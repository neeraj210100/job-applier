"""Resume text extraction and heuristic parsing (PDF, DOCX, TXT/MD)."""

from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path

from . import skills as skills_mod
from .textutil import keywords, normalize_ws, one_line, truncate

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

MAX_RESUME_CHARS = 120_000  # keep DB rows bounded; real resumes are far smaller

# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------


class ResumeParseError(ValueError):
    pass


def extract_text(data: bytes, filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeParseError("Unsupported file type. Upload a PDF, DOCX, TXT or MD resume.")
    if not data:
        raise ResumeParseError("The uploaded file is empty.")
    try:
        if ext == ".pdf":
            text = _extract_pdf(data)
        elif ext == ".docx":
            text = _extract_docx(data)
        else:
            text = data.decode("utf-8", errors="ignore")
    except ResumeParseError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ResumeParseError(f"Could not read the resume: {exc}") from exc
    text = normalize_ws(text)
    # Some PDF font maps emit stray control bytes for bullet glyphs.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    if len(text) < 40 or len(re.findall(r"[A-Za-z]", text)) < 20:
        raise ResumeParseError(
            "No readable text found in the file. If it is a scanned PDF, export it with selectable text first."
        )
    return text[:MAX_RESUME_CHARS]


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise ResumeParseError("The PDF is password protected. Remove the password and upload again.") from exc
    parts = []
    for page in reader.pages[:20]:
        parts.append(page.extract_text() or "")
    return "\n".join(parts)


def _extract_docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts: list[str] = []
    for para in doc.paragraphs:
        parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Section splitting
# ---------------------------------------------------------------------------

HEADING_MAP: dict[str, str] = {}
for _canon, _names in {
    "summary": [
        "summary", "professional summary", "career summary", "executive summary", "profile",
        "professional profile", "personal profile", "objective", "career objective", "about",
        "about me", "overview", "snapshot",
    ],
    "skills": [
        "skills", "technical skills", "core skills", "key skills", "skills & tools", "skills and tools",
        "technical proficiencies", "proficiencies", "competencies", "core competencies", "technologies",
        "tech stack", "technical stack", "tools & technologies", "tools and technologies", "expertise",
    ],
    "experience": [
        "experience", "work experience", "professional experience", "employment history", "work history",
        "career history", "relevant experience", "professional background", "employment", "internships",
        "internship experience",
    ],
    "education": ["education", "academic background", "academics", "qualifications", "academic qualifications", "education & training"],
    "projects": ["projects", "personal projects", "key projects", "selected projects", "academic projects", "side projects", "portfolio"],
    "certifications": ["certifications", "certification", "certificates", "licenses", "licenses & certifications", "courses", "training"],
    "awards": ["awards", "achievements", "honors", "honors & awards", "honours", "accomplishments", "awards & achievements"],
    "additional": [
        "additional information", "additional", "interests", "languages", "volunteer experience", "volunteering",
        "publications", "references", "activities", "extracurricular activities", "leadership activities",
    ],
}.items():
    for _n in _names:
        HEADING_MAP[_n] = _canon

DATE_RANGE_RE = re.compile(
    r"(?P<start>(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s*,?\s*\d{4}|\d{1,2}/\d{4}|\d{4})"
    r"\s*(?:-|–|—|to)\s*"
    r"(?P<end>(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s*,?\s*\d{4}|\d{1,2}/\d{4}|\d{4}|"
    r"present|current|now|ongoing)",
    re.IGNORECASE,
)

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _canonical_heading(line: str) -> str | None:
    raw = line.strip()
    if not raw or len(raw) > 70:
        return None
    cleaned = re.sub(r"^[#*\-\s_]+", "", raw)
    cleaned = re.sub(r"[:：\-\s_]+$", "", cleaned).strip()
    if not cleaned:
        return None
    low = re.sub(r"\s+", " ", cleaned.lower())
    if low in HEADING_MAP:
        return HEADING_MAP[low]
    alt = low.replace("&", "and")
    alt = re.sub(r"\s+", " ", alt)
    if alt in HEADING_MAP:
        return HEADING_MAP[alt]
    return None


def split_sections(text: str) -> tuple[list[str], dict[str, str], list[str]]:
    """Split resume text into preamble lines and canonical sections.

    Returns ``(preamble_lines, sections, order)``. Section detection is deliberately
    conservative: only short, known heading lines start a new section.
    """
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    preamble: list[str] = []
    sections: dict[str, list[str]] = {}
    order: list[str] = []
    current: str | None = None
    for line in lines:
        heading = _canonical_heading(line)
        if heading:
            current = heading
            if heading not in sections:
                sections[heading] = []
                order.append(heading)
            continue
        if current is None:
            preamble.append(line)
        else:
            sections[current].append(line)
    return preamble, {k: "\n".join(v).strip() for k, v in sections.items()}, order


def _clean_url(url: str) -> str:
    url = url.rstrip(".,;)|]")
    if url and not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    return url


def extract_contact(text: str, preamble_lines: list[str] | None = None) -> dict:
    head = "\n".join((preamble_lines or [])[:12]) or "\n".join(text.splitlines()[:12])
    email_m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    email = email_m.group(0).rstrip(".") if email_m else ""
    phone = ""
    phone_m = re.search(r"(?:\+\d{1,3}[\s\-.]?)?(?:\(?\d{2,5}\)?[\s\-.]?){2,4}\d{2,4}", head)
    if phone_m:
        candidate = phone_m.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        if 8 <= len(digits) <= 15:
            phone = re.sub(r"\s+", " ", candidate)
    elif re.search(r"\b\d{10}\b", text):
        phone = re.search(r"\b\d{10}\b", text).group(0)  # type: ignore[union-attr]

    # Strip email addresses first so a domain like "name@example.com" is never read as a website.
    url_source = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", " ", "\n".join(text.splitlines()[:25]))
    all_urls = re.findall(r"(?:https?://)?(?:www\.)?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?:/[^\s|,;)]*)?", url_source)
    linkedin = github = website = ""
    ignored_hosts = ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "protonmail.com", "icloud.com")
    for u in all_urls:
        low = u.lower()
        if any(h in low for h in ignored_hosts) and not low.startswith(("http", "www.")):
            continue
        if "linkedin.com" in low and not linkedin:
            linkedin = _clean_url(u)
        elif "github.com" in low and not github:
            github = _clean_url(u)
        elif re.match(r"^(https?://|www\.)", low) and not website:
            website = _clean_url(u)
        elif "." in low and " " not in low and not website and not low.endswith((".pdf", ".docx")):
            website = _clean_url(u)

    location = ""
    for seg in re.split(r"[|•·\n]", head):
        seg = seg.strip(" ,-")
        if not seg or "@" in seg or "http" in seg or "linkedin" in seg.lower() or "github" in seg.lower():
            continue
        if re.search(r"\d{4,}", re.sub(r"[^\d]", "", seg)) and not re.search(r"[A-Za-z]{3,}", seg):
            continue
        if re.match(r"^[A-Za-z .'-]{2,}(?:,\s*[A-Za-z .'-]{2,}){1,2}$", seg) and len(seg) <= 60:
            location = seg
            break

    name = ""
    for line in (preamble_lines or [])[:6]:
        cand = line.strip(" -|•")
        if not cand or len(cand) > 55:
            continue
        low = cand.lower()
        if "@" in cand or "http" in low or "linkedin" in low or "github" in low or re.search(r"\d{3,}", cand):
            continue
        words = cand.split()
        if 1 <= len(words) <= 5 and re.search(r"[A-Za-z]{2,}", cand) and not re.search(r"(resume|curriculum vitae|cv)$", low):
            if "," in cand and len(words) > 1:
                continue
            name = cand
            break
    return {"name": name, "email": email, "phone": phone, "linkedin": linkedin, "github": github, "website": website, "location": location}


