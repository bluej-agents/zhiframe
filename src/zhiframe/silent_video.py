"""Silent export of the confirmed outline. No online provider or voice asset is used."""
import asyncio
import hashlib
import json
import shutil

from .animation import caption_chunks, command
from .config import ROOT
from .errors import ProductError
from .mindmap_plan import make_mindmap_preview
from .storage import encoded
from .studio import StudioRenderer

PIPELINE='project-mindmap-silent-v1'


def prepare_silent(confirmation,source):
    plan=make_mindmap_preview(confirmation,source);captions=[]
    intro=max(5.0,(len(plan['title'])+len(plan['summary']))/5.5)
    shift=intro-plan['intro_end'];plan['intro_end']=intro;plan['duration']+=shift
    for section in plan['sections']:section['start']+=shift;section['end']+=shift
    if plan['duration']>600:raise ProductError('当前无配音导出最长支持10分钟，请精简确认内容后再导出；不会删减正文。',code='silent_video_too_long',status=422)
    def add(text,start,end):
        chunks=caption_chunks(text);total=sum(map(len,chunks));cursor=start
        for chunk in chunks:
            next_time=cursor+(end-start)*len(chunk)/total
            captions.append({'text':chunk,'start':cursor,'end':next_time});cursor=next_time
    add(plan['title']+'。'+plan['summary'],0,plan['intro_end'])
    for s in plan['sections']:add(s['title']+'。'+s['body'],s['start'],s['end'])
    plan.update(captions=captions,scene_mount='mountSilentMindmap',voiced=False)
    script=(ROOT/'web/mindmap-video.js').read_text()+'\n'+(ROOT/'web/silent-mindmap.js').read_text()
    style=(ROOT/'web/mindmap-video.css').read_text()
    return {'scope':'project','confirmation':confirmation,'plan':plan,'voice':'male','silent':True,
            'pipeline':PIPELINE,'renderer':hashlib.sha256((script+style).encode()).hexdigest(),'scene_script':script,'scene_style':style}


def require_silent(store,jobs,pid,job_id):
    job=jobs.get(job_id)
    if job.get('project_id')!=pid or job['pipeline']!=PIPELINE:raise ProductError('没有找到这份无配音动画。',code='silent_video_missing',status=404)
    snapshot=store.confirmed_snapshot(pid)
    if snapshot['revision']!=job['revision'] or snapshot['source_hash']!=job['source_hash']:
        raise ProductError('确认内容已变化，请重新确认后导出。',code='revision_conflict',status=409)
    return job


class SilentRenderer(StudioRenderer):
    async def finish_silent(self,plan,directory):
        # Preserve the MP4 video stream while checking that no audio stream was introduced.
        shutil.copyfile(directory/'silent.mp4',directory/'video.pending.mp4')
        raw=await command(self.config.ffprobe_binary,'-v','error','-show_entries','stream=codec_type,width,height:format=duration','-of','json',directory/'video.pending.mp4',timeout=20)
        data=json.loads(raw);video=next(s for s in data['streams'] if s['codec_type']=='video')
        if (video['width'],video['height'])!=(1280,720) or abs(float(data['format']['duration'])-plan['duration'])>.08 or any(s['codec_type']=='audio' for s in data['streams']):
            raise ProductError('无配音动画校验失败，请重试。',code='silent_video_invalid',status=502)
        await command(self.config.ffmpeg_binary,'-v','error','-i',directory/'video.pending.mp4','-f','null','-',timeout=120)


async def produce_silent(job,prepared,jobs,config,renderer_factory=None):
    directory=jobs.directory(job['id'])
    def active():return require_silent(jobs.store,jobs,job['project_id'],job['id'])
    try:
        active();directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        worker=renderer_factory(config) if renderer_factory else SilentRenderer(config)
        jobs.update(job['id'],'structure');await worker.check();active()
        (directory/'plan.json').write_text(encoded(prepared['plan']))
        (directory/'scene.js').write_text(prepared['scene_script']);(directory/'scene.css').write_text(prepared['scene_style'])
        def progress(done):active();jobs.update(job['id'],'rendering',frames=done)
        await worker.render_sample(prepared['plan'],directory,progress);active()
        jobs.update(job['id'],'validating');await worker.finish_silent(prepared['plan'],directory);active()
        (directory/'video.pending.mp4').replace(directory/'video.mp4');jobs.update(job['id'],'ready',status='completed')
    except asyncio.CancelledError:
        jobs.update(job['id'],'interrupted',status='failed',error='制作中断，可手动重试；不会请求配音。');raise
    except Exception as error:
        jobs.update(job['id'],'failed',status='failed',error=error.message if isinstance(error,ProductError) else '无配音动画未完成，请检查本机制片工具。')
    finally:
        try:keep=jobs.store.confirmed_snapshot(job['project_id'])==prepared['confirmation']
        except ProductError:keep=False
        if not keep:shutil.rmtree(directory,ignore_errors=True)
