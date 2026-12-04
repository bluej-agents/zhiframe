from __future__ import annotations

import asyncio
import json
import re
import hashlib
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable, Literal
from uuid import UUID

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import ROOT, Settings, get_settings
from .distillation import DeepSeekDistiller, DistillationWorkflow, validate_evidence
from .errors import ProductError
from .models import ParsedSource, RevisionRequest, SaveDraftRequest
from .mindmap_plan import make_mindmap_preview
from .knowledge_groups import DeepSeekGrouper, GroupingWorkflow, GroupStore
from .local_settings import LocalSettings, LocalSettingsRequest
from .narration import NarrationStore
from .silent_video import prepare_silent, produce_silent, require_silent
from .project_video import (delete_project_videos, latest_project_video,
                            prepare_project_video, produce_project_video, require_current)
from .parsing import MAX_FILE_BYTES, parse_document
from .review import ContentReviewWorkflow, DeepSeekReviewer
from .storage import Store
from .animation import MiniMaxSpeech, make_plan, produce_animation
from .animation_store import AnimationStore
from .studio import VOICES, PIPELINE_VERSION, StudioJobs, digest, load_voice, produce_sample, renderer_signature, sample_plan

PREFIX = "/zhiframe"


class AnimationRequest(BaseModel):
    revision: int = Field(ge=0)
    voiced: bool = False


class StudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: Literal["mindmap"]
    voice: Literal["male", "female"]
    sample_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    redo: bool = False


class ProjectVideoRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)
    voice: Literal['male'] = 'male'
    asset_digest: str = Field(pattern=r'^[a-f0-9]{64}$')
    redo: bool = False


class NarrationRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    revision: int=Field(ge=0)
    text: str=Field(min_length=1,max_length=60000)


class SilentVideoRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision: int=Field(ge=0)
    input_digest: str=Field(pattern=r'^[a-f0-9]{64}$')
    redo: bool=False


class SpeechPreviewRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    allow_charge: bool=False


