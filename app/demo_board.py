"""Built-in demo job board: server-rendered pages + a real multipart application form."""

from __future__ import annotations

import html
import uuid
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from . import repository as repo
from .sample_data import DEMO_JOBS, DEMO_JOBS_BY_SLUG
from .textutil import safe_filename

router = APIRouter(prefix="/demo-board", tags=["demo-board"])

COUNTRIES = ["India", "United States", "United Kingdom", "Canada", "Australia", "Germany", "Netherlands", "Singapore", "Other"]
NOTICE_OPTIONS = ["Immediately", "15 days", "30 days", "60 days", "90 days"]
SOURCE_OPTIONS = ["Company careers page", "LinkedIn", "Referral", "Job board", "Other"]
GENDER_OPTIONS = ["Male", "Female", "Non-binary", "Decline to self-identify"]

_CSS = """
:root { --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --brand:#0f766e; --brand-dark:#115e59; --bg:#f8fafc; }
* { box-sizing: border-box; }
body { margin:0; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; color:var(--ink); background:var(--bg); line-height:1.55; }
a { color:var(--brand-dark); }
.topbar { background:#fff; border-bottom:1px solid var(--line); padding:14px 24px; display:flex; align-items:center; justify-content:space-between; gap:16px; }
.brand { font-weight:800; letter-spacing:-.02em; font-size:19px; color:var(--ink); text-decoration:none; }
.brand span { color:var(--brand); }
.sandbox-note { font-size:12px; color:var(--muted); }
.wrap { max-width:900px; margin:0 auto; padding:28px 20px 60px; }
.hero { background:linear-gradient(135deg,#0f766e,#134e4a); color:#fff; border-radius:16px; padding:28px 30px; margin-bottom:22px; }
.hero h1 { margin:0 0 6px; font-size:26px; letter-spacing:-.02em; }
.hero p { margin:0; opacity:.9; max-width:640px; }
.job-card { background:#fff; border:1px solid var(--line); border-radius:14px; padding:18px 20px; margin-bottom:12px; display:flex; justify-content:space-between; gap:18px; align-items:center; }
.job-card h3 { margin:0 0 4px; font-size:17px; }
.job-meta { color:var(--muted); font-size:13px; }
.pill { display:inline-block; background:#f0fdfa; color:var(--brand-dark); border:1px solid #99f6e4; padding:2px 9px; border-radius:999px; font-size:12px; margin-right:5px; }
.btn { display:inline-flex; align-items:center; justify-content:center; gap:6px; border:0; border-radius:10px; background:var(--brand); color:#fff; padding:10px 18px; font-weight:650; font-size:14px; text-decoration:none; cursor:pointer; white-space:nowrap; }
.btn:hover { background:var(--brand-dark); }
.btn.ghost { background:#fff; color:var(--ink); border:1px solid var(--line); }
.card { background:#fff; border:1px solid var(--line); border-radius:14px; padding:26px 28px; }
.job-detail h1 { margin:0 0 6px; font-size:26px; letter-spacing:-.02em; }
.desc { white-space:pre-line; margin-top:18px; }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:16px 18px; }
.field { display:flex; flex-direction:column; gap:6px; }
.field.full { grid-column:1 / -1; }
.field label, .field legend { font-weight:600; font-size:13.5px; color:#1e293b; }
.req { color:#b91c1c; }
input[type=text], input[type=email], input[type=tel], input[type=url], input[type=file], select, textarea { width:100%; padding:10px 12px; border:1px solid #cbd5e1; border-radius:9px; font:inherit; font-size:14px; background:#fff; color:var(--ink); }
textarea { min-height:120px; resize:vertical; }
fieldset { border:0; padding:0; margin:0; }
.radio-row { display:flex; gap:18px; padding-top:4px; }
.radio-row label { font-weight:500; display:flex; align-items:center; gap:6px; }
.check-row { display:flex; align-items:flex-start; gap:9px; }
.check-row label { font-weight:500; }
.hint { font-size:12.5px; color:var(--muted); font-weight:400; }
.section-title { font-size:12px; font-weight:750; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); margin:26px 0 10px; border-bottom:1px solid var(--line); padding-bottom:6px; }
.actions { margin-top:24px; display:flex; gap:12px; align-items:center; }
.errors { background:#fef2f2; border:1px solid #fecaca; color:#991b1b; border-radius:10px; padding:12px 16px; margin-bottom:18px; font-size:14px; }
.thanks { text-align:center; padding:36px 20px; }
.thanks .tick { width:58px; height:58px; border-radius:50%; background:#dcfce7; color:#15803d; display:flex; align-items:center; justify-content:center; font-size:28px; margin:0 auto 14px; }
.ref { display:inline-block; margin-top:10px; background:#f1f5f9; border-radius:8px; padding:6px 12px; font-family:ui-monospace,monospace; font-size:13px; }
footer { color:var(--muted); font-size:12.5px; text-align:center; margin-top:30px; }
@media (max-width:680px) { .form-grid { grid-template-columns:1fr; } .job-card { flex-direction:column; align-items:flex-start; } }
"""


