"""Profile schema, defaults and normalisation."""

from __future__ import annotations

from copy import deepcopy

DEFAULT_PROFILE: dict = {
    # Personal
    "full_name": "",
    "first_name": "",
    "last_name": "",
    "email": "",
    "phone": "",
    "city": "",
    "state": "",
    "country": "",
    "postal_code": "",
    "location": "",
    # Links
    "linkedin_url": "",
    "github_url": "",
    "portfolio_url": "",
    "twitter_url": "",
    # Professional summary
    "headline": "",
    "summary": "",
    "current_title": "",
    "current_company": "",
    "years_experience": None,
    "highest_education": "",
    "skills": [],
    # Job search preferences
    "target_roles": [],
    "target_locations": [],
    "remote_preference": "any",  # remote | hybrid | onsite | any
    # Application answers
    "work_authorization": "",
    "requires_sponsorship": "no",  # yes | no | ""
    "willing_to_relocate": "yes",  # yes | no | ""
    "notice_period": "",
    "start_date": "",
    "salary_expectation": "",
    "currency": "INR",
    "how_did_you_hear": "Company careers page",
    "referred_by": "",
    # Reusable answers to custom application questions: [{question, answer}]
    "custom_answers": [],
    # Voluntary EEO defaults: "decline" means pick the decline option when offered.
    "eeo": {"gender": "decline", "race": "decline", "veteran": "decline", "disability": "decline"},
}

_LIST_FIELDS = {"skills", "target_roles", "target_locations"}
_STR_FIELDS = {
    k for k, v in DEFAULT_PROFILE.items() if isinstance(v, str)
}


def default_profile() -> dict:
    return deepcopy(DEFAULT_PROFILE)


def normalize_profile(data: dict | None) -> dict:
    out = default_profile()
    data = data or {}
    for key in _STR_FIELDS:
        val = data.get(key, out.get(key, ""))
        out[key] = "" if val is None else str(val).strip()
    for key in _LIST_FIELDS:
        val = data.get(key, out.get(key, []))
        if isinstance(val, str):
            val = [x.strip() for x in val.replace("\n", ",").split(",") if x.strip()]
        if not isinstance(val, list):
            val = []
        seen: set[str] = set()
        items: list[str] = []
        for x in val:
            s = " ".join(str(x).split())
            if s and s.lower() not in seen:
                seen.add(s.lower())
                items.append(s)
        out[key] = items
    years = data.get("years_experience", out.get("years_experience"))
    if years is None or years == "":
        out["years_experience"] = None
    else:
        try:
            out["years_experience"] = round(max(0.0, min(55.0, float(years))), 1)
        except (TypeError, ValueError):
            out["years_experience"] = None
    customs = data.get("custom_answers", [])
    clean_customs: list[dict] = []
    if isinstance(customs, list):
        for item in customs:
            if not isinstance(item, dict):
                continue
            q = " ".join(str(item.get("question", "")).split())
            a = str(item.get("answer", "")).strip()
            if q and a:
                clean_customs.append({"question": q, "answer": a})
    out["custom_answers"] = clean_customs[:60]
    eeo = data.get("eeo") if isinstance(data.get("eeo"), dict) else {}
    out["eeo"] = {
        "gender": str(eeo.get("gender", "decline") or "decline"),
        "race": str(eeo.get("race", "decline") or "decline"),
        "veteran": str(eeo.get("veteran", "decline") or "decline"),
        "disability": str(eeo.get("disability", "decline") or "decline"),
    }
    if out["remote_preference"] not in {"remote", "hybrid", "onsite", "any"}:
        out["remote_preference"] = "any"
    if out["requires_sponsorship"] not in {"yes", "no", ""}:
        out["requires_sponsorship"] = ""
    if out["willing_to_relocate"] not in {"yes", "no", ""}:
        out["willing_to_relocate"] = ""
    _derive_names(out)
    if not out["location"]:
        loc = ", ".join(x for x in (out["city"], out["state"], out["country"]) if x)
        out["location"] = loc
    return out


def _derive_names(p: dict) -> None:
    full = p.get("full_name", "").strip()
    first = p.get("first_name", "").strip()
    last = p.get("last_name", "").strip()
    if full and not (first or last):
        parts = full.split()
        p["first_name"] = parts[0]
        p["last_name"] = " ".join(parts[1:]) if len(parts) > 1 else ""
    elif (first or last) and not full:
        p["full_name"] = " ".join(x for x in (first, last) if x)


SAMPLE_PROFILE: dict = {
    "full_name": "Aarav Sharma",
    "first_name": "Aarav",
    "last_name": "Sharma",
    "email": "aarav.sharma@example.com",
    "phone": "+91 98765 43210",
    "city": "Bengaluru",
    "state": "Karnataka",
    "country": "India",
    "postal_code": "560001",
    "location": "Bengaluru, Karnataka, India",
    "linkedin_url": "https://www.linkedin.com/in/aaravsharma",
    "github_url": "https://github.com/aaravsharma",
    "portfolio_url": "https://aaravsharma.dev",
    "headline": "Backend Engineer — Python, FastAPI, distributed systems & AWS",
    "summary": (
        "Backend engineer with 5 years of experience designing Python services, REST APIs and event-driven "
        "pipelines on AWS. I enjoy owning systems end-to-end, from data model to deployment and observability."
    ),
    "current_title": "Senior Backend Engineer",
    "current_company": "Indigo Cloud",
    "years_experience": 5,
    "highest_education": "B.Tech in Computer Science",
    "skills": [
        "Python", "FastAPI", "Django", "PostgreSQL", "Redis", "Apache Kafka", "Docker", "Kubernetes",
        "AWS", "REST APIs", "Microservices", "System Design", "CI/CD", "Terraform", "TypeScript", "React",
    ],
    "target_roles": ["Backend Engineer", "Software Engineer", "Platform Engineer", "Data Engineer"],
    "target_locations": ["Bengaluru", "Remote", "India"],
    "remote_preference": "hybrid",
    "work_authorization": "Authorized to work in India (no sponsorship required)",
    "requires_sponsorship": "no",
    "willing_to_relocate": "yes",
    "notice_period": "30 days",
    "start_date": "Available within 30 days",
    "salary_expectation": "INR 32,00,000 per annum",
    "currency": "INR",
    "how_did_you_hear": "Company careers page",
    "custom_answers": [
        {
            "question": "Why are you interested in this role?",
            "answer": (
                "I am drawn to roles where I can own backend services end-to-end and work closely with product "
                "and data teams. The chance to build reliable, well-designed systems at this stage of the "
                "company's growth is exactly the kind of challenge I am looking for."
            ),
        },
        {
            "question": "What are you extremely good at?",
            "answer": (
                "Breaking ambiguous product requirements into clean service boundaries, then shipping them "
                "with strong testing, observability and clear documentation."
            ),
        },
        {
            "question": "Are you fluent in English?",
            "answer": "Yes",
        },
    ],
    "eeo": {"gender": "decline", "race": "decline", "veteran": "decline", "disability": "decline"},
}
