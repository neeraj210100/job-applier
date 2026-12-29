from __future__ import annotations

import json

import httpx
import pytest

from app.platforms import AdzunaAdapter, GreenhouseAdapter, InstahyreAdapter, LeverAdapter, RemoteOkAdapter
from app.platforms import instahyre as instahyre_module
from app.platforms.base import AdapterError, clean_tokens
from app.profile_defaults import SAMPLE_PROFILE, normalize_profile

PROFILE = normalize_profile(SAMPLE_PROFILE)


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_clean_tokens_accepts_urls_and_junk():
    raw = "gitlab, https://boards.greenhouse.io/figma\nhttps://job-boards.greenhouse.io/stripe?foo=1; gitlab, BA!D TOKEN!, jobs.lever.co/netflix/"
    assert clean_tokens(raw) == ["gitlab", "figma", "stripe", "netflix"]


def test_greenhouse_validate_and_fetch_parsing():
    a = GreenhouseAdapter()
    with pytest.raises(AdapterError):
        a.validate({"boards": ""}, {})
    cfg, sec = a.validate({"boards": "gitlab, figma"}, {})
    assert cfg == {"boards": ["gitlab", "figma"]} and sec == {}

    def handler(request: httpx.Request) -> httpx.Response:
        if "gitlab" in str(request.url):
            return httpx.Response(200, json={"jobs": [{
                "id": 123, "title": "Backend Engineer", "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/123",
                "location": {"name": "Remote, India"}, "company_name": "GitLab",
                "content": "<p>We use <b>Python</b> and FastAPI.</p><ul><li>AWS</li></ul>",
                "departments": [{"name": "Engineering"}], "offices": [{"name": "Remote"}],
                "first_published": "2026-12-01T10:00:00-05:00",
            }]})
        return httpx.Response(404, json={"error": "not found"})

    with mock_client(handler) as http:
        res = a.fetch(config=cfg, secrets=sec, profile=PROFILE, http=http, base_url="")
    assert len(res.listings) == 1
    j = res.listings[0]
    assert j.platform == "greenhouse" and j.external_id == "gitlab:123"
    assert j.title == "Backend Engineer" and j.company == "GitLab" and j.remote is True
    assert j.apply_url == "https://job-boards.greenhouse.io/gitlab/jobs/123"
    assert "Python" in j.description and "<" not in j.description
    assert "Engineering" in j.tags and "Remote" in j.tags
    assert len(res.warnings) == 1 and "figma" in res.warnings[0]


def test_greenhouse_all_boards_failing_raises():
    a = GreenhouseAdapter()
    cfg, sec = a.validate({"boards": "nope1, nope2"}, {})
    with mock_client(lambda req: httpx.Response(404, json={})) as http:
        with pytest.raises(AdapterError) as ei:
            a.fetch(config=cfg, secrets=sec, profile=PROFILE, http=http, base_url="")
    assert "nope1" in str(ei.value)


def test_lever_validate_and_fetch_parsing():
    a = LeverAdapter()
    with pytest.raises(AdapterError):
        a.validate({"companies": "  "}, {})
    cfg, sec = a.validate({"companies": "leverdemo"}, {})

    payload = [{
        "id": "abc-123", "text": "Senior Python Engineer", "hostedUrl": "https://jobs.lever.co/leverdemo/abc-123",
        "applyUrl": "https://jobs.lever.co/leverdemo/abc-123/apply", "descriptionPlain": "Build Python services on AWS.",
        "lists": [{"text": "Requirements", "content": "<ul><li>FastAPI</li><li>PostgreSQL</li></ul>"}],
        "additionalPlain": "Remote friendly.",
        "categories": {"location": "Bengaluru", "team": "Platform", "commitment": "Full-time", "allLocations": ["Bengaluru"]},
        "workplaceType": "hybrid", "createdAt": 1735689600000,
        "salaryRange": {"min": 2500000, "max": 3500000, "currency": "INR", "interval": "per-year-salary"},
    }]
    with mock_client(lambda req: httpx.Response(200, json=payload)) as http:
        res = a.fetch(config=cfg, secrets=sec, profile=PROFILE, http=http, base_url="")
    assert len(res.listings) == 1
    j = res.listings[0]
    assert j.external_id == "leverdemo:abc-123" and j.company == "Leverdemo"
    assert j.apply_url.endswith("/apply") and j.employment_type == "Full-time"
    assert "FastAPI" in j.description and "PostgreSQL" in j.description and "Requirements" in j.description
    assert j.remote is False and "INR" in j.salary and "2500k" in j.salary
    assert j.posted_at and j.posted_at.startswith("2025-01-01")
    assert "Platform" in j.tags