def _page(title: str, body: str) -> HTMLResponse:
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · Demo Board</title><style>{_CSS}</style></head>
<body>
<header class="topbar">
  <a class="brand" href="/demo-board">Demo<span>Board</span></a>
  <div class="sandbox-note">Sandbox employer site · part of ApplyPilot · <a href="/">Back to ApplyPilot</a></div>
</header>
<main class="wrap">{body}</main>
<footer>Demo Board is a fictional sandbox. Applications submitted here go only to your local ApplyPilot database.</footer>
</body></html>"""
    return HTMLResponse(doc)


def _job_card(job: dict) -> str:
    tags = "".join(f'<span class="pill">{html.escape(t)}</span>' for t in job.get("tags", [])[:4])
    remote = " · Remote" if job.get("remote") else ""
    return f"""
    <article class="job-card">
      <div>
        <h3><a href="/demo-board/jobs/{html.escape(job['slug'])}" style="color:inherit;text-decoration:none">{html.escape(job['title'])}</a></h3>
        <div class="job-meta">{html.escape(job['company'])} · {html.escape(job['location'])}{remote} · {html.escape(job.get('employment_type', ''))}</div>
        <div style="margin-top:8px">{tags}</div>
      </div>
      <a class="btn" href="/demo-board/jobs/{html.escape(job['slug'])}">View role</a>
    </article>"""


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def demo_index() -> HTMLResponse:
    cards = "".join(_job_card(j) for j in DEMO_JOBS)
    body = f"""
    <section class="hero">
      <h1>Demo Board</h1>
      <p>A fictional job board with ten open roles and a working application form. It exists so you can test ApplyPilot end-to-end without contacting a real employer.</p>
    </section>
    {cards}
    """
    return _page("Open roles", body)


@router.get("/jobs/{slug}", response_class=HTMLResponse)
def demo_job(slug: str) -> HTMLResponse:
    job = DEMO_JOBS_BY_SLUG.get(slug)
    if not job:
        return _page("Not found", '<div class="card"><h1>Role not found</h1><p><a href="/demo-board">See all demo roles</a></p></div>')
    tags = "".join(f'<span class="pill">{html.escape(t)}</span>' for t in job.get("tags", []))
    meta = " · ".join(x for x in [job.get("company"), job.get("location"), job.get("employment_type"), job.get("salary"), "Remote" if job.get("remote") else ""] if x)
    body = f"""
    <article class="card job-detail">
      <a href="/demo-board" style="font-size:13px;text-decoration:none">← All demo roles</a>
      <h1 style="margin-top:14px">{html.escape(job['title'])}</h1>
      <div class="job-meta">{html.escape(meta)}</div>
      <div style="margin-top:10px">{tags}</div>
      <div class="desc">{html.escape(job['description'])}</div>
      <div class="actions"><a class="btn" href="/demo-board/jobs/{html.escape(slug)}/apply">Apply for this job</a></div>
    </article>"""
    return _page(job["title"], body)


def _options(options: list[str], selected: str = "", include_blank: str = "Select…") -> str:
    out = [f'<option value="">{html.escape(include_blank)}</option>'] if include_blank is not None else []
    for o in options:
        sel = " selected" if str(o) == str(selected) else ""
        out.append(f'<option value="{html.escape(str(o), quote=True)}"{sel}>{html.escape(str(o))}</option>')
    return "".join(out)


def _render_form(job: dict, errors: list[str] | None = None, values: dict | None = None) -> HTMLResponse:
    v = values or {}
    err_html = ""
    if errors:
        items = "".join(f"<li>{html.escape(e)}</li>" for e in errors)
        err_html = f'<div class="errors" role="alert"><strong>Please fix the following:</strong><ul style="margin:6px 0 0;padding-left:18px">{items}</ul></div>'
    body = f"""
    <article class="card">
      <a href="/demo-board/jobs/{html.escape(job['slug'])}" style="font-size:13px;text-decoration:none">← Back to role</a>
      <h1 style="margin:12px 0 4px;font-size:24px;letter-spacing:-.02em">Apply — {html.escape(job['title'])}</h1>
      <div class="job-meta">{html.escape(job['company'])} · {html.escape(job['location'])}</div>
      {err_html}
      <form id="application-form" method="post" action="/demo-board/jobs/{html.escape(job['slug'])}/apply" enctype="multipart/form-data" novalidate>
        <div class="section-title">Personal details</div>
        <div class="form-grid">
          <div class="field"><label for="first_name">First name <span class="req">*</span></label>
            <input type="text" id="first_name" name="first_name" required value="{html.escape(str(v.get('first_name', '')))}"></div>
          <div class="field"><label for="last_name">Last name <span class="req">*</span></label>
            <input type="text" id="last_name" name="last_name" required value="{html.escape(str(v.get('last_name', '')))}"></div>
          <div class="field"><label for="email">Email <span class="req">*</span></label>
            <input type="email" id="email" name="email" required value="{html.escape(str(v.get('email', '')))}"></div>
          <div class="field"><label for="phone">Phone <span class="req">*</span></label>
            <input type="tel" id="phone" name="phone" required value="{html.escape(str(v.get('phone', '')))}"></div>
          <div class="field"><label for="country">Country <span class="req">*</span></label>
            <select id="country" name="country" required>{_options(COUNTRIES, v.get('country', ''))}</select></div>
          <div class="field"><label for="city">Current city</label>
            <input type="text" id="city" name="city" value="{html.escape(str(v.get('city', '')))}"></div>
          <div class="field"><label for="linkedin_url">LinkedIn profile</label>
            <input type="url" id="linkedin_url" name="linkedin_url" placeholder="https://linkedin.com/in/…" value="{html.escape(str(v.get('linkedin_url', '')))}"></div>
          <div class="field"><label for="current_company">Current company</label>
            <input type="text" id="current_company" name="current_company" value="{html.escape(str(v.get('current_company', '')))}"></div>
        </div>

        <div class="section-title">Resume &amp; cover letter</div>
        <div class="form-grid">
          <div class="field full"><label for="resume">Resume / CV <span class="req">*</span> <span class="hint">(PDF, DOC, DOCX or TXT — max 10 MB)</span></label>
            <input type="file" id="resume" name="resume" required accept=".pdf,.doc,.docx,.txt,.rtf"></div>
          <div class="field full"><label for="cover_letter">Cover letter</label>
            <textarea id="cover_letter" name="cover_letter" placeholder="Tell us briefly why you're a great fit for this role.">{html.escape(str(v.get('cover_letter', '')))}</textarea></div>
        </div>

        <div class="section-title">Eligibility &amp; availability</div>
        <div class="form-grid">
          <div class="field"><label for="work_authorization">Are you legally authorized to work in this country? <span class="req">*</span></label>
            <select id="work_authorization" name="work_authorization" required>{_options(['Yes', 'No'], v.get('work_authorization', ''))}</select></div>
          <div class="field"><label for="notice_period">Notice period <span class="req">*</span></label>
            <select id="notice_period" name="notice_period" required>{_options(NOTICE_OPTIONS, v.get('notice_period', ''))}</select></div>
          <div class="field full">
            <fieldset>
              <legend>Will you now or in the future require sponsorship for employment visa status? <span class="req">*</span></legend>
              <div class="radio-row">
                <label><input type="radio" name="visa_sponsorship" value="Yes" required> Yes</label>
                <label><input type="radio" name="visa_sponsorship" value="No" required> No</label>
              </div>
            </fieldset>
          </div>
          <div class="field"><label for="salary_expectation">Expected salary / CTC</label>
            <input type="text" id="salary_expectation" name="salary_expectation" value="{html.escape(str(v.get('salary_expectation', '')))}"></div>
          <div class="field"><label for="how_did_you_hear">How did you hear about us?</label>
            <select id="how_did_you_hear" name="how_did_you_hear">{_options(SOURCE_OPTIONS, v.get('how_did_you_hear', ''))}</select></div>
        </div>

        <div class="section-title">A few questions</div>
        <div class="form-grid">
          <div class="field full"><label for="why_interested">Why are you interested in this role? <span class="hint">(optional)</span></label>
            <textarea id="why_interested" name="why_interested" style="min-height:90px">{html.escape(str(v.get('why_interested', '')))}</textarea></div>
          <div class="field full"><label for="strengths">What are you extremely good at? <span class="hint">(optional)</span></label>
            <textarea id="strengths" name="strengths" style="min-height:80px">{html.escape(str(v.get('strengths', '')))}</textarea></div>
          <div class="field"><label for="gender">Gender <span class="hint">(voluntary)</span></label>
            <select id="gender" name="gender">{_options(GENDER_OPTIONS, v.get('gender', ''))}</select></div>
        </div>

        <div style="margin-top:18px" class="check-row">
          <input type="checkbox" id="consent" name="consent" value="yes" required>
          <label for="consent">I agree to the <a href="#" onclick="return false">privacy policy</a> and consent to my application data being processed for this role. <span class="req">*</span></label>
        </div>

        <div class="actions">
          <button type="submit" class="btn" id="submit-application">Submit application</button>
          <span class="hint">This is a sandbox form. Nothing is sent to a real employer.</span>
        </div>
      </form>
    </article>"""
    return _page(f"Apply — {job['title']}", body)


@router.get("/jobs/{slug}/apply", response_class=HTMLResponse)
def demo_apply_form(slug: str) -> HTMLResponse:
    job = DEMO_JOBS_BY_SLUG.get(slug)
    if not job:
        return _page("Not found", '<div class="card"><h1>Role not found</h1><p><a href="/demo-board">See all demo roles</a></p></div>')
    return _render_form(job)


@router.post("/jobs/{slug}/apply", response_class=HTMLResponse)
async def demo_apply_submit(slug: str, request: Request) -> HTMLResponse:
    job = DEMO_JOBS_BY_SLUG.get(slug)
    if not job:
        return _page("Not found", '<div class="card"><h1>Role not found</h1><p><a href="/demo-board">See all demo roles</a></p></div>')
    form = await request.form()
    values = {k: str(form.get(k, "")).strip() for k in (
        "first_name", "last_name", "email", "phone", "country", "city", "linkedin_url", "current_company",
        "cover_letter", "work_authorization", "notice_period", "visa_sponsorship", "salary_expectation",
        "how_did_you_hear", "why_interested", "strengths", "gender", "consent",
    )}
    errors: list[str] = []
    if not values["first_name"]:
        errors.append("First name is required.")
    if not values["last_name"]:
        errors.append("Last name is required.")
    if not values["email"] or "@" not in values["email"]:
        errors.append("A valid email is required.")
    if not values["phone"]:
        errors.append("Phone is required.")
    if not values["country"]:
        errors.append("Country is required.")
    if values["work_authorization"] not in {"Yes", "No"}:
        errors.append("Work authorization is required.")
    if values["notice_period"] not in NOTICE_OPTIONS:
        errors.append("Notice period is required.")
    if values["visa_sponsorship"] not in {"Yes", "No"}:
        errors.append("Visa sponsorship answer is required.")
    if values["consent"].lower() not in {"yes", "on", "true", "1"}:
        errors.append("Please accept the privacy consent to submit.")
    upload = form.get("resume")
    resume_bytes = b""
    resume_filename = ""
    if upload is None or isinstance(upload, str) or not getattr(upload, "filename", ""):
        errors.append("Please attach your resume.")
    else:
        resume_filename = safe_filename(upload.filename, "resume.pdf")
        resume_bytes = await upload.read()
        ext = Path(resume_filename).suffix.lower()
        if ext not in {".pdf", ".doc", ".docx", ".txt", ".rtf"}:
            errors.append("Resume must be a PDF, DOC, DOCX or TXT file.")
        if len(resume_bytes) > 10 * 1024 * 1024:
            errors.append("Resume must be 10 MB or smaller.")
        if len(resume_bytes) == 0:
            errors.append("The attached resume is empty.")

    if errors:
        return HTMLResponse(_render_form(job, errors, values).body.decode("utf-8"), status_code=400)

    services = request.app.state.services
    services.settings.demo_uploads_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex[:10]}_{resume_filename}"
    (services.settings.demo_uploads_dir / stored_name).write_bytes(resume_bytes)
    payload = {k: v for k, v in values.items() if k != "consent"}
    payload["consent"] = True
    payload["resume_original_filename"] = resume_filename
    payload["resume_stored_as"] = stored_name
    sub_id = repo.create_demo_submission(
        services.db, job_slug=slug, name=f"{values['first_name']} {values['last_name']}".strip(), email=values["email"], payload=payload, resume_filename=resume_filename,
    )
    body = f"""
    <article class="card thanks">
      <div class="tick">✓</div>
      <h1 style="margin:0 0 6px">Application submitted</h1>
      <p style="font-size:16px;margin:0 auto 6px;max-width:560px">Thank you for applying to the <strong>{html.escape(job['title'])}</strong> role at <strong>{html.escape(job['company'])}</strong>. We've received your application and will be in touch.</p>
      <div class="ref">Reference: DEMO-{sub_id:05d}</div>
      <div class="actions" style="justify-content:center;margin-top:22px"><a class="btn ghost" href="/demo-board">Browse more demo roles</a><a class="btn" href="/">Back to ApplyPilot</a></div>
    </article>"""
    return _page("Application submitted", body)
