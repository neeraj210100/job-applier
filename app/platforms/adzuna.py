"""Adzuna Jobs API (official search API; requires app_id + app_key credentials)."""

from __future__ import annotations

from ..textutil import strip_html, truncate
from .base import (
    AdapterError,
    FetchResult,
    JobListing,
    PlatformAdapter,
    config_field,
    credential_field,
    looks_remote,
)

API = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"

COUNTRIES = [
    {"value": "in", "label": "India"},
    {"value": "gb", "label": "United Kingdom"},
    {"value": "us", "label": "United States"},
    {"value": "au", "label": "Australia"},
    {"value": "ca", "label": "Canada"},
    {"value": "sg", "label": "Singapore"},
    {"value": "de", "label": "Germany"},
    {"value": "fr", "label": "France"},
    {"value": "nl", "label": "Netherlands"},
    {"value": "nz", "label": "New Zealand"},
    {"value": "za", "label": "South Africa"},
    {"value": "br", "label": "Brazil"},
    {"value": "mx", "label": "Mexico"},
    {"value": "pl", "label": "Poland"},
    {"value": "at", "label": "Austria"},
    {"value": "be", "label": "Belgium"},
    {"value": "ch", "label": "Switzerland"},
    {"value": "es", "label": "Spain"},
    {"value": "it", "label": "Italy"},
]
COUNTRY_CODES = {c["value"] for c in COUNTRIES}


class AdzunaAdapter(PlatformAdapter):
    key = "adzuna"
    name = "Adzuna"
    tagline = "Official jobs API · encrypted credentials"
    description = (
        "Search millions of listings through Adzuna's official Jobs API using your app_id and app_key. "
        "Credentials are encrypted at rest and never returned to the browser. Adzuna sends applicants to the "
        "employer's site, so these jobs are tracked as assisted/manual applications."
    )
    auto_apply = False
    docs_url = "https://developer.adzuna.com/"
    config_fields = [
        config_field("country", "Country", type="select", required=True, options=COUNTRIES, default="in"),
        config_field("what", "Job keywords", placeholder="backend engineer", help="Leave blank to use your first target role or headline."),
        config_field("where", "Location", placeholder="Bengaluru", help="Leave blank to use your city."),
        config_field("results", "Results per fetch", type="number", default=25, help="Between 5 and 50."),
        config_field("max_days_old", "Posted within (days)", type="number", default=21, help="Between 1 and 90."),
    ]
    credential_fields = [
        credential_field("app_id", "Adzuna App ID", help="From developer.adzuna.com → your account → API access details."),
        credential_field("app_key", "Adzuna App Key", help="Stored encrypted with the local vault key."),
    ]
    examples = ["Official API", "Credentials encrypted", "Assisted apply"]

    def validate(self, config: dict | None, secrets: dict | None) -> tuple[dict, dict]:
        cfg = config or {}
        sec = secrets or {}
        country = str(cfg.get("country") or "in").lower()
        if country not in COUNTRY_CODES:
            raise AdapterError("Choose a supported Adzuna country.")
        try:
            results = int(cfg.get("results") or 25)
        except (TypeError, ValueError):
            results = 25
        try:
            max_days = int(cfg.get("max_days_old") or 21)
        except (TypeError, ValueError):
            max_days = 21
        app_id = str(sec.get("app_id") or "").strip()
        app_key = str(sec.get("app_key") or "").strip()
        if not app_id or not app_key:
            raise AdapterError("Adzuna requires both an App ID and an App Key.")
        clean_cfg = {
            "country": country,
            "what": str(cfg.get("what") or "").strip()[:120],
            "where": str(cfg.get("where") or "").strip()[:120],
            "results": max(5, min(50, results)),
            "max_days_old": max(1, min(90, max_days)),
        }
        return clean_cfg, {"app_id": app_id, "app_key": app_key}

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http, base_url: str) -> FetchResult:
        country = config.get("country") or "in"
        targets = profile.get("target_roles") if isinstance(profile.get("target_roles"), list) else []
        what = (config.get("what") or (targets[0] if targets else "") or profile.get("headline") or "software engineer").strip()
        where = (config.get("where") or profile.get("city") or "").strip()
        params = {
            "app_id": secrets.get("app_id", ""),
            "app_key": secrets.get("app_key", ""),
            "results_per_page": int(config.get("results") or 25),
            "what": what,
            "max_days_old": int(config.get("max_days_old") or 21),
            "content-type": "application/json",
            "sort_by": "date",
        }
        if where:
            params["where"] = where
        try:
            resp = http.get(API.format(country=country), params=params)
        except Exception as exc:  # noqa: BLE001
            raise AdapterError(f"Could not reach Adzuna: {type(exc).__name__}") from exc
        if resp.status_code in (401, 403):
            raise AdapterError("Adzuna rejected the credentials. Check your App ID and App Key.")
        if resp.status_code == 429:
            raise AdapterError("Adzuna rate limit reached. Try again later or reduce results per fetch.")
        if resp.status_code >= 400:
            raise AdapterError(f"Adzuna returned HTTP {resp.status_code}.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise AdapterError("Adzuna returned an unreadable response.") from exc
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            raise AdapterError("Adzuna returned an unexpected response.")
        listings: list[JobListing] = []
        for raw in results:
            if not isinstance(raw, dict) or not raw.get("title") or raw.get("id") is None:
                continue
            company = ((raw.get("company") or {}).get("display_name") if isinstance(raw.get("company"), dict) else "") or "Unknown company"
            loc = ((raw.get("location") or {}).get("display_name") if isinstance(raw.get("location"), dict) else "") or ""
            desc = strip_html(raw.get("description") or "")
            salary = _salary(raw.get("salary_min"), raw.get("salary_max"))
            url = str(raw.get("redirect_url") or "").strip()
            if not url:
                continue
            cats = [c.get("tag", "") for c in (raw.get("category") or []) if isinstance(c, dict)] if isinstance(raw.get("category"), list) else []
            if isinstance(raw.get("category"), dict) and raw["category"].get("tag"):
                cats = [raw["category"]["tag"]]
            tags = [str(c) for c in cats if c]
            if raw.get("contract_type"):
                tags.append(str(raw["contract_type"]))
            listings.append(
                JobListing(
                    platform=self.key,
                    external_id=str(raw["id"]),
                    title=str(raw["title"]).strip(),
                    company=str(company).strip(),
                    location=str(loc).strip(),
                    remote=looks_remote(loc, str(raw["title"]), desc[:600]),
                    employment_type=str(raw.get("contract_time") or raw.get("contract_type") or ""),
                    salary=salary,
                    url=url,
                    apply_url=url,
                    description=truncate(desc, 20_000),
                    tags=tags[:8],
                    posted_at=str(raw.get("created") or "")[:10] or None,
                )
            )
        return FetchResult(listings=listings)


def _salary(lo, hi) -> str:  # noqa: ANN001
    def fmt(n):  # noqa: ANN001
        try:
            n = float(n)
        except (TypeError, ValueError):
            return ""
        return f"{n/100000:.1f}L" if n >= 100000 else f"{n:,.0f}"
    a, b = fmt(lo), fmt(hi)
    if a and b:
        return f"{a}–{b}"
    if a:
        return f"{a}+"
    if b:
        return f"up to {b}"
    return ""