# ---------------------------------------------------------------------------
# Experience
# ---------------------------------------------------------------------------


def _parse_date_token(token: str, *, end: bool = False) -> tuple[int, int] | None:
    tok = token.strip().lower().replace(".", "")
    if not tok:
        return None
    if tok in {"present", "current", "now", "ongoing"}:
        today = date.today()
        return today.year, today.month
    m = re.match(r"^([a-z]+)\s*,?\s*(\d{4})$", tok)
    if m and m.group(1)[:3] in _MONTHS:
        return int(m.group(2)), _MONTHS[m.group(1)[:3]]
    m = re.match(r"^(\d{1,2})/(\d{4})$", tok)
    if m:
        month = max(1, min(12, int(m.group(1))))
        return int(m.group(2)), month
    m = re.match(r"^(\d{4})$", tok)
    if m:
        return int(m.group(1)), (12 if end else 1)
    return None


def estimate_years_experience(text: str, experience_text: str | None = None) -> float | None:
    source = experience_text if experience_text and DATE_RANGE_RE.search(experience_text) else text
    intervals: list[tuple[int, int]] = []
    today = date.today()
    now_idx = today.year * 12 + (today.month - 1)
    for m in DATE_RANGE_RE.finditer(source or ""):
        start = _parse_date_token(m.group("start"))
        end = _parse_date_token(m.group("end"), end=True)
        if not start or not end:
            continue
        s = start[0] * 12 + (start[1] - 1)
        e = end[0] * 12 + (end[1] - 1)
        if e < s:
            continue
        if e > now_idx + 12:  # ignore future education ranges / typos
            continue
        intervals.append((s, e))
    if not intervals:
        return None
    intervals.sort()
    merged: list[list[int]] = []
    for s, e in intervals:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    months = sum(e - s for s, e in merged) + (1 if merged else 0)
    if months <= 0:
        return None
    years = months / 12.0
    if years > 45:
        return None
    return round(years, 1)


