"""Remote OK public API (remote jobs, apply on the company's site)."""

from __future__ import annotations

from datetime import datetime, timezone

from ..textutil import strip_html, truncate
from .base import (
    AdapterError,
    FetchResult,
    JobListing,
    PlatformAdapter,
    config_field,
    looks_remote,
)

API = "https://remoteok.com/api"


class RemoteOkAdapter(PlatformAdapter):
    key = "remoteok"
    name = "Remote OK"
    tagline = "Remote jobs feed · assisted apply"
    description = (
        "Fetch remote roles from Remote OK's public JSON feed, ranked against your resume. Applications open on "
        "the company's own site: ApplyPilot links you straight to the posting and tracks it as a manual application "
        "because most employers there do not use a standard auto-fillable form."
    )
    auto_apply = False
    docs_url = "https://remoteok.com/api"
    config_fields = [
        config_field("tags", "Optional role keywords", placeholder="python, backend, data", help="Leave blank to fetch the latest jobs across all categories, or enter comma-separated keywords to filter titles, tags and descriptions."),
        config_field("limit", "Maximum jobs per fetch", type="number", default=40, help="Between 5 and 100."),
    ]
    examples = ["Remote-first roles", "Public JSON feed", "Manual apply"]

    def validate(self, config: dict | None, secrets: dict | None) -> tuple[dict, dict]:
        cfg = config or {}
        raw = str(cfg.get("tags") or "").replace("\n", ",").replace(";", ",").replace("\r", ",")
        tags: list[str] = []
        for chunk in raw.split(","):
            for token in chunk.split():
                token = token.strip().lower()
                if token and token not in tags:
                    tags.append(token)
        try:
            limit = int(cfg.get("limit") or 40)
        except (TypeError, ValueError):
            limit = 40
        return {"tags": tags[:10], "limit": max(5, min(100, limit))}, {}

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http, base_url: str) -> FetchResult:
        try:
            resp = http.get(API, headers={"Accept": "application/json"})
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise AdapterError(f"Remote OK could not be fetched: {getattr(getattr(exc, 'response', None), 'status_code', '') or type(exc).__name__}") from exc
        if not isinstance(data, list):
            raise AdapterError("Remote OK returned an unexpected response.")
        tags = config.get("tags") or []
        limit = int(config.get("limit") or 40)
        listings: list[JobListing] = []
        for raw in data:
            if not isinstance(raw, dict) or not raw.get("position") or raw.get("id") is None:
                continue  # first element is the API's legal notice
            if raw.get("legal") and not raw.get("company"):
                continue
            title = str(raw.get("position") or "").strip()
            company = str(raw.get("company") or "").strip() or "Unknown company"
            desc = strip_html(raw.get("description") or "")
            tag_list = [str(t) for t in (raw.get("tags") or []) if str(t).strip()]
            if tags:
                hay = " ".join([title, company, " ".join(tag_list), desc[:1500]]).lower()
                if not any(t in hay for t in tags):
                    continue
            salary = ""
            if raw.get("salary_min") or raw.get("salary_max"):
                try:
                    lo, hi = int(raw.get("salary_min") or 0), int(raw.get("salary_max") or 0)
                    salary = f"${lo:,}–${hi:,}" if lo and hi else (f"${lo:,}+" if lo else f"up to ${hi:,}")
                except (TypeError, ValueError):
                    salary = ""
            location = str(raw.get("location") or "Remote").strip() or "Remote"
            url = str(raw.get("url") or raw.get("apply_url") or "").strip()
            apply_url = str(raw.get("apply_url") or url).strip()
            if not url:
                continue
            posted = None
            try:
                epoch = raw.get("epoch") or raw.get("date")
                if epoch is not None:
                    ts = float(epoch)
                    if ts > 10_000_000_000:
                        ts /= 1000.0
                    posted = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
            except (TypeError, ValueError, OSError):
                posted = None
            listings.append(
                JobListing(
                    platform=self.key,
                    external_id=str(raw.get("id") or raw.get("slug") or url),
                    title=title,
                    company=company,
                    location=location,
                    remote=True,  # Remote OK lists remote roles exclusively
                    employment_type="",
                    salary=salary,
                    url=url,
                    apply_url=apply_url,
                    description=truncate(desc, 30_000),
                    tags=tag_list[:12],
                    posted_at=posted,
                )
            )
            if len(listings) >= limit:
                break
        return FetchResult(listings=listings)
