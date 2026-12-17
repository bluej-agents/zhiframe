"""Project-bound, explicitly imported narration; no online speech or credit spending."""
from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import struct
import wave
from pathlib import Path
from uuid import UUID, uuid4

from .complete_plan import validate_complete_plan
from .config import ROOT
from .errors import ProductError
from .storage import encoded
from .studio import StudioRenderer, digest

PIPELINE = 'project-mindmap-voice-v1'


def assets_base(config, project_id):
    return config.data_dir / 'project-voices' / str(UUID(project_id))


def check_asset(audio, manifest, snapshot):
    try:
        if manifest['snapshot'] != snapshot or manifest['voice'] != 'male':
            raise ValueError()
        if audio.stat().st_size > 64 * 1024 * 1024 or hashlib.sha256(audio.read_bytes()).hexdigest() != manifest['audio_sha256']:
            raise ValueError()
        with wave.open(str(audio), 'rb') as wav:
            duration = wav.getnframes() / wav.getframerate()
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or not 8000 <= wav.getframerate() <= 48000 or not .1 < duration <= 600:
                raise ValueError()
        if manifest['plan']['audio_sha256'] != manifest['audio_sha256']:
            raise ValueError()
        validate_complete_plan(manifest['plan'], snapshot, duration, required_sections=None)
    except (OSError, ValueError, KeyError, TypeError, wave.Error, EOFError, ZeroDivisionError, OverflowError, struct.error):
        raise ProductError('配音或时点与这份确认内容不匹配，请重新准备。', code='project_voice_unavailable', status=503) from None


def load_project_voice(config, snapshot, asset_id=None):
    try:
        base = assets_base(config, snapshot['project_id'])
        asset_id = str(UUID(asset_id or json.loads((base/'male.json').read_text())['asset_id']))
        directory = base/'assets'/asset_id
        manifest = json.loads((directory/'manifest.json').read_text())
        audio = directory/'source.wav'
        check_asset(audio, manifest, snapshot)
        return audio, manifest, asset_id
    except (OSError, ValueError, KeyError, TypeError):
        raise ProductError('这份资料的温润男声尚未准备好。', code='project_voice_unavailable', status=503) from None


def import_project_voice(config, store, snapshot, audio: Path, plan):
    current = store.confirmed_snapshot(snapshot['project_id'])
    if current != snapshot:
        raise ProductError('确认内容已变化，请按当前版本重新准备配音。', status=409)
    manifest = {'voice':'male', 'snapshot':snapshot, 'plan':plan, 'audio_sha256':plan['audio_sha256']}
    check_asset(audio, manifest, snapshot)
    base = assets_base(config, snapshot['project_id'])
    asset_id = str(uuid4()); directory = base/'assets'/asset_id
    directory.mkdir(parents=True, mode=0o700)
    try:
        shutil.copyfile(audio, directory/'source.wav')
        check_asset(directory/'source.wav', manifest, snapshot)
        if store.confirmed_snapshot(snapshot['project_id']) != snapshot:
            raise ProductError('确认内容已变化，未发布这条配音。', status=409)
        (directory/'manifest.json').write_text(encoded(manifest), encoding='utf-8')
        pending = base/(str(uuid4())+'.pending')
        pending.write_text(encoded({'asset_id':asset_id}), encoding='utf-8')
        pending.replace(base/'male.json')
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def signature():
    return hashlib.sha256(b''.join((ROOT/p).read_bytes() for p in
        ('web/mindmap-video.js','web/mindmap-video.css','scripts/render_flow.mjs'))).hexdigest()


def prepare_project_video(config, confirmation):
    _, manifest, asset_id = load_project_voice(config, confirmation)
    return {'scope':'project', 'confirmation':confirmation, 'plan':manifest['plan'], 'manifest':manifest,
            'asset_id':asset_id, 'voice':'male', 'renderer':signature(), 'pipeline':PIPELINE,
            'scene_script':(ROOT/'web/mindmap-video.js').read_text(encoding='utf-8'),
            'scene_style':(ROOT/'web/mindmap-video.css').read_text(encoding='utf-8')}