def test_adzuna_validate_and_fetch_and_auth_error():
    a = AdzunaAdapter()
    with pytest.raises(AdapterError):
        a.validate({"country": "in"}, {"app_id": "x"})
    with pytest.raises(AdapterError):
        a.validate({"country": "zz"}, {"app_id": "x", "app_key": "y"})
    cfg, sec = a.validate({"country": "in", "what": "backend", "where": "", "results": 999, "max_days_old": 500}, {"app_id": " id ", "app_key": " key "})
    assert cfg["results"] == 50 and cfg["max_days_old"] == 90 and sec == {"app_id": "id", "app_key": "key"}

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["params"] = dict(request.url.params)
        if "bad" in str(request.url):
            return httpx.Response(401, json={"error": "unauthorized"})
        return httpx.Response(200, json={"results": [{
            "id": 98765, "title": "Backend Engineer", "company": {"display_name": "Acme Cloud"},
            "location": {"display_name": "Bengaluru, Karnataka"}, "description": "Python and PostgreSQL. Remote friendly.",
            "redirect_url": "https://www.adzuna.in/details/98765", "created": "2026-12-20T08:00:00Z",
            "salary_min": 1800000, "salary_max": 2800000, "contract_type": "permanent", "contract_time": "full_time",
            "category": {"tag": "IT Jobs"},
        }]})

    with mock_client(handler) as http:
        res = a.fetch(config=cfg, secrets=sec, profile=PROFILE, http=http, base_url="")
    assert len(res.listings) == 1
    j = res.listings[0]
    assert j.external_id == "98765" and j.company == "Acme Cloud" and j.remote is True
    assert j.apply_url == "https://www.adzuna.in/details/98765" and "IT Jobs" in j.tags
    assert seen["params"]["app_id"] == "id" and seen["params"]["what"] == "backend"
    assert seen["params"]["where"] == "Bengaluru"  # falls back to profile city

    def bad_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={})

    with mock_client(bad_handler) as http:
        with pytest.raises(AdapterError) as ei:
            a.fetch(config=cfg, secrets={"app_id": "bad", "app_key": "bad"}, profile=PROFILE, http=http, base_url="")
    assert "rejected the credentials" in str(ei.value)


def test_remoteok_validate_and_filtering():
    a = RemoteOkAdapter()
    cfg, _ = a.validate({"tags": "python backend", "limit": 3}, {})
    assert cfg == {"tags": ["python", "backend"], "limit": 5}  # min clamp to 5

    data = [
        {"legal": "API terms", "last_updated": 1},
        {"id": "1", "position": "Account Executive", "company": "SalesCo", "description": "<p>Sell things</p>", "tags": ["sales"], "url": "https://remoteok.com/1", "apply_url": "https://remoteok.com/1", "location": "Worldwide", "date": "2026-12-20T00:00:00Z"},
        {"id": "2", "position": "Python Backend Engineer", "company": "DevCo", "description": "<p>FastAPI and PostgreSQL</p>", "tags": ["python"], "url": "https://remoteok.com/2", "apply_url": "https://apply.devco.example/jobs/2", "location": "Remote", "date": "2026-12-21T00:00:00Z", "salary_min": 100000, "salary_max": 150000},
    ]
    with mock_client(lambda req: httpx.Response(200, json=data)) as http:
        res = a.fetch(config=cfg, secrets={}, profile=PROFILE, http=http, base_url="")
    assert len(res.listings) == 1
    j = res.listings[0]
    assert j.title == "Python Backend Engineer" and j.company == "DevCo" and j.remote is True
    assert j.apply_url == "https://apply.devco.example/jobs/2" and "$100,000" in j.salary
    assert "FastAPI" in j.description and "<p>" not in j.description


