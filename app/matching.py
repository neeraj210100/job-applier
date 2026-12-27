"""Explainable job↔resume match scoring."""

from __future__ import annotations

import math
import re
from collections import Counter

from . import skills as skills_mod
from .textutil import STOPWORDS, one_line, tokenize

GENERIC_TITLE_WORDS = {
    "senior", "junior", "staff", "lead", "principal", "mid", "entry", "level", "associate", "intern",
    "internship", "graduate", "fresher", "trainee", "i", "ii", "iii", "iv", "the", "a", "an", "of", "and",
    "for", "in", "at", "to", "with", "remote", "hybrid", "onsite", "full", "time", "part",
}


def _title_tokens(text: str | None) -> set[str]:
    return {
        t for t in tokenize(text)
        if t not in STOPWORDS and t not in GENERIC_TITLE_WORDS and len(t) > 1
    }


def _title_score(profile: dict, resume_text: str, job_title: str, resume_skill_counts: dict[str, int]) -> tuple[float, str]:
    tt = _title_tokens(job_title)
    if not tt:
        return 0.5, "Job title has no role keywords"
    target_roles = profile.get("target_roles") or []
    if isinstance(target_roles, str):
        target_roles = [target_roles]
    resume_tokens = set(tokenize(resume_text + " " + " ".join(skills_mod.label(k) for k in resume_skill_counts)))
    best_target = 0.0
    best_role = ""
    for role in target_roles:
        rt = _title_tokens(role)
        if not rt:
            continue
        overlap = len(rt & tt) / len(rt)
        score = 1.0 if rt <= tt else (0.55 + 0.45 * overlap if overlap > 0 else 0.0)
        if score > best_target:
            best_target, best_role = score, role
    current_title = profile.get("current_title") or ""
    ct_score = 0.0
    if current_title:
        ct = _title_tokens(current_title)
        if ct:
            ct_overlap = len(ct & tt) / len(ct)
            ct_score = 0.85 * ct_overlap if ct_overlap else 0.0
    # How well do the job-title words appear in the resume body?
    resume_cov = len(tt & resume_tokens) / len(tt)
    if target_roles:
        score = max(best_target, 0.75 * ct_score, 0.55 * resume_cov)
        if score <= 0:
            basis = "title does not line up with your target roles or resume"
        elif best_target >= max(0.75 * ct_score, 0.55 * resume_cov) and best_role:
            basis = f"matches target role “{best_role}”"
        elif ct_score >= 0.55 * resume_cov and current_title:
            basis = f"close to your current title “{current_title}”"
        else:
            basis = "job title terms appear in your resume"
    else:
        score = max(0.9 * ct_score, 0.9 * resume_cov)
        if resume_cov == 0 and ct_score == 0:
            basis = "title not found in resume"
        elif ct_score >= resume_cov and current_title:
            basis = f"close to your current title “{current_title}”"
        else:
            basis = "job title terms appear in your resume"
    return max(0.0, min(1.0, score)), basis


def _cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    if not common:
        return 0.0
    num = sum(a[t] * b[t] for t in common)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return num / den if den else 0.0


def _keyword_score(resume_text: str, profile: dict, job_text: str) -> float:
    extra = " ".join(
        [
            profile.get("headline") or "",
            profile.get("current_title") or "",
            " ".join(profile.get("target_roles") or [] if isinstance(profile.get("target_roles"), list) else []),
            " ".join(profile.get("skills") or []),
        ]
    )
    a = Counter(t for t in tokenize(resume_text + " " + extra) if t not in STOPWORDS and len(t) > 1)
    b = Counter(t for t in tokenize(job_text) if t not in STOPWORDS and len(t) > 1)
    cos = _cosine(a, b)
    # Job descriptions and resumes have different registers; cosine 0.5 is already a strong match.
    return max(0.0, min(1.0, cos / 0.5))


def _pref_score(profile: dict, job: dict) -> tuple[float, str]:
    loc = (job.get("location") or "").lower()
    remote = bool(job.get("remote"))
    target_locs = profile.get("target_locations") or []
    if isinstance(target_locs, str):
        target_locs = [target_locs]
    loc_terms = [x.strip().lower() for x in list(target_locs) + [profile.get("city") or "", profile.get("country") or ""] if x and len(x.strip()) >= 3]
    loc_match = any(term in loc for term in loc_terms) if loc else False
    pref = (profile.get("remote_preference") or "any").lower()
    if pref == "remote":
        base = 1.0 if remote else (0.7 if loc_match else 0.25)
    elif pref == "hybrid":
        base = 1.0 if (loc_match and not remote) else (0.8 if (remote or loc_match) else 0.45)
    elif pref == "onsite":
        base = 1.0 if (loc_match and not remote) else (0.6 if loc_match else 0.3)
    else:
        base = 0.85 if (remote or loc_match or not loc_terms) else 0.65

    years = profile.get("years_experience")
    try:
        years_f = float(years) if years is not None and str(years) != "" else None
    except (TypeError, ValueError):
        years_f = None
    title = (job.get("title") or "").lower()
    note = ""
    if years_f is not None:
        if re.search(r"\b(principal|staff|architect)\b", title) and years_f < 7:
            base -= 0.25
            note = "seniority may be above your experience"
        elif re.search(r"\b(senior|lead|manager|head)\b", title) and years_f < 4:
            base -= 0.2
            note = "seniority may be above your experience"
        elif re.search(r"\b(junior|intern|graduate|entry[- ]level|fresher|trainee)\b", title) and years_f >= 5:
            base -= 0.2
            note = "role is below your experience level"
    return max(0.0, min(1.0, base)), note


