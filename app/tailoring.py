"""Resume tailoring + ATS-friendly rendering.

Tailoring is extractive by default: it re-orders and re-emphasises facts that are
already in the resume and never invents skills or experience. An optional LLM pass
(see ``llm.py``) may rewrite wording, but its output is validated against the same
"no new skills" rule and falls back to this deterministic plan on any problem.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from . import skills as skills_mod
from .matching import compute_match
from .resume_parser import (
    DATE_RANGE_RE,
    estimate_years_experience,
    extract_contact,
    parse_entries,
    parse_resume,
    parsed_display_name,
    split_sections,
)
from .textutil import STOPWORDS, one_line, tokenize, truncate

SECTION_TITLES = {
    "summary": "Professional Summary",
    "skills": "Core Skills",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "certifications": "Certifications",
    "awards": "Awards & Achievements",
    "additional": "Additional Information",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _years_phrase(years: float | None) -> str:
    if years is None or years <= 0:
        return ""
    if years < 1:
        return "hands-on experience"
    return f"{int(years)}+ years of experience"


def _job_keywords(job: dict) -> set[str]:
    text = " ".join(str(x or "") for x in (job.get("title"), job.get("description"), " ".join(job.get("tags") or [])))
    return {t for t in tokenize(text) if len(t) > 2 and t not in STOPWORDS}


def _job_skill_keys(job: dict) -> set[str]:
    text = " ".join(str(x or "") for x in (job.get("title"), job.get("description"), " ".join(job.get("tags") or [])))
    return set(skills_mod.extract_skills(text).keys())


def _bullet_relevance(bullet: str, job_kw: set[str], job_skills: set[str], matched: set[str]) -> float:
    toks = set(tokenize(bullet))
    score = float(len(toks & job_kw))
    b_skills = set(skills_mod.extract_skills(bullet).keys())
    score += 2.5 * len(b_skills & job_skills)
    score += 1.5 * len(b_skills & matched)
    if re.search(r"\d", bullet):
        score += 0.75  # quantified impact reads better at the top of a role
    return score


def _reorder_bullets(bullets: list[str], job_kw: set[str], job_skills: set[str], matched: set[str]) -> list[str]:
    indexed = [(i, b, _bullet_relevance(b, job_kw, job_skills, matched)) for i, b in enumerate(bullets)]
    indexed.sort(key=lambda x: (-x[2], x[0]))
    return [b for _, b, _ in indexed]


def _ordered_skills(parsed: dict, profile: dict, matched_keys: list[str]) -> tuple[list[str], list[str]]:
    """Return ``(canonical_keys, display_labels)`` with matched skills first."""
    available: list[str] = []
    for k in matched_keys:
        if k not in available:
            available.append(k)
    for raw in parsed.get("raw_skills", []) or []:
        key = skills_mod.canonicalize(raw)
        if key and key not in available:
            available.append(key)
    for key in parsed.get("skills", []) or []:
        if key not in available:
            available.append(key)
    for raw in profile.get("skills", []) or []:
        key = skills_mod.canonicalize(raw)
        if key and key not in available:
            available.append(key)
    # Put genuinely matched job skills first, then the rest in resume order.
    head = [k for k in matched_keys if k in available]
    tail = [k for k in available if k not in head]
    ordered = (head + tail)[:24]
    labels = [skills_mod.label(k) for k in ordered]
    # Preserve a few free-form skills from the resume that aren't in the catalogue.
    blocked = {"languages", "backend", "frontend", "cloud", "data", "tools", "devops", "messaging"}
    for raw in parsed.get("raw_skills", []) or []:
        low = raw.lower()
        if (
            2 <= len(raw) <= 28
            and skills_mod.canonicalize(raw) is None
            and raw not in labels
            and ":" not in raw and "&" not in raw and "(" not in raw and ")" not in raw
            and low not in blocked
            and any(ch.isalpha() for ch in raw)
        ):
            if len(labels) < 28:
                labels.append(raw)
    return ordered, labels


def _lower_first(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    # Don't decapitalise acronyms (AWS, REST, CI/CD ...)
    first_word = re.split(r"\s+", text)[0]
    if len(first_word) > 1 and first_word.isupper():
        return text
    return text[0].lower() + text[1:]


def _ensure_period(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    return text if text[-1] in ".!?" else text + "."


def _human_join(items: list[str], conj: str = "and") -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} {conj} {items[1]}"
    return ", ".join(items[:-1]) + f", {conj} " + items[-1]


# ---------------------------------------------------------------------------
# Content planning
# ---------------------------------------------------------------------------


def _experience_entries_split(text: str) -> list[dict]:
    return parse_entries(text)


def _relevant_bullets(entries: list[dict], job_kw: set[str], job_skills: set[str], matched: set[str], limit: int = 3) -> list[str]:
    pool: list[tuple[float, int, str]] = []
    order = 0
    for e in entries:
        for b in e.get("bullets", []):
            score = _bullet_relevance(b, job_kw, job_skills, matched)
            pool.append((score, order, b))
            order += 1
    pool.sort(key=lambda x: (-x[0], x[1]))
    out = []
    for _, _, b in pool:
        clean = one_line(b)
        if 35 <= len(clean) <= 230 and clean not in out:
            out.append(clean)
        if len(out) >= limit:
            break
    return out


def build_cover_letter(profile: dict, job: dict, parsed: dict | None = None, match: dict | None = None) -> str:
    parsed = parsed or {}
    job = job or {}
    profile = profile or {}
    match = match or {}
    title = job.get("title") or "the open role"
    company = job.get("company") or "your team"
    name = profile.get("full_name") or parsed_display_name(parsed) or "Candidate"
    years = profile.get("years_experience")
    if years is None:
        years = parsed.get("years_experience")
    role = profile.get("current_title") or profile.get("headline") or ""
    matched = [m["label"] for m in (match.get("matched_skills") or [])][:6]
    if len(matched) < 3:
        extra = [skills_mod.label(k) for k in parsed.get("skills", []) if skills_mod.label(k) not in matched]
        matched = (matched + extra)[:5]
    intro_subject = role or "professional"
    years_phrase = _years_phrase(years)
    if years_phrase == "hands-on experience":
        intro = f"I bring {years_phrase} in {_human_join(matched[:3]) or 'this field'}."
    elif years_phrase:
        intro = f"I am a {intro_subject} with {years_phrase}, with a focus on {_human_join(matched[:3]) or 'building reliable software'}."
    else:
        intro = f"I am a {intro_subject} with hands-on experience in {_human_join(matched[:3]) or 'this field'}."

    # Pull the most job-relevant experience bullets from the resume.
    entries = parsed.get("_entries") or []
    job_kw = _job_keywords(job)
    job_sk = _job_skill_keys(job)
    matched_keys = {m["key"] for m in (match.get("matched_skills") or [])}
    bullets = _relevant_bullets(entries, job_kw, job_sk, matched_keys, limit=2)
    body_bits = []
    current_company = profile.get("current_company")
    if bullets:
        lead = f"Most recently, at {current_company}, I" if current_company else "In my recent work, I"
        body_bits.append(f"{lead} {_lower_first(_ensure_period(bullets[0]))}")
        if len(bullets) > 1:
            body_bits.append(f"I also {_lower_first(_ensure_period(bullets[1]))}")
    elif profile.get("summary"):
        body_bits.append(_ensure_period(profile["summary"]))

    job_skills_matched = [m["label"] for m in (match.get("matched_skills") or [])][:4]
    if job_skills_matched:
        align = (
            f"The {title} role's emphasis on {_human_join(job_skills_matched)} lines up closely with the work I do every day. "
            f"I would welcome the opportunity to bring that experience to {company} and contribute to your team from day one."
        )
    else:
        align = (
            f"I am excited by the scope of the {title} role at {company} and would welcome the opportunity to contribute. "
            "My background and approach align well with what you have described."
        )

    contact_bits = [x for x in (profile.get("email") or parsed.get("email"), profile.get("phone") or parsed.get("phone"), profile.get("linkedin_url") or (parsed.get("links") or {}).get("linkedin")) if x]
    greeting = f"Dear {company} Hiring Team," if company and company != "your team" else "Dear Hiring Manager,"
    letter = "\n\n".join(
        [
            greeting,
            f"I am writing to apply for the {title} role at {company}. {intro}",
            " ".join(body_bits) if body_bits else "",
            align,
            "Thank you for your time and consideration. I look forward to the possibility of speaking with you about how I can contribute.",
            "Sincerely,\n" + name + ("\n" + " | ".join(contact_bits) if contact_bits else ""),
        ]
    )
    # Collapse empty paragraphs and keep it to a crisp one-pager.
    letter = re.sub(r"\n{3,}", "\n\n", letter).strip()
    return truncate(letter, 2600)


def plan_tailored_content(resume_text: str, profile: dict, job: dict, *, parsed: dict | None = None, match: dict | None = None) -> dict:
    """Build a tailored resume/cover-letter plan using only facts in the resume."""
    profile = profile or {}
    job = job or {}
    parsed = parsed or parse_resume(resume_text)
    match = match or compute_match(profile, resume_text, job)
    preamble, sections, order = split_sections(resume_text)
    contact = extract_contact(resume_text, preamble)

    matched_keys = [m["key"] for m in (match.get("matched_skills") or [])]
    ordered_keys, skill_labels = _ordered_skills(parsed, profile, matched_keys)
    job_kw = _job_keywords(job)
    job_sk = _job_skill_keys(job)
    matched_set = set(matched_keys)

    experience_entries = _experience_entries_split(sections.get("experience", "")) if sections.get("experience") else []
    for e in experience_entries:
        e["bullets"] = _reorder_bullets(e["bullets"], job_kw, job_sk, matched_set)
    project_entries = _experience_entries_split(sections.get("projects", "")) if sections.get("projects") else []
    for e in project_entries:
        e["bullets"] = _reorder_bullets(e["bullets"], job_kw, job_sk, matched_set)

    # --- Summary -----------------------------------------------------------
    years = profile.get("years_experience")
    if years is None:
        years = parsed.get("years_experience")
    role = profile.get("current_title") or profile.get("headline") or ""
    skills_for_summary = [skills_mod.label(k) for k in matched_keys[:5]]
    if len(skills_for_summary) < 2:
        for k in ordered_keys:
            lab = skills_mod.label(k)
            if lab not in skills_for_summary:
                skills_for_summary.append(lab)
        skills_for_summary = skills_for_summary[:3]
    years_phrase = _years_phrase(years)
    existing_summary = one_line(sections.get("summary") or profile.get("summary") or "")
    if existing_summary:
        # Keep the candidate's own summary; add one focused line tying it to this role.
        if skills_for_summary and job.get("title"):
            focus = f"Targeting the {job['title']} role, with hands-on experience in {_human_join(skills_for_summary[:3])}."
        elif job.get("title"):
            focus = f"Targeting the {job['title']} role."
        else:
            focus = ""
        summary = (focus + " " + existing_summary).strip() if focus else existing_summary
    else:
        if role and years_phrase and years_phrase != "hands-on experience":
            opening = f"{role} with {years_phrase}"
        elif role and years_phrase == "hands-on experience":
            opening = f"{role} with hands-on experience"
        elif years_phrase and years_phrase != "hands-on experience":
            opening = f"Professional with {years_phrase}"
        elif role:
            opening = role
        else:
            opening = ""
        if skills_for_summary:
            opening = (opening + f" and hands-on strength in {_human_join(skills_for_summary[:3])}").strip() if opening else f"Hands-on experience with {_human_join(skills_for_summary[:3])}"
        if opening:
            opening += "."
        summary = opening
    summary = truncate(summary, 750)

    # --- Section blocks -----------------------------------------------------
    blocks: list[dict] = []
    if summary:
        blocks.append({"heading": SECTION_TITLES["summary"], "type": "paragraphs", "items": [summary]})
    if skill_labels:
        blocks.append({"heading": SECTION_TITLES["skills"], "type": "skills", "items": skill_labels})
    if experience_entries:
        blocks.append({"heading": SECTION_TITLES["experience"], "type": "entries", "entries": experience_entries})
    if project_entries:
        blocks.append({"heading": SECTION_TITLES["projects"], "type": "entries", "entries": project_entries})
    for sec in ("education", "certifications", "awards", "additional"):
        body = sections.get(sec, "")
        if not body.strip():
            continue
        items = [one_line(ln.lstrip("•*-–— ")) for ln in body.splitlines() if ln.strip()]
        items = [i for i in items if i]
        if items:
            blocks.append({"heading": SECTION_TITLES[sec], "type": "paragraphs", "items": items})
    # If the resume had no recognised sections at all, keep its text so nothing is lost.
    if not blocks and resume_text.strip():
        blocks.append(
            {
                "heading": "Resume",
                "type": "paragraphs",
                "items": [p.strip() for p in re.split(r"\n\s*\n", resume_text) if p.strip()][:30],
            }
        )

    name = profile.get("full_name") or parsed_display_name(parsed) or "Candidate"
    contact_line_bits = [
        profile.get("email") or contact.get("email") or "",
        profile.get("phone") or contact.get("phone") or "",
        profile.get("location") or contact.get("location") or "",
    ]
    links = []
    for val in (
        profile.get("linkedin_url") or contact.get("linkedin"),
        profile.get("github_url") or contact.get("github"),
        profile.get("portfolio_url") or contact.get("website"),
    ):
        if val and val not in links:
            links.append(val)
    contact_list = [b for b in contact_line_bits if b] + links

    content = {
        "name": name,
        "headline": job.get("title") or "",
        "contact": contact_list,
        "summary": summary,
        "skills": skill_labels,
        "skill_keys": ordered_keys,
        "sections": blocks,
        "matched_skills": [m["label"] for m in (match.get("matched_skills") or [])],
        "missing_skills": [m["label"] for m in (match.get("missing_skills") or [])],
        "source": "deterministic",
    }

    # Cover letter uses parsed entries; attach privately for the helper, then strip.
    parsed_for_letter = dict(parsed)
    parsed_for_letter["_entries"] = experience_entries or project_entries
    content["cover_letter"] = build_cover_letter(profile, job, parsed_for_letter, match)
    return content


def validate_ai_content(ai: dict, base_content: dict, resume_skills: set[str]) -> dict | None:
    """Validate an LLM rewrite before using it.

    Returns a merged content dict, or ``None`` if the rewrite invents skills or is
    malformed. Only ``summary``, experience bullets and ``cover_letter`` may change.
    """
    if not isinstance(ai, dict):
        return None
    summary = ai.get("summary")
    bullets = ai.get("bullets")  # list of {header?, bullets:[...]} aligned with experience section
    cover_letter = ai.get("cover_letter")
    if not isinstance(summary, str) or not (20 <= len(summary.strip()) <= 900):
        return None
    if not isinstance(cover_letter, str) or not (80 <= len(cover_letter.strip()) <= 3200):
        return None
    # No skill that isn't in the original resume may appear.
    for text in [summary, cover_letter] + ([b for grp in bullets for b in (grp.get("bullets") or [])] if isinstance(bullets, list) else []):
        if not isinstance(text, str):
            return None
        found = set(skills_mod.extract_skills(text).keys())
        if not found <= resume_skills:
            return None
    content = {k: v for k, v in base_content.items()}
    content["summary"] = summary.strip()
    content["cover_letter"] = cover_letter.strip()
    content["source"] = "ai"
    # Update summary block text
    for block in content["sections"]:
        if block["heading"] == SECTION_TITLES["summary"]:
            block["items"] = [content["summary"]]
            break
    # Rewrite experience bullets only when the number of entries matches exactly.
    if isinstance(bullets, list):
        for block in content["sections"]:
            if block["heading"] == SECTION_TITLES["experience"] and len(bullets) == len(block["entries"]):
                for orig, new in zip(block["entries"], bullets):
                    if not isinstance(new, dict):
                        return None
                    new_bullets = new.get("bullets")
                    if not isinstance(new_bullets, list) or not new_bullets or not all(isinstance(b, str) and 5 <= len(b) <= 600 for b in new_bullets):
                        return None
                    orig["bullets"] = [b.strip() for b in new_bullets]
    return content


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _pdf_styles():
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    base = getSampleStyleSheet()
    accent = colors.HexColor("#1e3a8a")
    text = colors.HexColor("#1f2937")
    muted = colors.HexColor("#4b5563")
    styles = {
        "name": ParagraphStyle("Name", parent=base["Title"], fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=text, spaceAfter=2, alignment=0),
        "headline": ParagraphStyle("Headline", parent=base["Normal"], fontName="Helvetica", fontSize=10.5, leading=14, textColor=accent, spaceAfter=3),
        "contact": ParagraphStyle("Contact", parent=base["Normal"], fontName="Helvetica", fontSize=8.8, leading=12, textColor=muted, spaceAfter=6),
        "section": ParagraphStyle("Section", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=accent, spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("Body", parent=base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13.4, textColor=text, spaceAfter=4),
        "entry_header": ParagraphStyle("EntryHeader", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.6, leading=13, textColor=text, spaceBefore=4, spaceAfter=2),
        "bullet": ParagraphStyle("Bullet", parent=base["Normal"], fontName="Helvetica", fontSize=9.3, leading=13, textColor=text, leftIndent=12, firstLineIndent=-8, spaceAfter=2.2),
        "skills": ParagraphStyle("Skills", parent=base["Normal"], fontName="Helvetica", fontSize=9.3, leading=13.4, textColor=text, spaceAfter=3),
    }
    return styles, accent, colors


def render_resume_pdf(content: dict, path: Path | str, *, title: str | None = None) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    styles, accent, _ = _pdf_styles()
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=17 * mm,
        rightMargin=17 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title or f"{content.get('name', 'Resume')} — Resume",
        author=content.get("name", ""),
    )
    story = []
    story.append(Paragraph(xml_escape(content.get("name") or "Candidate"), styles["name"]))
    story.append(Spacer(1, 6))
    if content.get("headline"):
        story.append(Paragraph(xml_escape(content["headline"]), styles["headline"]))
        story.append(Spacer(1, 3))
    if content.get("contact"):
        story.append(Paragraph(xml_escape(" | ".join(content["contact"])), styles["contact"]))
        story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=1.1, color=accent, spaceBefore=1, spaceAfter=2))

    for block in content.get("sections", []):
        story.append(Paragraph(xml_escape(block.get("heading", "").upper()), styles["section"]))
        story.append(HRFlowable(width="100%", thickness=0.5, color=accent, spaceBefore=0, spaceAfter=5))
        btype = block.get("type")
        if btype == "entries":
            for entry in block.get("entries", []):
                if entry.get("header"):
                    story.append(Paragraph(xml_escape(entry["header"]), styles["entry_header"]))
                for bullet in entry.get("bullets", []):
                    story.append(Paragraph("• " + xml_escape(bullet), styles["bullet"]))
                story.append(Spacer(1, 2))
        elif btype == "skills":
            story.append(Paragraph(xml_escape(" • ".join(block.get("items", []))), styles["skills"]))
        else:
            for item in block.get("items", []):
                story.append(Paragraph(xml_escape(item), styles["body"]))
    doc.build(story)
    return path


def render_resume_docx(content: dict, path: Path | str) -> Path:
    from docx import Document
    from docx.shared import Pt, RGBColor

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    for section in doc.sections:
        section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Pt(42)

    doc.add_heading(content.get("name") or "Candidate", level=0)
    if content.get("headline"):
        p = doc.add_paragraph()
        run = p.add_run(content["headline"])
        run.bold = True
        run.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
    if content.get("contact"):
        doc.add_paragraph(" | ".join(content["contact"]))
    for block in content.get("sections", []):
        doc.add_heading(block.get("heading", ""), level=1)
        btype = block.get("type")
        if btype == "entries":
            for entry in block.get("entries", []):
                if entry.get("header"):
                    p = doc.add_paragraph()
                    p.add_run(entry["header"]).bold = True
                for bullet in entry.get("bullets", []):
                    doc.add_paragraph(bullet, style="List Bullet")
        elif btype == "skills":
            doc.add_paragraph(" • ".join(block.get("items", [])))
        else:
            for item in block.get("items", []):
                doc.add_paragraph(item)
    doc.save(str(path))
    return path


def render_cover_letter_pdf(letter_text: str, name: str, path: Path | str) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    base = getSampleStyleSheet()
    body = ParagraphStyle("CoverBody", parent=base["Normal"], fontName="Helvetica", fontSize=10.2, leading=14.6, spaceAfter=8)
    doc = SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm, bottomMargin=20 * mm,
        title=f"Cover Letter — {name}", author=name,
    )
    story = []
    for para in re.split(r"\n\s*\n", letter_text.strip()):
        lines = para.split("\n")
        for i, line in enumerate(lines):
            story.append(Paragraph(xml_escape(line), body))
        story.append(Spacer(1, 4))
    doc.build(story)
    return path


# ---------------------------------------------------------------------------
# Plain resume PDF helper (for the quickstart sample resume)
# ---------------------------------------------------------------------------


def sample_resume_pdf_from_text(resume_text: str, profile: dict, path: Path | str) -> Path:
    """Render a parsed plain-text resume as a clean PDF (no job targeting)."""
    parsed = parse_resume(resume_text)
    content = plan_tailored_content(
        resume_text,
        profile,
        {"title": "", "company": "", "description": "", "tags": []},
        parsed=parsed,
        match={"matched_skills": [], "missing_skills": []},
    )
    return render_resume_pdf(content, path, title=f"{content.get('name', 'Resume')} — Resume")
