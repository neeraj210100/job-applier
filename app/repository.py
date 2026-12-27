"""Data-access helpers. All SQL lives here; services add business logic on top."""

from __future__ import annotations

import sqlite3
from typing import Any

from . import skills as skills_mod
from .db import Database, dumps, jloads, now_iso
from .profile_defaults import default_profile, normalize_profile

DEFAULT_SETTINGS: dict = {
    "schedule_enabled": True,
    "interval_minutes": 180,
    "min_match_score": 55,
    "auto_tailor": False,
    "use_ai_tailor": False,
}

# Application statuses that block another attempt for the same job.
ACTIVE_APPLICATION_STATUSES = {"preparing", "awaiting_approval", "submitting", "submitted", "needs_human", "manual"}
TERMINAL_APPLICATION_STATUSES = {"submitted", "withdrawn", "failed"}
EDITABLE_APPLICATION_STATUSES = {"awaiting_approval"}


# ---------------------------------------------------------------------------
# Serialisers
# ---------------------------------------------------------------------------


def _resume_dict(row: sqlite3.Row, *, include_text: bool = False) -> dict:
    parsed = jloads(row["parsed"], {}) or {}
    parsed["skill_labels"] = [skills_mod.label(k) for k in parsed.get("skills", [])]
    data = {
        "id": row["id"],
        "filename": row["filename"],
        "size_bytes": row["size_bytes"],
        "mime_type": row["mime_type"],
        "is_primary": bool(row["is_primary"]),
        "created_at": row["created_at"],
        "parsed": parsed,
        "word_count": parsed.get("word_count", 0),
    }
    if include_text:
        data["text"] = row["text"]
    else:
        data["text_preview"] = (row["text"] or "")[:600]
    return data


def _job_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "platform": row["platform"],
        "account_id": row["account_id"],
        "external_id": row["external_id"],
        "title": row["title"],
        "company": row["company"],
        "location": row["location"],
        "remote": bool(row["remote"]),
        "employment_type": row["employment_type"],
        "salary": row["salary"],
        "url": row["url"],
        "apply_url": row["apply_url"],
        "description": row["description"],
        "tags": jloads(row["tags"], []) or [],
        "posted_at": row["posted_at"],
        "fetched_at": row["fetched_at"],
        "match_score": row["match_score"],
        "match_data": jloads(row["match_data"], {}) or {},
        "status": row["status"],
        "fingerprint": row["fingerprint"],
    }


def _app_summary(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "job_id": row["job_id"],
        "status": row["status"],
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "prepared_at": row["prepared_at"],
        "approved_at": row["approved_at"],
        "submitted_at": row["submitted_at"],
    }


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


def get_profile(db: Database) -> dict:
    row = db.query_one("SELECT data FROM profile WHERE id = 1")
    if not row:
        return default_profile()
    return normalize_profile(jloads(row["data"], {}))


def save_profile(db: Database, data: dict) -> dict:
    profile = normalize_profile(data)
    db.execute(
        "INSERT INTO profile (id, data, updated_at) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
        (dumps(profile), now_iso()),
    )
    return profile


# ---------------------------------------------------------------------------
# Resumes
# ---------------------------------------------------------------------------


def list_resumes(db: Database, *, include_text: bool = False) -> list[dict]:
    rows = db.query("SELECT * FROM resumes ORDER BY is_primary DESC, created_at DESC, id DESC")
    return [_resume_dict(r, include_text=include_text) for r in rows]


def get_resume(db: Database, resume_id: int, *, include_text: bool = False) -> dict | None:
    row = db.query_one("SELECT * FROM resumes WHERE id = ?", (resume_id,))
    return _resume_dict(row, include_text=include_text) if row else None


