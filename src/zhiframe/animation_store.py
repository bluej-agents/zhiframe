"""Revision-bound local jobs. Claims are transactional to prevent duplicate TTS charges."""
from __future__ import annotations

import json
from uuid import uuid4

from .errors import ProductError
from .storage import Store, encoded, now


class AnimationStore:
    def __init__(self, store: Store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS animations (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL, status TEXT NOT NULL, phase TEXT NOT NULL,
                    plan_json TEXT NOT NULL, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    UNIQUE(project_id, revision)
                );
            """)

    @staticmethod
    def public(row):
        if row is None:
            return None
        return {**{k: row[k] for k in ("id", "project_id", "revision", "status", "phase", "error", "created_at", "updated_at")},
                "voiced": json.loads(row["plan_json"])["voiced"]}

    def get(self, project_id):
        with self.store.connection() as db:
            project = self.store._row(db, project_id)
            row = db.execute("SELECT * FROM animations WHERE project_id=? AND revision=?", (project_id, project["revision"])).fetchone()
            return self.public(row) if project["status"] == "confirmed" else None

    def claim(self, project_id, revision, plan):
        with self.store.connection(write=True) as db:
            project = self.store._row(db, project_id)
            self.store._revision(project, revision)
            if project["status"] != "confirmed" or project["confirmed_revision"] != revision:
                raise ProductError("请先确认当前内容，再生成动画。", code="not_confirmed", status=409)
            previous = db.execute("SELECT * FROM animations WHERE project_id=? AND revision=?", (project_id, revision)).fetchone()
            if previous and previous["status"] in {"running", "completed"}:
                file_exists = (self.store.data_dir / "animations" / project_id / previous["id"] / "video.mp4").is_file()
                previous_plan = json.loads(previous["plan_json"])
                same = all(previous_plan.get(key) == plan.get(key) for key in ("voiced", "template", "speech"))
                if same and (previous["status"] == "running" or file_exists):
                    return self.public(previous), False
                if previous["status"] == "running":
                    raise ProductError("已有动画正在生成，请等待完成后再切换配音模式。", code="animation_busy", status=409)
            timestamp, job_id = now(), str(uuid4())
            db.execute("""INSERT INTO animations(id,project_id,revision,status,phase,plan_json,created_at,updated_at)
                       VALUES(?,?,?,'running','queued',?,?,?) ON CONFLICT(project_id,revision) DO UPDATE SET
                       id=excluded.id,status='running',phase='queued',plan_json=excluded.plan_json,error=NULL,
                       created_at=excluded.created_at,updated_at=excluded.updated_at""",
                       (job_id, project_id, revision, encoded(plan), timestamp, timestamp))
            return self.public(db.execute("SELECT * FROM animations WHERE id=?", (job_id,)).fetchone()), True

    def active(self, job_id):
        with self.store.connection() as db:
            row = db.execute("""SELECT a.* FROM animations a JOIN projects p ON p.id=a.project_id
                              WHERE a.id=? AND a.status='running' AND p.status='confirmed'
                              AND p.revision=a.revision AND p.confirmed_revision=a.revision""", (job_id,)).fetchone()
            return dict(row) if row else None

    def update(self, job_id, *, phase, status="running", error=None, plan=None):
        with self.store.connection(write=True) as db:
            db.execute("""UPDATE animations SET status=?,phase=?,error=?,updated_at=?,
                          plan_json=COALESCE(?,plan_json) WHERE id=? AND status='running'""",
                       (status, phase, error, now(), encoded(plan) if plan else None, job_id))

    def artifact(self, project_id, job_id):
        current = self.get(project_id)
        if not current or current["id"] != job_id or current["status"] != "completed":
            raise ProductError("这份视频不可用或内容已修改，请重新确认并生成。", code="animation_unavailable", status=409)
        return self.store.data_dir / "animations" / current["project_id"] / current["id"] / "video.mp4"

    def recover(self):
        with self.store.connection(write=True) as db:
            db.execute("UPDATE animations SET status='failed',phase='interrupted',error=?,updated_at=? WHERE status='running'",
                       ("上次生成因服务重启中断。不会自动重发配音请求，请手动重试。", now()))
