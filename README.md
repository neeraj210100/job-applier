# ApplyPilot — automatic job applier with a human approval gate

ApplyPilot is a local-first web app that turns a resume and profile into a shortlist of matching jobs, prefills real employer application forms in a headless browser, and submits them **only after you review and approve**. It fetches jobs on a schedule, explains every match score, tracks every application, and can tailor your resume and cover letter per role — without inventing experience.

![ApplyPilot dashboard](docs/screenshots/dashboard.png)

Built with **Python 3.13 + FastAPI + SQLite + Playwright**, and a zero-build vanilla JS frontend served by the same process.

---

## What it does

| Your requirement | How ApplyPilot delivers it |
|---|---|
| User provides profile details, resume/CV and job platform credentials | Profile & reusable answers in the UI; PDF/DOCX/TXT resume upload with text extraction and skill detection; platform connections with **encrypted** credentials (Fernet vault) for API-based sources. See [Job platforms](#job-platforms). |
| Periodically fetches job listings matching the uploaded resume | Background APScheduler job (configurable 5–1440 min, default every 3 h) + manual **Fetch now**. Every listing is scored against your primary resume with an explainable 0–100 match score; the Jobs view defaults to your threshold. |
| Prefills application form and automatically applies upon user's approval | Headless Chromium opens the real application URL, extracts and classifies fields, fills your details, uploads the resume, and saves a **screenshot of the prefilled form**. You edit anything that's wrong, then press **Approve & submit**. Only then does a second browser pass refill and submit the form and capture confirmation. |
| Optional — tailors resume per matching job role requirements | Deterministic tailoring reorders real skills/bullets toward the job and writes a role-focused summary + cover letter, rendered to ATS-friendly **PDF and DOCX**. Optional **Claude rewrite** rewords only facts already in your resume, with a validator that rejects invented skills and falls back safely. |

### A look inside

| Job matches | Job detail + tailoring |
|---|---|
| ![Job matches](docs/screenshots/job-matches.png) | ![Job detail](docs/screenshots/job-detail.png) |
| **Approval review (prefilled fields)** | **Actual prefilled employer form (screenshot)** |
| ![Review](docs/screenshots/review.png) | ![Prefilled form screenshot](docs/screenshots/review-screenshot.png) |

More: [submitted confirmation](docs/screenshots/submitted.png) · [job platforms](docs/screenshots/platforms.png).

---

## Quick start

**Prerequisites:** Python 3.11+ (tested on 3.13), ~400 MB for the Chromium runtime, internet access for job sources.

```bash
cd applypilot
python -m venv .venv

# Windows (Git Bash / PowerShell)
.venv\Scripts\activate          # PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
python -m playwright install chromium
python run.py
```

Open **http://127.0.0.1:8000**. Everything is stored under `./data/` (SQLite DB, uploaded resumes, tailored PDFs/DOCX, screenshots, encrypted secrets).

> The app binds to `127.0.0.1` and has no login screen by design — it is a single-user local tool. Do not expose it to a network or the public internet.

### Try it in 60 seconds

On a fresh install, click **Explore with sample data** on the Dashboard. It fills only empty slots:

1. loads a sample profile (Aarav Sharma, backend engineer) and a sample resume PDF,
2. connects the built-in **Demo Board** (10 fictional jobs + a working application form),
3. fetches and scores the jobs, and
4. leaves you on the dashboard with 6 matches above the 55% threshold.

Open a match → **Prepare application** → review → **Approve & submit**. The application is posted to the local Demo Board and appears under Applications as Submitted. Nothing leaves your machine.

To test your own resume first, go to **Resume & CV** → upload → **Profile** → fill your details → **Job platforms** → connect a Greenhouse/Lever board or Adzuna → **Fetch now**.

---

## Job platforms

| Platform | Fetch | Apply | Credentials | Notes |
|---|---|---|---|---|
| **Demo Board** (built in) | 10 sandbox jobs | **Full auto-fill + submit** | None | Safe end-to-end trial; also used by the test suite. |
| **Greenhouse** | Public [Job Board API](https://developers.greenhouse.io/job-board.html) per company board token | **Full auto-fill + submit** | None (public) | Enter board slugs from `boards.greenhouse.io/<token>` or `job-boards.greenhouse.io/<token>`. Handles react-select dropdowns. |
| **Lever** | Public [Postings API](https://github.com/lever/postings-api) per company slug | **Full auto-fill + submit** | None (public) | Enter slugs from `jobs.lever.co/<company>`. Handles Yes/No cards and EEO sections. |
| **Remote OK** | Public JSON feed | Assisted (opens employer site) | None | Filter by keywords. ApplyPilot tracks manual applications. |
| **Adzuna** | Official [Jobs API](https://developer.adzuna.com/) | Assisted (opens employer site) | `app_id` + `app_key`, encrypted | Free API key from Adzuna. Results clamped to 5–50 per fetch. |
| **Instahyre** | Public unauthenticated job-search feed | Assisted (opens the Instahyre posting) | None | India tech roles. Filter by skills; sourced third-party copies hidden by default. Applying on Instahyre requires your login, so it is tracked as a manual application. |

### About credentials and login-gated networks

ApplyPilot's vault encrypts platform credentials at rest and never returns them to the browser. **Adzuna** is the supported credential-based source (API ID + key). **Instahyre** is supported for discovery through its public job-search feed with no credentials; its applications open on Instahyre after you sign in and are tracked as assisted/manual applications.

Networks such as **LinkedIn, Naukri and Indeed are intentionally not automated**: their terms prohibit bots/scraping and they use aggressive anti-bot controls. ApplyPilot does not store those logins, does not scrape them, does not embed inside login walls, and **never solves or bypasses CAPTCHAs**. If a CAPTCHA or human-verification challenge appears during prepare or submit, the application is handed back to you as **Needs attention** with instructions and a screenshot. A job on other platforms can still be applied to manually and tracked in a spreadsheet, but it will not appear in ApplyPilot's pipeline automatically.

---

### Connect each job portal — step by step

All sources are connected from **Job platforms** (`http://127.0.0.1:8000/#/platforms`): click **Connect** on the platform card, fill the fields below, press **Connect source**, then **Fetch now**. Connected cards can be paused, edited, or removed at any time.

1. **Demo Board (built-in, no setup)**
   - Click **Connect** on the Demo Board card → leave the label blank → **Connect source**. It needs no fields or credentials.
   - Press **Fetch now** to load 10 sandbox jobs; prepare → review → **Approve & submit** works end to end.

2. **Greenhouse (public ATS boards, auto-apply)**
   - Open a company's careers page and copy the board token from the URL: `boards.greenhouse.io/<token>` or `job-boards.greenhouse.io/<token>` (for example, `figma` or `gitlab`). You can paste full URLs instead of tokens.
   - In **Job platforms → Greenhouse → Connect**, enter one or more tokens/URLs in **Company board tokens** (comma or newline separated; e.g. `gitlab, figma`). No credentials needed. Connect, then **Fetch now**.
   - Jobs get **Prepare application** with full prefill + approval-gated submit.

3. **Lever (public ATS boards, auto-apply)**
   - Find the company slug in any Lever job URL: `jobs.lever.co/<company>` (for example, `leverdemo` or `netflix`).
   - Enter the slug(s) in **Company slugs** (comma or newline separated; URLs are accepted too). No credentials needed. Connect, then **Fetch now**.
   - Jobs get **Prepare application** with full prefill + approval-gated submit.

4. **Remote OK (public remote-jobs feed, assisted apply)**
   - Connect with **Optional role keywords** left blank for the latest jobs, or comma-separated keywords (e.g. `python, backend`) to filter; set **Maximum jobs per fetch** (5–100).
   - No credentials needed. After fetching, open a job and press **Open application** to go to the employer's site; apply there and click **Track as manual**, then **Mark as applied** on the application once submitted.

5. **Adzuna (official Jobs API, requires free API key)**
   - Sign up at [developer.adzuna.com](https://developer.adzuna.com/), create an app, and copy its **App ID** and **App Key**.
   - In **Adzuna → Connect**, choose the **Country**, optionally set **Job keywords** and **Location** (blank fields fall back to your target role and city), and set **Results per fetch** (5–50) and **Posted within (days)**.
   - Paste the **Adzuna App ID** and **Adzuna App Key**. They are encrypted with the local vault (`.vault.key` / `APPLYPILOT_VAULT_KEY`) and never returned to the browser.
   - Fetch, open a listing and press **Open application** to apply on the employer/Adzuna page, then **Track as manual**; mark it applied once submitted.

6. **Instahyre (public job-search feed, assisted apply)**
   - In **Instahyre → Connect**, optionally enter **Skills / keywords** (comma separated, e.g. `python, fastapi`). Instahyre matches **all** listed skills; leave it blank to use the first two skills from your profile.
   - Set **Maximum jobs per fetch** (5–30; default 15). Each job takes one extra polite description request, so larger values take longer and may hit Instahyre's rate limit.
   - Leave **Third-party sourced listings** on *Hide sourced copies* unless you want mirrored employer postings too. No credentials needed.
   - After **Fetch now**, open a matched job and press **Open application** (or **Track as manual** first); it opens the Instahyre posting. Sign in there, apply, and click **Mark as applied** on the tracked application once submitted. If Instahyre shows a Cloudflare challenge or rate limit, the fetch reports it as an error and ApplyPilot does not attempt to bypass it.

Automation is best-effort: employers change their forms. When a form can't be handled safely, the application ends as **Failed** with a clear reason and you can retry or apply manually. You are responsible for complying with each employer's and platform's terms.

---

## How it works

### 1. Profile, resume and matching

- **Resume parsing** (`app/resume_parser.py`, `app/skills.py`): extracts text from PDF, DOCX, TXT or MD; detects contact details and links, section structure, work history entries, estimated years of experience, and canonical skills from a ~150-skill catalogue (aliases resolve `React.js` → `react`, `Postgres` → `postgresql`; `Java` never matches `JavaScript`).
- **Match score** (`app/matching.py`), 0–100:

  ```
  score = 100 × (0.50 × skill coverage
               + 0.20 × title fit
               + 0.20 × keyword cosine similarity
               + 0.10 × preferences)
  ```

  - **Skill coverage** weights skills mentioned in the job title ×3 and by frequency; if a posting has no recognised skills, keyword similarity fills that component.
  - **Title fit** compares the job title to your target roles, current title and resume terms, ignoring seniority words so “Senior Backend Engineer” matches “Backend Engineer”.
  - **Preferences** checks work mode (remote/hybrid/on-site), preferred locations, and warns when seniority (e.g. Staff) is far above your experience.
  - Every score comes with components, matched skills, missing skills and a one-line explanation. Threshold is configurable (default 55%).

### 2. Periodic fetching

- `POST /api/fetch` or the scheduler runs the same cycle: for each enabled source, fetch → upsert (deduped by `platform + external_id`) → score → store a fetch run with per-source counts, warnings and timings.
- The scheduler is in-process APScheduler (`app/scheduler.py`). Changing schedule settings reschedules immediately. If a fetch is already running, a new one is skipped.
- Sources are isolated: one bad board, missing credential or HTTP error never stops the others; it is reported per source and in the activity feed.
- Optional **auto-tailor**: when enabled, the top three new matches at/above your threshold get a tailored resume automatically.

### 3. Tailored resume + cover letter (optional)

- **Deterministic mode** (always available, offline): `app/tailoring.py` extracts your real sections, puts job-matched skills first, reorders existing experience/project bullets by relevance (quantified bullets get a small nudge), writes a role-focused summary and a cover letter from your facts, and renders ATS-friendly single-column **PDF** and **DOCX**. It never adds a skill or bullet that isn't in your resume.
- **AI rewrite** (optional): if `ANTHROPIC_API_KEY` is configured (or an `ant auth login` profile is present) and `use_ai` is ticked, Claude rewrites the summary, experience bullets and cover letter using only your resume/profile. `validate_ai_content` rejects output that contains any catalogue skill absent from your resume, malformed JSON, wrong entry counts or refusals, and silently falls back to deterministic tailoring. Default model: `claude-opus-5-6` (`APPLYPILOT_LLM_MODEL` overrides). When no credential is available the toggle is disabled and the UI says so.
- Tailored versions are stored per job with PDF/DOCX downloads. Prepare uses the latest tailored PDF as the uploaded resume when “Use the latest tailored resume” is ticked.

### 4. Prepare → review → approve → submit

```
Prepare (never submits)                          Approve (explicit)                    Submit
────────────────────────                         ──────────────────                    ──────
Open apply_url in Chromium                       Re-check no required field is empty   Re-open fresh page
Pick the application <form>                      Show confirm dialog with company/title Re-extract fields
Extract controls, labels, groups, options        Mark application "submitting"          Refill the approved plan
Classify + map from profile/resume/answers        Enqueue submit worker                  Upload resume & cover PDF
Fill mapped fields, upload resume PDF            ── nothing is sent before this ──►     Click submit, wait for confirmation
Screenshot the prefilled form                                                           Save screenshot + confirmation
Status = awaiting_approval                                                              Detect CAPTCHA → needs_human
                                                                                         Ambiguous → needs_human (no retry)
```

**Field mapping** (`app/automation/fields.py`) understands common ATS patterns:

- Name, email, phone, location/city, country, LinkedIn/GitHub/portfolio/X, current company/title, education, years of experience, notice period, start date, salary expectation, work authorization, visa sponsorship, relocation, work mode, referral source.
- Resume and cover-letter uploads (a PDF cover letter is rendered for forms that ask for a file; generated text fills textareas).
- Custom questions from **Profile → Reusable answers** matched by exact or safe similarity (e.g. “Why are you interested in this role?”). A near-miss like “Are you fluent in Dutch?” will **not** reuse an answer saved for “Are you fluent in English?”.
- **Voluntary EEO** (gender, race, veteran, disability) defaults to the form's “decline / don't wish to answer” option whenever one exists; if none exists the optional field is left untouched. Pronouns are never guessed. Consent checkboxes are ticked only when required and explicitly about privacy/terms/accuracy.
- **Country-specific work authorization** questions (“Are you eligible to work in the United States?” for an India-based profile) are never auto-answered from a generic authorization statement; they become required fields for your review.
- **Unanswered or unmapped fields**: optional unknown fields are left alone and hidden from the review list; required unknown fields are highlighted in the review panel and block approval until you fill them. For custom dropdowns (react-select), enter the option text and ApplyPilot matches it on submit.
- Custom comboboxes, native selects, radio/checkbox groups (including Lever's Yes/No cards), hidden file inputs and react-select widgets are supported in `app/automation/browser.py` + `dom.py`.

**Safety semantics**

- **No submission without approval**, enforced server-side: `approve_application` only accepts `awaiting_approval` drafts, verifies required fields, and atomically flips the status before the submit worker starts. Clearing a required field after preparation blocks approval.
- At submit time the form is re-opened and refilled from the approved plan (not from stale browser state); if the page now shows required fields that weren't reviewed, submission aborts with “form changed — prepare again”.
- **No blind retries**: if the employer page doesn't clearly confirm submission, the application becomes **Needs attention** instead of being resubmitted, so duplicate applications aren't sent. You can finish manually, mark it applied, or withdraw and retry.
- **CAPTCHA / human verification** is detected and handed off — never solved.
- **One active application per job**: a second prepare while a draft/submission is active returns `409` with the existing application id; submitted jobs stay locked.

Application statuses: `preparing → awaiting_approval → submitting → submitted`, plus `failed`, `needs_human`, `manual`, `withdrawn`. Jobs can be `new`, `shortlisted`, `ignored` or `applied`.

### 5. Manual / assisted sources

Sources without a standard fillable form (Remote OK, Adzuna) create a `manual` application: open the employer site from ApplyPilot, then click **Mark as applied**. Manual applications stay in the same pipeline and counts.

---

## Architecture

```
┌──────────────────────────── Browser (vanilla JS SPA) ────────────────────────────┐
│ Dashboard · Job matches · Applications review · Profile · Resume · Platforms ·   │
│ Automation settings        static/index.html + js/{core,dashboard,jobs,          │
│                            applications,setup}.js + styles.css                   │
└───────────────────────────────────────┬──────────────────────────────────────────┘
                                        │ JSON /api/*, multipart uploads
┌───────────────────────────────────────▼──────────────────────────────────────────┐
│ FastAPI app (app/main.py, single uvicorn worker)                                  │
│  ├─ AppServices (app/services.py)  business logic + background worker threads     │
│  ├─ Repository (app/repository.py) SQLite via sqlite3 (WAL), no ORM               │
│  ├─ FetchScheduler (app/scheduler.py)  APScheduler interval trigger               │
│  ├─ Resume parsing · Matching · Tailoring · LLM rewrite (app/*.py)                │
│  ├─ Platform adapters (app/platforms/)  demo · greenhouse · lever · remoteok ·    │
│  │                                      adzuna · instahyre  (add new adapters here)│
│  ├─ Automation (app/automation/)  Playwright + DOM extraction + field mapping     │
│  ├─ Vault (app/security.py)  Fernet encryption for platform secrets               │
│  └─ Demo Board (app/demo_board.py)  /demo-board HTML pages + multipart form       │
└───────────────┬───────────────────────────────┬───────────────────────────────────┘
                │                               │
        ┌───────▼────────┐              ┌───────▼─────────────────────────┐
        │ SQLite ./data  │              │ Chromium (Playwright, headless) │
        │ applypilot.db  │              │ opens real employer forms       │
        │ uploads/       │              └───────┬─────────────────────────┘
        │ tailored/      │                      │ HTTPS
        │ screenshots/   │              ┌───────▼─────────────────────────┐
        │ covers/        │              │ Greenhouse / Lever / Adzuna /   │
        │ .vault.key     │              │ Remote OK / local Demo Board    │
        └────────────────┘              └─────────────────────────────────┘
```

### Project layout

```
applypilot/
├─ run.py                       # python run.py [--port 8000] [--headed]
├─ requirements.txt / requirements-dev.txt
├─ .env.example
├─ app/
│  ├─ main.py                   # FastAPI app factory, JSON API, static serving
│  ├─ config.py                 # Settings + tiny .env loader
│  ├─ db.py / repository.py     # schema + data access
│  ├─ services.py               # business logic, fetch cycle, prepare/submit orchestration
│  ├─ scheduler.py              # APScheduler wrapper
│  ├─ security.py               # Vault (Fernet)
│  ├─ profile_defaults.py       # profile schema, normalisation, sample profile
│  ├─ sample_data.py            # sample resume + 10 demo jobs
│  ├─ resume_parser.py          # PDF/DOCX/TXT extraction, sections, entries, years
│  ├─ skills.py                 # canonical skill catalogue + extraction
│  ├─ matching.py               # explainable scoring
│  ├─ tailoring.py              # deterministic tailoring + PDF/DOCX renderers
│  ├─ llm.py                    # optional Claude rewrite + fallback
│  ├─ textutil.py               # HTML stripping, tokens, keywords, helpers
│  ├─ platforms/                # base contract + demo, greenhouse, lever, remoteok, adzuna, instahyre
│  ├─ automation/               # dom.py (in-page JS), fields.py (mapping), browser.py (Playwright)
│  ├─ demo_board.py             # built-in sandbox employer site
│  └─ static/                   # index.html, styles.css, js/*.js, favicon.svg
├─ tests/                       # 47 pytest tests incl. live-server browser E2E
└─ docs/screenshots/
```

### Data model (SQLite)

`profile` (single JSON row) · `resumes` (text, parsed JSON, primary flag) · `platform_accounts` (config JSON, encrypted secrets) · `jobs` (listing, match score/data, status, unique `platform+external_id`) · `tailored_resumes` (content JSON, PDF/DOCX paths) · `applications` (status, field plan JSON, meta, screenshots, timestamps) · `events` (activity feed) · `fetch_runs` (per-run stats/errors) · `settings` (schedule, thresholds, AI flags) · `demo_submissions` (sandbox employer inbox).

### API surface (selected)

| Method & path | Purpose |
|---|---|
| `GET /api/dashboard`, `/api/events`, `/api/meta` | Overview stats, activity, runtime info |
| `GET/PUT /api/profile` | Read/save profile (saving rescores all jobs) |
| `GET/POST /api/resumes`, `POST /api/resumes/{id}/primary`, `DELETE /api/resumes/{id}`, `GET /api/resumes/{id}/file` | Resume management (PDF, DOCX, TXT, MD ≤ 10 MB) |
| `GET/POST /api/platforms`, `PUT/DELETE /api/platforms/{id}` | Sources; secrets are write-only |
| `POST /api/fetch`, `GET /api/fetch/status` | Start background fetch / poll runs |
| `GET /api/jobs`, `GET/PATCH /api/jobs/{id}`, `POST /api/jobs/rescore` | Filtered, scored jobs; shortlist/ignore |
| `POST /api/jobs/{id}/tailor` | Generate tailored resume + cover letter (`{use_ai}`) |
| `POST /api/jobs/{id}/prepare` | Start prefill (`{use_tailored, tailor_first, use_ai, resume_id, tailored_resume_id}`) |
| `POST /api/jobs/{id}/manual` | Track an assisted/manual application |
| `GET /api/tailored/{id}`, `GET /api/tailored/{id}/download/{pdf\|docx}` | Tailored resume metadata and files |
| `GET /api/applications`, `GET /api/applications/{id}` | Pipeline list / full detail (fields, meta, jobs) |
| `PUT /api/applications/{id}/fields` | Save edits to a draft's fields |
| `POST /api/applications/{id}/approve` | Approve & submit (optional `{fields}` edits); 400 if required fields missing |
| `POST /api/applications/{id}/withdraw`, `/mark-applied` | Withdraw a draft; mark manual or human-completed application as submitted |
| `GET /api/applications/{id}/screenshot/{before\|after}` | Prefilled / post-submission screenshots |
| `GET/PUT /api/settings` | Schedule, threshold, auto-tailor, AI flags |
| `POST /api/quickstart` | Seed sample profile/resume + Demo Board (only empty slots) |
| `GET /healthz`, `/api/docs` | Health check and OpenAPI docs |

---

## Configuration

Copy `.env.example` to `.env` (loaded automatically) or export variables in your shell.

| Variable | Default | Description |
|---|---|---|
| `APPLYPILOT_HOST` | `127.0.0.1` | Bind address. Keep on localhost. |
| `APPLYPILOT_PORT` | `8000` | Port (`run.py --port` overrides). |
| `APPLYPILOT_PUBLIC_BASE_URL` | `http://HOST:PORT` | Used to resolve the Demo Board's relative URLs. Set if you put a reverse proxy in front. |
| `APPLYPILOT_DATA_DIR` | `./data` | SQLite DB, uploads, screenshots, tailored files, vault key. |
| `APPLYPILOT_VAULT_KEY` | generated `data/.vault.key` | Fernet key for credential encryption. Back it up; losing it means re-entering credentials. |
| `ANTHROPIC_API_KEY` | unset | Enables optional Claude resume rewriting. Without it, tailoring is fully deterministic/offline. |
| `APPLYPILOT_LLM_MODEL` | `claude-opus-5-6` | Claude model used for AI rewrite. |
| `APPLYPILOT_HEADLESS` | `true` | `false` (or `python run.py --headed`) shows the browser window so you can watch the prefill. |

Runtime settings in **Automation**: periodic fetching on/off, interval (5–1440 min), minimum match score (0–100), auto-tailor top new matches, AI rewrite.

### Deploying on Render

- **Docker**: Render uses the root `Dockerfile` (Playwright base image). All state lives under `/data`, which the image creates and makes writable.
- **Native Python runtime**: the filesystem outside the repo is read-only, so `APPLYPILOT_DATA_DIR=/app/data` (valid only inside the Docker image) fails with `PermissionError: '/app'`. Leave `APPLYPILOT_DATA_DIR` unset (defaults to `./data` in the repo) or point it at a writable path/mounted disk. If `/app/...` is configured on a native runtime, ApplyPilot automatically remaps it to the same relative path in the project directory and logs a warning.
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Add `playwright install chromium` (plus OS dependencies) to the build command if you rely on form automation. Data on Render's ephemeral disk resets on redeploy unless you attach a persistent disk.

---

## Security & privacy

- **Local by default**: binds `127.0.0.1`, no external telemetry, no CDN assets. The only outbound traffic is to sources you connect, the Demo Board on localhost, and Anthropic if AI rewrite is used.
- **Secrets**: platform credentials are encrypted with Fernet (AES-128-CBC + HMAC) using `APPLYPILOT_VAULT_KEY` or a generated `data/.vault.key`. API responses expose only field names/booleans (`has_credentials`, `credentials_set`), never values. Logs never include secrets.
- **Approval gate** is enforced in the backend, not just hidden in the UI.
- **Browser isolation**: a fresh Chromium context per prepare/submit, no persisted logins, no user-supplied scripts; navigation is restricted to `http(s)` URLs. Saved page content is treated as data.
- **Uploads**: extension allow-list, 10 MB cap, text extraction only (no macro execution). Non-http(s) links and path traversal in file serving are blocked.
- **HTTPS verification** remains on for all outbound requests.
- **Politeness**: no CAPTCHA bypass, no stealth evasion, no login scraping, conservative retry behaviour.

---

## Testing

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium    # required for the E2E browser test
python -m pytest
```

**50 tests pass locally** (Python 3.13, Windows 10), covering:

- skill extraction & canonicalisation, match scoring/explanation/ordering, fallbacks;
- resume parsing (TXT, DOCX round-trip, generated PDF round-trip) and tailoring facts/validation/rendering;
- vault encryption/decryption and key handling;
- field classification and mapping rules (EEO decline variants, country-specific work auth, custom-answer near-miss rejection, required-field gating, option validation);
- platform adapters with mocked HTTP (Greenhouse, Lever, RemoteOK, Adzuna, Instahyre parsing/validation/errors, sourced-listing filtering, Cloudflare-block handling);
- API lifecycle with `TestClient` (profile, resume upload/validation, credential masking, quickstart fetch, filters, tailoring downloads, scheduler settings, manual applications, conflict rules);
- **full browser E2E** (`tests/test_e2e_demo.py`): starts a real uvicorn server, seeds sample data, tailors a resume, runs headless Chromium to prefill the Demo Board form, verifies fields and screenshots, blocks approval when a required field is cleared, approves with an edit, confirms the employer received the exact edited values and tailored PDF, and checks duplicate-prevention/withdraw/retry flows.

During development the Greenhouse and Lever adapters were also exercised against live boards (GitLab on Greenhouse, Lever Demo): listings fetched and real application forms prefilled in headless Chromium and inspected — **no applications were submitted to real employers**.

---

## Extending ApplyPilot

### Add a platform

1. Create `app/platforms/<name>.py` subclassing `PlatformAdapter`:
   - declare `key/name/tagline/description/auto_apply/docs_url/examples`
   - `config_fields` (non-secret) and `credential_fields` (secrets, automatically encrypted)
   - `validate(config, secrets)` → normalised `(config, secrets)` or raise `AdapterError`
   - `fetch(config, secrets, profile, http, base_url)` → `FetchResult(listings=[JobListing(...)])`
2. Register it in `app/platforms/__init__.py`. The connect modal, credential vault, catalog card and fetch orchestration are generated from your declarations.
3. Set `auto_apply=True` only if the destination uses a publicly fillable form that the generic field mapper can handle; otherwise leave it `False` for assisted apply.

### Teach the field mapper a new field

Add a rule in `detect_key` / `_profile_desired` (`app/automation/fields.py`) and a test in `tests/test_security_fields.py`. If a site needs widget-specific interaction, extend `_fill_group` / `_fill_combobox` in `app/automation/browser.py` and the DOM extraction in `app/automation/dom.py`.

---

## Limitations & troubleshooting

- **Not every form is automatable.** Embedded iframes (e.g. Greenhouse embeds on a custom careers site — ApplyPilot uses the canonical hosted apply URL instead), login-gated portals, multi-step wizard forms with non-standard widgets, and sites with visible CAPTCHAs will end as `Failed` or `Needs attention`; apply manually from the provided link.
- **Selectors drift.** Employers change forms; submit re-validates the DOM and refuses to proceed when required fields differ from what you reviewed.
- **Scanned/image-only PDFs** can't be read; export a text-based PDF or upload DOCX/TXT.
- **`Executable doesn't exist … playwright install`** → run `python -m playwright install chromium` with the same interpreter as `python run.py`.
- **Slow first fetch:** Remote OK's feed is ~1 MB and some corporate networks throttle it; the UI polls and keeps working, and other sources complete independently. Per-source timings are stored in the fetch run.
- **Credentials lost after moving data:** keep `data/.vault.key` (or set `APPLYPILOT_VAULT_KEY`) when copying `data/`.
- **Don't run multiple workers** (`--workers N`): the in-process scheduler and background threads assume a single worker. `run.py` does this correctly.
- **AI rewrite shows ready on a machine with an Anthropic CLI profile** even without `ANTHROPIC_API_KEY`; the SDK resolves the profile automatically. If a rewrite call fails, ApplyPilot silently falls back to deterministic tailoring and reports the reason.
- **No login-gated platforms by design** — see [About credentials and login-gated networks](#about-credentials-and-login-gated-networks).

### Ideas for next iterations

- More ATS adapters (Ashby, Workable, SmartRecruiters, Teamtailor) with form-specific handlers.
- Parallel source fetching and resumable pagination.
- PDF form-field parsing for scanned resumes (OCR) and richer structured resume editing.
- Optional email/desktop notifications when a review is ready or an application needs attention.
- Interview tracker, follow-up reminders and outcome analytics.

---

## License

No license has been added yet. Add one before distributing or publishing this repository.