def get_resume_row(db: Database, resume_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM resumes WHERE id = ?", (resume_id,))
    if not row:
        return None
    return {k: row[k] for k in row.keys()}


def primary_resume_row(db: Database) -> dict | None:
    row = db.query_one("SELECT * FROM resumes WHERE is_primary = 1 ORDER BY id DESC LIMIT 1")
    if not row:
        row = db.query_one("SELECT * FROM resumes ORDER BY created_at DESC, id DESC LIMIT 1")
    if not row:
        return None
    return {k: row[k] for k in row.keys()}


def create_resume(db: Database, *, filename: str, stored_path: str, mime_type: str, size_bytes: int, text: str, parsed: dict) -> dict:
    with db.transaction() as conn:
        count = conn.execute("SELECT COUNT(*) AS n FROM resumes").fetchone()["n"]
        is_primary = 1 if count == 0 else 0
        if is_primary:
            conn.execute("UPDATE resumes SET is_primary = 0")
        cur = conn.execute(
            "INSERT INTO resumes (filename, stored_path, mime_type, size_bytes, text, parsed, is_primary, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (filename, stored_path, mime_type, size_bytes, text, dumps(parsed), is_primary, now_iso()),
        )
        rid = cur.lastrowid
    return get_resume(db, int(rid), include_text=True)  # type: ignore[return-value]


def set_primary_resume(db: Database, resume_id: int) -> dict | None:
    with db.transaction() as conn:
        exists = conn.execute("SELECT id FROM resumes WHERE id = ?", (resume_id,)).fetchone()
        if not exists:
            return None
        conn.execute("UPDATE resumes SET is_primary = 0")
        conn.execute("UPDATE resumes SET is_primary = 1 WHERE id = ?", (resume_id,))
    return get_resume(db, resume_id, include_text=True)


def delete_resume(db: Database, resume_id: int) -> dict | None:
    """Delete a resume and promote another to primary. Returns the removed row."""
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM resumes WHERE id = ?", (resume_id,)).fetchone()
        if not row:
            return None
        was_primary = bool(row["is_primary"])
        conn.execute("DELETE FROM resumes WHERE id = ?", (resume_id,))
        if was_primary:
            nxt = conn.execute("SELECT id FROM resumes ORDER BY created_at DESC, id DESC LIMIT 1").fetchone()
            if nxt:
                conn.execute("UPDATE resumes SET is_primary = 1 WHERE id = ?", (nxt["id"],))
    return {k: row[k] for k in row.keys()}


# ---------------------------------------------------------------------------
# Platform accounts
# ---------------------------------------------------------------------------


def _account_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "platform": row["platform"],
        "label": row["label"],
        "config": jloads(row["config"], {}) or {},
        "secrets_enc": row["secrets_enc"],
        "enabled": bool(row["enabled"]),
        "last_fetched_at": row["last_fetched_at"],
        "last_status": row["last_status"],
        "created_at": row["created_at"],
    }


def list_accounts(db: Database) -> list[dict]:
    return [_account_dict(r) for r in db.query("SELECT * FROM platform_accounts ORDER BY id ASC")]


def get_account(db: Database, account_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM platform_accounts WHERE id = ?", (account_id,))
    return _account_dict(row) if row else None


def create_account(db: Database, *, platform: str, label: str, config: dict, secrets_enc: str | None, enabled: bool = True) -> dict:
    aid = db.execute(
        "INSERT INTO platform_accounts (platform, label, config, secrets_enc, enabled, created_at) VALUES (?,?,?,?,?,?)",
        (platform, label, dumps(config), secrets_enc, 1 if enabled else 0, now_iso()),
    )
    return get_account(db, aid)  # type: ignore[return-value]


def update_account(db: Database, account_id: int, *, label: str | None = None, config: dict | None = None, secrets_enc: str | None = None, enabled: bool | None = None, credentials_changed: bool = False) -> dict | None:
    sets = []
    params: list[Any] = []
    if label is not None:
        sets.append("label = ?"); params.append(label)
    if config is not None:
        sets.append("config = ?"); params.append(dumps(config))
    if credentials_changed:
        sets.append("secrets_enc = ?"); params.append(secrets_enc)
    if enabled is not None:
        sets.append("enabled = ?"); params.append(1 if enabled else 0)
    if not sets:
        return get_account(db, account_id)
    params.append(account_id)
    db.execute(f"UPDATE platform_accounts SET {', '.join(sets)} WHERE id = ?", params)
    return get_account(db, account_id)


def mark_account_fetch(db: Database, account_id: int, status: str, when: str | None = None) -> None:
    db.execute("UPDATE platform_accounts SET last_fetched_at = ?, last_status = ? WHERE id = ?", (when or now_iso(), status[:500], account_id))


def delete_account(db: Database, account_id: int) -> bool:
    row = db.query_one("SELECT id FROM platform_accounts WHERE id = ?", (account_id,))
    if not row:
        return False
    with db.transaction() as conn:
        conn.execute("DELETE FROM platform_accounts WHERE id = ?", (account_id,))
        conn.execute("UPDATE jobs SET account_id = NULL WHERE account_id = ?", (account_id,))
    return True


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


def job_fingerprint(company: str, title: str, location: str) -> str:
    from .textutil import slugify

    return "|".join((slugify(company or "unknown"), slugify(title or "role"), slugify(location or ("remote" if "remote" in (location or "").lower() else "any"))))


def upsert_job(db: Database, *, listing: dict, account_id: int | None) -> tuple[int, bool]:
    """Insert or refresh a job listing. Returns ``(job_id, created)``."""
    fp = job_fingerprint(listing.get("company", ""), listing.get("title", ""), listing.get("location", ""))
    now = now_iso()
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM jobs WHERE platform = ? AND external_id = ?",
            (listing["platform"], listing["external_id"]),
        ).fetchone()
        if existing:
            conn.execute(
                """UPDATE jobs SET account_id = ?, fingerprint = ?, title = ?, company = ?, location = ?, remote = ?,
                   employment_type = ?, salary = ?, url = ?, apply_url = ?, description = ?, tags = ?, posted_at = ?,
                   fetched_at = ? WHERE id = ?""",
                (
                    account_id, fp, listing.get("title", ""), listing.get("company", ""), listing.get("location", ""),
                    1 if listing.get("remote") else 0, listing.get("employment_type", ""), listing.get("salary", ""),
                    listing.get("url", ""), listing.get("apply_url", ""), listing.get("description", ""),
                    dumps(listing.get("tags", [])), listing.get("posted_at"), now, existing["id"],
                ),
            )
            return int(existing["id"]), False
        cur = conn.execute(
            """INSERT INTO jobs (platform, account_id, external_id, fingerprint, title, company, location, remote,
               employment_type, salary, url, apply_url, description, tags, posted_at, fetched_at, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'new')""",
            (
                listing["platform"], account_id, listing["external_id"], fp, listing.get("title", ""),
                listing.get("company", ""), listing.get("location", ""), 1 if listing.get("remote") else 0,
                listing.get("employment_type", ""), listing.get("salary", ""), listing.get("url", ""),
                listing.get("apply_url", ""), listing.get("description", ""), dumps(listing.get("tags", [])),
                listing.get("posted_at"), now,
            ),
        )
        return int(cur.lastrowid), True


