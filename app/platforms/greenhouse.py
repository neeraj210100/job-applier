"""Greenhouse job boards (public Board API + hosted application forms)."""

from __future__ import annotations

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

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
MAX_PER_BOARD = 120


class GreenhouseAdapter(PlatformAdapter):
    key = "greenhouse"
    name = "Greenhouse"
    tagline = "Public job boards · auto-apply"
    description = (
        "Fetch open roles from any company's public Greenhouse board and auto-fill + submit the hosted application "
        "form after you approve it. No login or API key is required: enter one or more board tokens "
        "(the company slug in boards.greenhouse.io/<token>)."
    )
    auto_apply = True
    docs_url = "https://developers.greenhouse.io/job-board.html"
    config_fields = [
        config_field(
            "boards",
            "Company board tokens",
            required=True,
            placeholder="gitlab, figma, stripe",
            help="Comma or newline separated. Find a token from the company's careers URL, e.g. boards.greenhouse.io/<b>figma</b> or job-boards.greenhouse.io/<b>gitlab</b>.",
        )
    ]
    examples = ["gitlab", "figma", "stripe", "datadog", "airbnb"]

    def validate(self, config: dict | None, secrets: dict | None) -> tuple[dict, dict]:
        tokens = clean_tokens((config or {}).get("boards"))
        if not tokens:
            raise AdapterError("Enter at least one Greenhouse board token (e.g. gitlab, figma).")
        return {"boards": tokens}, {}

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http, base_url: str) -> FetchResult:
        tokens = clean_tokens(config.get("boards"))
        listings: list[JobListing] = []
        warnings: list[str] = []
        ok_boards = 0
        for token in tokens:
            try:
                resp = http.get(API.format(token=token))
                if resp.status_code == 404:
                    warnings.append(f"Board “{token}” was not found on Greenhouse.")
                    continue
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Board “{token}” could not be fetched: {_short_error(exc)}")
                continue
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                warnings.append(f"Board “{token}” returned an unexpected response.")
                continue
            ok_boards += 1
            for raw in jobs[:MAX_PER_BOARD]:
                title = (raw.get("title") or "").strip()
                job_id = raw.get("id")
                if not title or job_id is None:
                    continue
                location = ((raw.get("location") or {}).get("name") or "").strip() if isinstance(raw.get("location"), dict) else str(raw.get("location") or "")
                content = strip_html(raw.get("content") or "")
                departments = [d.get("name", "").strip() for d in (raw.get("departments") or []) if isinstance(d, dict) and d.get("name")]
                offices = [o.get("name", "").strip() for o in (raw.get("offices") or []) if isinstance(o, dict) and o.get("name")]
                tags = []
                for t in departments + offices:
                    if t and t not in tags:
                        tags.append(t)
                company = (raw.get("company_name") or "").strip() or token.replace("-", " ").replace("_", " ").title()
                apply_url = f"https://job-boards.greenhouse.io/{token}/jobs/{job_id}"
                url = (raw.get("absolute_url") or "").strip() or apply_url
                listings.append(
                    JobListing(
                        platform=self.key,
                        external_id=f"{token}:{job_id}",
                        title=title,
                        company=company,
                        location=location,
                        remote=looks_remote(location, title),
                        employment_type=(raw.get("metadata") or [{}])[0].get("value", "") if isinstance(raw.get("metadata"), list) and raw.get("metadata") else "",
                        salary="",
                        url=url,
                        apply_url=apply_url,
                        description=truncate(content, 40_000),
                        tags=tags[:12],
                        posted_at=(raw.get("first_published") or raw.get("updated_at") or None),
                    )
                )
        if ok_boards == 0:
            detail = "; ".join(warnings) if warnings else "No Greenhouse boards could be read."
            raise AdapterError(detail)
        return FetchResult(listings=listings, warnings=warnings)


def _short_error(exc: Exception) -> str:
    if hasattr(exc, "response") and getattr(exc, "response", None) is not None:
        return f"HTTP {exc.response.status_code}"  # type: ignore[union-attr]
    return str(exc)[:160] or type(exc).__name__