def create_app(settings: Settings | None = None, provider_factory: Callable | None = None,
               reviewer_factory: Callable | None = None, *, speech_factory: Callable | None = None,
               renderer_factory: Callable | None = None, studio_renderer_factory: Callable | None = None,
               grouper_factory: Callable | None = None, settings_path: Path | None = None,
               silent_renderer_factory: Callable | None = None) -> FastAPI:
    current_settings = (lambda: settings) if settings is not None else lambda: get_settings(settings_path)
    store = Store(current_settings().data_dir)
    animations = AnimationStore(store)
    studio_jobs = StudioJobs(store)
    knowledge_groups = GroupStore(store)
    narration = NarrationStore(store)
    local_settings = LocalSettings(settings_path or (ROOT/'.env' if settings is None else store.data_dir/'local-settings.env'),writable=settings is None)
    tasks: set[asyncio.Task] = set()
    semaphore = asyncio.Semaphore(1)
    render_semaphore = asyncio.Semaphore(1)
    preview_lock = asyncio.Lock()
    last_preview = 0.0

    @asynccontextmanager
    async def lifespan(app):
        store.recover_interrupted()
        animations.recover()
        studio_jobs.recover()
        knowledge_groups.recover()
        yield
        for task in list(tasks):
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="知象", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    app.state.store = store
    app.state.knowledge_groups = knowledge_groups

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"error": {"code": "invalid_origin", "message": "请从知象页面内操作。"}}, status_code=403)
            length = request.headers.get("content-length")
            if length and (not length.isdigit() or int(length) > MAX_FILE_BYTES + 1024 * 1024):
                return JSONResponse({"error": {"code": "file_too_large", "message": "文件太大，当前版本最多支持8MB。"}}, status_code=413)
        response = await call_next(request)
        if request.url.path.startswith(f"{PREFIX}/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ProductError)
    async def product_error(request, error: ProductError):
        return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        # Do not echo uploaded text, credential values or the whole validation payload.
        return JSONResponse({"error": {"code": "invalid_fields", "message": "内容未能保存，请检查是否有空白字段、过长内容或缺失的引用。"}}, status_code=422)

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse(f"{PREFIX}/")

    @app.get(PREFIX, include_in_schema=False)
    async def slash():
        return RedirectResponse(f"{PREFIX}/")

    @app.get(f"{PREFIX}/", include_in_schema=False)
    async def index():
        return studio_page('index.html')

    @app.get(f"{PREFIX}/api/health")
    async def health():
        return {"ok": True}

    def studio_page(name):
        # HTML and its transitive modules share a content revision, so an existing
        # browser cache cannot mix the old short template with the complete plan.
        revision = hashlib.sha256()
        for file in sorted((ROOT / 'web').iterdir()):
            if file.suffix in {'.js', '.css', '.html'}:
                revision.update(file.name.encode())
                revision.update(file.read_bytes())
        version = revision.hexdigest()[:16]
        html = (ROOT / 'web' / name).read_text(encoding='utf-8')
        html = re.sub(r'(/zhiframe/static/[A-Za-z0-9_.-]+\.(?:js|css|html))(?=["\'])',
                      lambda match: match[1] + '?v=' + version, html)
        return HTMLResponse(html, headers={'Cache-Control': 'no-store'})

    @app.get(f"{PREFIX}/studio-preview", include_in_schema=False)
    async def studio_preview():
        return studio_page('studio-preview.html')

    @app.get(f"{PREFIX}/settings", include_in_schema=False)
    async def settings_page():
        return studio_page('settings.html')

    # Register before StaticFiles so the iframe also receives versioned entry assets.
    @app.get(f"{PREFIX}/static/mindmap-scene.html", include_in_schema=False)
    async def complete_mindmap_scene():
        return studio_page('mindmap-scene.html')

    @app.get(f"{PREFIX}/api/mindmap-demo", include_in_schema=False)
    async def mindmap_demo():
        return sample_plan(current_settings())

    @app.get(f"{PREFIX}/api/mindmap-demo/video", include_in_schema=False)
    async def mindmap_demo_video():
        with store.connection() as db:
            rows = db.execute("SELECT * FROM studio_jobs WHERE status='completed' ORDER BY updated_at DESC").fetchall()
        for row in rows:
            if json.loads(row['snapshot_json']).get('pipeline') == PIPELINE_VERSION:
                path = studio_jobs.directory(row['id']) / 'video.mp4'
                if path.is_file():
                    return FileResponse(path, media_type='video/mp4', filename='zhiframe-complete.mp4')
        raise ProductError('还没有制作完成的完整视频，请先开始生成。', code='sample_video_missing', status=404)

    @app.get(f"{PREFIX}/api/studio/config")
    async def studio_configuration():
        config = current_settings()
        try:
            plan = sample_plan(config)
        except ProductError:
            plan = None
        voices = []
        for voice, label in VOICES.items():
            try:
                if plan is None:
                    raise ProductError('完整内容尚未准备好。')
                load_voice(config, voice, plan)
                ready = True
            except ProductError:
                ready = False
            voices.append({'id': voice, 'label': label, 'ready': ready})
        return {'sample_digest': digest(plan) if plan else None, 'title': plan['title'] if plan else '从游戏构思到可迭代原型',
                'duration': plan['duration'] if plan else None, 'pipeline': PIPELINE_VERSION,
                'template': 'mindmap', 'voices': voices,
                'notice': '当前演示贪吃蛇教程的六条完整确认内容，其他资料的制作仍待接入。' if plan else '当前设备尚未准备好完整示例。'}

    @app.get(f"{PREFIX}/api/studio/voices/{{voice}}/audio")
    async def studio_voice_audio(voice: Literal["male", "female"]):
        path, _ = load_voice(current_settings(), voice, sample_plan(current_settings()))
        return FileResponse(path, media_type="audio/wav")

    async def make_studio_sample(job, snapshot, config):
        async with render_semaphore:
            await produce_sample(job, snapshot, studio_jobs, config, studio_renderer_factory)

    @app.post(f"{PREFIX}/api/studio/jobs", status_code=202)
    async def start_studio_sample(body: StudioRequest):
        config = current_settings()
        plan = sample_plan(config)
        if body.sample_digest != digest(plan):
            raise ProductError("示例内容已更新，请刷新制作设置再开始。", code="studio_sample_changed", status=409)
        _, manifest = load_voice(config, body.voice, plan)
        snapshot = {"plan": manifest["plan"], "sample_plan": plan, "manifest": manifest, "voice": body.voice,
                    "renderer": renderer_signature(), "pipeline": PIPELINE_VERSION,
                    "scene_script": (ROOT / "web/mindmap-complete.js").read_text(encoding="utf-8"),
                    "scene_style": (ROOT / "web/mindmap-complete.css").read_text(encoding="utf-8")}
        job, claimed = studio_jobs.claim(snapshot, redo=body.redo)
        if claimed:
            task = asyncio.create_task(make_studio_sample(job, snapshot, config))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return {"job": job, "reused": not claimed}

    @app.get(f"{PREFIX}/api/studio/jobs/{{job_id}}")
    async def studio_sample_status(job_id: UUID):
        job = studio_jobs.get(str(job_id))
        if 'project_id' in job:
            raise ProductError('请从这份资料的预览查看制作结果。', code='studio_not_found', status=404)
        return {"job": job}

    @app.get(f"{PREFIX}/api/studio/jobs/{{job_id}}/video")
    async def studio_sample_video(job_id: UUID, download: bool = False):
        job = studio_jobs.get(str(job_id))
        if 'project_id' in job:
            raise ProductError('请从这份资料的预览查看制作结果。', code='studio_not_found', status=404)
        path = studio_jobs.artifact(job["id"])
        return FileResponse(path, media_type="video/mp4",
                            filename=f"zhiframe-complete-{job['voice']}.mp4" if download else None)

    @app.get(f"{PREFIX}/api/config")
    async def configuration():
        config = current_settings()
        return {"provider": "DeepSeek", "model": config.model, "model_ready": config.model_ready,
                "animation": {"template": "flow-map-v1", "speech_ready": config.speech_ready,
                              "voice": "温润男声", "speech_notice": "API 配音可能产生费用，海螺网页声贝不通用。"},
                "limits": {"max_file_bytes": MAX_FILE_BYTES, "max_pdf_pages": 100,
                           "max_characters": 80000, "formats": ["pdf", "docx", "txt"]}}

    def require_local(request):
        if not request.client or request.client.host not in {'127.0.0.1','::1','testclient'}:
            raise ProductError('密钥设置仅允许从本机访问。',code='local_settings_only',status=403)

    @app.get(f"{PREFIX}/api/local-settings")
    async def read_local_settings(request: Request):
        require_local(request)
        return local_settings.public(current_settings())

    @app.put(f"{PREFIX}/api/local-settings")
    async def write_local_settings(request: Request,body: LocalSettingsRequest):
        require_local(request);local_settings.save(body,current_settings())
        return local_settings.public(current_settings())

    @app.post(f"{PREFIX}/api/local-settings/speech-preview")
    async def speech_preview(request: Request,body: SpeechPreviewRequest):
        nonlocal last_preview
        require_local(request)
        if not body.allow_charge:raise ProductError('请先确认试听会调用你配置的语音服务并可能产生费用。',code='speech_charge_confirmation',status=422)
        config=current_settings()
        if not config.speech_ready:raise ProductError('请先保存语音Key并明确启用AI配音。',code='speech_not_configured',status=409)
        if preview_lock.locked() or time.monotonic()-last_preview<30:raise ProductError('请等待当前试听完成，或30秒后再试。',code='speech_preview_busy',status=429)
        async with preview_lock:
            last_preview=time.monotonic()
            speech=speech_factory(config) if speech_factory else MiniMaxSpeech(config)
            content=await speech.synthesize('你好，这里是知象。让资料里的重点，变成清楚的讲解。')
        return Response(content,media_type='audio/mpeg',headers={'Cache-Control':'no-store'})

    @app.get(f"{PREFIX}/api/demo-source", include_in_schema=False)
    async def demo_source():
        # Only this prepared example is downloadable; never accept an arbitrary path.
        return FileResponse(
            ROOT / "examples/stage-1/snake-and-beats-en.txt",
            media_type="text/plain; charset=utf-8",
            filename="Snake-and-Beats-English.txt",
        )

    @app.get(f"{PREFIX}/api/projects")
    async def projects():
        return {"projects": store.list()}

    @app.post(f"{PREFIX}/api/projects", status_code=201)
    async def upload(file: UploadFile = File(...)):
        try:
            content = await file.read(MAX_FILE_BYTES + 1)
        finally:
            await file.close()
        if len(content) > MAX_FILE_BYTES:
            raise ProductError("文件太大，当前版本最多支持8MB。", code="file_too_large", status=413)
        source = await asyncio.to_thread(parse_document, file.filename or "未命名", content)
        return store.create(source, hashlib.sha256(content).hexdigest())

    @app.get(f"{PREFIX}/api/projects/{{project_id}}")
    async def project(project_id: str):
        return store.get(project_id)

    async def do_distillation(project_id: str, run_revision: int, config: Settings):
        try:
            async with semaphore:
                project = store.get(project_id)
                if project["status"] != "distilling" or project["revision"] != run_revision:
                    return
                provider = (provider_factory(config) if provider_factory else
                            DeepSeekDistiller(api_key=config.api_key, model=config.model, base_url=config.base_url))
                workflow = DistillationWorkflow(distiller=provider, timeout=165, verbose=False)
                draft = await workflow.run(source=project["source"])
                store.finish_distillation(project_id, run_revision, draft)
        except asyncio.CancelledError:
            store.fail_distillation(project_id, run_revision, "提炼因服务停止中断，资料已保留，可以重新提炼。")
            raise
        except Exception as error:
            # Workflows versions may wrap a step exception. Only expose our own safe messages.
            cause, seen, product = error, set(), None
            while cause is not None and id(cause) not in seen:
                seen.add(id(cause))
                if isinstance(cause, ProductError):
                    product = cause
                    break
                cause = cause.__cause__ or cause.__context__
            if product:
                message = product.message
            elif "Timeout" in type(error).__name__:
                message = "这次提炼等待时间较长，尚未保存新草稿，请稍后重试。"
            else:
                message = "这次提炼未完成，资料已保留，请稍后重试。"
            store.fail_distillation(project_id, run_revision, message)

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/distill", status_code=202)
    async def distill(project_id: str, body: RevisionRequest):
        config = current_settings()
        if not config.model_ready:
            raise ProductError("提炼服务尚未连接。请先在本机配置DeepSeek密钥，再继续提炼。", code="model_not_configured", status=503)
        project, claimed = store.claim_distillation(project_id, body.revision)
        if claimed:
            task = asyncio.create_task(do_distillation(project_id, project["revision"], config))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return project

    @app.put(f"{PREFIX}/api/projects/{{project_id}}/draft")
    async def save(project_id: str, body: SaveDraftRequest):
        project = store.get(project_id)
        validate_evidence(body.draft, ParsedSource.model_validate(project["source"]))
        return store.save_draft(project_id, body.revision, body.draft)

    async def do_review(project_id: str, run_id: str, config: Settings):
        try:
            async with semaphore:
                project = store.get(project_id)
                report = project.get("review")
                if not report or report["id"] != run_id or report["status"] != "running":
                    return
                reviewer = (reviewer_factory(config) if reviewer_factory else
                            DeepSeekReviewer(api_key=config.api_key, model=config.model, base_url=config.base_url))
                workflow = ContentReviewWorkflow(reviewer=reviewer, timeout=100, verbose=False)
                result = await workflow.run(source=project["source"], draft=project["draft"])
                store.finish_review(project_id, run_id, result)
        except asyncio.CancelledError:
            store.fail_review(project_id, run_id, "内容核对因服务停止中断，草稿已保留，可以重新核对。")
            raise
        except Exception as error:
            cause, seen, product = error, set(), None
            while cause is not None and id(cause) not in seen:
                seen.add(id(cause))
                if isinstance(cause, ProductError):
                    product = cause
                    break
                cause = cause.__cause__ or cause.__context__
            if product:
                message = product.message
            elif "Timeout" in type(error).__name__:
                message = "这次内容核对等待时间较长，草稿已保留，请稍后重试。"
            else:
                message = "这次内容核对未完成，草稿已保留，请稍后重试。"
            store.fail_review(project_id, run_id, message)

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/review", status_code=202)
    async def review(project_id: str, body: RevisionRequest):
        config = current_settings()
        if not config.model_ready:
            raise ProductError("核对服务尚未连接。请先在本机配置DeepSeek密钥，再继续。", code="model_not_configured", status=503)
        project, claimed = store.claim_review(project_id, body.revision, config.model)
        if claimed:
            task = asyncio.create_task(do_review(project_id, project["review"]["id"], config))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return project

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/confirm")
    async def confirm(project_id: str, body: RevisionRequest):
        return store.confirm(project_id, body.revision)

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/confirmed")
    async def confirmed(project_id: str):
        return store.confirmed_snapshot(project_id)

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/mindmap-plan")
    async def mindmap_preview_plan(project_id: str, revision: int):
        snapshot = store.confirmed_snapshot(project_id)
        if snapshot['revision'] != revision:
            raise ProductError('确认版本已变化，请重新打开资料后预览。', code='revision_conflict', status=409)
        project = store.get(project_id)
        if project['status'] != 'confirmed' or project['revision'] != revision:
            raise ProductError('确认版本已变化，请重新打开资料后预览。', code='revision_conflict', status=409)
        return make_mindmap_preview(snapshot, project['source'])

    async def do_grouping(project_id, run_id, revision, config):
        try:
            async with semaphore:
                snapshot = knowledge_groups.snapshot(project_id, revision)
                current = knowledge_groups.get(project_id, revision)
                if not current or current['id'] != run_id or current['status'] != 'running':
                    return
                grouper = grouper_factory(config) if grouper_factory else DeepSeekGrouper(config)
                result = await GroupingWorkflow(grouper=grouper, timeout=100, verbose=False).run(draft=snapshot['draft'])
                knowledge_groups.finish(project_id, run_id, revision, result)
        except asyncio.CancelledError:
            knowledge_groups.fail(project_id, run_id, '知识分组因服务停止中断，可手动重试。')
            raise
        except Exception as error:
            cause, seen, message = error, set(), '这次知识分组没有完成，原内容未变，可手动重试。'
            while cause is not None and id(cause) not in seen:
                seen.add(id(cause))
                if isinstance(cause, ProductError):
                    message = cause.message
                    break
                cause = cause.__cause__ or cause.__context__
            knowledge_groups.fail(project_id, run_id, message)

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/knowledge-groups")
    async def get_knowledge_groups(project_id: str, revision: int):
        return {'grouping': knowledge_groups.get(project_id, revision), 'model_ready': current_settings().model_ready}

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/knowledge-groups", status_code=202)
    async def start_knowledge_groups(project_id: str, body: RevisionRequest):
        config = current_settings()
        knowledge_groups.snapshot(project_id, body.revision)
        if not config.model_ready:
            raise ProductError('知识分组需要先配置DeepSeek。', code='model_not_configured', status=503)
        run_id, claimed = knowledge_groups.claim(project_id, body.revision, config.model)
        if claimed:
            task = asyncio.create_task(do_grouping(project_id, run_id, body.revision, config))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return {'grouping': knowledge_groups.get(project_id, body.revision), 'reused': not claimed, 'model_ready': True}

    def current_confirmation(project_id, revision):
        snapshot = store.confirmed_snapshot(project_id)
        if snapshot['revision'] != revision:
            raise ProductError('确认版本已变化，请重新打开资料。', code='revision_conflict', status=409)
        return snapshot

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/narration")
    async def get_narration(project_id: str,revision: int):
        return narration.get(project_id,revision)

    @app.put(f"{PREFIX}/api/projects/{{project_id}}/narration")
    async def save_narration(project_id: str,body: NarrationRequest):
        return narration.save(project_id,body.revision,body.text)

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/silent-video-config")
    async def silent_config(project_id: str,revision: int):
        snapshot=current_confirmation(project_id,revision)
        prepared=prepare_silent(snapshot,store.get(project_id)['source'])
        return {'input_digest':digest(prepared),'duration':prepared['plan']['duration'],'job':latest_project_video(studio_jobs,prepared),
                'notice':'顺序思维导图，无配音；按确认内容估算阅读时长，不会自动对齐自行录制的声音。'}

    async def make_silent(job,prepared,config):
        async with render_semaphore:
            await produce_silent(job,prepared,studio_jobs,config,silent_renderer_factory)

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/silent-video-jobs",status_code=202)
    async def start_silent(project_id: str,body: SilentVideoRequest):
        snapshot=current_confirmation(project_id,body.revision)
        prepared=prepare_silent(snapshot,store.get(project_id)['source'])
        if body.input_digest!=digest(prepared):raise ProductError('内容或模板已更新，请重新打开导出。',code='silent_video_changed',status=409)
        job,claimed=studio_jobs.claim(prepared,redo=body.redo)
        if claimed:
            task=asyncio.create_task(make_silent(job,prepared,current_settings()));tasks.add(task);task.add_done_callback(tasks.discard)
        return {'job':job,'reused':not claimed}

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/silent-video-jobs/{{job_id}}")
    async def silent_status(project_id: str,job_id: str):
        return {'job':require_silent(store,studio_jobs,project_id,job_id)}

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/silent-video-jobs/{{job_id}}/video")
    async def silent_file(project_id: str,job_id: str,download: bool=False):
        require_silent(store,studio_jobs,project_id,job_id)
        path=studio_jobs.artifact(job_id)
        return FileResponse(path,media_type='video/mp4',filename='zhiframe-silent.mp4' if download else None)

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/video-config")
    async def project_video_config(project_id: str, revision: int):
        confirmation = current_confirmation(project_id, revision)
        try:
            prepared = prepare_project_video(current_settings(), confirmation)
        except ProductError as error:
            if error.code != 'project_voice_unavailable':
                raise
            return {'ready':False, 'voice':'male', 'voice_label':'温润男声', 'notice':error.message, 'job':None}
        return {'ready':True, 'voice':'male', 'voice_label':'温润男声',
                'asset_digest':digest(prepared), 'duration':prepared['plan']['duration'],
                'job':latest_project_video(studio_jobs,prepared),
                'notice':'这份确认内容的温润男声已准备好，可以制作配音动画。'}

    async def make_project_video(job, snapshot, config):
        async with render_semaphore:
            await produce_project_video(job,snapshot,studio_jobs,config,studio_renderer_factory)

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/video-jobs", status_code=202)
    async def start_project_video(project_id: str, body: ProjectVideoRequest):
        confirmation = current_confirmation(project_id,body.revision)
        config=current_settings()
        prepared=prepare_project_video(config,confirmation)
        if body.asset_digest != digest(prepared):
            raise ProductError('配音或模板已更新，请重新打开预览后制作。',code='project_video_changed',status=409)
        job,claimed=studio_jobs.claim(prepared,redo=body.redo)
        if claimed:
            task=asyncio.create_task(make_project_video(job,prepared,config))
            tasks.add(task); task.add_done_callback(tasks.discard)
        return {'job':job,'reused':not claimed}

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/video-jobs/{{job_id}}")
    async def project_video_status(project_id: str, job_id: UUID):
        return {'job':require_current(store,studio_jobs,project_id,str(job_id))}

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/video-jobs/{{job_id}}/video")
    async def project_video_file(project_id: str, job_id: UUID, download: bool=False):
        require_current(store,studio_jobs,project_id,str(job_id))
        path=studio_jobs.artifact(str(job_id))
        return FileResponse(path,media_type='video/mp4',filename='zhiframe-mindmap.mp4' if download else None)

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/animation-plan")
    async def animation_plan(project_id: str):
        return make_plan(store.confirmed_snapshot(project_id))

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/animation")
    async def animation_status(project_id: str):
        return {"animation": animations.get(project_id)}

    async def animate(job, plan, config):
        async with render_semaphore:
            await produce_animation(job, plan, animations, config, speech_factory=speech_factory,
                                    renderer_factory=renderer_factory)

    @app.post(f"{PREFIX}/api/projects/{{project_id}}/animation", status_code=202)
    async def generate_animation(project_id: str, body: AnimationRequest):
        config = current_settings()
        if body.voiced and not config.speech_ready:
            raise ProductError("温润男声待配置。当前可生成无声动画，不会发起配音请求。",
                               code="speech_not_configured", status=503)
        snapshot = store.confirmed_snapshot(project_id)
        plan = make_plan(snapshot, voiced=body.voiced)
        if body.voiced:
            plan["speech"] = {"model": config.speech_model, "voice": config.speech_voice, "speed": config.speech_speed,
                              "base_url": config.speech_base_url}
            plan['voice'] = '温润男声' if config.speech_voice=='Chinese (Mandarin)_Gentleman' else '已配置音色'
        job, claimed = animations.claim(project_id, body.revision, plan)
        if claimed:
            task = asyncio.create_task(animate(job, plan, config))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return {"animation": job}

    @app.get(f"{PREFIX}/api/projects/{{project_id}}/animation/{{job_id}}/video")
    async def animation_video(project_id: str, job_id: str, download: bool = False):
        path = animations.artifact(project_id, job_id)
        if not path.is_file():
            raise ProductError("视频文件已缺失，请重新生成。", code="animation_file_missing", status=404)
        return FileResponse(path, media_type="video/mp4", filename="zhiframe-flow-map.mp4" if download else None)

    @app.delete(f"{PREFIX}/api/projects/{{project_id}}", status_code=204)
    async def remove(project_id: str):
        store.delete(project_id)
        delete_project_videos(store,studio_jobs,project_id)
        shutil.rmtree(store.data_dir / "animations" / project_id, ignore_errors=True)
        # Project IDs originate in the database, not untrusted path input.
        shutil.rmtree(store.data_dir / "speech-cache" / project_id, ignore_errors=True)
        return Response(status_code=204)

    app.mount(f"{PREFIX}/static", StaticFiles(directory=ROOT / "web"), name="static")
    return app
