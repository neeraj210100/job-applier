from __future__ import annotations

import io
import re

import pytest

from app import skills
from app.profile_defaults import SAMPLE_PROFILE, normalize_profile
from app.resume_parser import ResumeParseError, extract_text, parse_entries, parse_resume
from app.sample_data import DEMO_JOBS, SAMPLE_RESUME_TEXT
from app.tailoring import (
    plan_tailored_content,
    render_cover_letter_pdf,
    render_resume_docx,
    render_resume_pdf,
    sample_resume_pdf_from_text,
    validate_ai_content,
)


def test_parse_sample_resume():
    parsed = parse_resume(SAMPLE_RESUME_TEXT)
    assert parsed["name"] == "AARAV SHARMA"
    assert parsed["email"] == "aarav.sharma@example.com"
    assert parsed["phone"] == "+91 98765 43210"
    assert parsed["links"]["website"] == "https://aaravsharma.dev"
    assert parsed["contact"]["location"] == "Bengaluru, Karnataka, India"
    assert parsed["sections_present"][:3] == ["summary", "skills", "experience"]
    assert 5.0 <= parsed["years_experience"] <= 5.6
    assert parsed["experience_entries"] == 2
    assert {"python", "fastapi", "postgresql", "aws", "docker"}.issubset(set(parsed["skills"]))
    assert parsed["word_count"] > 200


def test_extract_text_txt_and_rejects_bad_input():
    assert "Python" in extract_text(b"Jane Doe\njane@example.com\nPython developer with five years of experience.", "resume.txt")
    with pytest.raises(ResumeParseError):
        extract_text(b"hello", "resume.exe")
    with pytest.raises(ResumeParseError):
        extract_text(b"", "resume.txt")
    with pytest.raises(ResumeParseError):
        extract_text(b"too short", "resume.txt")


def test_extract_text_docx_roundtrip(tmp_path):
    from docx import Document

    doc = Document()
    doc.add_heading("JANE DOE", level=0)
    doc.add_paragraph("jane.doe@example.com | +1 415 555 0134")
    doc.add_heading("SUMMARY", level=1)
    doc.add_paragraph("Data analyst with four years of experience in SQL, Python and Tableau.")
    doc.add_heading("SKILLS", level=1)
    doc.add_paragraph("SQL, Python, Tableau, Excel")
    buf = io.BytesIO()
    doc.save(buf)
    text = extract_text(buf.getvalue(), "jane.docx")
    parsed = parse_resume(text)
    assert parsed["email"] == "jane.doe@example.com"
    assert "sql" in parsed["skills"] and "tableau" in parsed["skills"]
    assert parsed["sections_present"] == ["summary", "skills"]


def test_parse_entries_handles_bullets_and_wrapped_lines():
    section = """Senior Engineer — Acme | 2021 – Present
• Built APIs with Python and FastAPI serving millions of requests
• Led migration to Kafka
Junior Engineer — Beta | 2019 – 2021
• Wrote tests and CI pipelines for the billing team"""
    entries = parse_entries(section)
    assert len(entries) == 2
    assert "Senior Engineer" in entries[0]["header"] and "Acme" in entries[0]["header"]
    assert len(entries[0]["bullets"]) == 2
    assert entries[1]["header"].startswith("Junior Engineer")


def test_tailoring_only_uses_resume_facts():
    profile = normalize_profile(SAMPLE_PROFILE)
    resume_skills = set(skills.extract_skills(SAMPLE_RESUME_TEXT))
    job = DEMO_JOBS[0]
    content = plan_tailored_content(SAMPLE_RESUME_TEXT, profile, job)
    assert content["name"] == "Aarav Sharma"
    assert "Senior Backend Engineer" in content["summary"]
    assert content["skills"][0] in {"AWS", "FastAPI", "Kafka", "PostgreSQL", "Python"}  # matched skills first
    assert len(content["skills"]) >= 15
    for block in content["sections"]:
        for item in block.get("items", []):
            assert set(skills.extract_skills(item)) <= resume_skills
        for entry in block.get("entries", []):
            for bullet in entry["bullets"]:
                assert set(skills.extract_skills(bullet)) <= resume_skills
    assert set(skills.extract_skills(content["cover_letter"])) <= resume_skills
    assert "Nimbus Cloud" in content["cover_letter"]
    assert "Aarav Sharma" in content["cover_letter"]
    assert content["source"] == "deterministic"


