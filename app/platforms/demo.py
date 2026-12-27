"""Built-in demo job board: a safe sandbox for trying fetch → prepare → approve → submit."""

from __future__ import annotations

from ..sample_data import DEMO_JOBS
from .base import FetchResult, JobListing, PlatformAdapter


class DemoAdapter(PlatformAdapter):
    key = "demo"
    name = "Demo Board"
    tagline = "Built-in sandbox job board"
    description = (
        "Ten sample jobs and a working application form served by ApplyPilot itself. "
        "Use it to try the full pipeline — periodic fetch, resume matching, form prefill, approval and submission — "
        "without touching any real employer."
    )
    auto_apply = True
    examples = ["No setup required", "Full auto-apply supported"]

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http, base_url: str) -> FetchResult:
        listings = [
            JobListing(
                platform=self.key,
                external_id=j["slug"],
                title=j["title"],
                company=j["company"],
                location=j.get("location", ""),
                remote=bool(j.get("remote")),
                employment_type=j.get("employment_type", ""),
                salary=j.get("salary", ""),
                url=f"/demo-board/jobs/{j['slug']}",
                apply_url=f"/demo-board/jobs/{j['slug']}/apply",
                description=j.get("description", ""),
                tags=list(j.get("tags", [])),
                posted_at=j.get("posted_at"),
            )
            for j in DEMO_JOBS
        ]
        return FetchResult(listings=listings)
