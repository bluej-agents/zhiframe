"""Zero-key voiced mindmap MP4 pipeline using optional Edge-TTS + local FFmpeg."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import math
import shutil
from pathlib import Path

from .animation import caption_chunks, command
from .config import ROOT
from .errors import ProductError
from .mindmap_plan import make_mindmap_preview
from .narration import render_srt
from .storage import encoded
from .studio import StudioRenderer

PIPELINE = "project-mindmap-voiced-edge-v1"

EDGE_VOICES: dict[str, dict[str, str]] = {
    "zh-CN-YunxiNeural": {"id": "zh-CN-YunxiNeural", "label": "云希 · 温润男声（免费免 Key）"},
    "zh-CN-XiaoxiaoNeural": {"id": "zh-CN-XiaoxiaoNeural", "label": "晓晓 · 自然女声（免费免 Key）"},
    "zh-CN-YunjianNeural": {"id": "zh-CN-YunjianNeural", "label": "云健 · 沉稳解说（免费免 Key）"},
    "zh-CN-XiaoyiNeural": {"id": "zh-CN-XiaoyiNeural", "label": "晓伊 · 亲切女声（免费免 Key）"},
}
DEFAULT_EDGE_VOICE = "zh-CN-YunxiNeural"


def edge_tts_available() -> bool:
    return importlib.util.find_spec("edge_tts") is not None


def _rate_string(speed: float) -> str:
    pct = round((speed - 1.0) * 100)
    return f"+{pct}%" if pct >= 0 else f"{pct}%"


class EdgeTTSSynthesizer:
    """Synthesize Mandarin speech segments via edge-tts without requiring an API key."""

    def __init__(self, voice: str = DEFAULT_EDGE_VOICE, speed: float = 1.0):
        self.voice = voice if voice in EDGE_VOICES else DEFAULT_EDGE_VOICE
        self.speed = max(0.5, min(2.0, float(speed)))

    async def synthesize_to_file(self, text: str, output_path: Path) -> None:
        try:
            import edge_tts  # type: ignore[import-not-found]
        except ImportError:
            raise ProductError(
                "尚未安装免费语音依赖 edge-tts。请在本机虚拟环境运行：.venv/bin/python -m pip install edge-tts",
                code="edge_tts_missing",
                status=503,
            ) from None
        communicate = edge_tts.Communicate(text=text, voice=self.voice, rate=_rate_string(self.speed))
        await communicate.save(str(output_path))


def prepare_voiced(confirmation: dict, source: dict, voice: str = DEFAULT_EDGE_VOICE, speed: float = 1.0) -> dict:
    if voice not in EDGE_VOICES:
        raise ProductError("不支持该免费配音音色，请重新选择。", code="invalid_voice", status=422)
    speed = round(max(0.5, min(2.0, float(speed))), 2)
    plan = make_mindmap_preview(confirmation, source)
    segments = [
        {"id": "intro", "text": plan["title"].rstrip("。！？.!?") + "。" + plan["summary"]},
        *[
            {"id": s["id"], "text": s["title"].rstrip("。！？.!?") + "。" + s["body"]}
            for s in plan["sections"]
        ],
    ]
    total_chars = sum(len(seg["text"]) for seg in segments)
    if total_chars > 12000:
        raise ProductError("当前有声动画单次最多支持 12,000 字讲解内容，请精简确认稿后重试。", code="voiced_video_too_long", status=422)
    script = (ROOT / "web/mindmap-video.js").read_text(encoding="utf-8") + "\n" + (ROOT / "web/silent-mindmap.js").read_text(encoding="utf-8")
    style = (ROOT / "web/mindmap-video.css").read_text(encoding="utf-8")
    return {
        "scope": "project",
        "confirmation": confirmation,
        "plan": plan,
        "segments": segments,
        "voice": voice,
        "voice_label": EDGE_VOICES[voice]["label"],
        "speed": speed,
        "silent": False,
        "pipeline": PIPELINE,
        "renderer": hashlib.sha256((script + style + voice + str(speed)).encode()).hexdigest(),
        "scene_script": script,
        "scene_style": style,
    }


def require_voiced(store, jobs, pid: str, job_id: str) -> dict:
    job = jobs.get(job_id)
    if job.get("project_id") != pid or job["pipeline"] != PIPELINE:
        raise ProductError("没有找到这份有声动画。", code="voiced_video_missing", status=404)
    snapshot = store.confirmed_snapshot(pid)
    if snapshot["revision"] != job["revision"] or snapshot["source_hash"] != job["source_hash"]:
        raise ProductError("确认内容已变化，请重新确认后导出。", code="revision_conflict", status=409)
    return job


def _build_timed_plan(base_plan: dict, segments: list[dict], durations: list[float]) -> dict:
    plan = json.loads(json.dumps(base_plan))
    captions: list[dict] = []

    def add_captions(text: str, start: float, end: float) -> None:
        chunks = caption_chunks(text)
        total = max(1, sum(len(c) for c in chunks))
        cursor = start
        for chunk in chunks:
            nxt = cursor + (end - start) * len(chunk) / total
            captions.append({"text": chunk, "start": round(cursor, 3), "end": round(nxt, 3)})
            cursor = nxt

    intro_dur = max(1.0, float(durations[0]))
    plan["intro_end"] = round(intro_dur, 3)
    add_captions(segments[0]["text"], 0.0, intro_dur)
    cursor = intro_dur
    for section, seg, dur in zip(plan["sections"], segments[1:], durations[1:], strict=True):
        seg_dur = max(1.0, float(dur))
        section["start"] = round(cursor, 3)
        section["end"] = round(cursor + seg_dur, 3)
        add_captions(seg["text"], cursor, cursor + seg_dur)
        cursor += seg_dur
    if cursor > 600:
        raise ProductError("合成配音总时长超过 10 分钟，请精简确认内容后再导出。", code="voiced_video_too_long", status=422)
    plan["duration"] = round(cursor + 2.5, 3)
    plan["captions"] = captions
    plan["scene_mount"] = "mountSilentMindmap"
    plan["voiced"] = True
    plan["timing_status"] = "synthesized_audio"
    return plan


class VoicedRenderer(StudioRenderer):
    async def probe_duration(self, audio_path: Path) -> float:
        raw = await command(
            self.config.ffprobe_binary, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", audio_path, timeout=20,
        )
        try:
            dur = float(raw.strip())
        except ValueError:
            raise ProductError("无法读取合成配音时长，请重试。", code="invalid_audio", status=502) from None
        if dur <= 0.1 or dur > 600:
            raise ProductError("合成配音时长异常，请重试。", code="invalid_audio", status=502)
        return dur

    async def mux_voiced(self, plan: dict, directory: Path, audio_paths: list[Path]) -> None:
        listing = directory / "audio.ffconcat"
        listing.write_text(
            "ffconcat version 1.0\n" + "".join(f"file '{p.name}'\n" for p in audio_paths),
            encoding="utf-8",
        )
        merged_audio = directory / "narration.m4a"
        await command(
            self.config.ffmpeg_binary, "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", listing,
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            merged_audio, timeout=180,
        )
        pending = directory / "video.pending.mp4"
        await command(
            self.config.ffmpeg_binary, "-y", "-v", "error",
            "-i", directory / "silent.mp4",
            "-i", merged_audio,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "copy",
            "-movflags", "+faststart",
            pending, timeout=180,
        )
        raw = await command(
            self.config.ffprobe_binary, "-v", "error",
            "-show_entries", "stream=codec_type,width,height:format=duration",
            "-of", "json", pending, timeout=20,
        )
        data = json.loads(raw)
        video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
        audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
        if not video or not audio or (video["width"], video["height"]) != (1280, 720):
            raise ProductError("有声动画成片校验失败，请重试。", code="voiced_video_invalid", status=502)


async def produce_voiced(
    job: dict,
    prepared: dict,
    jobs,
    config,
    *,
    renderer_factory=None,
    synthesizer_factory=None,
) -> None:
    directory = jobs.directory(job["id"])

    def active():
        return require_voiced(jobs.store, jobs, job["project_id"], job["id"])

    try:
        active()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        worker = renderer_factory(config) if renderer_factory else VoicedRenderer(config)
        synthesizer = (
            synthesizer_factory(prepared["voice"], prepared["speed"])
            if synthesizer_factory
            else EdgeTTSSynthesizer(prepared["voice"], prepared["speed"])
        )
        jobs.update(job["id"], "structure")
        await worker.check()
        active()

        total_segments = len(prepared["segments"])
        jobs.update(job["id"], f"voice:0/{total_segments}")
        sem = asyncio.Semaphore(4)
        done_count = 0
        audio_paths: list[Path] = [directory / f"seg-{idx:03d}.mp3" for idx in range(total_segments)]
        durations: list[float] = [0.0] * total_segments

        async def synth_one(idx: int, segment: dict) -> None:
            nonlocal done_count
            seg_path = audio_paths[idx]
            async with sem:
                active()
                last_error: Exception | None = None
                for attempt in range(2):
                    try:
                        await asyncio.wait_for(
                            synthesizer.synthesize_to_file(segment["text"], seg_path),
                            timeout=45.0,
                        )
                        if seg_path.is_file() and seg_path.stat().st_size >= 32:
                            break
                        last_error = ProductError("免费语音合成返回了空音频，请检查网络后重试。", code="speech_failed", status=502)
                    except TimeoutError:
                        last_error = ProductError("免费语音合成响应超时，请检查网络后重试。", code="speech_timeout", status=504)
                    except ProductError as err:
                        if err.code == "edge_tts_missing":
                            raise
                        last_error = err
                    except Exception as err:
                        last_error = err
                    if attempt == 0:
                        await asyncio.sleep(0.5)
                else:
                    if isinstance(last_error, ProductError):
                        raise last_error
                    raise ProductError("免费语音合成失败，请检查网络后重试。", code="speech_failed", status=502) from None
                durations[idx] = await worker.probe_duration(seg_path)
                done_count += 1
                active()
                jobs.update(job["id"], f"voice:{done_count}/{total_segments}")

        await asyncio.gather(*(synth_one(i, seg) for i, seg in enumerate(prepared["segments"])))

        timed_plan = _build_timed_plan(prepared["plan"], prepared["segments"], durations)
        jobs.update(job["id"], "rendering", frames=0, frames_total=math.ceil(timed_plan["duration"] * 30))
        (directory / "plan.json").write_text(encoded(timed_plan), encoding="utf-8")
        (directory / "subtitles.srt").write_text(render_srt(timed_plan["captions"]), encoding="utf-8")
        (directory / "scene.js").write_text(prepared["scene_script"], encoding="utf-8")
        (directory / "scene.css").write_text(prepared["scene_style"], encoding="utf-8")

        def progress(done: int):
            active()
            jobs.update(job["id"], "rendering", frames=done)

        await worker.render_sample(timed_plan, directory, progress)
        active()
        jobs.update(job["id"], "muxing")
        await worker.mux_voiced(timed_plan, directory, audio_paths)
        active()
        (directory / "video.pending.mp4").replace(directory / "video.mp4")
        (directory / "silent.mp4").unlink(missing_ok=True)
        jobs.update(job["id"], "ready", status="completed")
    except asyncio.CancelledError:
        jobs.update(job["id"], "interrupted", status="failed", error="制作中断，可手动重试。")
        raise
    except Exception as error:
        jobs.update(
            job["id"],
            "failed",
            status="failed",
            error=error.message if isinstance(error, ProductError) else "有声动画未完成，请检查网络与本机制片工具后重试。",
        )
    finally:
        try:
            keep = jobs.store.confirmed_snapshot(job["project_id"]) == prepared["confirmation"]
        except ProductError:
            keep = False
        if not keep:
            shutil.rmtree(directory, ignore_errors=True)
