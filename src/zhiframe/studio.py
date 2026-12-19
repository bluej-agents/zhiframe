"""Full confirmed-sample jobs using explicitly imported local assets; no online speech."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import shutil
import struct
import wave
from pathlib import Path
from uuid import UUID, uuid4

from .animation import FlowRenderer, command
from .complete_plan import validate_complete_plan
from .config import ROOT
from .errors import ProductError
from .storage import encoded, now

VOICES = {"male": "温润男声", "female": "温柔女教师"}
TEMPLATE = "mindmap"
PIPELINE_VERSION = "confirmed-mindmap-complete-v2"


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def sample_bundle(config):
    try:
        value = json.loads((config.data_dir / 'studio-complete/sample.json').read_text(encoding='utf-8'))
        validate_complete_plan(value['plan'], value['snapshot'], value['audio_duration'])
        return value
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        raise ProductError('当前设备尚未准备好完整示例，请先导入完整内容与对应配音。', code='studio_sample_unavailable', status=503) from None


def sample_plan(config):
    return sample_bundle(config)['plan']


def renderer_signature():
    return hashlib.sha256(b''.join((ROOT / p).read_bytes() for p in
        ('web/mindmap-complete.js', 'web/mindmap-complete.css', 'scripts/render_flow.mjs'))).hexdigest()


def validate_voice(audio: Path, manifest: dict, voice: str, plan: dict):
    try:
        if voice not in VOICES or manifest['voice'] != voice or manifest['sample_digest'] != digest(plan):
            raise ValueError()
        if audio.stat().st_size > 64 * 1024 * 1024:
            raise ValueError()
        if hashlib.sha256(audio.read_bytes()).hexdigest() != manifest['audio_sha256']:
            raise ValueError()
        with wave.open(str(audio), 'rb') as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or not 8000 <= wav.getframerate() <= 48000:
                raise ValueError()
            duration = wav.getnframes() / wav.getframerate()
        if not .1 < duration <= 600 or manifest['plan']['audio_sha256'] != manifest['audio_sha256']:
            raise ValueError()
        validate_complete_plan(manifest['plan'], manifest['snapshot'], duration)
        # A voice may have its own timings, but must cover exactly the same confirmed content.
        expected = {'project_id': plan['project_id'], 'revision': plan['revision'], 'source_hash': plan['source_hash'],
                    'draft': {'title': plan['title'], 'summary': plan['summary'],
                              'sections': [{key: s[key] for key in ('id', 'title', 'body', 'evidence')} for s in plan['sections']]}}
        if manifest['snapshot'] != expected:
            raise ValueError()
    except (KeyError, TypeError, ValueError, OSError, wave.Error, EOFError, ZeroDivisionError, OverflowError, struct.error):
        raise ProductError('这条完整配音缺失或与当前内容不匹配，请重新准备后再制作。', code='studio_voice_unavailable', status=503) from None


def load_voice(config, voice, plan):
    if voice not in VOICES:
        raise ProductError('请选择当前支持的配音。', status=422)
    try:
        index = json.loads((config.data_dir / 'studio-complete' / (voice + '.json')).read_text())
        asset = str(UUID(index['asset_id']))
        directory = config.data_dir / 'studio-complete/assets' / asset
        manifest = json.loads((directory / 'manifest.json').read_text())
    except (OSError, ValueError, TypeError, KeyError):
        raise ProductError('这条完整配音尚未准备好，请选择可用声音。', code='studio_voice_unavailable', status=503) from None
    audio = directory / 'source.wav'
    validate_voice(audio, manifest, voice, plan)
    return audio, manifest


def import_voice(config, voice, audio, timing):
    """Import a validated full plan/snapshot/WAV atomically; never synthesize speech."""
    plan, snapshot = timing['plan'], timing['snapshot']
    with wave.open(str(audio), 'rb') as wav:
        duration = wav.getnframes() / wav.getframerate()
    if voice == 'male' or not (config.data_dir / 'studio-complete/sample.json').exists():
        preview = plan
    else:
        preview = sample_plan(config)
    manifest = {'voice': voice, 'sample_digest': digest(preview), 'audio_sha256': timing['source_audio_sha256'],
                'plan': plan, 'snapshot': snapshot}
    validate_voice(audio, manifest, voice, preview)
    base = config.data_dir / 'studio-complete'
    asset_id = str(uuid4())
    directory = base / 'assets' / asset_id
    directory.mkdir(parents=True, mode=0o700)
    shutil.copyfile(audio, directory / 'source.wav')
    # Verify the immutable copied bytes before publishing any pointer.
    validate_voice(directory / 'source.wav', manifest, voice, preview)
    (directory / 'manifest.json').write_text(encoded(manifest), encoding='utf-8')
    def publish(name, value):
        temp = base / (name + '.' + str(uuid4()) + '.pending')
        temp.write_text(encoded(value), encoding='utf-8')
        temp.replace(base / name)
    publish(voice + '.json', {'asset_id': asset_id})
    if preview is plan:
        publish('sample.json', {'plan': plan, 'snapshot': snapshot, 'audio_duration': duration})


class StudioJobs:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS studio_jobs (
                id TEXT PRIMARY KEY, job_key TEXT NOT NULL, voice TEXT NOT NULL,
                status TEXT NOT NULL, phase TEXT NOT NULL, frames_done INTEGER NOT NULL DEFAULT 0,
                frames_total INTEGER NOT NULL DEFAULT 450, snapshot_json TEXT NOT NULL,
                error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS studio_job_key ON studio_jobs(job_key);
            """)

    def directory(self, job_id):
        return self.store.data_dir / "studio-jobs" / job_id

    @staticmethod
    def public(row):
        snapshot = json.loads(row['snapshot_json'])
        scoped = {key: snapshot['confirmation'][key] for key in ('project_id', 'revision', 'source_hash')} if snapshot.get('scope') == 'project' else {}
        return {**{key: row[key] for key in ("id", "voice", "status", "phase", "frames_done", "frames_total", "error", "created_at", "updated_at")},
                **scoped,
                "template": TEMPLATE, "duration": json.loads(row['snapshot_json'])['plan']['duration'],
                "pipeline": json.loads(row['snapshot_json']).get('pipeline', 'legacy'),
                "voice_label": '无配音' if snapshot.get('silent') else snapshot.get('voice_label') or VOICES.get(row["voice"], row["voice"])}

    def get(self, job_id):
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM studio_jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise ProductError("没有找到这次制作，请返回设置重新开始。", code="studio_not_found", status=404)
            return self.public(row)

    def claim(self, snapshot, *, redo=False):
        key = digest(snapshot)
        with self.store.connection(write=True) as db:
            rows = db.execute("SELECT * FROM studio_jobs WHERE job_key=? AND status IN ('queued','running','completed') ORDER BY created_at DESC", (key,)).fetchall()
            for row in rows:
                if row["status"] != "completed":
                    return self.public(row), False
                if not (self.directory(row["id"]) / "video.mp4").is_file():
                    db.execute("UPDATE studio_jobs SET status='failed',error=?,updated_at=? WHERE id=?", ("成片文件已缺失，可以重新制作。", now(), row["id"]))
                elif not redo:
                    return self.public(row), False
            if db.execute("SELECT count(*) FROM studio_jobs WHERE status IN ('queued','running')").fetchone()[0] >= 4:
                raise ProductError("已有制作任务在排队，请稍后再试。", code="studio_busy", status=429)
            job_id, timestamp = str(uuid4()), now()
            db.execute("INSERT INTO studio_jobs(id,job_key,voice,status,phase,frames_total,snapshot_json,created_at,updated_at) VALUES(?,?,?,'queued','queued',?,?,?,?)",
                       (job_id, key, snapshot["voice"], math.ceil(snapshot["plan"]["duration"] * 30), encoded(snapshot), timestamp, timestamp))
            return self.public(db.execute("SELECT * FROM studio_jobs WHERE id=?", (job_id,)).fetchone()), True

    def update(self, job_id, phase, *, status="running", frames=None, frames_total=None, error=None):
        with self.store.connection(write=True) as db:
            db.execute("""UPDATE studio_jobs SET status=?,phase=?,frames_done=COALESCE(?,frames_done),
                          frames_total=COALESCE(?,frames_total),error=?,updated_at=?
                          WHERE id=? AND status IN ('queued','running')""", (status, phase, frames, frames_total, error, now(), job_id))

    def recover(self):
        with self.store.connection(write=True) as db:
            db.execute("UPDATE studio_jobs SET status='failed',error=?,updated_at=? WHERE status IN ('queued','running')",
                       ("上次制作因服务重启中断。已有音轨保留，请手动重试，不会自动扣费。", now()))

    def artifact(self, job_id):
        job = self.get(job_id)
        path = self.directory(job["id"]) / "video.mp4"
        if job["status"] != "completed" or not path.is_file():
            raise ProductError("视频尚未完成或文件已缺失，请查看制作状态后重试。", code="studio_not_ready", status=409)
        return path


