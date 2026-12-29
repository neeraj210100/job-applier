"""Business logic orchestrating storage, matching, tailoring, fetching and browser automation."""

from __future__ import annotations

import logging
import mimetypes
import threading
import time
import traceback
import uuid
from pathlib import Path

from . import repository as repo
from .automation import browser
from .automation.browser import AutomationError
from .automation.fields import apply_user_edits, plan_summary
from .config import Settings
from .db import Database, now_iso
from .llm import ai_tailor_content
from .matching import compute_match, profile_resume_text
from .platforms import AdapterError, all_adapters, catalog, get_adapter
from .platforms.base import make_http_client
from .profile_defaults import SAMPLE_PROFILE, normalize_profile
from .resume_parser import ResumeParseError, extract_text, parse_resume
from .sample_data import DEMO_JOBS_BY_SLUG, SAMPLE_RESUME_TEXT
from .security import Vault, VaultError
from .tailoring import (
    plan_tailored_content,
    render_cover_letter_pdf,
    render_resume_docx,
    render_resume_pdf,
)
from .textutil import safe_filename, slugify

log = logging.getLogger("applypilot.services")


class ServiceError(Exception):
    def __init__(self, status_code: int, message: str, extra: dict | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.extra = extra or {}


class AppServices:
    def __init__(self, settings: Settings, db: Database, vault: Vault) -> None:
        self.settings = settings
        self.db = db
        self.vault = vault
        self._fetch_guard = threading.Lock()
        self._fetch_running = False
        self._threads: dict[str, threading.Thread] = {}
        self._thread_guard = threading.Lock()
        self.scheduler = None  # set by create_app once scheduler is constructed

    # ------------------------------------------------------------------ paths

    def _rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.settings.data_dir).as_posix()

    def _abs(self, rel: str | None) -> Path | None:
        if not rel:
            return None
        p = (self.settings.data_dir / rel).resolve()
        try:
            p.relative_to(self.settings.data_dir)
        except ValueError:
            return None
        return p

    def _spawn(self, name: str, target, *args) -> None:  # noqa: ANN001
        def runner() -> None:
            try:
                target(*args)
            except Exception:  # noqa: BLE001
                log.exception("Background task %s crashed", name)
            finally:
                with self._thread_guard:
                    self._threads.pop(name, None)

        t = threading.Thread(target=runner, daemon=True, name=f"applypilot-{name}")
        with self._thread_guard:
            self._threads[name] = t
        t.start()

    # ------------------------------------------------------------- runtime cfg

    def get_runtime_settings(self) -> dict:
        return repo.get_settings(self.db)

    def save_runtime_settings(self, data: dict) -> dict:
        cleaned = repo.save_settings(self.db, data or {})
        if self.scheduler is not None:
            self.scheduler.reschedule()
        self.db.log_event("settings", "Scheduling and matching settings updated", cleaned)
        return cleaned

    # ----------------------------------------------------------------- profile

    def get_profile(self) -> dict:
        return repo.get_profile(self.db)

    def save_profile(self, data: dict) -> dict:
        profile = repo.save_profile(self.db, data)
        self.rescore_all_jobs(profile=profile)
        self.db.log_event("profile", "Profile saved; job matches refreshed")
        return profile

    # ----------------------------------------------------------------- resumes

    def _matching_text_and_profile(self) -> tuple[dict, str, dict | None]:
        profile = repo.get_profile(self.db)
        primary = repo.primary_resume_row(self.db)
        if primary and primary.get("text"):
            return profile, primary["text"], primary
        return profile, profile_resume_text(profile), None

    def rescore_all_jobs(self, *, profile: dict | None = None) -> int:
        if profile is None:
            profile, text, _ = self._matching_text_and_profile()
        else:
            primary = repo.primary_resume_row(self.db)
            text = primary["text"] if primary and primary.get("text") else profile_resume_text(profile)
        rows = repo.all_job_rows(self.db)
        for row in rows:
            job = dict(row)
            job["tags"] = repo.jloads(job.get("tags"), []) or []
            match = compute_match(profile, text, job)
            self.db.execute(
                "UPDATE jobs SET match_score = ?, match_data = ? WHERE id = ?",
                (match["score"], repo.dumps(match), row["id"]),
            )
        return len(rows)

    def list_resumes(self) -> list[dict]:
        return repo.list_resumes(self.db)

    def get_resume(self, resume_id: int, *, include_text: bool = True) -> dict | None:
        return repo.get_resume(self.db, resume_id, include_text=include_text)

    def upload_resume(self, filename: str, data: bytes, content_type: str | None = None) -> dict:
        if len(data) > self.settings.max_upload_bytes:
            raise ServiceError(413, f"Resume is too large (max {self.settings.max_upload_bytes // (1024 * 1024)} MB).")
        safe = safe_filename(filename or "resume.txt", "resume.txt")
        try:
            text = extract_text(data, safe)
        except ResumeParseError as exc:
            raise ServiceError(400, str(exc)) from exc
        parsed = parse_resume(text)
        unique = uuid.uuid4().hex[:10]
        stored = self.settings.uploads_dir / f"{unique}_{safe}"
        stored.write_bytes(data)
        mime = content_type or mimetypes.guess_type(safe)[0] or "application/octet-stream"
        resume = repo.create_resume(
            self.db,
            filename=safe,
            stored_path=self._rel(stored),
            mime_type=mime,
            size_bytes=len(data),
            text=text,
            parsed=parsed,
        )
        self.rescore_all_jobs()
        self.db.log_event("resume", f"Resume “{safe}” uploaded ({parsed.get('word_count', 0)} words, {len(parsed.get('skills', []))} skills detected)", {"resume_id": resume["id"], "primary": resume["is_primary"]})
        return resume

    def set_primary_resume(self, resume_id: int) -> dict:
        resume = repo.set_primary_resume(self.db, resume_id)
        if not resume:
            raise ServiceError(404, "Resume not found.")
        self.rescore_all_jobs()
        self.db.log_event("resume", f"“{resume['filename']}” is now the primary resume; matches refreshed", {"resume_id": resume_id})
        return resume

    def delete_resume(self, resume_id: int) -> None:
        row = repo.get_resume_row(self.db, resume_id)
        if not row:
            raise ServiceError(404, "Resume not found.")
        active = self.db.query(
            "SELECT id, status FROM applications WHERE resume_id = ? AND status IN ('preparing','awaiting_approval','submitting') LIMIT 1",
            (resume_id,),
        )
        if active:
            raise ServiceError(409, f"This resume is used by application #{active[0]['id']} ({active[0]['status']}). Finish or withdraw that application first.")
        removed = repo.delete_resume(self.db, resume_id)
        if removed:
            path = self._abs(removed["stored_path"])
            if path and path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass
            self.rescore_all_jobs()
            self.db.log_event("resume", f"Resume “{removed['filename']}” deleted")

    # --------------------------------------------------------------- platforms

    def _secrets(self, account: dict) -> dict:
        try:
            return self.vault.decrypt(account.get("secrets_enc"))
        except VaultError as exc:
            raise ServiceError(500, str(exc)) from exc

    def account_public(self, account: dict) -> dict:
        adapter = get_adapter(account["platform"]) if account["platform"] in {a.key for a in all_adapters()} else None
        try:
            secrets = self.vault.decrypt(account.get("secrets_enc"))
        except VaultError:
            secrets = {}
        credential_fields = adapter.credential_fields if adapter else []
        return {
            "id": account["id"],
            "platform": account["platform"],
            "platform_name": adapter.name if adapter else account["platform"],
            "label": account["label"],
            "config": account["config"],
            "enabled": account["enabled"],
            "has_credentials": bool(secrets),
            "credentials_set": [f["name"] for f in credential_fields if secrets.get(f["name"])],
            "credential_fields": credential_fields,
            "config_fields": adapter.config_fields if adapter else [],
            "auto_apply": adapter.auto_apply if adapter else False,
            "last_fetched_at": account["last_fetched_at"],
            "last_status": account["last_status"],
            "created_at": account["created_at"],
        }

    def list_platforms(self) -> dict:
        accounts = [self.account_public(a) for a in repo.list_accounts(self.db)]
        return {"catalog": catalog(), "accounts": accounts}

    def _default_label(self, adapter, config: dict) -> str:  # noqa: ANN001
        if adapter.key == "demo":
            return "Demo Board"
        if adapter.key == "greenhouse":
            boards = config.get("boards") or []
            return "Greenhouse · " + (", ".join(boards[:3]) + ("…" if len(boards) > 3 else "") if boards else "boards")
        if adapter.key == "lever":
            comps = config.get("companies") or []
            return "Lever · " + (", ".join(comps[:3]) + ("…" if len(comps) > 3 else "") if comps else "companies")
        if adapter.key == "adzuna":
            return f"Adzuna · {str(config.get('country', 'in')).upper()}"
        if adapter.key == "remoteok":
            return "Remote OK"
        if adapter.key == "instahyre":
            skills = config.get("skills") or []
            return "Instahyre · " + (", ".join(skills[:3]) + ("…" if len(skills) > 3 else "") if skills else "profile skills")
        return adapter.name

    def create_account(self, payload: dict) -> dict:
        platform = str(payload.get("platform") or "")
        try:
            adapter = get_adapter(platform)
            config, secrets = adapter.validate(payload.get("config") or {}, payload.get("credentials") or {})
        except AdapterError as exc:
            raise ServiceError(400, str(exc)) from exc
        label = str(payload.get("label") or "").strip()[:80] or self._default_label(adapter, config)
        secrets_enc = self.vault.encrypt(secrets) if secrets else None
        account = repo.create_account(self.db, platform=platform, label=label, config=config, secrets_enc=secrets_enc, enabled=bool(payload.get("enabled", True)))
        self.db.log_event("platform", f"Connected {adapter.name}: {label}", {"account_id": account["id"], "platform": platform})
        return self.account_public(account)

    def update_account(self, account_id: int, payload: dict) -> dict:
        account = repo.get_account(self.db, account_id)
        if not account:
            raise ServiceError(404, "Platform connection not found.")
        adapter = get_adapter(account["platform"])
        config_in = payload.get("config", account["config"])
        provided_secrets = payload.get("credentials")
        if provided_secrets is not None and any(str(v or "").strip() for v in provided_secrets.values()):
            existing_secrets = self._secrets(account)
            merged_secrets = {**existing_secrets, **{k: str(v).strip() for k, v in provided_secrets.items() if str(v or "").strip()}}
            credentials_changed = True
        else:
            merged_secrets = self._secrets(account)
            credentials_changed = False
        try:
            config, secrets = adapter.validate(config_in or {}, merged_secrets)
        except AdapterError as exc:
            raise ServiceError(400, str(exc)) from exc
        label = payload.get("label")
        if label is not None:
            label = str(label).strip()[:80] or None
        secrets_enc = self.vault.encrypt(secrets) if secrets else None
        if secrets != merged_secrets:
            credentials_changed = True
        updated = repo.update_account(
            self.db,
            account_id,
            label=label,
            config=config,
            secrets_enc=secrets_enc,
            enabled=payload.get("enabled") if "enabled" in payload else None,
            credentials_changed=credentials_changed,
        )
        self.db.log_event("platform", f"Updated {adapter.name} connection: {updated['label']}", {"account_id": account_id})
        return self.account_public(updated)  # type: ignore[arg-type]

    def delete_account(self, account_id: int) -> None:
        account = repo.get_account(self.db, account_id)
        if not account:
            raise ServiceError(404, "Platform connection not found.")
        repo.delete_account(self.db, account_id)
        self.db.log_event("platform", f"Disconnected {account['label']}", {"account_id": account_id})

    # ------------------------------------------------------------------- fetch

    def fetch_status(self) -> dict:
        with self._fetch_guard:
            running = self._fetch_running
        return {"running": running, "latest_run": repo.latest_fetch_run(self.db), "runs": repo.list_fetch_runs(self.db, 6)}

    def start_fetch(self, trigger: str = "manual") -> bool:
        with self._fetch_guard:
            if self._fetch_running:
                return False
            self._fetch_running = True
        self._spawn("fetch", self._run_fetch_marked, trigger)
        return True

    def _run_fetch_marked(self, trigger: str) -> None:
        try:
            self._execute_fetch(trigger)
        finally:
            with self._fetch_guard:
                self._fetch_running = False
            self._spawn("post-fetch-rescore", self.rescore_all_jobs)

    def run_fetch_cycle(self, trigger: str = "manual") -> dict:
        """Synchronous fetch used by the scheduler and tests."""
        with self._fetch_guard:
            if self._fetch_running:
                return {"skipped": True, "reason": "A fetch is already running."}
            self._fetch_running = True
        try:
            return self._execute_fetch(trigger)
        finally:
            with self._fetch_guard:
                self._fetch_running = False

    def _execute_fetch(self, trigger: str) -> dict:
        run_id = repo.create_fetch_run(self.db)
        started = time.monotonic()
        runtime = self.get_runtime_settings()
        profile = repo.get_profile(self.db)
        primary = repo.primary_resume_row(self.db)
        resume_text = primary["text"] if primary and primary.get("text") else profile_resume_text(profile)
        accounts = [a for a in repo.list_accounts(self.db) if a["enabled"]]
        errors: list[str] = []
        details: list[dict] = []
        scanned = 0
        new_jobs = 0
        matched = 0
        new_matched_jobs: list[dict] = []
        account_errors = 0

        if not accounts:
            repo.finish_fetch_run(self.db, run_id, status="no_sources", scanned=0, new_jobs=0, matched=0, errors=[], details={"message": "No enabled sources."})
            return {"run_id": run_id, "status": "no_sources", "scanned": 0, "new_jobs": 0, "matched": 0, "errors": []}

        with make_http_client() as http:
            for account in accounts:
                adapter = get_adapter(account["platform"])
                info = {"account_id": account["id"], "platform": adapter.key, "label": account["label"], "fetched": 0, "new": 0, "matched": 0, "warnings": [], "error": None, "duration_ms": 0}
                account_started = time.monotonic()
                try:
                    secrets = self.vault.decrypt(account.get("secrets_enc"))
                    result = adapter.fetch(config=account["config"], secrets=secrets, profile=profile, http=http, base_url=self.settings.public_base_url)
                except VaultError as exc:
                    info["error"] = str(exc)
                    info["duration_ms"] = int((time.monotonic() - account_started) * 1000)
                    account_errors += 1
                    errors.append(f"{account['label']}: {exc}")
                    repo.mark_account_fetch(self.db, account["id"], f"error: {exc}")
                    details.append(info)
                    continue
                except AdapterError as exc:
                    info["error"] = str(exc)[:400]
                    info["duration_ms"] = int((time.monotonic() - account_started) * 1000)
                    account_errors += 1
                    errors.append(f"{account['label']}: {exc}")
                    repo.mark_account_fetch(self.db, account["id"], f"error: {exc}")
                    details.append(info)
                    continue
                except Exception as exc:  # noqa: BLE001
                    info["error"] = f"Unexpected error: {type(exc).__name__}"
                    info["duration_ms"] = int((time.monotonic() - account_started) * 1000)
                    account_errors += 1
                    errors.append(f"{account['label']}: unexpected error ({type(exc).__name__})")
                    log.exception("Fetch failed for %s", account["label"])
                    repo.mark_account_fetch(self.db, account["id"], f"error: {type(exc).__name__}")
                    details.append(info)
                    continue

                info["duration_ms"] = int((time.monotonic() - account_started) * 1000)
                info["warnings"] = list(result.warnings)[:10]
                seen_ids: set[str] = set()
                for listing in result.listings:
                    if listing.external_id in seen_ids:
                        continue
                    seen_ids.add(listing.external_id)
                    listing_dict = listing.to_dict()
                    try:
                        job_id, created = repo.upsert_job(self.db, listing=listing_dict, account_id=account["id"])
                    except Exception:  # noqa: BLE001
                        log.exception("Could not store job %s/%s", listing.platform, listing.external_id)
                        continue
                    job = repo.get_job(self.db, job_id)
                    if not job:
                        continue
                    match = compute_match(profile, resume_text, job)
                    repo.update_job(self.db, job_id, match_score=match["score"], match_data=match)
                    scanned += 1
                    info["fetched"] += 1
                    if created:
                        new_jobs += 1
                        info["new"] += 1
                        if match["score"] >= runtime["min_match_score"]:
                            matched += 1
                            info["matched"] += 1
                            new_matched_jobs.append({**job, "match_score": match["score"], "match_data": match})
                status_text = f"ok · {info['fetched']} jobs, {info['new']} new"
                if info["warnings"]:
                    status_text += f" · {len(info['warnings'])} warning(s)"
                repo.mark_account_fetch(self.db, account["id"], status_text)
                details.append(info)
                for w in info["warnings"]:
                    self.db.log_event("fetch_warning", f"{account['label']}: {w}")

        # Optional: auto-tailor the best new matches (bounded so a fetch never becomes a batch job).
        tailored_count = 0
        if runtime["auto_tailor"] and new_matched_jobs and primary:
            for job in sorted(new_matched_jobs, key=lambda j: -j["match_score"])[:3]:
                try:
                    self.tailor_for_job(job["id"], use_ai=runtime["use_ai_tailor"], resume_id=primary["id"], trigger="auto")
                    tailored_count += 1
                except Exception as exc:  # noqa: BLE001
                    log.warning("Auto-tailor failed for job %s: %s", job["id"], type(exc).__name__)

        ok_accounts = sum(1 for d in details if not d.get("error"))
        if ok_accounts == 0:
            status = "failed"
        elif errors:
            status = "completed_with_errors"
        else:
            status = "completed"
        repo.finish_fetch_run(
            self.db, run_id, status=status, scanned=scanned, new_jobs=new_jobs, matched=matched, errors=errors,
            details={"accounts": details, "trigger": trigger, "duration_ms": int((time.monotonic() - started) * 1000), "auto_tailored": tailored_count, "min_match_score": runtime["min_match_score"]},
        )
        msg = f"Fetch {('finished' if status != 'failed' else 'failed')}: {scanned} jobs scanned, {new_jobs} new, {matched} above {runtime['min_match_score']}%"
        if errors:
            msg += f" · {len(errors)} source error(s)"
        self.db.log_event("fetch", msg, {"run_id": run_id, "status": status, "errors": errors[:5]})
        return {"run_id": run_id, "status": status, "scanned": scanned, "new_jobs": new_jobs, "matched": matched, "errors": errors, "details": details, "auto_tailored": tailored_count}

    # -------------------------------------------------------------------- jobs

    def list_jobs(self, **kwargs) -> dict:
        jobs, total = repo.list_jobs(self.db, **kwargs)
        runtime = self.get_runtime_settings()
        return {"jobs": jobs, "total": total, "min_match_score": runtime["min_match_score"]}

    def get_job_detail(self, job_id: int) -> dict:
        job = repo.get_job(self.db, job_id)
        if not job:
            raise ServiceError(404, "Job not found.")
        job["applications"] = [self.application_public(a, include_job=False) for a in repo.list_applications(self.db, limit=500) if a["job_id"] == job_id]
        job["tailored_resumes"] = [self.tailored_public(t, include_content=False) for t in repo.list_tailored_for_job(self.db, job_id)]
        adapter = get_adapter(job["platform"]) if job["platform"] in {a.key for a in all_adapters()} else None
        job["apply_mode"] = adapter.apply_mode(job) if adapter else "manual"
        return job

    def update_job_status(self, job_id: int, status: str) -> dict:
        if status not in {"new", "shortlisted", "ignored"}:
            raise ServiceError(400, "Status must be new, shortlisted or ignored.")
        job = repo.update_job(self.db, job_id, status=status)
        if not job:
            raise ServiceError(404, "Job not found.")
        self.db.log_event("job", f"Marked “{job['title']}” at {job['company']} as {status}", {"job_id": job_id})
        return job

    def rescore_job(self, job_id: int) -> dict:
        job = repo.get_job(self.db, job_id)
        if not job:
            raise ServiceError(404, "Job not found.")
        profile, text, _ = self._matching_text_and_profile()
        match = compute_match(profile, text, job)
        updated = repo.update_job(self.db, job_id, match_score=match["score"], match_data=match)
        return updated  # type: ignore[return-value]

    # -------------------------------------------------------------- tailoring

    def tailored_public(self, tailored: dict, *, include_content: bool = True) -> dict:
        data = {
            "id": tailored["id"],
            "job_id": tailored["job_id"],
            "resume_id": tailored["resume_id"],
            "mode": tailored["mode"],
            "summary": tailored["summary"],
            "created_at": tailored["created_at"],
            "downloads": {
                "pdf": f"/api/tailored/{tailored['id']}/download/pdf" if tailored.get("pdf_path") else None,
                "docx": f"/api/tailored/{tailored['id']}/download/docx" if tailored.get("docx_path") else None,
            },
        }
        if include_content:
            content = tailored.get("content") or {}
            data["content"] = {
                "name": content.get("name"),
                "headline": content.get("headline"),
                "contact": content.get("contact"),
                "summary": content.get("summary"),
                "skills": content.get("skills"),
                "sections": content.get("sections"),
                "cover_letter": content.get("cover_letter"),
                "matched_skills": content.get("matched_skills"),
                "missing_skills": content.get("missing_skills"),
                "source": content.get("source"),
                "ai_note": content.get("ai_note"),
            }
        return data

    def tailor_for_job(self, job_id: int, *, use_ai: bool = False, resume_id: int | None = None, trigger: str = "manual") -> dict:
        job = repo.get_job(self.db, job_id)
        if not job:
            raise ServiceError(404, "Job not found.")
        if resume_id:
            resume = repo.get_resume_row(self.db, resume_id)
            if not resume:
                raise ServiceError(404, "Resume not found.")
        else:
            resume = repo.primary_resume_row(self.db)
            if not resume:
                raise ServiceError(400, "Upload a resume before tailoring.")
        profile = repo.get_profile(self.db)
        parsed = repo.jloads(resume.get("parsed"), {}) or {}
        match = compute_match(profile, resume["text"], job)
        base = plan_tailored_content(resume["text"], profile, job, parsed=parsed, match=match)
        content = base
        note = None
        if use_ai:
            content, note = ai_tailor_content(base, profile, job, resume["text"], self.settings)
            if note:
                content = {**content, "ai_note": note}
        stamp = f"{int(time.time())}_{uuid.uuid4().hex[:6]}"
        pdf_name = f"job{job_id}_resume{resume['id']}_{content.get('source', 'det')}_{stamp}.pdf"
        docx_name = f"job{job_id}_resume{resume['id']}_{content.get('source', 'det')}_{stamp}.docx"
        pdf_path = self.settings.tailored_dir / pdf_name
        docx_path = self.settings.tailored_dir / docx_name
        render_resume_pdf(content, pdf_path, title=f"{content.get('name', 'Candidate')} — {job['title']}")
        render_resume_docx(content, docx_path)
        tailored = repo.create_tailored(
            self.db,
            job_id=job_id,
            resume_id=resume["id"],
            mode=content.get("source", "deterministic"),
            summary=content.get("summary", ""),
            content=content,
            pdf_path=self._rel(pdf_path),
            docx_path=self._rel(docx_path),
        )
        label = "AI-tailored" if tailored["mode"] == "ai" else "Tailored"
        self.db.log_event("tailor", f"{label} resume for “{job['title']}” at {job['company']}", {"job_id": job_id, "tailored_id": tailored["id"], "mode": tailored["mode"], "trigger": trigger, "note": note})
        public = self.tailored_public(tailored)
        public["note"] = note
        return public

    def tailored_file(self, tailored_id: int, fmt: str) -> tuple[Path, str]:
        tailored = repo.get_tailored(self.db, tailored_id)
        if not tailored:
            raise ServiceError(404, "Tailored resume not found.")
        rel = tailored.get("pdf_path") if fmt == "pdf" else tailored.get("docx_path")
        path = self._abs(rel)
        if not path or not path.exists():
            raise ServiceError(404, "File not found.")
        job = repo.get_job(self.db, tailored["job_id"]) or {}
        who = slugify((tailored.get("content") or {}).get("name") or "Candidate", "Candidate")
        filename = f"{who}_Resume_{slugify(job.get('company', 'company')) or 'company'}_{slugify(job.get('title', 'role')) or 'role'}.{fmt}"
        return path, filename

    # ------------------------------------------------------------ applications

    def application_public(self, app: dict, *, include_job: bool = True) -> dict:
        data = dict(app)
        data["summary"] = plan_summary(app.get("fields") or [])
        data["screenshot_before_url"] = f"/api/applications/{app['id']}/screenshot/before" if app.get("screenshot_before") else None
        data["screenshot_after_url"] = f"/api/applications/{app['id']}/screenshot/after" if app.get("screenshot_after") else None
        data["screenshot_before"] = bool(app.get("screenshot_before"))
        data["screenshot_after"] = bool(app.get("screenshot_after"))
        resume = repo.get_resume(self.db, app["resume_id"], include_text=False) if app.get("resume_id") else None
        data["resume_filename"] = resume["filename"] if resume else None
        if app.get("tailored_resume_id"):
            t = repo.get_tailored(self.db, app["tailored_resume_id"])
            if t:
                data["tailored"] = self.tailored_public(t, include_content=False)
        if include_job:
            job = repo.get_job(self.db, app["job_id"])
            if job:
                adapter = get_adapter(job["platform"]) if job["platform"] in {a.key for a in all_adapters()} else None
                data["job"] = {
                    "id": job["id"],
                    "title": job["title"],
                    "company": job["company"],
                    "location": job["location"],
                    "platform": job["platform"],
                    "url": job["url"],
                    "apply_url": job["apply_url"],
                    "match_score": job["match_score"],
                    "remote": job["remote"],
                    "salary": job["salary"],
                    "apply_mode": adapter.apply_mode(job) if adapter else "manual",
                }
        return data

    def list_applications(self, status: str | None = None) -> list[dict]:
        apps = repo.list_applications(self.db, status=status, limit=300)
        return [self.application_public(a) for a in apps]

    def get_application(self, app_id: int) -> dict:
        app = repo.get_application(self.db, app_id)
        if not app:
            raise ServiceError(404, "Application not found.")
        data = self.application_public(app)
        if app.get("tailored_resume_id"):
            t = repo.get_tailored(self.db, app["tailored_resume_id"])
            if t:
                data["tailored"] = self.tailored_public(t, include_content=True)
        return data

    def prepare_application(
        self,
        job_id: int,
        *,
        tailor_first: bool = False,
        use_tailored: bool = True,
        use_ai: bool = False,
        resume_id: int | None = None,
        tailored_resume_id: int | None = None,
    ) -> dict:
        job = repo.get_job(self.db, job_id)
        if not job:
            raise ServiceError(404, "Job not found.")
        adapter = get_adapter(job["platform"]) if job["platform"] in {a.key for a in all_adapters()} else None
        if not adapter or adapter.apply_mode(job) != "auto":
            raise ServiceError(400, "This platform doesn't support automatic form filling. Open the job to apply manually, then track it here.")
        existing = repo.active_application_for_job(self.db, job_id)
        if existing:
            raise ServiceError(409, f"This job already has an application in progress (status: {existing['status'].replace('_', ' ')}).", {"application_id": existing["id"], "status": existing["status"]})

        resume = repo.get_resume_row(self.db, resume_id) if resume_id else repo.primary_resume_row(self.db)
        if not resume:
            raise ServiceError(400, "Upload a resume before preparing an application.")
        resume_file = self._abs(resume["stored_path"])
        if not resume_file or not resume_file.exists():
            raise ServiceError(400, "The resume file is missing from disk. Upload it again.")

        tailored = None
        if tailored_resume_id:
            tailored = repo.get_tailored(self.db, tailored_resume_id)
            if not tailored or tailored["job_id"] != job_id:
                raise ServiceError(400, "The selected tailored resume doesn't belong to this job.")
        elif tailor_first:
            pub = self.tailor_for_job(job_id, use_ai=use_ai, resume_id=resume["id"])
            tailored = repo.get_tailored(self.db, pub["id"])
        elif use_tailored:
            tailored = repo.latest_tailored_for_job(self.db, job_id)

        use_resume = resume
        app_resume_id = resume["id"]
        app_resume_path = resume["stored_path"]
        app_tailored_id = None
        cover_letter = ""
        if tailored:
            t_resume = repo.get_resume_row(self.db, tailored["resume_id"])
            if not t_resume:
                raise ServiceError(400, "The original resume for this tailored version was deleted.")
            use_resume = t_resume
            app_resume_id = t_resume["id"]
            app_resume_path = tailored["pdf_path"]
            app_tailored_id = tailored["id"]
            cover_letter = (tailored.get("content") or {}).get("cover_letter", "")
        if not cover_letter:
            profile = repo.get_profile(self.db)
            parsed = repo.jloads(use_resume.get("parsed"), {}) or {}
            plan = plan_tailored_content(use_resume["text"], profile, job, parsed=parsed, match=compute_match(profile, use_resume["text"], job))
            cover_letter = plan.get("cover_letter", "")

        meta = {"cover_letter": cover_letter, "tailor_first": tailor_first, "use_ai": use_ai}
        app = repo.create_application(self.db, job_id=job_id, status="preparing", resume_id=app_resume_id, tailored_resume_id=app_tailored_id, resume_path=app_resume_path, meta=meta)
        app_id = app["id"]

        # Render a cover-letter PDF for forms that ask for a file rather than a textarea.
        profile = repo.get_profile(self.db)
        candidate_name = profile.get("full_name") or (use_resume.get("parsed") or {}).get("name") or "Candidate"
        cover_pdf = self.settings.covers_dir / f"app_{app_id}_cover_letter.pdf"
        try:
            render_cover_letter_pdf(cover_letter, candidate_name, cover_pdf)
            meta["cover_pdf"] = self._rel(cover_pdf)
            repo.update_application(self.db, app_id, meta=meta)
        except Exception:  # noqa: BLE001
            log.warning("Could not render cover letter PDF for application %s", app_id)

        self.db.log_event("application", f"Preparing application for “{job['title']}” at {job['company']}", {"job_id": job_id, "application_id": app_id})
        self._spawn(f"prepare-{app_id}", self._prepare_worker, app_id)
        return self.get_application(app_id)

    def _prepare_worker(self, app_id: int) -> None:
        app = repo.get_application(self.db, app_id)
        if not app or app["status"] != "preparing":
            return
        job = repo.get_job(self.db, app["job_id"])
        if not job:
            repo.update_application(self.db, app_id, status="failed", error="The job no longer exists.")
            return
        profile = repo.get_profile(self.db)
        resume = repo.get_resume_row(self.db, app["resume_id"]) if app.get("resume_id") else None
        resume_text = resume["text"] if resume else profile_resume_text(profile)
        meta = app.get("meta") or {}
        cover_letter = meta.get("cover_letter", "")
        screenshot_rel = f"screenshots/app_{app_id}_before.png"
        screenshot_abs = self.settings.screenshots_dir / f"app_{app_id}_before.png"
        try:
            result = browser.prepare_application(
                url=job["apply_url"],
                settings=self.settings,
                profile=profile,
                job=job,
                resume_text=resume_text,
                cover_letter=cover_letter,
                resume_path=self._abs(app.get("resume_path")),
                cover_letter_path=self._abs(meta.get("cover_pdf")),
                screenshot_path=screenshot_abs,
            )
            new_meta = {**meta, **(result.get("meta") or {})}
            summary = new_meta.get("summary") or plan_summary(result["fields"])
            new_meta["summary"] = summary
            repo.update_application(
                self.db, app_id, status="awaiting_approval", fields=result["fields"], meta=new_meta,
                screenshot_before=screenshot_rel if screenshot_abs.exists() else None, prepared_at=now_iso(), error=None,
            )
            msg = f"Application ready for review: “{job['title']}” at {job['company']} — {summary.get('filled', 0)} fields prefilled"
            if summary.get("missing_required"):
                msg += f", {summary['missing_required']} required need your input"
            self.db.log_event("application", msg, {"job_id": job["id"], "application_id": app_id})
        except AutomationError as exc:
            status = "needs_human" if exc.kind == "needs_human" else "failed"
            repo.update_application(self.db, app_id, status=status, error=exc.message, meta={**meta, "stage": "prepare"})
            self.db.log_event("application", f"Could not prepare application for “{job['title']}” at {job['company']}: {exc.message}", {"job_id": job["id"], "application_id": app_id, "status": status})
        except Exception as exc:  # noqa: BLE001
            log.error("Prepare crashed for app %s: %s", app_id, traceback.format_exc())
            repo.update_application(self.db, app_id, status="failed", error=f"Unexpected error while preparing the form ({type(exc).__name__}).", meta={**meta, "stage": "prepare"})
            self.db.log_event("application", f"Preparation failed for “{job['title']}” at {job['company']} (unexpected error)", {"job_id": job["id"], "application_id": app_id})

    def _require_editable(self, app: dict | None) -> dict:
        if not app:
            raise ServiceError(404, "Application not found.")
        if app["status"] != "awaiting_approval":
            raise ServiceError(409, f"This application can't be edited right now (status: {app['status'].replace('_', ' ')}).")
        return app

    def update_application_fields(self, app_id: int, edits: list[dict]) -> dict:
        app = self._require_editable(repo.get_application(self.db, app_id))
        fields = apply_user_edits(app["fields"], edits or [])
        meta = {**(app.get("meta") or {}), "summary": plan_summary(fields)}
        repo.update_application(self.db, app_id, fields=fields, meta=meta)
        return self.get_application(app_id)

    def approve_application(self, app_id: int, edits: list[dict] | None = None) -> dict:
        app = repo.get_application(self.db, app_id)
        if not app:
            raise ServiceError(404, "Application not found.")
        if app["status"] != "awaiting_approval":
            raise ServiceError(409, f"Only applications awaiting approval can be approved (current status: {app['status'].replace('_', ' ')}).")
        fields = apply_user_edits(app["fields"], edits or []) if edits else app["fields"]
        summary = plan_summary(fields)
        if summary["missing_required"]:
            labels = [f["label"] for f in fields if f["required"] and (f.get("needs_input") or f.get("value") in ("", None, False, []))]
            raise ServiceError(400, "Answer the remaining required fields before approving: " + ", ".join(labels[:5]))
        meta = {**(app.get("meta") or {}), "summary": summary}
        approved_at = now_iso()
        with self.db.transaction() as conn:
            row = conn.execute("SELECT status FROM applications WHERE id = ?", (app_id,)).fetchone()
            if not row or row["status"] != "awaiting_approval":
                raise ServiceError(409, "This application was already approved or changed state.")
            conn.execute(
                "UPDATE applications SET status = 'submitting', fields = ?, meta = ?, approved_at = ?, updated_at = ?, error = NULL WHERE id = ? AND status = 'awaiting_approval'",
                (repo.dumps(fields), repo.dumps(meta), approved_at, approved_at, app_id),
            )
        job = repo.get_job(self.db, app["job_id"]) or {}
        self.db.log_event("application", f"Approved: submitting application for “{job.get('title', 'job')}” at {job.get('company', '')}", {"job_id": app["job_id"], "application_id": app_id})
        self._spawn(f"submit-{app_id}", self._submit_worker, app_id)
        return self.get_application(app_id)

    def _submit_worker(self, app_id: int) -> None:
        app = repo.get_application(self.db, app_id)
        if not app or app["status"] != "submitting":
            return
        job = repo.get_job(self.db, app["job_id"])
        if not job:
            repo.update_application(self.db, app_id, status="failed", error="The job no longer exists.")
            return
        meta = app.get("meta") or {}
        screenshot_rel = f"screenshots/app_{app_id}_after.png"
        screenshot_abs = self.settings.screenshots_dir / f"app_{app_id}_after.png"
        try:
            result = browser.submit_application(
                url=job["apply_url"],
                settings=self.settings,
                plan=app["fields"],
                meta=meta,
                resume_path=self._abs(app.get("resume_path")),
                cover_letter_path=self._abs(meta.get("cover_pdf")),
                screenshot_path=screenshot_abs,
            )
            outcome = result.get("outcome")
            shot = screenshot_rel if screenshot_abs.exists() else None
            if outcome == "submitted":
                repo.update_application(
                    self.db, app_id, status="submitted", submitted_at=now_iso(), confirmation=(result.get("confirmation") or "Application submitted.")[:500],
                    error=None, screenshot_after=shot, meta={**meta, "final_url": result.get("final_url"), "stage": "done"},
                )
                repo.update_job(self.db, job["id"], status="applied")
                self.db.log_event("application", f"Submitted: “{job['title']}” at {job['company']}", {"job_id": job["id"], "application_id": app_id})
            elif outcome == "needs_human":
                repo.update_application(
                    self.db, app_id, status="needs_human", error=(result.get("error") or "Manual attention required.")[:500],
                    screenshot_after=shot, meta={**meta, "final_url": result.get("final_url"), "stage": "submit"},
                )
                self.db.log_event("application", f"Needs your attention: “{job['title']}” at {job['company']} — {'CAPTCHA or unconfirmed submission'}", {"job_id": job["id"], "application_id": app_id})
            else:
                repo.update_application(
                    self.db, app_id, status="failed", error=(result.get("error") or "The form was not accepted.")[:500],
                    screenshot_after=shot, meta={**meta, "final_url": result.get("final_url"), "stage": "submit"},
                )
                self.db.log_event("application", f"Submit failed for “{job['title']}” at {job['company']}: {(result.get('error') or 'form rejected')[:160]}", {"job_id": job["id"], "application_id": app_id})
        except AutomationError as exc:
            status = "needs_human" if exc.kind == "needs_human" else "failed"
            repo.update_application(self.db, app_id, status=status, error=exc.message[:500], screenshot_after=screenshot_rel if screenshot_abs.exists() else None, meta={**meta, "stage": "submit"})
            self.db.log_event("application", f"Submit {'needs attention' if status == 'needs_human' else 'failed'} for “{job['title']}” at {job['company']}: {exc.message[:160]}", {"job_id": job["id"], "application_id": app_id})
        except Exception as exc:  # noqa: BLE001
            log.error("Submit crashed for app %s: %s", app_id, traceback.format_exc())
            repo.update_application(self.db, app_id, status="failed", error=f"Unexpected error while submitting ({type(exc).__name__}). Check the employer's site before retrying.", meta={**meta, "stage": "submit"})
            self.db.log_event("application", f"Submit failed for “{job['title']}” at {job['company']} (unexpected error)", {"job_id": job["id"], "application_id": app_id})

    def withdraw_application(self, app_id: int) -> dict:
        app = repo.get_application(self.db, app_id)
        if not app:
            raise ServiceError(404, "Application not found.")
        if app["status"] in {"submitting", "submitted", "withdrawn"}:
            raise ServiceError(409, f"An application that is {app['status']} can't be withdrawn.")
        if app["status"] == "preparing":
            raise ServiceError(409, "Wait a moment for preparation to finish, then withdraw it.")
        with self.db.transaction() as conn:
            conn.execute("UPDATE applications SET status = 'withdrawn', updated_at = ? WHERE id = ? AND status NOT IN ('submitting','submitted','withdrawn')", (now_iso(), app_id))
        job = repo.get_job(self.db, app["job_id"]) or {}
        self.db.log_event("application", f"Withdrew application for “{job.get('title', 'job')}” at {job.get('company', '')}", {"job_id": app["job_id"], "application_id": app_id})
        return self.get_application(app_id)

    def manual_application(self, job_id: int) -> dict:
        job = repo.get_job(self.db, job_id)
        if not job:
            raise ServiceError(404, "Job not found.")
        existing = repo.active_application_for_job(self.db, job_id)
        if existing:
            return self.application_public(existing)
        resume = repo.primary_resume_row(self.db)
        app = repo.create_application(self.db, job_id=job_id, status="manual", resume_id=resume["id"] if resume else None, tailored_resume_id=None, resume_path=resume["stored_path"] if resume else None, meta={"manual": True})
        self.db.log_event("application", f"Tracking manual application for “{job['title']}” at {job['company']}", {"job_id": job_id, "application_id": app["id"]})
        return self.application_public(app)

    def mark_manual_applied(self, app_id: int) -> dict:
        app = repo.get_application(self.db, app_id)
        if not app:
            raise ServiceError(404, "Application not found.")
        if app["status"] not in {"manual", "needs_human"}:
            raise ServiceError(409, "Only manual applications or ones awaiting your attention can be marked as applied.")
        confirmation = "Marked as applied manually." if app["status"] == "manual" else "Completed manually by you after ApplyPilot handed off."
        repo.update_application(self.db, app_id, status="submitted", submitted_at=now_iso(), confirmation=confirmation, error=None)
        job = repo.get_job(self.db, app["job_id"]) or {}
        repo.update_job(self.db, app["job_id"], status="applied")
        self.db.log_event("application", f"Marked as applied: “{job.get('title', 'job')}” at {job.get('company', '')}", {"job_id": app["job_id"], "application_id": app_id})
        return self.get_application(app_id)

    def application_screenshot(self, app_id: int, which: str) -> Path:
        app = repo.get_application(self.db, app_id)
        if not app:
            raise ServiceError(404, "Application not found.")
        rel = app.get("screenshot_before") if which == "before" else app.get("screenshot_after")
        path = self._abs(rel)
        if not path or not path.exists():
            raise ServiceError(404, "Screenshot not available.")
        return path

    # ------------------------------------------------------------------ events

    def list_events(self, limit: int = 30) -> list[dict]:
        return repo.list_events(self.db, limit)

    # --------------------------------------------------------------- dashboard

    def dashboard(self) -> dict:
        runtime = self.get_runtime_settings()
        counts = repo.job_counts(self.db)
        app_counts = repo.application_counts(self.db)
        jobs, _ = repo.list_jobs(self.db, min_score=runtime["min_match_score"], limit=5, sort="score")
        accounts = repo.list_accounts(self.db)
        resumes = repo.list_resumes(self.db)
        profile = repo.get_profile(self.db)
        with self._fetch_guard:
            running = self._fetch_running
        onboarding = {
            "has_profile": bool(profile.get("full_name") and profile.get("email")),
            "has_resume": bool(resumes),
            "has_source": bool(accounts),
        }
        return {
            "stats": {
                "jobs": counts["total"],
                "matched_jobs": self.db.query_one("SELECT COUNT(*) AS n FROM jobs WHERE match_score >= ? AND status != 'ignored'", (runtime["min_match_score"],))["n"],  # type: ignore[index]
                "shortlisted": counts["shortlisted"],
                "sources": sum(1 for a in accounts if a["enabled"]),
                "sources_total": len(accounts),
                "awaiting_approval": app_counts.get("awaiting_approval", 0),
                "needs_input": sum(1 for a in repo.list_applications(self.db, status="awaiting_approval", limit=500) if plan_summary(a["fields"]).get("missing_required")),
                "submitted": app_counts.get("submitted", 0),
                "needs_human": app_counts.get("needs_human", 0),
                "failed": app_counts.get("failed", 0),
                "applications": app_counts.get("_total", 0),
                "in_progress": app_counts.get("preparing", 0) + app_counts.get("submitting", 0),
            },
            "top_jobs": jobs,
            "events": repo.list_events(self.db, 10),
            "fetch": self.fetch_status(),
            "settings": runtime,
            "profile_name": profile.get("full_name") or "",
            "primary_resume": resumes[0]["filename"] if resumes else None,
            "onboarding": onboarding,
            "next_run": self.scheduler.next_run() if self.scheduler else None,
            "ai": {"configured": self.settings.llm_configured, "model": self.settings.llm_model},
        }

    # ---------------------------------------------------------------- quickstart

    def quickstart(self) -> dict:
        """One-click sample setup: Demo Board source, sample profile/resume (only if empty), initial fetch."""
        created_platform = False
        accounts = repo.list_accounts(self.db)
        if not any(a["platform"] == "demo" for a in accounts):
            self.create_account({"platform": "demo", "label": "Demo Board", "config": {}})
            created_platform = True
        profile = repo.get_profile(self.db)
        filled_profile = False
        if not (profile.get("full_name") or profile.get("email")):
            repo.save_profile(self.db, {**SAMPLE_PROFILE})
            filled_profile = True
            self.db.log_event("profile", "Sample profile loaded (edit it with your real details)")
        added_resume = False
        if not repo.list_resumes(self.db):
            from .tailoring import sample_resume_pdf_from_text

            pdf_path = self.settings.uploads_dir / f"{uuid.uuid4().hex[:10]}_Aarav_Sharma_Resume.pdf"
            sample_profile = normalize_profile(SAMPLE_PROFILE)
            sample_resume_pdf_from_text(SAMPLE_RESUME_TEXT, sample_profile, pdf_path)
            self.upload_resume("Aarav_Sharma_Resume.pdf", pdf_path.read_bytes(), "application/pdf")
            try:
                pdf_path.unlink()
            except OSError:
                pass
            added_resume = True
        started = self.start_fetch(trigger="quickstart")
        return {"platform_added": created_platform, "profile_filled": filled_profile, "resume_added": added_resume, "fetch_started": started}
