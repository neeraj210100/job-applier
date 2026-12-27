"""Lever job boards (public Postings API + hosted application forms)."""

from __future__ import annotations

from datetime import datetime, timezone

from ..textutil import strip_html, truncate
from .base import (
    AdapterError,
    FetchResult,
    JobListing,
    PlatformAdapter,
    clean_tokens,
    config_field,
    looks_remote,
)

API = "https://api.lever.co/v0/postings/{company}?mode=json"
MAX_PER_COMPANY = 150


class LeverAdapter(PlatformAdapter):
    key = "lever"
    name = "Lever"
    tagline = "Public job boards · auto-apply"
    description = (
        "Fetch open roles from any company's public Lever board and auto-fill + submit the hosted application form "
        "after you approve it. No login is required: enter company slugs from jobs.lever.co/<company>."
    )
    auto_apply = True
    docs_url = "https://github.com/lever/postings-api"
    config_fields = [
        config_field(
            "companies",
            "Company slugs",
            required=True,
            placeholder="leverdemo, netflix",
            help="Comma or newline separated. The slug is the part after jobs.lever.co/ in a job URL.",
        )
    ]
    examples = ["leverdemo", "palantir", "netflix", "spotify"]

    def validate(self, config: dict | None, secrets: dict | None) -> tuple[dict, dict]:
        companies = clean_tokens((config or {}).get("companies"))
        if not companies:
            raise AdapterError("Enter at least one Lever company slug (e.g. leverdemo).")
        return {"companies": companies}, {}

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http, base_url: str) -> FetchResult:
        companies = clean_tokens(config.get("companies"))
        listings: list[JobListing] = []
        warnings: list[str] = []
        ok = 0
        for company in companies:
            try:
                resp = http.get(API.format(company=company))
                if resp.status_code == 404:
                    warnings.append(f"Company “{company}” was not found on Lever.")
                    continue
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Company “{company}” could not be fetched: {_short_error(exc)}")
                continue
            if not isinstance(data, list):
                warnings.append(f"Company “{company}” returned an unexpected response.")
                continue
            ok += 1
            display = company.replace("-", " ").replace("_", " ").title()
            for raw in data[:MAX_PER_COMPANY]:
                if not isinstance(raw, dict):
                    continue
                job_id = raw.get("id")
                title = (raw.get("text") or "").strip()
                if not job_id or not title:
                    continue
                cats = raw.get("categories") if isinstance(raw.get("categories"), dict) else {}
                location = (cats.get("location") or "").strip()
                all_locs = cats.get("allLocations") if isinstance(cats.get("allLocations"), list) else []
                if all_locs and not location:
                    location = ", ".join(str(x) for x in all_locs[:3])
                description_parts = [raw.get("descriptionPlain") or strip_html(raw.get("description") or "")]
                for lst in raw.get("lists") or []:
                    if isinstance(lst, dict):
                        description_parts.append((lst.get("text") or "").strip())
                        description_parts.append(lst.get("content") or strip_html(lst.get("content") or ""))
                if raw.get("additionalPlain") or raw.get("additional"):
                    description_parts.append(raw.get("additionalPlain") or strip_html(raw.get("additional") or ""))
                description = strip_html("\n".join(p for p in description_parts if p))
                tags = []
                for k in ("team", "department", "commitment"):
                    v = cats.get(k)
                    if v and str(v) not in tags:
                        tags.append(str(v))
                hosted = (raw.get("hostedUrl") or "").strip()
                apply_url = (raw.get("applyUrl") or "").strip() or (f"https://jobs.lever.co/{company}/{job_id}/apply")
                remote = (raw.get("workplaceType") or "").lower() == "remote" or looks_remote(location, title)
                salary = _format_salary(raw.get("salaryRange"))
                posted = _epoch_to_iso(raw.get("createdAt"))
                listings.append(
                    JobListing(
                        platform=self.key,
                        external_id=f"{company}:{job_id}",
                        title=title,
                        company=display,
                        location=location,
                        remote=remote,
                        employment_type=str(cats.get("commitment") or ""),
                        salary=salary,
                        url=hosted or apply_url,
                        apply_url=apply_url,
                        description=truncate(description, 40_000),
                        tags=tags[:10],
                        posted_at=posted,
                    )
                )
        if ok == 0:
            raise AdapterError("; ".join(warnings) if warnings else "No Lever boards could be read.")
        return FetchResult(listings=listings, warnings=warnings)


def _format_salary(sr) -> str:  # noqa: ANN001
    if not isinstance(sr, dict):
        return ""
    lo, hi, cur, interval = sr.get("min"), sr.get("max"), sr.get("currency") or "", sr.get("interval") or ""
    if lo is None and hi is None:
        return ""
    def fmt(n):  # noqa: ANN001
        try:
            n = float(n)
        except (TypeError, ValueError):
            return str(n)
        if n >= 1000:
            return f"{n/1000:.0f}k"
        return f"{n:.0f}"
    span = f"{fmt(lo)}–{fmt(hi)}" if lo is not None and hi is not None else fmt(lo if lo is not None else hi)
    return " ".join(x for x in (cur, span, (f"/ {interval}" if interval else "")) if x)


def _epoch_to_iso(value) -> str | None:  # noqa: ANN001
    try:
        ms = float(value)
        if ms > 10_000_000_000:
            ms /= 1000.0
        return datetime.fromtimestamp(ms, tz=timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return None


def _short_error(exc: Exception) -> str:
    if hasattr(exc, "response") and getattr(exc, "response", None) is not None:
        return f"HTTP {exc.response.status_code}"  # type: ignore[union-attr]
    return str(exc)[:160] or type(exc).__name__
