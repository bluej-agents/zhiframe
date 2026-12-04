"""Flow-map planning, opt-in speech, and offline HTML/SVG video rendering."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import shutil
from pathlib import Path

import httpx

from .config import ROOT, Settings
from .errors import ProductError

TEMPLATE_VERSION = "flow-map-v1"
VOICE_LABEL = "温润男声"
MAX_NARRATION = 2400


def make_plan(snapshot, voiced=False):
    draft = snapshot["draft"]
    scenes = [{"id": "overview", "title": draft["title"], "text": draft["summary"], "evidence": []}]
    scenes += [{"id": s["id"], "title": s["title"], "text": s["body"],
                "evidence": s["evidence"]} for s in draft["sections"]]
    for scene in scenes:
        # Read only confirmed wording. No new model call or semantic regrouping.
        scene["narration"] = scene["title"].rstrip("。！？.!?") + "。" + scene["text"]
    length = sum(len(s["narration"]) for s in scenes)
    if length > MAX_NARRATION:
        raise ProductError(f"当前流程全图最多支持 {MAX_NARRATION} 字讲解内容，请先精简并重新确认。不会静默删减。",
                           code="animation_too_long", status=422)
    return {"template": TEMPLATE_VERSION, "project_id": snapshot["project_id"], "revision": snapshot["revision"],
            "title": draft["title"], "voiced": voiced, "voice": VOICE_LABEL if voiced else None,
            "characters": length, "scenes": scenes}


def caption_chunks(text, limit=32):
    # Prefer punctuation boundaries; never omit any confirmed characters.
    parts = re.findall(r"[^，。！？；、,.!?;\n]+[，。！？；、,.!?;\n]*|[，。！？；、,.!?;\n]+", text)
    chunks = []
    for part in parts:
        for offset in range(0, len(part), limit):
            chunk = part[offset:offset + limit]
            if chunks and len(chunks[-1]) + len(chunk) <= limit:
                chunks[-1] += chunk
            else:
                chunks.append(chunk)
    return chunks or [text]


def time_plan(plan, durations):
    result = json.loads(json.dumps(plan))
    offset = 0.0
    for scene, duration in zip(result["scenes"], durations, strict=True):
        if not math.isfinite(duration) or not 0.1 < duration <= 900:
            raise ProductError("配音长度异常，未生成视频。", code="invalid_audio", status=502)
        scene.update(start=offset, duration=duration)
        chunks = caption_chunks(scene["narration"])
        count = sum(len(c) for c in chunks)
        cursor = offset
        scene["captions"] = []
        for chunk in chunks:
            end = cursor + duration * len(chunk) / count
            scene["captions"].append({"text": chunk, "start": cursor, "end": end})
            cursor = end
        offset += duration
    result["duration"] = offset
    result["caption_timing"] = "character-weighted-within-audio-segment" if plan["voiced"] else "reading-pace"
    return result


async def command(*args, timeout=900):
    try:
        process = await asyncio.create_subprocess_exec(*map(str, args), stdout=asyncio.subprocess.PIPE,
                                                       stderr=asyncio.subprocess.PIPE)
    except OSError:
        raise ProductError("视频制作工具尚未就绪，请按开发说明配置 Node、Chromium 和 FFmpeg。",
                           code="renderer_not_configured", status=503) from None
    try:
        stdout, _stderr = await asyncio.wait_for(process.communicate(), timeout)
    except (asyncio.CancelledError, TimeoutError):
        if process.returncode is None:
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            process.kill()
            await process.wait()
        raise
    if process.returncode:
        raise ProductError("视频制作没有完成，请检查本机浏览器与视频工具配置后重试。",
                           code="render_failed", status=503)
    return stdout


class MiniMaxSpeech:
    def __init__(self, config, *, transport=None):
        self.config, self.transport = config, transport

    async def synthesize(self, text):
        if not self.config.speech_ready:
            raise ProductError("温润男声待配置。配置 API 额度并明确启用后才能合成。", code="speech_not_configured", status=503)
        payload = {"model": self.config.speech_model, "text": text, "stream": False, "output_format": "hex",
                   "language_boost": "Chinese", "voice_setting": {"voice_id": self.config.speech_voice,
                   "speed": self.config.speech_speed, "vol": 1, "pitch": 0},
                   "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3", "channel": 1}}
        try:
            # Never retry a potentially charged request automatically. No redirected credentials.
            async with httpx.AsyncClient(timeout=120, transport=self.transport, follow_redirects=False) as client:
                response = await client.post(self.config.speech_base_url.rstrip('/')+"/t2a_v2", json=payload,
                                             headers={"Authorization": "Bearer " + self.config.speech_api_key})
            if response.status_code != 200:
                raise ValueError("provider_http_error")
            data = response.json()
            if data.get("base_resp", {}).get("status_code") != 0 or data.get("data", {}).get("status") != 2:
                raise ValueError("provider_error")
            audio_hex = data["data"]["audio"]
            if not isinstance(audio_hex, str) or len(audio_hex) > 32_000_000:
                raise ValueError("invalid_audio")
            audio = bytes.fromhex(audio_hex)
            if len(audio) < 32:
                raise ValueError("empty_audio")
            return audio
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ProductError("配音服务未返回可用音频，请检查 API 密钥、额度和音色权限。不会自动重试或更换音色。",
                               code="speech_failed", status=502) from None


class FlowRenderer:
    def __init__(self, config: Settings):
        self.config = config

    async def check(self):
        await command(self.config.ffmpeg_binary, "-version", timeout=10)
        await command(self.config.ffprobe_binary, "-version", timeout=10)
        await command(self.config.node_binary, ROOT / "scripts/render_flow.mjs", "--check",
                      self.config.chromium_binary, timeout=35)

    async def duration(self, path):
        result = await command(self.config.ffprobe_binary, "-v", "error", "-show_entries", "format=duration",
                               "-of", "default=noprint_wrappers=1:nokey=1", path, timeout=20)
        try:
            return float(result.strip())
        except ValueError:
            raise ProductError("无法读取配音长度，请重新检查音频。", code="invalid_audio", status=502) from None

    async def render(self, plan, directory, audio_paths):
        (directory / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        config = {"plan": str(directory / "plan.json"), "output": str(directory / "silent.mp4"),
                  "ffmpeg": self.config.ffmpeg_binary, "chromium": self.config.chromium_binary,
                  "script": str(ROOT / "web/flow-map.js"), "style": str(ROOT / "web/flow-map.css")}
        (directory / "render.json").write_text(json.dumps(config), encoding="utf-8")
        await command(self.config.node_binary, ROOT / "scripts/render_flow.mjs", directory / "render.json")
        temporary = directory / "video.pending.mp4"
        if audio_paths:
            # Paths are generated numeric filenames, never filenames supplied by a user.
            listing = directory / "audio.ffconcat"
            listing.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.name}'\n" for p in audio_paths), encoding="utf-8")
            await command(self.config.ffmpeg_binary, "-y", "-v", "error", "-i", directory / "silent.mp4",
                          "-f", "concat", "-safe", "1", "-i", listing, "-map", "0:v:0", "-map", "1:a:0",
                          "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", temporary)
        else:
            shutil.copyfile(directory / "silent.mp4", temporary)
        temporary.replace(directory / "video.mp4")
        (directory / "silent.mp4").unlink(missing_ok=True)


async def produce_animation(job, plan, jobs, config, *, speech_factory=None, renderer_factory=None):
    renderer = renderer_factory(config) if renderer_factory else FlowRenderer(config)
    directory = config.data_dir / "animations" / job["project_id"] / job["id"]
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        if not jobs.active(job["id"]):
            return
        await renderer.check()  # Discover renderer failure before spending on speech.
        audio_paths, durations = [], []
        speech = speech_factory(config) if speech_factory else MiniMaxSpeech(config)
        cache = config.data_dir / "speech-cache" / plan["project_id"]
        for i, scene in enumerate(plan["scenes"]):
            if not jobs.active(job["id"]):
                jobs.update(job["id"], phase="stale", status="failed", error="内容已修改，请重新确认后生成。")
                return
            if plan["voiced"]:
                jobs.update(job["id"], phase=f"speech:{i + 1}/{len(plan['scenes'])}")
                cache.mkdir(parents=True, exist_ok=True, mode=0o700)
                digest = hashlib.sha256(json.dumps([config.speech_base_url, config.speech_model, config.speech_voice, config.speech_speed,
                                                   scene["narration"]], ensure_ascii=False).encode()).hexdigest()
                audio = cache / (digest + ".mp3")
                if not audio.exists():
                    content = await speech.synthesize(scene["narration"])
                    pending = cache / (job["id"] + ".pending.mp3")
                    pending.write_bytes(content)
                    await renderer.duration(pending)
                    pending.replace(audio)
                target = directory / f"audio-{i:02d}.mp3"
                shutil.copyfile(audio, target)
                audio_paths.append(target)
                durations.append(await renderer.duration(target))
            else:
                durations.append(max(4, len(scene["narration"]) / 5))
        timed = time_plan(plan, durations)
        jobs.update(job["id"], phase="rendering", plan=timed)
        await renderer.render(timed, directory, audio_paths)
        if jobs.active(job["id"]):
            jobs.update(job["id"], phase="ready", status="completed")
        else:
            jobs.update(job["id"], phase="stale", status="failed", error="内容已修改，请重新确认后生成。")
            shutil.rmtree(directory, ignore_errors=True)
    except asyncio.CancelledError:
        jobs.update(job["id"], phase="interrupted", status="failed", error="生成已中断，请手动重试。已成功的配音片段会复用。")
        raise
    except Exception as error:
        message = error.message if isinstance(error, ProductError) else "动画未生成完成，请检查本机制作环境后重试。"
        jobs.update(job["id"], phase="failed", status="failed", error=message)
    finally:
        # Deleting a project while a render is running must not leave its output behind.
        with jobs.store.connection() as db:
            exists = db.execute("SELECT 1 FROM animations WHERE id=?", (job["id"],)).fetchone()
        if not exists:
            shutil.rmtree(directory, ignore_errors=True)
            with jobs.store.connection() as db:
                project_exists = db.execute("SELECT 1 FROM projects WHERE id=?", (plan["project_id"],)).fetchone()
            if not project_exists:
                shutil.rmtree(config.data_dir / "speech-cache" / plan["project_id"], ignore_errors=True)
