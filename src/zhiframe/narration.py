"""Editable narration and SRT subtitles derived from confirmed wording, without a model call."""
from .errors import ProductError
from .storage import now


def _srt_timestamp(seconds: float) -> str:
    ms = max(0, round(float(seconds) * 1000))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def render_srt(captions: list[dict]) -> str:
    """Format timed caption cues as standard UTF-8 SubRip (.srt)."""
    blocks = []
    for idx, cue in enumerate(captions, 1):
        text = " ".join(str(cue.get("text", "")).split())
        if not text:
            continue
        start = _srt_timestamp(cue["start"])
        end = _srt_timestamp(max(float(cue["end"]), float(cue["start"]) + 0.1))
        blocks.append(f"{idx}\n{start} --> {end}\n{text}")
    return ("\n\n".join(blocks) + "\n") if blocks else ""


class NarrationStore:
    def __init__(self, store):
        self.store=store
        with store.connection() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS narration_drafts (
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                revision INTEGER NOT NULL, text TEXT NOT NULL, updated_at TEXT NOT NULL,
                PRIMARY KEY(project_id,revision))''')

    def snapshot(self,pid,revision):
        snapshot=self.store.confirmed_snapshot(pid)
        if snapshot['revision']!=revision:raise ProductError('确认内容已变化，请重新打开讲解文案。',code='revision_conflict',status=409)
        return snapshot

    def get(self,pid,revision):
        snapshot=self.snapshot(pid,revision);draft=snapshot['draft']
        paragraphs=[draft['title']+'。',draft['summary']]
        for i,s in enumerate(draft['sections']):paragraphs.append(f"第{i+1}点，{s['title']}。\n{s['body']}")
        with self.store.connection() as db:
            saved=db.execute('SELECT text,updated_at FROM narration_drafts WHERE project_id=? AND revision=?',(pid,revision)).fetchone()
        return {'project_id':pid,'revision':revision,'title':draft['title'],'text':saved['text'] if saved else '\n\n'.join(paragraphs),
                'saved':bool(saved),'updated_at':saved['updated_at'] if saved else None,'method':'confirmed_wording',
                'sections':draft['sections'],'notice':'按确认内容整理，无额外模型调用。编辑只影响这份文案，不改变确认内容或自动调整动画时长。'}

    def save(self,pid,revision,text):
        self.snapshot(pid,revision)
        with self.store.connection(write=True) as db:
            row=self.store._row(db,pid);self.store._revision(row,revision)
            if row['status']!='confirmed':raise ProductError('请先确认内容。',code='not_confirmed',status=409)
            db.execute('''INSERT INTO narration_drafts VALUES(?,?,?,?) ON CONFLICT(project_id,revision)
                DO UPDATE SET text=excluded.text,updated_at=excluded.updated_at''',(pid,revision,text,now()))
        return self.get(pid,revision)