def compute_match(profile: dict, resume_text: str, job: dict) -> dict:
    """Score a job against the primary resume + profile.

    ``job`` requires ``title`` and ``description``; optional ``tags``, ``location``,
    ``remote``, ``company``. Returns a JSON-serialisable explanation dict.
    """
    profile = profile or {}
    resume_text = resume_text or ""
    title = job.get("title") or ""
    description = (job.get("description") or "")[:30_000]
    tags = job.get("tags") or []
    if isinstance(tags, list):
        tags_text = " ".join(str(t) for t in tags)
    else:
        tags_text = str(tags)
    job_text = "\n".join(x for x in (title, tags_text, description) if x)

    resume_skill_counts = skills_mod.extract_skills(resume_text)
    for s in profile.get("skills") or []:
        key = skills_mod.canonicalize(s)
        if key and key not in resume_skill_counts:
            resume_skill_counts[key] = 1
    job_skill_counts = skills_mod.extract_skills(job_text)
    # Skills mentioned in the title matter more than passing mentions in "nice to have".
    title_skills = skills_mod.extract_skills(title)

    matched_skills: list[dict] = []
    missing_skills: list[dict] = []
    total_w = 0.0
    matched_w = 0.0
    for key, count in job_skill_counts.items():
        weight = 1.0 + math.log1p(count) + (2.0 if key in title_skills else 0.0)
        total_w += weight
        item = {"key": key, "label": skills_mod.label(key), "weight": round(weight, 2)}
        if key in resume_skill_counts:
            matched_w += weight
            item["resume_mentions"] = min(resume_skill_counts[key], 20)
            matched_skills.append(item)
        else:
            missing_skills.append(item)
    matched_skills.sort(key=lambda x: (-x["weight"], x["label"]))
    missing_skills.sort(key=lambda x: (-x["weight"], x["label"]))

    keyword_component = _keyword_score(resume_text, profile, job_text)
    if total_w > 0:
        skill_component = matched_w / total_w
    else:
        # No recognisable skills in the posting (common for generic/managerial roles):
        # fall back to keyword similarity so the score stays meaningful.
        skill_component = keyword_component

    title_component, title_basis = _title_score(profile, resume_text, title, resume_skill_counts)
    pref_component, seniority_note = _pref_score(profile, job)

    score = 100.0 * (
        0.50 * skill_component
        + 0.20 * title_component
        + 0.20 * keyword_component
        + 0.10 * pref_component
    )
    score = round(max(0.0, min(100.0, score)), 1)

    if score >= 75:
        band = "Strong match"
    elif score >= 60:
        band = "Good match"
    elif score >= 45:
        band = "Partial match"
    else:
        band = "Weak match"

    pieces = []
    if matched_skills:
        pieces.append(
            f"{len(matched_skills)} of {len(job_skill_counts)} recognised skills match "
            f"({', '.join(s['label'] for s in matched_skills[:4])})"
        )
    elif job_skill_counts:
        pieces.append("none of the recognised skills in this posting appear in your resume")
    else:
        pieces.append(f"keyword overlap {int(round(keyword_component * 100))}%")
    pieces.append(title_basis)
    if seniority_note:
        pieces.append(seniority_note)
    summary = f"{band} — " + "; ".join(pieces) + "."

    return {
        "score": score,
        "band": band,
        "summary": summary,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills[:10],
        "job_skill_count": len(job_skill_counts),
        "components": {
            "skills": round(skill_component, 3),
            "title": round(title_component, 3),
            "keywords": round(keyword_component, 3),
            "preferences": round(pref_component, 3),
        },
        "title_basis": title_basis,
        "seniority_note": seniority_note,
    }


def profile_resume_text(profile: dict) -> str:
    """Compact text representation of profile facts (used when no resume is uploaded yet)."""
    p = profile or {}
    parts = [
        p.get("headline") or "",
        p.get("summary") or "",
        p.get("current_title") or "",
        " ".join(p.get("target_roles") or []),
        " ".join(p.get("skills") or []),
    ]
    return one_line(" ".join(x for x in parts if x))