class StudioRenderer(FlowRenderer):
    async def render_sample(self, plan, directory, progress):
        config = {"plan": str(directory / "plan.json"), "output": str(directory / "silent.mp4"),
                  "script": str(directory / "scene.js"), "style": str(directory / "scene.css"),
                  "mount": plan.get('scene_mount', "mountCompleteMindmap"), "fps": 30, "ffmpeg": self.config.ffmpeg_binary,
                  "chromium": self.config.chromium_binary, "progress": str(directory / "render-progress.json")}
        (directory / "render.json").write_text(encoded(config), encoding="utf-8")
        total = math.ceil(plan['duration'] * 30)
        task = asyncio.create_task(command(self.config.node_binary, ROOT / "scripts/render_flow.mjs", directory / "render.json", timeout=900))
        try:
            while not task.done():
                try:
                    value = json.loads((directory / "render-progress.json").read_text(encoding="utf-8"))
                    if value["total"] == total and 0 <= value["done"] <= total:
                        progress(value["done"])
                except (OSError, ValueError, KeyError, TypeError):
                    pass
                await asyncio.wait({task}, timeout=.4)
            await task
            progress(total)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def mux(self, plan, manifest, directory):
        await command(self.config.ffmpeg_binary, '-y', '-v', 'error', '-i', directory / 'silent.mp4',
                      '-i', directory / 'source.wav', '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy',
                      '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11,apad', '-c:a', 'aac', '-b:a', '160k',
                      '-t', str(plan['duration']), '-movflags', '+faststart', directory / 'video.pending.mp4', timeout=120)

    async def verify(self, directory):
        plan = json.loads((directory / 'plan.json').read_text())
        path = directory / 'video.pending.mp4'
        raw = await command(self.config.ffprobe_binary, '-v', 'error', '-show_entries',
                            'stream=codec_type,width,height:format=duration', '-of', 'json', path, timeout=20)
        result = json.loads(raw)
        video = next(s for s in result['streams'] if s['codec_type'] == 'video')
        if (video['width'], video['height']) != (1280, 720) or abs(float(result['format']['duration']) - plan['duration']) > .08 or not any(s['codec_type'] == 'audio' for s in result['streams']):
            raise ProductError('成片校验未通过，请重试。', code='studio_invalid_video', status=502)
        await command(self.config.ffmpeg_binary, '-v', 'error', '-i', path, '-f', 'null', '-', timeout=120)