def get_job(db: Database, job_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
    return _job_dict(row) if row else None


def get_job_row(db: Database, job_id: int) -> sqlite3.Row | None:
    return db.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))


def list_jobs(
    db: Database,
    *,
    min_score: float = 0,
    status: str | None = None,
    platform: str | None = None,
    q: str | None = None,
    include_ignored: bool = False,
    limit: int = 200,
    offset: int = 0,
    sort: str = "score",
) -> tuple[list[dict], int]:
    where = ["1=1"]
    params: list[Any] = []
    if status:
        where.append("status = ?"); params.append(status)
    elif not include_ignored:
        where.append("status != 'ignored'")
    if min_score and min_score > 0:
        where.append("match_score >= ?"); params.append(min_score)
    if platform:
        where.append("platform = ?"); params.append(platform)
    if q:
        where.append("(LOWER(title) LIKE ? OR LOWER(company) LIKE ? OR LOWER(location) LIKE ?)")
        like = f"%{q.lower()}%"
        params.extend([like, like, like])
    where_sql = " AND ".join(where)
    total = db.query_one(f"SELECT COUNT(*) AS n FROM jobs WHERE {where_sql}", params)["n"]  # type: ignore[index]
    order = "match_score DESC, fetched_at DESC, id DESC" if sort != "date" else "COALESCE(posted_at, fetched_at) DESC, id DESC"
    rows = db.query(f"SELECT * FROM jobs WHERE {where_sql} ORDER BY {order} LIMIT ? OFFSET ?", params + [limit, offset])
    jobs = [_job_dict(r) for r in rows]
    if jobs:
        ids = [j["id"] for j in jobs]
        placeholders = ",".join("?" for _ in ids)
        app_rows = db.query(
            f"SELECT * FROM applications WHERE job_id IN ({placeholders}) ORDER BY id DESC", ids
        )
        latest: dict[int, dict] = {}
        for r in app_rows:
            latest.setdefault(r["job_id"], _app_summary(r))
        for j in jobs:
            j["application"] = latest.get(j["id"])
    return jobs, int(total)


