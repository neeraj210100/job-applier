"""End-to-end test: real HTTP server + real Chromium filling and submitting the Demo Board form."""

from __future__ import annotations

import socket
import threading
import time

import httpx
import pytest
import uvicorn

from app.config import Settings
from app.main import create_app


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _wait_until(fn, timeout: float, interval: float = 0.3, what: str = "condition"):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {what} (last={last!r})")


@pytest.fixture()
def live_server(tmp_path):
    port = _free_port()
    settings = Settings(
        data_dir=tmp_path / "e2e_data", host="127.0.0.1", port=port,
        public_base_url=f"http://127.0.0.1:{port}", headless=True,
    )
    app = create_app(settings)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        _wait_until(lambda: _healthy(base), 20.0, 0.2, "test server")
        yield base, settings
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def _healthy(base: str) -> bool:
    try:
        return httpx.get(base + "/healthz", timeout=1.0).status_code == 200
    except Exception:
        return False


def test_full_prepare_review_approve_submit_flow(live_server):
    base, settings = live_server
    client = httpx.Client(base_url=base, timeout=30.0)
    try:
        # 1. Seed sample data and fetch demo jobs through the API
        r = client.post("/api/quickstart")
        assert r.status_code == 200, r.text
        run = _wait_until(
            lambda: (lambda st: st["latest_run"] if (not st["running"] and st["latest_run"] and st["latest_run"]["status"] != "running") else None)(client.get("/api/fetch/status").json()),
            20.0, 0.25, "initial fetch",
        )
        assert run["status"] == "completed" and run["new_jobs"] == 10 and run["matched"] == 6, run

        jobs = client.get("/api/jobs", params={"min_score": 55}).json()["jobs"]
        job = next(j for j in jobs if j["title"] == "Senior Backend Engineer")
        assert job["platform"] == "demo"

        # 2. Tailor resume for this job and verify downloads
        r = client.post(f"/api/jobs/{job['id']}/tailor", json={})
        assert r.status_code == 200, r.text
        tailored = r.json()["tailored"]
        assert tailored["mode"] == "deterministic"
        pdf = client.get(tailored["downloads"]["pdf"])
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

        # 3. Prepare: headless Chromium opens the real demo form and prefills it (does NOT submit)
        r = client.post(f"/api/jobs/{job['id']}/prepare", json={"use_tailored": True})
        assert r.status_code == 200, r.text
        app_id = r.json()["application"]["id"]

        def fetch_app():
            return client.get(f"/api/applications/{app_id}").json()["application"]

        app_data = _wait_until(lambda: (lambda a: a if a["status"] != "preparing" else None)(fetch_app()), 75.0, 0.5, "application preparation")
        if app_data["status"] == "failed" and ("Chromium is not installed" in (app_data.get("error") or "") or "Could not start the browser" in (app_data.get("error") or "")):
            pytest.skip("Playwright Chromium is not installed in this environment")

        assert app_data["status"] == "awaiting_approval", f"{app_data['status']}: {app_data.get('error')}"
        assert app_data["tailored_resume_id"] == tailored["id"]
        assert app_data["resume_filename"].endswith(".pdf")
        assert app_data["screenshot_before"] is True
        assert client.get(f"/api/applications/{app_id}/screenshot/before").content[:8] == b"\x89PNG\r\n\x1a\n"

        fields = app_data["fields"]
        assert app_data["summary"]["missing_required"] == 0
        assert app_data["meta"]["fill_errors"] == []
        assert client.get("/api/demo/submissions").json()["submissions"] == []  # prepare must not submit

        by_key = {}
        for f in fields:
            by_key.setdefault(f["key"], []).append(f)
        assert by_key["first_name"][0]["value"] == "Aarav"
        assert by_key["email"][0]["value"] == "aarav.sharma@example.com"
        assert by_key["country"][0]["value"] == "India"
        assert by_key["resume_file"][0]["value"] == "resume"
        assert by_key["work_authorization"][0]["value"] == "Yes"
        assert by_key["notice_period"][0]["value"] == "30 days"
        assert by_key["visa_sponsorship"][0]["display_value"] == "No"
        assert by_key["consent"][0]["value"] is True
        assert by_key["gender"][0]["display_value"] == "Decline to self-identify"
        assert by_key["cover_letter_text"][0]["value"].startswith("Dear Nimbus Cloud Hiring Team")
        assert any(f["label"] == "Why are you interested in this role?" and f["source"] == "custom_answer" for f in fields)
        # No field was left needing input
        assert all(not f["needs_input"] for f in fields)

        # 4. Server-side approval gate: clearing a required field blocks approval
        first_uid = by_key["first_name"][0]["uid"]
        r = client.put(f"/api/applications/{app_id}/fields", json={"fields": [{"uid": first_uid, "value": ""}]})
        assert r.status_code == 200
        edited = r.json()["application"]
        assert edited["summary"]["missing_required"] == 1
        r = client.post(f"/api/applications/{app_id}/approve", json={})
        assert r.status_code == 400 and "First name" in r.json()["detail"]
        assert client.get(f"/api/applications/{app_id}").json()["application"]["status"] == "awaiting_approval"
        assert client.get("/api/demo/submissions").json()["submissions"] == []

        # 5. Edit a field and approve with the edit in the same request
        linkedin_uid = by_key["linkedin"][0]["uid"]
        new_url = "https://www.linkedin.com/in/aarav-edited"
        r = client.post(f"/api/applications/{app_id}/approve", json={"fields": [
            {"uid": first_uid, "value": "Aarav"},
            {"uid": linkedin_uid, "value": new_url},
        ]})
        assert r.status_code == 200, r.text
        assert r.json()["application"]["status"] == "submitting"

        app_data = _wait_until(lambda: (lambda a: a if a["status"] not in ("submitting", "awaiting_approval") else None)(fetch_app()), 75.0, 0.5, "application submission")
        assert app_data["status"] == "submitted", f"{app_data['status']}: {app_data.get('error')}"
        assert "Thank you for applying" in app_data["confirmation"]
        assert app_data["submitted_at"] and app_data["approved_at"]
        assert app_data["screenshot_after"] is True
        assert client.get(f"/api/applications/{app_id}/screenshot/after").content[:8] == b"\x89PNG\r\n\x1a\n"

        # 6. The demo employer actually received the approved values and the tailored PDF
        subs = client.get("/api/demo/submissions").json()["submissions"]
        assert len(subs) == 1
        sub = subs[0]
        payload = sub["payload"]
        assert sub["job_slug"] == "senior-backend-engineer-nimbus"
        assert sub["name"] == "Aarav Sharma" and sub["email"] == "aarav.sharma@example.com"
        assert payload["first_name"] == "Aarav"
        assert payload["linkedin_url"] == new_url
        assert payload["visa_sponsorship"] == "No"
        assert payload["work_authorization"] == "Yes"
        assert payload["notice_period"] == "30 days"
        assert payload["gender"] == "Decline to self-identify"
        assert payload["consent"] is True
        assert payload["resume_original_filename"].lower().endswith(".pdf")
        assert "Senior Backend Engineer" in payload["cover_letter"] or "Nimbus Cloud" in payload["cover_letter"]
        assert payload["why_interested"].startswith("I am drawn to roles")
        # The uploaded file is a real PDF from the tailored resume
        stored = settings.demo_uploads_dir / payload["resume_stored_as"]
        assert stored.exists() and stored.read_bytes()[:4] == b"%PDF"

        # 7. State is reflected across the app and duplicate attempts are blocked
        job_detail = client.get(f"/api/jobs/{job['id']}").json()["job"]
        assert job_detail["status"] == "applied"
        assert job_detail["applications"][0]["status"] == "submitted"
        r = client.post(f"/api/jobs/{job['id']}/prepare", json={})
        assert r.status_code == 409 and r.json()["application_id"] == app_id
        dash = client.get("/api/dashboard").json()
        assert dash["stats"]["submitted"] == 1
        assert any("Submitted" in e["message"] for e in dash["events"])
        assert any("Approved" in e["message"] for e in dash["events"])

        # 8. A second job can be prepared and withdrawn without submitting
        other = next(j for j in jobs if j["title"] == "Backend Engineer (Python)")
        r = client.post(f"/api/jobs/{other['id']}/prepare", json={"use_tailored": False})
        assert r.status_code == 200, r.text
        app2 = r.json()["application"]["id"]
        a2 = _wait_until(lambda: (lambda a: a if a["status"] != "preparing" else None)(client.get(f"/api/applications/{app2}").json()["application"]), 75.0, 0.5, "second preparation")
        assert a2["status"] == "awaiting_approval", f"{a2['status']}: {a2.get('error')}"
        assert client.post(f"/api/applications/{app2}/withdraw").json()["application"]["status"] == "withdrawn"
        assert len(client.get("/api/demo/submissions").json()["submissions"]) == 1  # still only the first
        # After withdrawing, the job can be prepared again
        r = client.post(f"/api/jobs/{other['id']}/prepare", json={"use_tailored": True})
        assert r.status_code == 200, r.text
        app3 = r.json()["application"]["id"]
        _wait_until(lambda: (lambda a: a if a["status"] != "preparing" else None)(client.get(f"/api/applications/{app3}").json()["application"]), 75.0, 0.5, "third preparation")
        assert client.post(f"/api/applications/{app3}/withdraw").status_code == 200
    finally:
        client.close()
