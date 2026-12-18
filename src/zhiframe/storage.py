from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .distillation import validate_evidence
from .errors import ProductError
from .models import ContentDraft, ParsedSource
from .review import draft_fingerprint, validate_review
from .review_models import ContentReview


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def encoded(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.data_dir / "projects.sqlite3"
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, filename TEXT NOT NULL, status TEXT NOT NULL,
                    revision INTEGER NOT NULL, source_json TEXT NOT NULL,
                    source_hash TEXT NOT NULL, draft_json TEXT, error TEXT,
                    confirmed_revision INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS confirmations (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL, snapshot_json TEXT NOT NULL, created_at TEXT NOT NULL,
                    UNIQUE(project_id, revision)
                );
                CREATE TABLE IF NOT EXISTS content_reviews (
                    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
                    id TEXT NOT NULL, status TEXT NOT NULL,
                    source_hash TEXT NOT NULL, draft_fingerprint TEXT NOT NULL,
                    draft_revision INTEGER NOT NULL, model TEXT NOT NULL,
                    result_json TEXT, error TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
            """)

    @contextmanager
    def connection(self, *, write: bool = False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _row(db, project_id: str):
        row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise ProductError("没有找到这份资料，请从最近资料重新打开。", code="not_found", status=404)
        return row

    @staticmethod
    def _revision(row, revision: int):
        if row["revision"] != revision:
            raise ProductError("内容已在其他页面更新，请刷新后再操作。", code="revision_conflict", status=409)

    def _project(self, db, row) -> dict:
        source = json.loads(row["source_json"])
        draft = json.loads(row["draft_json"]) if row["draft_json"] else None
        confirmation = None
        if row["confirmed_revision"] is not None:
            record = db.execute("SELECT id,revision,created_at FROM confirmations WHERE project_id=? AND revision=?",
                                (row["id"], row["confirmed_revision"])).fetchone()
            if record:
                confirmation = dict(record)
        review_row = db.execute("SELECT * FROM content_reviews WHERE project_id=?", (row["id"],)).fetchone()
        review = None
        if review_row:
            review = {key: review_row[key] for key in (
                "id", "status", "draft_fingerprint", "draft_revision", "model", "error", "created_at", "updated_at"
            )}
            if not draft or review_row["source_hash"] != row["source_hash"] or review_row["draft_fingerprint"] != draft_fingerprint(draft):
                review["status"] = "stale"
            review["result"] = (json.loads(review_row["result_json"])
                                if review["status"] in {"completed", "partial", "failed"} and review_row["result_json"] else None)
        reusable = None
        if row["status"] == "failed" and not draft:
            candidate = db.execute(
                "SELECT id,draft_json FROM projects WHERE source_hash=? AND status IN ('awaiting_review','confirmed')"
                " AND draft_json IS NOT NULL ORDER BY updated_at DESC LIMIT 1",
                (row["source_hash"],),
            ).fetchone()
            if candidate:
                prior = json.loads(candidate["draft_json"])
                reusable = {"id": candidate["id"], "title": prior["title"], "count": len(prior["sections"])}
        return {"id": row["id"], "filename": row["filename"], "status": row["status"],
                "revision": row["revision"], "source": source,
                "character_count": sum(len(u["text"]) for u in source["units"]),
                "draft": draft, "error": row["error"], "confirmation": confirmation, "review": review,
                "reusable_draft": reusable,
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def create(self, source: ParsedSource, source_hash: str) -> dict:
        project_id, timestamp = str(uuid4()), now()
        with self.connection(write=True) as db:
            db.execute("INSERT INTO projects(id,filename,status,revision,source_json,source_hash,created_at,updated_at) VALUES(?,?,'uploaded',0,?,?,?,?)",
                       (project_id, source.filename, encoded(source.model_dump()), source_hash, timestamp, timestamp))
            return self._project(db, self._row(db, project_id))

    def get(self, project_id: str) -> dict:
        with self.connection() as db:
            return self._project(db, self._row(db, project_id))

    def list(self) -> list[dict]:
        with self.connection() as db:
            rows = db.execute("SELECT id,filename,status,revision,draft_json,created_at,updated_at FROM projects ORDER BY updated_at DESC LIMIT 50").fetchall()
            return [{"id": r["id"], "filename": r["filename"], "status": r["status"], "revision": r["revision"],
                     "title": json.loads(r["draft_json"])["title"] if r["draft_json"] else None,
                     "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows]

    def claim_distillation(self, project_id: str, revision: int) -> tuple[dict, bool]:
        with self.connection(write=True) as db:
            row = self._row(db, project_id)
            # A retry while this exact request is already running does not create a second paid call.
            if row["status"] == "distilling" and revision in {row["revision"], row["revision"] - 1}:
                return self._project(db, row), False
            self._revision(row, revision)
            db.execute("UPDATE content_reviews SET status='stale',updated_at=? WHERE project_id=?", (now(), project_id))
            db.execute("UPDATE projects SET status='distilling',revision=revision+1,error=NULL,confirmed_revision=NULL,updated_at=? WHERE id=?", (now(), project_id))
            return self._project(db, self._row(db, project_id)), True

    def finish_distillation(self, project_id: str, run_revision: int, draft: ContentDraft) -> bool:
        with self.connection(write=True) as db:
            result = db.execute("UPDATE projects SET status='awaiting_review',revision=revision+1,draft_json=?,error=NULL,confirmed_revision=NULL,updated_at=? WHERE id=? AND revision=? AND status='distilling'",
                                (encoded(draft.model_dump()), now(), project_id, run_revision))
            return result.rowcount == 1

    def fail_distillation(self, project_id: str, run_revision: int, message: str):
        with self.connection(write=True) as db:
            db.execute("UPDATE projects SET status='failed',revision=revision+1,error=?,updated_at=? WHERE id=? AND revision=? AND status='distilling'",
                       (message, now(), project_id, run_revision))

    def recover_interrupted(self):
        with self.connection(write=True) as db:
            db.execute("UPDATE projects SET status='failed',revision=revision+1,error=?,updated_at=? WHERE status='distilling'",
                       ("上次提炼因服务重启中断，资料已保留，可以重新提炼。", now()))
            db.execute("UPDATE content_reviews SET status='failed',error=?,updated_at=? WHERE status='running'",
                       ("上次内容核对因服务重启中断，草稿已保留，可以重新核对。", now()))

    def save_draft(self, project_id: str, revision: int, draft: ContentDraft) -> dict:
        with self.connection(write=True) as db:
            row = self._row(db, project_id)
            self._revision(row, revision)
            if row["status"] not in {"awaiting_review", "confirmed", "failed"} or not row["draft_json"]:
                raise ProductError("请先完成资料提炼，再编辑内容。", code="invalid_state", status=409)
            value = encoded(draft.model_dump())
            if value != row["draft_json"]:
                db.execute("UPDATE projects SET draft_json=?,status='awaiting_review',revision=revision+1,confirmed_revision=NULL,error=NULL,updated_at=? WHERE id=?",
                           (value, now(), project_id))
                db.execute("UPDATE content_reviews SET status='stale',updated_at=? WHERE project_id=?", (now(), project_id))
            return self._project(db, self._row(db, project_id))

    def claim_review(self, project_id: str, revision: int, model: str) -> tuple[dict, bool]:
        with self.connection(write=True) as db:
            row = self._row(db, project_id)
            self._revision(row, revision)
            if not row["draft_json"] or row["status"] == "distilling":
                raise ProductError("请先完成提炼并保存内容，再进行核对。", code="invalid_state", status=409)
            draft = ContentDraft.model_validate_json(row["draft_json"])
            validate_evidence(draft, ParsedSource.model_validate_json(row["source_json"]))
            fingerprint = draft_fingerprint(json.loads(row["draft_json"]))
            previous = db.execute("SELECT * FROM content_reviews WHERE project_id=?", (project_id,)).fetchone()
            prior_result = None
            if previous and previous["draft_fingerprint"] == fingerprint and previous["source_hash"] == row["source_hash"]:
                if previous["status"] in {"running", "completed"}:
                    return self._project(db, row), False
                if previous["status"] in {"partial", "failed"}:
                    prior_result = previous["result_json"]
            timestamp = now()
            db.execute("""INSERT INTO content_reviews(project_id,id,status,source_hash,draft_fingerprint,draft_revision,model,created_at,updated_at,result_json)
                       VALUES(?,?,'running',?,?,?,?,?,?,?)
                       ON CONFLICT(project_id) DO UPDATE SET id=excluded.id,status='running',source_hash=excluded.source_hash,
                       draft_fingerprint=excluded.draft_fingerprint,draft_revision=excluded.draft_revision,model=excluded.model,
                       result_json=excluded.result_json,error=NULL,created_at=excluded.created_at,updated_at=excluded.updated_at""",
                       (project_id, str(uuid4()), row["source_hash"], fingerprint, revision, model, timestamp, timestamp, prior_result))
            return self._project(db, row), True

    def finish_review(self, project_id: str, run_id: str, result: ContentReview) -> bool:
        with self.connection(write=True) as db:
            review = db.execute("SELECT * FROM content_reviews WHERE project_id=? AND id=? AND status='running'", (project_id, run_id)).fetchone()
            row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
            if not review or not row or not row["draft_json"] or row["status"] == "distilling":
                return False
            draft = ContentDraft.model_validate(json.loads(row["draft_json"]))
            if review["source_hash"] != row["source_hash"] or review["draft_fingerprint"] != draft_fingerprint(draft):
                db.execute("UPDATE content_reviews SET status='stale',updated_at=? WHERE project_id=? AND id=?", (now(), project_id, run_id))
                return False
            validate_review(result, ParsedSource.model_validate(json.loads(row["source_json"])), draft)
            status = "partial" if any(item.verdict == "unchecked" for item in result.items) else "completed"
            db.execute("UPDATE content_reviews SET status=?,result_json=?,error=NULL,updated_at=? WHERE project_id=? AND id=?",
                       (status, encoded(result.model_dump(mode="json")), now(), project_id, run_id))
            return True

    def fail_review(self, project_id: str, run_id: str, message: str):
        with self.connection(write=True) as db:
            db.execute("UPDATE content_reviews SET status='failed',error=?,updated_at=? WHERE project_id=? AND id=? AND status='running'",
                       (message, now(), project_id, run_id))

    def confirm(self, project_id: str, revision: int) -> dict:
        with self.connection(write=True) as db:
            row = self._row(db, project_id)
            if row["status"] == "confirmed" and revision in {row["revision"], row["revision"] - 1}:
                return self._project(db, row)
            self._revision(row, revision)
            if row["status"] != "awaiting_review" or not row["draft_json"]:
                raise ProductError("请先提炼、检查并保存内容，再确认。", code="invalid_state", status=409)
            draft = ContentDraft.model_validate_json(row["draft_json"])
            validate_evidence(draft, ParsedSource.model_validate_json(row["source_json"]))
            new_revision = revision + 1
            timestamp = now()
            snapshot = {"project_id": project_id, "revision": new_revision,
                        "source_hash": row["source_hash"], "draft": json.loads(row["draft_json"])}
            db.execute("INSERT INTO confirmations(id,project_id,revision,snapshot_json,created_at) VALUES(?,?,?,?,?)",
                       (str(uuid4()), project_id, new_revision, encoded(snapshot), timestamp))
            db.execute("UPDATE projects SET status='confirmed',revision=?,confirmed_revision=?,updated_at=? WHERE id=?",
                       (new_revision, new_revision, timestamp, project_id))
            return self._project(db, self._row(db, project_id))

    def confirmed_snapshot(self, project_id: str) -> dict:
        with self.connection() as db:
            row = self._row(db, project_id)
            if row["status"] != "confirmed" or row["confirmed_revision"] != row["revision"]:
                raise ProductError("当前内容还未确认。", code="not_confirmed", status=409)
            record = db.execute("SELECT snapshot_json FROM confirmations WHERE project_id=? AND revision=?",
                                (project_id, row["revision"])).fetchone()
            return json.loads(record["snapshot_json"])

    def delete(self, project_id: str):
        with self.connection(write=True) as db:
            self._row(db, project_id)
            db.execute("DELETE FROM projects WHERE id=?", (project_id,))

    @staticmethod
    def _deletion_scope(db):
        # Include rows beyond the recent-list limit. Revision changes also
        # invalidate a confirmation that is already open in another tab.
        rows = [(row["id"], row["revision"]) for row in db.execute(
            "SELECT id,revision FROM projects ORDER BY id")]
        fingerprint = hashlib.sha256(encoded(rows).encode("utf-8")).hexdigest()
        return rows, fingerprint

    def deletion_scope(self) -> dict:
        with self.connection() as db:
            rows, fingerprint = self._deletion_scope(db)
        return {"count": len(rows), "fingerprint": fingerprint}

    def delete_all(self, expected_fingerprint: str) -> set[str]:
        with self.connection(write=True) as db:
            rows, fingerprint = self._deletion_scope(db)
            if fingerprint != expected_fingerprint:
                raise ProductError("资料记录已变化，请重新查看并确认删除范围。",
                                   code="deletion_scope_changed", status=409)
            db.execute("DELETE FROM projects")
        return {project_id for project_id, _ in rows}