def job_counts(db: Database) -> dict:
    row = db.query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END) AS new,
                  SUM(CASE WHEN status = 'shortlisted' THEN 1 ELSE 0 END) AS shortlisted,
                  SUM(CASE WHEN status = 'ignored' THEN 1 ELSE 0 END) AS ignored
           FROM jobs"""
    )
    return {k: int(row[k] or 0) for k in ("total", "new", "shortlisted", "ignored")}  # type: ignore[index]


def update_job(db: Database, job_id: int, **fields: Any) -> dict | None:
    allowed = {"status", "match_score", "match_data", "title", "company", "description"}
    sets, params = [], []
    for k, v in fields.items():
        if k not in allowed:
            continue
        sets.append(f"{k} = ?")
        params.append(dumps(v) if k == "match_data" else v)
    if sets:
        params.append(job_id)
        db.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id = ?", params)
    return get_job(db, job_id)


def all_job_rows(db: Database) -> list[sqlite3.Row]:
    return db.query("SELECT * FROM jobs ORDER BY id ASC")


# ---------------------------------------------------------------------------
# Tailored resumes
# ---------------------------------------------------------------------------


def _tailored_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "job_id": row["job_id"],
        "resume_id": row["resume_id"],
        "mode": row["mode"],
        "summary": row["summary"],
        "content": jloads(row["content"], {}) or {},
        "pdf_path": row["pdf_path"],
        "docx_path": row["docx_path"],
        "created_at": row["created_at"],
    }


def create_tailored(db: Database, *, job_id: int, resume_id: int, mode: str, summary: str, content: dict, pdf_path: str | None, docx_path: str | None) -> dict:
    tid = db.execute(
        "INSERT INTO tailored_resumes (job_id, resume_id, mode, summary, content, pdf_path, docx_path, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (job_id, resume_id, mode, summary, dumps(content), pdf_path, docx_path, now_iso()),
    )
    return get_tailored(db, tid)  # type: ignore[return-value]


def get_tailored(db: Database, tailored_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM tailored_resumes WHERE id = ?", (tailored_id,))
    return _tailored_dict(row) if row else None


def list_tailored_for_job(db: Database, job_id: int) -> list[dict]:
    rows = db.query("SELECT * FROM tailored_resumes WHERE job_id = ? ORDER BY id DESC", (job_id,))
    return [_tailored_dict(r) for r in rows]


def latest_tailored_for_job(db: Database, job_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM tailored_resumes WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,))
    return _tailored_dict(row) if row else None


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------


def _application_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "job_id": row["job_id"],
        "status": row["status"],
        "resume_id": row["resume_id"],
        "tailored_resume_id": row["tailored_resume_id"],
        "resume_path": row["resume_path"],
        "fields": jloads(row["fields"], []) or [],
        "meta": jloads(row["meta"], {}) or {},
        "error": row["error"],
        "confirmation": row["confirmation"],
        "screenshot_before": row["screenshot_before"],
        "screenshot_after": row["screenshot_after"],
        "created_at": row["created_at"],
        "prepared_at": row["prepared_at"],
        "approved_at": row["approved_at"],
        "submitted_at": row["submitted_at"],
        "updated_at": row["updated_at"],
    }


def create_application(db: Database, *, job_id: int, status: str, resume_id: int | None, tailored_resume_id: int | None, resume_path: str | None, meta: dict | None = None) -> dict:
    now = now_iso()
    aid = db.execute(
        "INSERT INTO applications (job_id, status, resume_id, tailored_resume_id, resume_path, meta, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (job_id, status, resume_id, tailored_resume_id, resume_path, dumps(meta or {}), now, now),
    )
    return get_application(db, aid)  # type: ignore[return-value]


def get_application(db: Database, app_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM applications WHERE id = ?", (app_id,))
    return _application_dict(row) if row else None


def update_application(db: Database, app_id: int, **fields: Any) -> dict | None:
    allowed = {
        "status", "resume_id", "tailored_resume_id", "resume_path", "fields", "meta", "error", "confirmation",
        "screenshot_before", "screenshot_after", "prepared_at", "approved_at", "submitted_at",
    }
    sets, params = [], []
    for k, v in fields.items():
        if k not in allowed:
            continue
        sets.append(f"{k} = ?")
        params.append(dumps(v) if k in {"fields", "meta"} else v)
    sets.append("updated_at = ?")
    params.append(now_iso())
    params.append(app_id)
    db.execute(f"UPDATE applications SET {', '.join(sets)} WHERE id = ?", params)
    return get_application(db, app_id)


def latest_application_for_job(db: Database, job_id: int) -> dict | None:
    row = db.query_one("SELECT * FROM applications WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,))
    return _application_dict(row) if row else None


def active_application_for_job(db: Database, job_id: int) -> dict | None:
    placeholders = ",".join("?" for _ in ACTIVE_APPLICATION_STATUSES)
    row = db.query_one(f"SELECT * FROM applications WHERE job_id = ? AND status IN ({placeholders}) ORDER BY id DESC LIMIT 1", [job_id, *ACTIVE_APPLICATION_STATUSES])
    return _application_dict(row) if row else None


def list_applications(db: Database, *, status: str | None = None, limit: int = 200) -> list[dict]:
    if status:
        rows = db.query("SELECT * FROM applications WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limit))
    else:
        rows = db.query("SELECT * FROM applications ORDER BY id DESC LIMIT ?", (limit,))
    return [_application_dict(r) for r in rows]


def application_counts(db: Database) -> dict:
    rows = db.query("SELECT status, COUNT(*) AS n FROM applications GROUP BY status")
    counts = {r["status"]: r["n"] for r in rows}
    counts["_total"] = sum(counts.values())
    return counts


# ---------------------------------------------------------------------------
# Runtime settings
# ---------------------------------------------------------------------------


def get_settings(db: Database) -> dict:
    out = dict(DEFAULT_SETTINGS)
    for row in db.query("SELECT key, value FROM settings"):
        if row["key"] in out:
            out[row["key"]] = jloads(row["value"], out[row["key"]])
    # normalise / clamp
    try:
        out["interval_minutes"] = max(5, min(1440, int(out["interval_minutes"])))
    except (TypeError, ValueError):
        out["interval_minutes"] = 180
    try:
        out["min_match_score"] = max(0, min(100, int(out["min_match_score"])))
    except (TypeError, ValueError):
        out["min_match_score"] = 55
    out["schedule_enabled"] = bool(out["schedule_enabled"])
    out["auto_tailor"] = bool(out["auto_tailor"])
    out["use_ai_tailor"] = bool(out["use_ai_tailor"])
    return out


def save_settings(db: Database, data: dict) -> dict:
    current = get_settings(db)
    merged = {**current, **(data or {})}
    cleaned = {
        "schedule_enabled": bool(merged.get("schedule_enabled")),
        "interval_minutes": max(5, min(1440, int(merged.get("interval_minutes") or 180))),
        "min_match_score": max(0, min(100, int(merged.get("min_match_score") or 0))),
        "auto_tailor": bool(merged.get("auto_tailor")),
        "use_ai_tailor": bool(merged.get("use_ai_tailor")),
    }
    now = now_iso()
    with db.transaction() as conn:
        for k, v in cleaned.items():
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (k, dumps(v), now),
            )
    return cleaned


# ---------------------------------------------------------------------------
# Events & fetch runs
# ---------------------------------------------------------------------------


def list_events(db: Database, limit: int = 30) -> list[dict]:
    rows = db.query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
    return [
        {"id": r["id"], "type": r["type"], "message": r["message"], "data": jloads(r["data"], {}) or {}, "created_at": r["created_at"]}
        for r in rows
    ]


def create_fetch_run(db: Database) -> int:
    return db.execute("INSERT INTO fetch_runs (status, started_at) VALUES ('running', ?)", (now_iso(),))


def finish_fetch_run(db: Database, run_id: int, *, status: str, scanned: int, new_jobs: int, matched: int, errors: list[str], details: dict) -> None:
    db.execute(
        "UPDATE fetch_runs SET status = ?, finished_at = ?, scanned = ?, new_jobs = ?, matched = ?, errors = ?, details = ? WHERE id = ?",
        (status, now_iso(), scanned, new_jobs, matched, dumps(errors), dumps(details), run_id),
    )


def _fetch_run_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "status": row["status"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "scanned": row["scanned"],
        "new_jobs": row["new_jobs"],
        "matched": row["matched"],
        "errors": jloads(row["errors"], []) or [],
        "details": jloads(row["details"], {}) or {},
    }


def latest_fetch_run(db: Database) -> dict | None:
    row = db.query_one("SELECT * FROM fetch_runs ORDER BY id DESC LIMIT 1")
    return _fetch_run_dict(row) if row else None


def list_fetch_runs(db: Database, limit: int = 10) -> list[dict]:
    rows = db.query("SELECT * FROM fetch_runs ORDER BY id DESC LIMIT ?", (limit,))
    return [_fetch_run_dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Demo board submissions
# ---------------------------------------------------------------------------


def create_demo_submission(db: Database, *, job_slug: str, name: str, email: str, payload: dict, resume_filename: str) -> int:
    return db.execute(
        "INSERT INTO demo_submissions (job_slug, name, email, payload, resume_filename, created_at) VALUES (?,?,?,?,?,?)",
        (job_slug, name, email, dumps(payload), resume_filename, now_iso()),
    )


def list_demo_submissions(db: Database, limit: int = 50) -> list[dict]:
    rows = db.query("SELECT * FROM demo_submissions ORDER BY id DESC LIMIT ?", (limit,))
    return [
        {
            "id": r["id"],
            "job_slug": r["job_slug"],
            "name": r["name"],
            "email": r["email"],
            "payload": jloads(r["payload"], {}) or {},
            "resume_filename": r["resume_filename"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
