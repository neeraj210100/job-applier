from __future__ import annotations

import io
import time

from app import repository as repo
from app.sample_data import DEMO_JOBS, SAMPLE_RESUME_TEXT


def wait_for_fetch(client, timeout=15.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        st = client.get("/api/fetch/status").json()
        last = st
        run = st.get("latest_run")
        if not st.get("running") and run and run.get("status") != "running":
            return st
        time.sleep(0.1)
    raise AssertionError(f"fetch did not finish: {last}")


def seed_demo(client):
    r = client.post("/api/quickstart")
    assert r.status_code == 200, r.text
    return wait_for_fetch(client)


def test_health_meta_dashboard_and_shell(client):
    assert client.get("/healthz").json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert meta["name"] == "ApplyPilot" and "ai" in meta and meta["limits"]["max_upload_mb"] == 10
    d = client.get("/api/dashboard").json()
    assert d["stats"]["jobs"] == 0 and d["stats"]["submitted"] == 0
    assert d["onboarding"] == {"has_profile": False, "has_resume": False, "has_source": False}
    assert d["ai"]["configured"] in (True, False)
    html = client.get("/")
    assert html.status_code == 200 and "ApplyPilot" in html.text and "/static/js/core.js" in html.text
    assert client.get("/static/js/core.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200
    catalog = client.get("/api/platforms").json()["catalog"]
    by_key = {c["key"]: c for c in catalog}
    assert set(by_key) == {"demo", "greenhouse", "lever", "remoteok", "adzuna", "instahyre"}
    assert by_key["greenhouse"]["auto_apply"] is True and by_key["lever"]["auto_apply"] is True
    assert by_key["adzuna"]["auto_apply"] is False and len(by_key["adzuna"]["credential_fields"]) == 2
    assert by_key["instahyre"]["auto_apply"] is False and by_key["instahyre"]["credential_fields"] == []


def test_profile_save_normalizes_fields(client):
    r = client.put("/api/profile", json={
        "full_name": "Meera Iyer", "email": " meera@example.com ", "city": "Pune", "country": "India",
        "skills": "Python, SQL,  Python ,Docker", "target_roles": ["Data Analyst", "Business Analyst"],
        "years_experience": "3.5", "remote_preference": "weird", "requires_sponsorship": "no",
        "custom_answers": [{"question": " Why us? ", "answer": " Because. "}, {"question": "", "answer": "x"}],
    })
    assert r.status_code == 200
    p = r.json()["profile"]
    assert p["first_name"] == "Meera" and p["last_name"] == "Iyer"
    assert p["email"] == "meera@example.com"
    assert p["location"] == "Pune, India"
    assert p["skills"] == ["Python", "SQL", "Docker"]
    assert p["years_experience"] == 3.5 and p["remote_preference"] == "any"
    assert p["custom_answers"] == [{"question": "Why us?", "answer": "Because."}]
    assert client.get("/api/profile").json()["profile"]["full_name"] == "Meera Iyer"


def test_resume_upload_lifecycle_and_validation(client):
    content = b"Jane Doe\njane@example.com | +1 415 555 0134\n\nSUMMARY\nData analyst with 4 years of experience in SQL, Python and Tableau.\n\nSKILLS\nSQL, Python, Tableau, Excel\n"
    r = client.post("/api/resumes", files={"file": ("jane_resume.txt", content, "text/plain")})
    assert r.status_code == 200, r.text
    data = r.json()
    first = data["resume"]
    assert first["is_primary"] is True and first["filename"] == "jane_resume.txt"
    assert "sql" in first["parsed"]["skills"]
    assert first["parsed"]["skill_labels"]
    assert data["resumes"][0]["id"] == first["id"]

    second = client.post("/api/resumes", files={"file": ("second.txt", content + b"\nMore text to satisfy minimum length for extraction.", "text/plain")}).json()["resume"]
    assert second["is_primary"] is False
    assert client.post(f"/api/resumes/{second['id']}/primary").json()["resume"]["is_primary"] is True
    assert client.get(f"/api/resumes/{first['id']}").json()["resume"]["text"].startswith("Jane Doe")
    assert client.get(f"/api/resumes/{first['id']}/file").status_code == 200

    # Unsupported / broken uploads
    assert client.post("/api/resumes", files={"file": ("virus.exe", content, "application/octet-stream")}).status_code == 400
    assert client.post("/api/resumes", files={"file": ("broken.pdf", b"not really a pdf", "application/pdf")}).status_code == 400
    assert client.post("/api/resumes", files={"file": ("tiny.txt", b"hi", "text/plain")}).status_code == 400

    assert client.delete(f"/api/resumes/{second['id']}").status_code == 200
    remaining = client.get("/api/resumes").json()["resumes"]
    assert len(remaining) == 1 and remaining[0]["is_primary"] is True
    assert client.delete("/api/resumes/9999").status_code == 404


def test_platform_credentials_are_encrypted_and_never_returned(client, settings):
    # Validation failure
    r = client.post("/api/platforms", json={"platform": "adzuna", "config": {"country": "in"}, "credentials": {}})
    assert r.status_code == 400 and "App ID" in r.json()["detail"]
    assert client.post("/api/platforms", json={"platform": "nope"}).status_code == 400

    secret_id, secret_key = "my-app-id-12345", "super-secret-key-98765"
    r = client.post("/api/platforms", json={
        "platform": "adzuna", "config": {"country": "in", "what": "backend engineer", "results": 999},
        "credentials": {"app_id": secret_id, "app_key": secret_key},
    })
    assert r.status_code == 200, r.text
    acc = r.json()["account"]
    assert acc["has_credentials"] is True
    assert set(acc["credentials_set"]) == {"app_id", "app_key"}
    assert acc["config"]["results"] == 50  # clamped
    body = client.get("/api/platforms").text
    assert secret_id not in body and secret_key not in body
    assert client.get("/api/platforms").json()["accounts"][0]["credentials_set"] == ["app_id", "app_key"]
    # On disk, the secret is encrypted (not plaintext)
    raw_db = settings.db_path.read_bytes()
    assert secret_key.encode() not in raw_db

    # Updating without credentials keeps them; toggling enabled works
    r = client.put(f"/api/platforms/{acc['id']}", json={"label": "Adzuna India", "enabled": False, "config": {"country": "in", "what": "python"}})
    assert r.status_code == 200
    upd = r.json()["account"]
    assert upd["label"] == "Adzuna India" and upd["enabled"] is False and upd["has_credentials"] is True
    assert secret_key not in r.text

    # Replacing credentials validates them and never echoes values
    r = client.put(f"/api/platforms/{acc['id']}", json={"credentials": {"app_key": "new-secret-555"}})
    assert r.status_code == 200 and r.json()["account"]["has_credentials"] is True
    assert "new-secret-555" not in r.text and secret_id not in r.text

    assert client.delete(f"/api/platforms/{acc['id']}").status_code == 200
    assert client.get("/api/platforms").json()["accounts"] == []


def test_quickstart_fetch_jobs_filters_and_tailoring(client):
    seed_demo(client)
    d = client.get("/api/dashboard").json()
    assert d["onboarding"] == {"has_profile": True, "has_resume": True, "has_source": True}
    assert d["stats"]["sources"] == 1
    assert d["stats"]["jobs"] == 10
    assert d["stats"]["matched_jobs"] == 6
    assert d["primary_resume"].endswith(".pdf")

    jobs = client.get("/api/jobs", params={"min_score": 55}).json()
    assert jobs["total"] == 6 and len(jobs["jobs"]) == 6
    scores = [j["match_score"] for j in jobs["jobs"]]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] > 90
    assert all(j["platform"] == "demo" and j["application"] is None for j in jobs["jobs"])
    assert all(j["match_score"] >= 55 for j in jobs["jobs"])
    assert client.get("/api/jobs", params={"min_score": 0}).json()["total"] == 10

    target = next(j for j in jobs["jobs"] if j["title"] == "Senior Backend Engineer")
    assert target["apply_url"].startswith("/demo-board/")
    detail = client.get(f"/api/jobs/{target['id']}").json()["job"]
    assert detail["apply_mode"] == "auto" and detail["tailored_resumes"] == []
    assert len(detail["description"]) > 200

    # Shortlist / ignore filters
    assert client.patch(f"/api/jobs/{target['id']}", json={"status": "shortlisted"}).json()["job"]["status"] == "shortlisted"
    assert client.get("/api/jobs", params={"status": "shortlisted"}).json()["total"] == 1
    client.patch(f"/api/jobs/{target['id']}", json={"status": "ignored"})
    assert all(j["id"] != target["id"] for j in client.get("/api/jobs", params={"min_score": 0}).json()["jobs"])
    assert any(j["id"] == target["id"] for j in client.get("/api/jobs", params={"min_score": 0, "include_ignored": "true"}).json()["jobs"])
    client.patch(f"/api/jobs/{target['id']}", json={"status": "new"})
    assert client.patch(f"/api/jobs/{target['id']}", json={"status": "bogus"}).status_code == 400

    # Search / platform filters
    assert client.get("/api/jobs", params={"q": "financial", "min_score": 0}).json()["total"] == 1
    assert client.get("/api/jobs", params={"platform": "demo", "min_score": 0}).json()["total"] == 10
    assert client.get("/api/jobs", params={"platform": "lever", "min_score": 0}).json()["total"] == 0

    # Tailor -> files downloadable
    r = client.post(f"/api/jobs/{target['id']}/tailor", json={})
    assert r.status_code == 200, r.text
    t = r.json()["tailored"]
    assert t["mode"] == "deterministic" and t["job_id"] == target["id"]
    assert "Senior Backend Engineer" in t["summary"]
    assert t["downloads"]["pdf"] and t["downloads"]["docx"]
    pdf = client.get(t["downloads"]["pdf"])
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and "attachment" in pdf.headers.get("content-disposition", "")
    docx = client.get(t["downloads"]["docx"])
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    assert len(client.get(f"/api/jobs/{target['id']}").json()["job"]["tailored_resumes"]) == 1

    # AI requested without credentials falls back safely with a note
    r = client.post(f"/api/jobs/{target['id']}/tailor", json={"use_ai": True})
    assert r.status_code == 200
    t2 = r.json()["tailored"]
    assert t2["mode"] in {"deterministic", "ai"}
    if t2["mode"] == "deterministic":
        assert "note" in t2

    # Rescore
    assert client.post(f"/api/jobs/{target['id']}/rescore").json()["job"]["match_score"] > 80
    assert client.post("/api/jobs/rescore").json()["rescored"] == 10

    # Quickstart again must not overwrite existing data
    again = client.post("/api/quickstart").json()
    assert again["platform_added"] is False and again["profile_filled"] is False and again["resume_added"] is False
    wait_for_fetch(client)


def test_settings_are_clamped_and_rescheduled(client):
    s = client.get("/api/settings").json()
    assert s["settings"]["interval_minutes"] == 180 and s["next_run"]
    r = client.put("/api/settings", json={"schedule_enabled": False, "interval_minutes": 1, "min_match_score": 150, "auto_tailor": True}).json()
    assert r["settings"]["schedule_enabled"] is False and r["settings"]["interval_minutes"] == 5
    assert r["settings"]["min_match_score"] == 100 and r["settings"]["auto_tailor"] is True
    assert r["next_run"] is None
    r = client.put("/api/settings", json={"schedule_enabled": True, "interval_minutes": 45, "min_match_score": 60}).json()
    assert r["settings"]["interval_minutes"] == 45 and r["settings"]["min_match_score"] == 60 and r["next_run"]


def test_prepare_rejects_assisted_sources_and_manual_flow(client):
    seed_demo(client)
    db = client.app.state.db
    listing = {
        "platform": "remoteok", "external_id": "ro-1", "title": "Python Backend Developer", "company": "Acme Remote",
        "location": "Remote", "remote": True, "employment_type": "", "salary": "", "url": "https://remoteok.com/x",
        "apply_url": "https://remoteok.com/x", "description": "Python FastAPI PostgreSQL backend role.", "tags": ["python"], "posted_at": "2026-12-20",
    }
    job_id, _ = repo.upsert_job(db, listing=listing, account_id=None)
    r = client.post(f"/api/jobs/{job_id}/prepare", json={})
    assert r.status_code == 400 and "manual" in r.json()["detail"].lower()

    r = client.post(f"/api/jobs/{job_id}/manual")
    assert r.status_code == 200
    app_data = r.json()["application"]
    assert app_data["status"] == "manual"
    # creating again returns the same active application
    assert client.post(f"/api/jobs/{job_id}/manual").json()["application"]["id"] == app_data["id"]
    r = client.post(f"/api/applications/{app_data['id']}/mark-applied")
    assert r.status_code == 200 and r.json()["application"]["status"] == "submitted"
    assert client.post(f"/api/applications/{app_data['id']}/withdraw").status_code == 409
    assert client.post(f"/api/applications/{app_data['id']}/approve", json={}).status_code == 409
    # Once submitted, a second auto-prepare is blocked
    demo_job = client.get("/api/jobs", params={"platform": "demo", "min_score": 0}).json()["jobs"][0]
    client.post(f"/api/jobs/{demo_job['id']}/manual")
    r = client.post(f"/api/jobs/{demo_job['id']}/prepare", json={})
    assert r.status_code == 409 and r.json()["application_id"] == client.get("/api/jobs", params={"platform": "demo", "min_score": 0}).json()["jobs"][0]["application"]["id"]


def test_events_and_unknown_routes(client):
    seed_demo(client)
    events = client.get("/api/events").json()["events"]
    assert events and any(e["type"] == "fetch" for e in events)
    assert client.get("/api/jobs/99999").status_code == 404
    assert client.get("/api/applications/99999").status_code == 404
    assert client.get("/api/tailored/99999/download/pdf").status_code == 404
    assert client.post("/api/jobs/99999/tailor", json={}).status_code == 404