def require_current(store, jobs, project_id, job_id):
    job = jobs.get(job_id)
    if job.get('project_id') != project_id or job['pipeline'] != PIPELINE:
        raise ProductError('没有找到这份资料的制作任务。', code='project_video_missing', status=404)
    current = store.confirmed_snapshot(project_id)
    if current['revision'] != job['revision'] or current['source_hash'] != job['source_hash']:
        raise ProductError('确认内容已变化，请重新确认后制作。', code='project_video_stale', status=409)
    return job


def latest_project_video(jobs, prepared):
    key = digest(prepared)
    with jobs.store.connection() as db:
        row = db.execute("SELECT * FROM studio_jobs WHERE job_key=? ORDER BY created_at DESC LIMIT 1", (key,)).fetchone()
    if row is None:
        return None
    job = jobs.public(row)
    if job['status'] == 'completed' and not (jobs.directory(job['id'])/'video.mp4').is_file():
        return None
    return job


async def produce_project_video(job, snapshot, jobs, config, renderer_factory=None):
    directory = jobs.directory(job['id'])
    def active():
        require_current(jobs.store, jobs, job['project_id'], job['id'])
    try:
        active(); directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        worker = renderer_factory(config) if renderer_factory else StudioRenderer(config)
        jobs.update(job['id'],'structure'); await worker.check(); active()
        plan = snapshot['plan']
        (directory/'plan.json').write_text(encoded(plan), encoding='utf-8')
        jobs.update(job['id'],'voice')
        source, manifest, _ = load_project_voice(config, snapshot['confirmation'], snapshot['asset_id'])
        if manifest != snapshot['manifest'] or signature() != snapshot['renderer']:
            raise ProductError('制作素材已变化，请重新开始。', status=409)
        shutil.copyfile(source, directory/'source.wav'); check_asset(directory/'source.wav',manifest,snapshot['confirmation'])
        (directory/'scene.js').write_text(snapshot['scene_script'],encoding='utf-8')
        (directory/'scene.css').write_text(snapshot['scene_style'],encoding='utf-8')
        def progress(done):
            active(); jobs.update(job['id'],'rendering',frames=done)
        jobs.update(job['id'],'rendering'); await worker.render_sample(plan,directory,progress)
        active(); jobs.update(job['id'],'muxing'); await worker.mux(plan,manifest,directory)
        active(); jobs.update(job['id'],'validating'); await worker.verify(directory); active()
        (directory/'video.pending.mp4').replace(directory/'video.mp4')
        jobs.update(job['id'],'ready',status='completed')
    except asyncio.CancelledError:
        jobs.update(job['id'],'interrupted',status='failed',error='制作中断，配音保留，可手动重试。')
        raise
    except Exception as error:
        jobs.update(job['id'],'failed',status='failed',error=error.message if isinstance(error,ProductError) else '制作未完成，请检查本机工具后重试。')
    finally:
        try:
            current = jobs.store.confirmed_snapshot(job['project_id'])
            keep = current == snapshot['confirmation']
        except ProductError:
            keep = False
        if not keep:
            shutil.rmtree(directory,ignore_errors=True)


def delete_project_videos(store, jobs, project_ids):
    with store.connection(write=True) as db:
        rows = db.execute('SELECT id,snapshot_json FROM studio_jobs').fetchall()
        ids = []
        for row in rows:
            snapshot = json.loads(row['snapshot_json'])
            if snapshot.get('scope') == 'project' and snapshot['confirmation']['project_id'] in project_ids:
                ids.append(row['id'])
        db.executemany('DELETE FROM studio_jobs WHERE id=?', [(job_id,) for job_id in ids])
    for job_id in ids:
        shutil.rmtree(jobs.directory(job_id),ignore_errors=True)
    for project_id in project_ids:
        shutil.rmtree(store.data_dir/'project-voices'/str(UUID(project_id)),ignore_errors=True)
