from __future__ import annotations

import pytest

from app import skills
from app.matching import compute_match, profile_resume_text
from app.profile_defaults import SAMPLE_PROFILE, normalize_profile
from app.sample_data import DEMO_JOBS, SAMPLE_RESUME_TEXT


def test_skill_extraction_avoids_substring_false_positives():
    found = skills.extract_skills("JavaScript and Java, C++ and C#, .NET, Node.js, excel in excellent writing")
    assert "javascript" in found and "java" in found
    assert found["c++"] == 1 and found["c#"] == 1 and found[".net"] == 1 and found["node.js"] == 1
    assert found.get("excel") == 1  # "excellent" must not count
    assert "golang" not in skills.extract_skills("go to market strategy")


def test_canonicalize_and_labels():
    assert skills.canonicalize("React.js") == "react"
    assert skills.canonicalize("Postgres") == "postgresql"
    assert skills.canonicalize("Apache Kafka") == "kafka"
    assert skills.canonicalize("Underwater basket weaving") is None
    assert skills.label("rest api") == "REST APIs"
    assert skills.label("etl") == "ETL"


def test_sample_resume_scores_are_ordered_and_explainable():
    profile = normalize_profile(SAMPLE_PROFILE)
    scores = {j["slug"]: compute_match(profile, SAMPLE_RESUME_TEXT, j) for j in DEMO_JOBS}
    backend = scores["senior-backend-engineer-nimbus"]
    finance = scores["financial-analyst-greengrid"]
    assert backend["score"] >= 85
    assert backend["band"] == "Strong match"
    assert finance["score"] < 30
    assert backend["score"] > scores["data-engineer-lumen"]["score"] > scores["product-manager-lumen"]["score"] > finance["score"]
    # explanation pieces
    assert "FastAPI" in [m["label"] for m in backend["matched_skills"]]
    assert set(backend["components"]) == {"skills", "title", "keywords", "preferences"}
    assert "Backend Engineer" in backend["summary"]
    assert backend["job_skill_count"] >= 12


def test_missing_skills_are_reported():
    profile = normalize_profile(SAMPLE_PROFILE)
    match = compute_match(profile, SAMPLE_RESUME_TEXT, DEMO_JOBS[0])
    missing = {m["key"] for m in match["missing_skills"]}
    assert "graphql" in missing  # nice-to-have in posting, absent from resume
    assert "python" not in missing


def test_job_without_recognised_skills_falls_back_to_keywords():
    profile = normalize_profile(SAMPLE_PROFILE)
    job = {
        "title": "Warehouse Coordinator",
        "description": "Coordinate inbound shipments, manage inventory counts and keep safety records up to date.",
        "tags": [],
    }
    match = compute_match(profile, SAMPLE_RESUME_TEXT, job)
    assert match["job_skill_count"] == 0
    assert match["components"]["skills"] == match["components"]["keywords"]
    assert match["score"] < 50


def test_title_and_preferences_influence_score():
    profile = normalize_profile(SAMPLE_PROFILE)
    job = dict(DEMO_JOBS[0])
    base = compute_match(profile, SAMPLE_RESUME_TEXT, job)
    remote_job = {**job, "remote": True, "location": "Remote"}
    # Hybrid preference matches Bengaluru better than a remote-only posting.
    assert base["components"]["preferences"] >= compute_match(profile, SAMPLE_RESUME_TEXT, remote_job)["components"]["preferences"]
    # A candidate with only 1 year gets a seniority caution for a Staff role.
    junior = normalize_profile({**SAMPLE_PROFILE, "years_experience": 1})
    staff_job = {**job, "title": "Staff Backend Engineer"}
    m = compute_match(junior, SAMPLE_RESUME_TEXT, staff_job)
    assert m["seniority_note"]
    assert m["components"]["preferences"] < 1.0


def test_plain_profile_text_works_as_fallback():
    profile = normalize_profile({"headline": "Python developer", "skills": ["Python", "SQL"]})
    text = profile_resume_text(profile)
    assert "Python" in text
    m = compute_match(profile, text, {"title": "Python Developer", "description": "Looking for Python and SQL."})
    assert m["score"] > 40


@pytest.mark.parametrize("job_title", ["Product Manager — Growth", "Enterprise Account Executive"])
def test_unrelated_roles_score_low(job_title):
    profile = normalize_profile(SAMPLE_PROFILE)
    job = next(j for j in DEMO_JOBS if j["title"] == job_title)
    assert compute_match(profile, SAMPLE_RESUME_TEXT, job)["score"] < 45