_BULLET_RE = re.compile(r"^\s*(?:[•●▪◦‣·●○◆◇■□➢➤✓✔]|[-*–—]|\d{1,2}[.)])\s+")


def _strip_bullet(line: str) -> str:
    return _BULLET_RE.sub("", line, count=1).strip()


def parse_entries(section_text: str) -> list[dict]:
    """Parse an experience/projects section into ``[{header, bullets}]`` blocks."""
    text = (section_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    raw_lines = [ln.strip() for ln in text.split("\n")]
    lines = [ln for ln in raw_lines if ln]
    if not lines:
        return []

    has_bullets = any(_BULLET_RE.match(ln) for ln in lines)
    date_header_idx = [
        i for i, ln in enumerate(lines)
        if DATE_RANGE_RE.search(ln) and not _BULLET_RE.match(ln) and len(ln) <= 170
    ]

    entries: list[dict] = []

    if date_header_idx and len(date_header_idx) >= 1 and (len(date_header_idx) > 1 or has_bullets):
        # Line-oriented: each line containing a date range starts a new role header.
        starts = set(date_header_idx)
        current_header: list[str] = []
        bullets: list[str] = []

        def flush() -> None:
            nonlocal current_header, bullets
            if current_header or bullets:
                entries.append({"header": " | ".join(h for h in current_header if h), "bullets": [b for b in bullets if b]})
            current_header, bullets = [], []

        for i, ln in enumerate(lines):
            if i in starts:
                if bullets or (current_header and len(current_header) >= 2):
                    flush()
                current_header.append(ln)
                continue
            if _BULLET_RE.match(ln):
                bullets.append(_strip_bullet(ln))
                continue
            # Non-bullet line: continuation of header while no bullets yet, otherwise a bullet.
            if not bullets and len(current_header) < 2 and len(ln) <= 90 and not re.search(r"[.!?]$", ln):
                current_header.append(ln)
            elif bullets:
                # wrapped continuation of the previous bullet, or a separate bullet
                if bullets and len(ln) <= 100 and not re.search(r"[.!?]$", ln) and not re.match(r"^[A-Z][a-z]+ ", ln):
                    bullets[-1] = (bullets[-1] + " " + ln).strip()
                else:
                    bullets.append(ln)
            else:
                bullets.append(ln)
        flush()
        return [e for e in entries if e["bullets"] or e["header"]]

    # Paragraph-oriented: blank-line separated blocks (or whole text as one block)
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    if len(blocks) == 1 and has_bullets:
        # split before the first bullet only
        blocks = [text]
    for block in blocks:
        blines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not blines:
            continue
        header_lines: list[str] = []
        bullets: list[str] = []
        seen_bullet = False
        for ln in blines:
            if _BULLET_RE.match(ln):
                seen_bullet = True
                bullets.append(_strip_bullet(ln))
            elif not seen_bullet and len(header_lines) < 2 and len(ln) <= 120:
                header_lines.append(ln)
            elif not seen_bullet and not header_lines and len(blines) == 1:
                header_lines.append(ln)
            else:
                seen_bullet = True
                if bullets and not re.search(r"[.!?]$", ln) and len(ln) <= 100:
                    bullets[-1] = (bullets[-1] + " " + ln).strip()
                else:
                    bullets.append(ln)
        if not bullets and header_lines:
            # A plain paragraph (e.g. project description) becomes a header + body split.
            if len(header_lines) >= 2:
                entries.append({"header": header_lines[0], "bullets": [" ".join(header_lines[1:])]})
            else:
                entries.append({"header": "", "bullets": header_lines})
        else:
            entries.append({"header": " | ".join(header_lines), "bullets": bullets})
    return [e for e in entries if e["bullets"] or e["header"]]


# ---------------------------------------------------------------------------
# Top-level parsing
# ---------------------------------------------------------------------------


def parse_resume(text: str) -> dict:
    text = normalize_ws(text)
    preamble, sections, order = split_sections(text)
    contact = extract_contact(text, preamble)
    skill_counts = skills_mod.extract_skills(text)
    # Pull ordered skill words from the skills section as a display list.
    skill_section = sections.get("skills", "")
    raw_skill_items: list[str] = []
    if skill_section:
        normalized_skill_lines = []
        for line in skill_section.splitlines():
            # "Languages: Python, SQL" -> "Python, SQL"; "Cloud & DevOps: AWS, ..." -> "AWS, ..."
            normalized_skill_lines.append(re.sub(r"^[^:\n]{2,40}:\s*", "", line.strip()))
        for chunk in re.split(r"[\n,;|•●▪]+", "\n".join(normalized_skill_lines)):
            item = one_line(chunk.strip(" -–—*")).strip("()")
            if not (1 <= len(item) <= 40):
                continue
            low = item.lower()
            if low.startswith(("skills", "tools", "languages", "technologies")):
                continue
            if ":" in item or "&" in item or item.count("(") != item.count(")"):
                continue  # category labels and grouped tool lists add noise, not signal
            if item not in raw_skill_items:
                raw_skill_items.append(item)
    years = estimate_years_experience(text, sections.get("experience", ""))
    summary = sections.get("summary", "")
    return {
        "contact": contact,
        "name": contact.get("name", ""),
        "email": contact.get("email", ""),
        "phone": contact.get("phone", ""),
        "links": {
            "linkedin": contact.get("linkedin", ""),
            "github": contact.get("github", ""),
            "website": contact.get("website", ""),
        },
        "skills": sorted(skill_counts.keys()),
        "skill_counts": skill_counts,
        "raw_skills": raw_skill_items[:40],
        "years_experience": years,
        "top_keywords": [{"term": t, "count": c} for t, c in keywords(text, 25)],
        "sections_present": order,
        "summary_excerpt": truncate(summary or text, 400),
        "word_count": len(re.findall(r"\b\w+\b", text)),
        "experience_entries": len(parse_entries(sections.get("experience", ""))) if sections.get("experience") else 0,
    }


def parsed_display_name(parsed: dict) -> str:
    name = (parsed or {}).get("name") or ""
    if name and name.isupper():
        return " ".join(w.capitalize() if len(w) > 1 else w for w in name.split())
    return name
