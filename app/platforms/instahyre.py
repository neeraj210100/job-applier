"""Instahyre public job search feed (India tech jobs; apply on Instahyre)."""

from __future__ import annotations

import time

from ..textutil import strip_html, truncate
from .base import (
    AdapterError,
    FetchResult,
    JobListing,
    PlatformAdapter,
    config_field,
    looks_remote,
)

API_SEARCH = "https://www.instahyre.com/api/v1/candidate_opportunities/job_search"
API_DETAIL = "https://www.instahyre.com/api/v1/employer_public_jobs/{job_id}"
DETAIL_DELAY_SECONDS = 0.6


class InstahyreAdapter(PlatformAdapter):
    key = "instahyre"
    name = "Instahyre"
    tagline = "India tech jobs · assisted apply"
    description = (
        "Fetch open roles from Instahyre's public job search feed and score them against your resume. "
        "No login or credentials are needed. Applying happens on Instahyre after you sign in, so ApplyPilot "
        "links you straight to the posting and tracks it as a manual application."
    )
    auto_apply = False
    docs_url = "https://www.instahyre.com/"
    config_fields = [
        config_field(
            "skills",
            "Skills / keywords",
            placeholder="python, fastapi",
            help="Comma separated. Instahyre matches ALL listed skills. Leave blank to use your first two profile skills.",
        ),
        config_field(
            "limit",
            "Maximum jobs per fetch",
            type="number",
            default=15,
            help="Between 5 and 30. Each listing takes one extra polite request to load its full description.",
        ),
        config_field(
            "include_sourced",
            "Third-party sourced listings",
            type="select",
            default="false",
            options=[
                {"value": "false", "label": "Hide sourced copies (recommended)"},
                {"value": "true", "label": "Include sourced copies"},
            ],
            help="Instahyre mirrors some postings from employer career sites; hiding them avoids near-duplicates.",
        ),
    ]
    examples = ["Python, FastAPI", "Assisted apply", "No credentials needed"]

    def validate(self, config: dict | None, secrets: dict | None) -> tuple[dict, dict]:
        cfg = config or {}
        raw_skills = str(cfg.get("skills") or "").replace("\n", ",").replace(";", ",").replace("\r", ",")
        skills: list[str] = []
        for piece in raw_skills.split(","):
            token = " ".join(piece.split()).strip().lower()
            if token and token not in skills:
                skills.append(token)
            if len(skills) >= 8:
                break
        try:
            limit = int(cfg.get("limit") or 15)
        except (TypeError, ValueError):
            limit = 15
        include_sourced = str(cfg.get("include_sourced") or "false").strip().lower() == "true"
        return {
            "skills": skills,
            "limit": max(5, min(30, limit)),
            "include_sourced": "true" if include_sourced else "false",
        }, {}

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http, base_url: str) -> FetchResult:
        skills = config.get("skills") or _profile_skills(profile)
        limit = max(5, min(30, int(config.get("limit") or 15)))
        include_sourced = str(config.get("include_sourced") or "false").lower() == "true"
        params: dict[str, object] = {"offset": 0, "limit": limit}
        if skills:
            params["skills"] = ",".join(skills)
        try:
            resp = http.get(API_SEARCH, params=params, headers={"Accept": "application/json"})
        except Exception as exc:  # noqa: BLE001
            raise AdapterError(f"Could not reach Instahyre: {type(exc).__name__}") from exc
        _raise_for_blocked(resp, "Instahyre")
        if resp.status_code == 429:
            raise AdapterError("Instahyre rate limit reached. Try again later or reduce the number of jobs per fetch.")
        if resp.status_code >= 400:
            raise AdapterError(f"Instahyre returned HTTP {resp.status_code}.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise AdapterError("Instahyre returned an unreadable response.") from exc
        objects = data.get("objects") if isinstance(data, dict) else None
        if not isinstance(objects, list):
            raise AdapterError("Instahyre returned an unexpected response.")

        listings: list[JobListing] = []
        warnings: list[str] = []
        detail_blocked = False
        details_loaded = 0
        for raw in objects:
            if len(listings) >= limit:
                break
            if not isinstance(raw, dict):
                continue
            job_id = raw.get("id")
            title = " ".join(str(raw.get("title") or "").split())
            if job_id is None or not title:
                continue
            if raw.get("is_sourced") and not include_sourced:
                continue
            employer = raw.get("employer") if isinstance(raw.get("employer"), dict) else {}
            company = " ".join(str(employer.get("company_name") or "").split()) or "Unknown company"
            locations_raw = raw.get("locations")
            if isinstance(locations_raw, list):
                locations = [str(x).strip() for x in locations_raw if str(x).strip()]
            else:
                locations = [x.strip() for x in str(locations_raw or "").split(",") if x.strip()]
            location = ", ".join(locations[:4])
            keywords = [str(k).strip() for k in (raw.get("keywords") or []) if str(k).strip()]
            url = str(raw.get("public_url") or "").strip()
            if not url:
                url = f"https://www.instahyre.com/job-{job_id}/"

            description = ""
            employment_type = ""
            if not detail_blocked:
                if details_loaded and DETAIL_DELAY_SECONDS > 0:
                    time.sleep(DETAIL_DELAY_SECONDS)
                detail = _fetch_detail(http, job_id)
                details_loaded += 1
                if detail is None:
                    detail_blocked = True
                    warnings.append("Instahyre throttled or blocked extra description requests; some jobs have titles only.")
                elif detail:
                    company_detail = " ".join(str(detail.get("hiring_company_name") or "").split())
                    if company == "Unknown company" and company_detail:
                        company = company_detail
                    if detail.get("is_internship"):
                        employment_type = "Internship"
                    description = truncate(strip_html(detail.get("description") or ""), 30_000)
                    detail_keywords = [str(k).strip() for k in (detail.get("keywords") or []) if str(k).strip()]
                    for k in detail_keywords:
                        if k not in keywords:
                            keywords.append(k)
                    detail_locs = detail.get("locations")
                    if not location and isinstance(detail_locs, list):
                        location = ", ".join(str(x).strip() for x in detail_locs[:4] if str(x).strip())

            listings.append(
                JobListing(
                    platform=self.key,
                    external_id=str(job_id),
                    title=title,
                    company=company,
                    location=location,
                    remote=looks_remote(location, title),
                    employment_type=employment_type,
                    salary="",
                    url=url,
                    apply_url=url,
                    description=description,
                    tags=keywords[:12],
                    posted_at=None,
                )
            )
        return FetchResult(listings=listings, warnings=warnings)


def _profile_skills(profile: dict) -> list[str]:
    raw = profile.get("skills") if isinstance(profile.get("skills"), list) else []
    skills: list[str] = []
    for item in raw:
        token = " ".join(str(item).split()).strip().lower()
        if token and token not in skills:
            skills.append(token)
        if len(skills) >= 2:
            break
    if skills:
        return skills
    roles = profile.get("target_roles") if isinstance(profile.get("target_roles"), list) else []
    for item in roles:
        token = " ".join(str(item).split()).strip().lower()
        if token:
            return [token]
    return []


def _fetch_detail(http, job_id) -> dict | None:  # noqa: ANN001
    """Return detail dict, ``{}`` when unavailable, or ``None`` when throttled/blocked."""
    try:
        resp = http.get(API_DETAIL.format(job_id=job_id), headers={"Accept": "application/json"})
    except Exception:  # noqa: BLE001
        return {}
    if resp.status_code in (403, 429) or _looks_blocked(resp):
        return None
    if resp.status_code >= 400:
        return {}
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _looks_blocked(resp) -> bool:  # noqa: ANN001
    if resp.status_code != 403:
        return False
    text = (resp.text or "")[:2000].lower()
    return "just a moment" in text or "cf-chl" in text or "cloudflare" in text


def _raise_for_blocked(resp, source: str) -> None:  # noqa: ANN001
    if _looks_blocked(resp):
        raise AdapterError(
            f"{source} blocked automated access with a Cloudflare challenge. Try again later — "
            "ApplyPilot does not bypass challenges."
        )