async def produce_sample(job, snapshot, jobs, config, renderer_factory=None):
    directory = jobs.directory(job['id'])
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        worker = renderer_factory(config) if renderer_factory else StudioRenderer(config)
        jobs.update(job['id'], 'structure')
        await worker.check()
        plan = snapshot['plan']
        (directory / 'plan.json').write_text(encoded(plan), encoding='utf-8')
        jobs.update(job['id'], 'voice')
        source, manifest = load_voice(config, job['voice'], snapshot['sample_plan'])
        if manifest != snapshot['manifest']:
            raise ProductError('配音在制作前发生变化，请返回设置重新开始。', status=409)
        shutil.copyfile(source, directory / 'source.wav')
        validate_voice(directory / 'source.wav', manifest, job['voice'], snapshot['sample_plan'])
        jobs.update(job['id'], 'rendering')
        if renderer_signature() != snapshot['renderer']:
            raise ProductError('模板在排队期间已更新，请返回设置重新开始。', status=409)
        (directory / 'scene.js').write_text(snapshot['scene_script'], encoding='utf-8')
        (directory / 'scene.css').write_text(snapshot['scene_style'], encoding='utf-8')
        await worker.render_sample(plan, directory, lambda done: jobs.update(job['id'], 'rendering', frames=done))
        jobs.update(job['id'], 'muxing')
        await worker.mux(plan, manifest, directory)
        jobs.update(job['id'], 'validating')
        await worker.verify(directory)
        (directory / 'video.pending.mp4').replace(directory / 'video.mp4')
        jobs.update(job['id'], 'ready', status='completed', frames=math.ceil(plan['duration'] * 30))
    except asyncio.CancelledError:
        jobs.update(job['id'], jobs.get(job['id'])['phase'], status='failed', error='制作因服务停止中断，请手动重试。请返回设置重新开始。')
        raise
    except Exception as error:
        message = error.message if isinstance(error, ProductError) else '这次动画未能制作完成，请检查本机制片工具后重试。'
        jobs.update(job['id'], jobs.get(job['id'])['phase'], status='failed', error=message)
