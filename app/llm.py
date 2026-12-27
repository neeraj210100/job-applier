"""Optional Claude-powered resume rewrite.

The deterministic tailoring plan is always built first. When AI mode is requested
and credentials are available, Claude only *rewords* that plan; ``validate_ai_content``
rejects any output that introduces skills absent from the original resume, and any
API/parse failure silently falls back to the deterministic plan.
"""

from __future__ import annotations

import json
import logging
import re

from . import skills as skills_mod
from .tailoring import SECTION_TITLES, validate_ai_content

log = logging.getLogger("applypilot.llm")

SYSTEM_PROMPT = """You are an expert resume editor. You tailor an existing resume to a specific job posting.

Hard rules:
- Use ONLY facts contained in the supplied resume and profile. Never invent employers, job titles, dates, degrees, certifications, metrics, or skills.
- You may reorder, rephrase, shorten, and emphasise existing content so it speaks to the job's requirements.
- Do not add any skill that is not present in the supplied resume. The allowed_skills list is exhaustive.
- Keep every experience entry's header exactly as supplied, in the same order, with the same number of entries.
- Return strict JSON only (no markdown fences) with this shape:
  {"summary": "<2-4 sentence professional summary, max 90 words>",
   "bullets": [{"header": "<unchanged header>", "bullets": ["<rewritten bullet>", "..."]}, ...],
   "cover_letter": "<plain-text cover letter, max 280 words, no placeholders, starts with a greeting and ends with the candidate's name>"}
"""


def _client(settings):
    import anthropic

    if settings.anthropic_api_key:
        return anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=90.0, max_retries=1)
    return anthropic.Anthropic(timeout=90.0, max_retries=1)


def _extract_json(text: str) -> dict | None:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except ValueError:
            return None
    return None


def ai_tailor_content(base_content: dict, profile: dict, job: dict, resume_text: str, settings) -> tuple[dict, str | None]:
    """Return ``(content, note)``. On any failure, returns the untouched base content."""
    if not settings.llm_configured:
        return base_content, "AI rewrite is not configured (set ANTHROPIC_API_KEY); used deterministic tailoring."

    experience_block = next((b for b in base_content.get("sections", []) if b.get("heading") == SECTION_TITLES["experience"]), None)
    experience = experience_block.get("entries", []) if experience_block else []
    resume_skills = set(skills_mod.extract_skills(resume_text).keys())
    for raw in profile.get("skills", []) or []:
        key = skills_mod.canonicalize(raw)
        if key:
            resume_skills.add(key)

    payload = {
        "job": {
            "title": job.get("title", ""),
            "company": job.get("company", ""),
            "description": (job.get("description") or "")[:7000],
        },
        "candidate": {
            "name": base_content.get("name", ""),
            "current_title": profile.get("current_title", ""),
            "years_experience": profile.get("years_experience"),
            "headline": profile.get("headline", ""),
            "summary": profile.get("summary", ""),
        },
        "experience": experience,
        "base_summary": base_content.get("summary", ""),
        "base_cover_letter": base_content.get("cover_letter", ""),
        "allowed_skills": sorted(skills_mod.label(k) for k in resume_skills),
    }

    try:
        import anthropic

        client = _client(settings)
        response = client.messages.create(
            model=settings.llm_model,
            max_tokens=6000,
            system=SYSTEM_PROMPT,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        )
        if getattr(response, "stop_reason", None) == "refusal":
            return base_content, "The AI rewrite was declined; used deterministic tailoring."
        text = "".join(getattr(block, "text", "") for block in response.content if getattr(block, "type", "") == "text")
    except anthropic.APIError as exc:  # network / auth / rate-limit errors
        log.warning("AI tailoring API error: %s", getattr(exc, "type", type(exc).__name__))
        return base_content, "AI rewrite failed (API error); used deterministic tailoring."
    except Exception as exc:  # noqa: BLE001 - optional feature must never break preparation
        log.warning("AI tailoring failed: %s", type(exc).__name__)
        return base_content, "AI rewrite failed; used deterministic tailoring."

    parsed = _extract_json(text)
    validated = validate_ai_content(parsed, base_content, resume_skills) if parsed else None
    if not validated:
        return base_content, "AI rewrite did not pass fact checks; used deterministic tailoring."
    return validated, None