def test_instahyre_validate_defaults_and_clamps():
    a = InstahyreAdapter()
    cfg, sec = a.validate({"skills": "Python, FastAPI; python\nDjango", "limit": 999}, {})
    assert cfg == {"skills": ["python", "fastapi", "django"], "limit": 30, "include_sourced": "false"} and sec == {}
    cfg, _ = a.validate({"limit": "x", "include_sourced": "true"}, {})
    assert cfg == {"skills": [], "limit": 15, "include_sourced": "true"}


def test_instahyre_fetch_parsing_filters_sourced_and_loads_details(monkeypatch):
    monkeypatch.setattr(instahyre_module, "DETAIL_DELAY_SECONDS", 0)
    a = InstahyreAdapter()
    cfg, sec = a.validate({"limit": 10, "include_sourced": "false"}, {})
    seen_search = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/employer_public_jobs/" in url:
            job_id = url.rsplit("/", 1)[-1]
            if job_id == "222":
                return httpx.Response(429, json={"error": "throttled"})
            return httpx.Response(200, json={
                "id": 111, "hiring_company_name": "Acme Tech", "title": "Backend Engineer",
                "locations": ["Bangalore", "Work From Home"], "keywords": ["Python", "FastAPI"],
                "description": "<p>Build <b>Python</b> APIs with FastAPI.</p>", "workex_min": 2, "workex_max": 5,
                "is_internship": False,
            })
        seen_search.update(dict(request.url.params))
        return httpx.Response(200, json={"meta": {"total_count": 3}, "objects": [
            {"id": 111, "title": "Backend Engineer", "locations": "Bangalore, Work From Home",
             "keywords": ["Python"], "is_sourced": False,
             "public_url": "https://www.instahyre.com/job-111-backend-engineer/",
             "employer": {"company_name": "Acme"}},
            {"id": 999, "title": "Sourced Copy", "locations": "Pune", "keywords": [], "is_sourced": True,
             "public_url": "https://www.instahyre.com/job-999/", "employer": {"company_name": "CopyCo"}},
            {"id": 222, "title": "Data Engineer", "locations": "Hyderabad", "keywords": ["Spark"],
             "is_sourced": False, "public_url": "https://www.instahyre.com/job-222-data-engineer/",
             "employer": {"company_name": "DataCo"}},
        ]})

    with mock_client(handler) as http:
        res = a.fetch(config=cfg, secrets=sec, profile=PROFILE, http=http, base_url="")
    assert seen_search["skills"] == "python,fastapi"  # profile skills fallback
    assert seen_search["limit"] == "10"
    assert len(res.listings) == 2
    first, second = res.listings
    assert first.platform == "instahyre" and first.external_id == "111"
    assert first.title == "Backend Engineer" and first.company == "Acme" and first.remote is True
    assert first.apply_url == "https://www.instahyre.com/job-111-backend-engineer/"
    assert "FastAPI" in first.description and "<p>" not in first.description
    assert "Python" in first.tags and "FastAPI" in first.tags and "Bangalore" in first.location
    assert second.external_id == "222" and second.description == ""
    assert len(res.warnings) == 1 and "description" in res.warnings[0]


def test_instahyre_cloudflare_block_raises_clear_error(monkeypatch):
    monkeypatch.setattr(instahyre_module, "DETAIL_DELAY_SECONDS", 0)
    a = InstahyreAdapter()
    cfg, sec = a.validate({}, {})
    resp = httpx.Response(403, text="<html><title>Just a moment...</title>cf-chl</html>")
    with mock_client(lambda req: resp) as http:
        with pytest.raises(AdapterError) as ei:
            a.fetch(config=cfg, secrets=sec, profile=PROFILE, http=http, base_url="")
    assert "Cloudflare" in str(ei.value) and "does not bypass" in str(ei.value)