def test_bullets_are_reordered_but_preserved():
    profile = normalize_profile(SAMPLE_PROFILE)
    job = DEMO_JOBS[0]
    content = plan_tailored_content(SAMPLE_RESUME_TEXT, profile, job)
    original = parse_entries(SAMPLE_RESUME_TEXT.split("EXPERIENCE")[1].split("EDUCATION")[0])
    tailored = next(b for b in content["sections"] if b["heading"] == "Experience")["entries"]
    assert len(tailored) == len(original)
    for orig, new in zip(original, tailored):
        assert new["header"] == orig["header"]
        assert sorted(new["bullets"]) == sorted(orig["bullets"])  # same facts, new order
    assert tailored[0]["bullets"] != original[0]["bullets"]


def test_render_pdf_docx_and_cover_letter(tmp_path):
    profile = normalize_profile(SAMPLE_PROFILE)
    content = plan_tailored_content(SAMPLE_RESUME_TEXT, profile, DEMO_JOBS[0])
    pdf = render_resume_pdf(content, tmp_path / "resume.pdf")
    docx = render_resume_docx(content, tmp_path / "resume.docx")
    cover = render_cover_letter_pdf(content["cover_letter"], content["name"], tmp_path / "cover.pdf")
    for f in (pdf, docx, cover):
        assert f.exists() and f.stat().st_size > 1500
    from pypdf import PdfReader

    text = "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf)).pages)
    assert "Aarav Sharma" in text and "Indigo Cloud" in text and "FastAPI" in text
    cover_text = "\n".join(p.extract_text() or "" for p in PdfReader(str(cover)).pages)
    assert "Nimbus Cloud" in cover_text


def test_sample_resume_pdf_roundtrip_parses_cleanly(tmp_path):
    profile = normalize_profile(SAMPLE_PROFILE)
    pdf = sample_resume_pdf_from_text(SAMPLE_RESUME_TEXT, profile, tmp_path / "sample.pdf")
    text = extract_text(pdf.read_bytes(), "sample.pdf")
    parsed = parse_resume(text)
    assert parsed["name"] == "Aarav Sharma"
    assert parsed["email"] == "aarav.sharma@example.com"
    assert "linkedin.com/in/aaravsharma" in parsed["links"]["linkedin"]
    assert 5.0 <= parsed["years_experience"] <= 5.6
    assert "python" in parsed["skills"] and "fastapi" in parsed["skills"]


def test_validate_ai_content_rejects_invented_skills():
    profile = normalize_profile(SAMPLE_PROFILE)
    content = plan_tailored_content(SAMPLE_RESUME_TEXT, profile, DEMO_JOBS[0])
    resume_skills = set(skills.extract_skills(SAMPLE_RESUME_TEXT))
    exp = next(b for b in content["sections"] if b["heading"] == "Experience")["entries"]
    good = {
        "summary": "Backend engineer focused on Python, FastAPI and Kafka systems, with five years of experience.",
        "bullets": [{"header": e["header"], "bullets": list(e["bullets"])} for e in exp],
        "cover_letter": "Dear Nimbus Cloud Hiring Team,\n\nI am excited to apply for the Senior Backend Engineer role. My work with Python, FastAPI and Kafka maps closely to your needs.\n\nSincerely,\nAarav Sharma",
    }
    merged = validate_ai_content(good, content, resume_skills)
    assert merged is not None and merged["source"] == "ai"
    assert merged["summary"] == good["summary"]
    bad = dict(good)
    bad["summary"] = "Staff engineer with deep Kubernetes, Terraform, GraphQL and PyTorch expertise who scaled teams to 200."
    assert validate_ai_content(bad, content, resume_skills) is None
    assert validate_ai_content({"summary": "x"}, content, resume_skills) is None
    assert validate_ai_content({**good, "cover_letter": "short"}, content, resume_skills) is None
