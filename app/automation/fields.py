"""Field classification and profile→form mapping (pure logic, no browser needed).

The browser layer extracts raw HTML controls; this module groups them into logical
questions, decides what each one is asking for, and proposes a prefilled value plus
provenance. Anything it cannot confidently answer is surfaced to the user for review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .. import skills as skills_mod
from ..textutil import one_line

EEE_KEYS = {"gender", "race", "veteran", "disability"}
FILE_KEYS = {"resume_file", "cover_letter_file", "file_other"}

KEY_LABELS = {
    "first_name": "first name",
    "last_name": "last name",
    "full_name": "full name",
    "email": "email",
    "phone": "phone number",
    "location": "location",
    "country": "country",
    "linkedin": "LinkedIn URL",
    "github": "GitHub URL",
    "website": "portfolio / website URL",
    "twitter": "X / Twitter URL",
    "current_company": "current company",
    "current_title": "current job title",
    "education": "highest education",
    "years_experience": "years of experience",
    "work_authorization": "work authorization",
    "visa_sponsorship": "visa sponsorship requirement",
    "salary_expectation": "salary expectation",
    "notice_period": "notice period",
    "start_date": "start date / availability",
    "how_did_you_hear": "how you heard about the company",
    "referred_by": "referrer",
    "willing_to_relocate": "relocation preference",
    "work_preference": "work mode preference",
    "cover_letter_text": "cover letter",
    "resume_file": "resume file",
    "cover_letter_file": "cover letter file",
}

_DECLINE_PATTERNS = [
    r"decline", r"prefer not", r"wish to answer", r"don'?t wish", r"do not wish", r"do not want", r"don'?t want",
    r"not want to answer", r"not to (disclose|answer|identify)", r"rather not", r"no answer",
    r"not (specified|disclosed|provided)", r"choose not", r"not self",
]
EEO_LABELS = {"gender": "Gender", "race": "Race / Ethnicity", "veteran": "Veteran status", "disability": "Disability status"}
EEO_DECLINE_TEXTS = ["Decline to self-identify", "I don't wish to answer", "I do not want to answer", "Prefer not to say", "Decline"]
_CONSENT_RE = re.compile(r"\b(agree|consent|certify|acknowledge|confirm that|terms|privacy policy|data policy|accurate)\b", re.I)
_QUESTION_START_RE = re.compile(r"^(are|do|does|did|will|would|have|has|is|can|could|should|may|were|was)\b", re.I)
_EQUALS = {"gender", "first_name", "last_name", "full_name", "email", "phone", "location", "country",
           "linkedin", "github", "website", "twitter", "current_company", "current_title", "education",
           "years_experience", "work_authorization", "visa_sponsorship", "salary_expectation",
           "notice_period", "start_date", "how_did_you_hear", "referred_by", "willing_to_relocate",
           "work_preference", "cover_letter_text", "resume_file", "cover_letter_file", "file_other",
           "gender", "race", "veteran", "disability", "pronouns", "consent", "custom"}


def _norm(text: str | None) -> str:
    text = (text or "").lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return " ".join(text.split())


def _norm_opt(text: str | None) -> str:
    """Normalisation used for matching answer values to option labels."""
    text = (text or "").lower().replace("&", " and ")
    text = text.replace("on-site", "onsite").replace("on site", "onsite").replace("in-office", "onsite").replace("in office", "onsite")
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return " ".join(text.split())


def _clean_label(raw: str | None) -> str:
    text = one_line(raw or "")
    text = re.sub(r"[\s*✱:：]+$", "", text).strip()
    text = re.sub(r"^\s*[*✱]+\s*", "", text)
    text = re.sub(r"\s*\((required|optional)\)\s*$", "", text, flags=re.I)
    # Collapse duplicated accessible-name copies: "First Name First Name" -> "First Name"
    words = text.split()
    if len(words) >= 2 and len(words) % 2 == 0:
        half = len(words) // 2
        if [w.lower().strip("*✱") for w in words[:half]] == [w.lower().strip("*✱") for w in words[half:]]:
            text = " ".join(words[:half])
    return text.strip()


@dataclass
class FieldGroup:
    uid: str
    tag: str
    html_type: str
    name: str = ""
    id: str = ""
    placeholder: str = ""
    aria: str = ""
    autocomplete: str = ""
    label: str = ""
    group_label: str = ""
    required: bool = False
    options: list[dict] = field(default_factory=list)  # [{value,label,selector}]
    controls: list[dict] = field(default_factory=list)
    widget: str | None = None
    selector: str = ""
    maxlength: int | None = None

    @property
    def type(self) -> str:
        if self.widget == "react-select":
            return "combobox"
        if self.tag == "select":
            return "select"
        if self.tag == "textarea":
            return "textarea"
        return self.html_type


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------


def _is_star_required(raw: dict) -> bool:
    text = f"{raw.get('label') or ''} {raw.get('group_label') or ''}"
    return "*" in text or "✱" in text


def group_raw_fields(raw_fields: list[dict]) -> list[FieldGroup]:
    """Combine raw controls into logical fields (radio groups, checkbox groups, inputs)."""
    raw_fields = [r for r in raw_fields if not r.get("disabled")]
    # Pre-assign group buckets for radios and named multi-checkboxes.
    check_counts: dict[str, int] = {}
    for r in raw_fields:
        if (r.get("type") or "").lower() == "checkbox" and r.get("name"):
            check_counts[r["name"]] = check_counts.get(r["name"], 0) + 1

    groups: list[FieldGroup] = []
    index_by_key: dict[tuple, FieldGroup] = {}

    for raw in raw_fields:
        rtype = (raw.get("type") or "text").lower()
        if rtype == "radio":
            key = ("radio", raw.get("name") or raw.get("group_label") or raw.get("selector") or str(raw.get("idx")))
        elif rtype == "checkbox" and raw.get("name") and check_counts.get(raw["name"], 0) > 1:
            key = ("checkbox_group", raw["name"])
        else:
            key = ("single", raw.get("idx"), raw.get("selector"))

        if key in index_by_key:
            g = index_by_key[key]
            g.controls.append(raw)
            continue

        if key[0] in ("radio", "checkbox_group"):
            g = FieldGroup(
                uid="",
                tag="input",
                html_type="choice",
                name=raw.get("name") or "",
                id=raw.get("id") or "",
                label=_clean_label(raw.get("group_label") or raw.get("label") or ""),
                group_label=_clean_label(raw.get("group_label") or ""),
                controls=[raw],
                selector=raw.get("selector") or "",
            )
        else:
            g = FieldGroup(
                uid="",
                tag=raw.get("tag") or "input",
                html_type=rtype,
                name=raw.get("name") or "",
                id=raw.get("id") or "",
                placeholder=raw.get("placeholder") or "",
                aria=raw.get("aria") or "",
                autocomplete=raw.get("autocomplete") or "",
                label=_clean_label(raw.get("label") or raw.get("aria") or raw.get("placeholder") or ""),
                group_label=_clean_label(raw.get("group_label") or ""),
                required=bool(raw.get("required")) or _is_star_required(raw),
                widget=raw.get("widget"),
                selector=raw.get("selector") or "",
                maxlength=raw.get("maxlength") if isinstance(raw.get("maxlength"), int) else None,
                controls=[raw],
                options=[o for o in (raw.get("options") or []) if str(o.get("value", "")) != "" or o.get("label")],
            )
            # Prefer an explicit label over aria/placeholder when available
            if raw.get("label"):
                g.label = _clean_label(raw["label"])
        index_by_key[key] = g
        groups.append(g)

    # Post-process choice groups: options from controls, required flag, better labels
    for g in groups:
        if g.html_type == "choice":
            g.required = any(bool(c.get("required")) or _is_star_required(c) for c in g.controls)
            # Lever renders custom application questions as optional-looking "cards" that its JS still requires.
            if (g.name or "").startswith("cards["):
                g.required = True
            opts = []
            for i, c in enumerate(g.controls):
                opts.append(
                    {
                        "value": f"opt{i}",
                        "label": _clean_label(c.get("label") or c.get("aria") or c.get("value") or f"Option {i + 1}"),
                        "selector": c.get("selector") or "",
                        "checked": bool(c.get("checked")),
                    }
                )
            g.options = opts
            if not g.label or _looks_like_option_list(g.label, opts):
                g.label = _clean_label(g.group_label or g.aria or g.id or g.name or "Choose one")
        if g.html_type == "select":
            g.options = [o for o in g.options if str(o.get("value", "")) != "" and not _norm(o.get("label", "")).startswith(("select", "choose", "please select", "--"))]

    # Some checkboxes with an empty `name` are really "Yes/No" pairs distinguished by group_label.
    # (Handled by the browser's group_label extraction; leave them as single checkboxes otherwise.)

    for i, g in enumerate(groups):
        g.uid = f"f{i}"
    return groups


def _looks_like_option_list(label: str, opts: list[dict]) -> bool:
    low = (label or "").lower()
    if not opts:
        return False
    option_texts = [_norm(o["label"]) for o in opts if o.get("label")]
    if not option_texts:
        return False
    # If the container text is basically just the options (e.g. "Yes No"), it's not a question.
    stripped = _norm(low)
    for t in option_texts:
        stripped = stripped.replace(t, " ")
    stripped = " ".join(stripped.split())
    return len(stripped) <= 2


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def detect_key(field: FieldGroup) -> str:
    label = field.label or ""
    sig = " ".join([label, field.group_label, field.placeholder, field.aria, field.autocomplete]).lower()
    ident = f"{field.name} {field.id}".lower()
    both = f"{ident} {sig}"
    ftype = field.type
    is_checkbox = ftype == "checkbox"
    low_label = label.lower().strip()
    has_qmark = "?" in label
    is_question = has_qmark or bool(_QUESTION_START_RE.match(low_label))

    # --- file inputs -------------------------------------------------------
    if ftype == "file":
        if re.search(r"cover[\s_-]*letter", both):
            return "cover_letter_file"
        if re.search(r"\b(resume|cv|curriculum)\b", both):
            return "resume_file"
        return "file_other"

    # --- explicit EEO identifiers (Lever / Greenhouse) ---------------------
    if re.search(r"eeo\s*\[?\s*gender|\bgender\b", ident) and not field.name.startswith(("cards", "surveys")):
        return "gender"
    if re.search(r"eeo\s*\[?\s*(race|ethnicity)|hispanic_ethnicity", ident):
        return "race"
    if re.search(r"eeo\s*\[?\s*veteran|veteran_status", ident):
        return "veteran"
    if re.search(r"eeo\s*\[?\s*disability", ident):
        return "disability"
    if re.search(r"urls\s*\[\s*linkedin", ident):
        return "linkedin"
    if re.search(r"urls\s*\[\s*github", ident):
        return "github"
    if re.search(r"urls\s*\[\s*other website|urls\s*\[\s*portfolio", ident):
        return "website"
    if re.search(r"^org$|current[_ ]?company", ident.replace("[", " ").replace("]", " ").strip()):
        return "current_company"
    if "_systemfield_name" in ident or "systemfield name" in ident.replace("_", " "):
        return "full_name"

    # --- contact -----------------------------------------------------------
    if re.search(r"first[\s_-]*name|given[\s_-]*name|\bfname\b", both):
        return "first_name"
    if re.search(r"last[\s_-]*name|family[\s_-]*name|sur[\s_-]*name|\blname\b", both):
        return "last_name"
    if ftype == "email" or re.search(r"\b(e[\s_-]*mail)\b|email address", both):
        return "email"
    if ftype == "tel" or re.search(r"\b(phone|mobile|telephone|contact number|whatsapp)\b", both):
        return "phone"
    if re.search(r"linkedin", both):
        return "linkedin"
    if re.search(r"github", both):
        return "github"
    if re.search(r"twitter|\bx\.com\b|twitter/x", both):
        return "twitter"
    if re.search(r"portfolio|personal (web)?site|website( url)?|url of your (site|portfolio)|other website", both):
        return "website"

    # --- cover letter text ---------------------------------------------------
    if re.search(r"cover[\s_-]*letter", both):
        return "cover_letter_text"

    # --- voluntary self-identification --------------------------------------
    if re.search(r"\bgender\b|\bsex\b(?!\s*ual)", sig):
        return "gender"
    if re.search(r"\brace\b|ethnicity|hispanic|latino", sig):
        return "race"
    if re.search(r"\bveteran\b", sig):
        return "veteran"
    if re.search(r"\bdisabilit", sig):
        return "disability"
    if re.search(r"\bpronouns?\b", sig):
        return "pronouns"

    # --- work eligibility (matched before the generic question guard) -------
    if re.search(r"sponsor(ship)?|visa (status|transfer|sponsorship)|require.*visa", sig):
        return "visa_sponsorship"
    if re.search(
        r"work authori[sz]ation|legally authori[sz]ed|authori[sz]ed to work|right to work|eligible to work|"
        r"employment eligibility|work permit|permission to work|eligible to work in",
        sig,
    ):
        return "work_authorization"
    if re.search(r"relocat", sig):
        return "willing_to_relocate"
    if re.search(r"remote (work|position|role)?\s*(preference|preferred)|work (mode|preference|setup)|"
                 r"prefer to work|onsite or remote|remote, hybrid|hybrid or remote|work arrangement", sig) and not re.search(r"hear about|job description", sig):
        return "work_preference"

    # --- logistics ---------------------------------------------------------
    if re.search(r"salary|compensation expectation|expected (ctc|pay|salary|compensation|package)|desired (salary|compensation|ctc)|pay expectation|annual (ctc|compensation)", sig):
        return "salary_expectation"
    if re.search(r"notice period|notice\b.*\b(join|joining|available)|how soon can you join", sig):
        return "notice_period"
    if re.search(r"start date|date you can start|available to start|availability to start|earliest (start|availability|joining)|when can you (start|join)|joining date|available from", sig):
        return "start_date"
    if re.search(r"how did you (hear|find|learn)|hear about (us|this|the)|how you (heard|found)|referral source|source of (application|hire)|where did you (hear|find)", sig):
        return "how_did_you_hear"
    if re.search(r"referred by|referrer|who referred|referral name|name of (your )?referr", sig):
        return "referred_by"
    if re.search(r"years? of (relevant |professional |work |total )?experience|total experience|how many years|experience in years|number of years", sig):
        return "years_experience"
    if re.search(r"highest (education|qualification|degree)|education(al)? (level|qualification|background)|highest degree", sig):
        return "education"
    if re.search(r"current (job )?title|your (job )?title|current (role|designation)|job title|designation", sig):
        return "current_title"
    if re.search(r"current (company|employer|organi[sz]ation)|present (company|employer)|name of your (current )?(employer|company)|where do you (currently )?work", sig):
        # "Are you subject to restrictions with your current employer?" is a yes/no question, not an employer field.
        if not is_question or re.search(r"what (is|was) your (current )?(company|employer)|which company|where do you (currently )?work|name of your (current )?(employer|company)", low_label):
            return "current_company"
    if _norm(low_label) in {"company", "employer", "organization", "current company", "current employer"}:
        return "current_company"

    # --- location (skip yes/no questions like "Are you based in the Netherlands?")
    asks_place = re.search(r"what (country|city|state)|which (country|city|state)|where (are you|do you) (currently )?(based|located|residing|live)|country of residence", sig)
    if re.search(r"\bcountry\b", low_label) and not has_qmark:
        return "country"
    if asks_place and re.search(r"\bcountry\b", sig) and not re.search(r"\bcity\b", sig):
        return "country"
    if re.search(r"\b(location|city|state|province|postal|zip|pin ?code)\b", sig) and not is_question:
        return "location"
    if asks_place:
        return "location"

    # --- full name (careful: not every question containing "name") ---------
    if ftype in {"text", "textarea", "select", "combobox"} and not is_question:
        if _norm(low_label) in {"name", "full name", "your name", "legal name", "complete name", "candidate name"}:
            return "full_name"
        if re.search(r"\b(full|legal)\s+name\b|\byour\s+name\b", sig):
            return "full_name"

    # --- consent checkbox ----------------------------------------------------
    if is_checkbox and _CONSENT_RE.search(label):
        return "consent"

    # --- generic custom question --------------------------------------------
    if re.search(r"\bwhy\b|\btell us\b|\bdescribe\b|anything else|additional (information|comments)|message to|cover note|what would you|what are you|how would you", sig):
        return "custom"
    return "custom"


# ---------------------------------------------------------------------------
# Value mapping
# ---------------------------------------------------------------------------


def _profile_desired(key: str, profile: dict, label: str = "") -> str:
    p = profile or {}
    if key == "first_name":
        return p.get("first_name") or ""
    if key == "last_name":
        return p.get("last_name") or ""
    if key == "full_name":
        return p.get("full_name") or " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x)
    if key == "email":
        return p.get("email") or ""
    if key == "phone":
        return p.get("phone") or ""
    if key == "linkedin":
        return p.get("linkedin_url") or ""
    if key == "github":
        return p.get("github_url") or ""
    if key == "website":
        return p.get("portfolio_url") or ""
    if key == "twitter":
        return p.get("twitter_url") or ""
    if key == "location":
        if re.search(r"\bcity\b", label or "", re.I) and p.get("city"):
            return p.get("city") or ""
        return p.get("location") or ", ".join(x for x in (p.get("city"), p.get("state"), p.get("country")) if x)
    if key == "country":
        return p.get("country") or ""
    if key == "current_company":
        return p.get("current_company") or ""
    if key == "current_title":
        return p.get("current_title") or ""
    if key == "education":
        return p.get("highest_education") or ""
    if key == "years_experience":
        y = p.get("years_experience")
        if y is None or y == "":
            return ""
        return str(int(float(y))) if float(y) == int(float(y)) else str(y)
    if key == "work_authorization":
        return p.get("work_authorization") or ""
    if key == "visa_sponsorship":
        v = str(p.get("requires_sponsorship") or "").lower()
        return {"yes": "Yes", "no": "No", "true": "Yes", "false": "No"}.get(v, "")
    if key == "salary_expectation":
        return p.get("salary_expectation") or ""
    if key == "notice_period":
        return p.get("notice_period") or ""
    if key == "start_date":
        return p.get("start_date") or (f"Available after {p.get('notice_period')}" if p.get("notice_period") else "")
    if key == "how_did_you_hear":
        return p.get("how_did_you_hear") or ""
    if key == "referred_by":
        return p.get("referred_by") or ""
    if key == "willing_to_relocate":
        v = str(p.get("willing_to_relocate") or "").lower()
        return {"yes": "Yes", "no": "No", "true": "Yes", "false": "No"}.get(v, "")
    if key == "work_preference":
        v = str(p.get("remote_preference") or "").lower()
        return {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}.get(v, "")
    return ""


def _find_decline_option(options: list[dict]) -> dict | None:
    for opt in options:
        label = _norm(opt.get("label", ""))
        if any(re.search(pat, label) for pat in _DECLINE_PATTERNS):
            return opt
    return None


def _match_yes_no(options: list[dict], desired: str) -> dict | None:
    want = "yes" if desired.lower().startswith(("yes", "true")) else "no"
    for opt in options:
        n = _norm_opt(opt.get("label", ""))
        if n == want or n.startswith(want + " ") or n.startswith(want + ","):
            return opt
    for opt in options:
        n = _norm_opt(opt.get("label", ""))
        if n in ({"y", "true"} if want == "yes" else {"n", "false"}):
            return opt
    return None


def _match_option(options: list[dict], desired: str, key: str = "") -> dict | None:
    """Pick the option that best represents ``desired`` (label or token)."""
    if not options or not desired:
        return None
    desired = desired.strip()
    # 1. exact token (for pre-tokenised choices)
    for opt in options:
        if str(opt.get("value")) == desired:
            return opt
    want_norm = _norm_opt(desired)
    if not want_norm:
        return None
    # 2. yes/no questions
    if want_norm in {"yes", "no"}:
        hit = _match_yes_no(options, want_norm)
        if hit:
            return hit
    # 3. exact normalised label match
    for opt in options:
        if _norm_opt(opt.get("label", "")) == want_norm:
            return opt
    # 4. work authorisation: a yes/no select should get "Yes" when the profile says authorised
    if key == "work_authorization" and not re.match(r"^(no|not)\b", want_norm):
        hit = _match_yes_no(options, "yes")
        if hit and any(_norm_opt(o.get("label", "")) in {"yes", "no"} for o in options):
            return hit
    # 5. containment either way
    for opt in options:
        lab = _norm_opt(opt.get("label", ""))
        if len(lab) >= 3 and (lab in want_norm or want_norm in lab):
            return opt
    # 6. token overlap
    want_tokens = set(want_norm.split()) - {"the", "a", "an", "of", "in", "to", "for", "and", "or", "i", "my", "is", "am"}
    best, best_score = None, 0.0
    for opt in options:
        lab_tokens = set(_norm_opt(opt.get("label", "")).split()) - {"the", "a", "an", "of", "in", "to", "for", "and", "or", "i", "my", "is", "am"}
        if not lab_tokens or not want_tokens:
            continue
        overlap = len(want_tokens & lab_tokens) / len(want_tokens | lab_tokens)
        score = overlap + 0.15 * len(want_tokens & lab_tokens) / max(1, len(lab_tokens))
        if score > best_score:
            best, best_score = opt, score
    return best if best_score >= 0.35 else None


def _match_custom_answer(label: str, custom_answers: list[dict], field: FieldGroup | None = None) -> tuple[str, float] | None:
    if not custom_answers:
        return None
    target = _norm(label)
    if len(target) < 4:
        return None
    target_tokens = set(target.split())
    best: tuple[str, float] | None = None
    for item in custom_answers:
        q = _norm(item.get("question", ""))
        ans = item.get("answer", "")
        if not q or not ans:
            continue
        if target == q:
            return ans, 1.0
        score = 0.0
        if len(q) >= 10 and (q in target or target in q):
            score = 0.95
        else:
            ratio = SequenceMatcher(None, target, q).ratio()
            q_tokens = set(q.split())
            stop = {"a", "an", "the", "are", "is", "do", "does", "you", "your", "have", "has", "to", "of", "in", "for", "this", "that", "with", "and", "or"}
            t_sig = target_tokens - stop
            q_sig = q_tokens - stop
            union = t_sig | q_sig
            jac = len(t_sig & q_sig) / len(union) if union else 0.0
            # A near-miss on a key word ("fluent in Dutch" vs "fluent in English") must NOT reuse an old answer.
            score = min(ratio, jac + 0.08) if t_sig != q_sig else max(ratio, jac)
        if score > (best[1] if best else 0.0):
            best = (ans, score)
    if best and best[1] >= 0.86:
        return best
    return None


def _choose(field: FieldGroup, desired: str, key: str = "") -> tuple[str, str, dict | None]:
    """Adapt a desired value to the field's HTML type.

    Returns ``(value, display_value, option)``. For select/choice ``value`` is the
    option token; for text/combobox fields it is the string to type.
    """
    if field.type in {"select", "choice"}:
        opt = _match_option(field.options, desired, key)
        if opt:
            return str(opt["value"]), str(opt["label"]), opt
        return "", "", None
    text = desired.strip()
    if field.maxlength and len(text) > field.maxlength:
        text = text[: field.maxlength].rstrip()
    return text, text, None


def _map_eeo(field: FieldGroup, key: str, profile: dict) -> tuple[str, str, str, bool]:
    pref = (profile.get("eeo") or {}).get(key, "decline") or "decline"
    if field.type in {"select", "choice"}:
        if pref == "decline":
            opt = _find_decline_option(field.options)
        else:
            opt = _match_option(field.options, pref)
        if opt:
            return str(opt["value"]), str(opt["label"]), "eeo_default" if pref == "decline" else "profile.eeo", False
        # No decline option offered: leave blank rather than making a disclosure choice.
        return "", "", "eeo_skipped", bool(field.required)
    if field.type == "combobox":
        text = "Decline to self-identify" if pref == "decline" else pref
        return text, text, "eeo_default" if pref == "decline" else "profile.eeo", False
    return "", "", "eeo_skipped", bool(field.required)


_COUNTRY_MENTIONS = [
    "united states", "united states of america", "usa", "u.s.a", "u.k", "united kingdom", "england", "canada",
    "australia", "germany", "france", "netherlands", "ireland", "singapore", "new zealand", "switzerland",
    "sweden", "spain", "italy", "poland", "japan", "india", "united arab emirates", "uae", "saudi arabia",
    "south africa", "brazil", "mexico", "european union", "eu",
]


def _mentions_other_country(label: str, profile_country: str) -> str | None:
    """Return the foreign country named in a work-authorisation question, if any."""
    low = f" {_norm(label)} "
    home = _norm(profile_country)
    for country in sorted(_COUNTRY_MENTIONS, key=len, reverse=True):
        if f" {country} " in low:
            c_norm = _norm(country)
            aliases = {c_norm}
            if c_norm in {"usa", "u s a", "united states of america"}:
                aliases.add("united states")
            if c_norm in {"u k", "england"}:
                aliases.add("united kingdom")
            if c_norm == "uae":
                aliases.add("united arab emirates")
            if home and (home in aliases or c_norm in home):
                return None
            return country
    return None


def classify_field(field: FieldGroup, profile: dict, cover_letter: str = "") -> dict:
    """Classify one field group and propose a value. Returns a plan-field dict."""
    key = detect_key(field)
    ftype = field.type
    label = field.label or field.name or field.id or "Question"
    if key in EEO_LABELS:
        label = EEO_LABELS[key]
    if key == "work_authorization":
        foreign = _mentions_other_country(label, str(profile.get("country") or ""))
        if foreign:
            # "Eligible to work in the United States?" is not answered by an India work-authorisation note.
            key = "custom"
    base = {
        "uid": field.uid,
        "key": key,
        "label": label,
        "type": ftype,
        "widget": field.widget,
        "required": bool(field.required),
        "value": "",
        "display_value": "",
        "options": [{"value": str(o.get("value")), "label": str(o.get("label"))} for o in field.options] if ftype in {"select", "choice"} else [],
        "source": "unmapped",
        "needs_input": False,
        "hint": "",
        "selector": field.selector,
        "name": field.name,
        "placeholder": field.placeholder,
        "maxlength": field.maxlength,
    }

    # --- files ---------------------------------------------------------------
    if key in FILE_KEYS:
        if key == "cover_letter_file" and cover_letter:
            base.update(value="cover_letter", display_value="Generated cover letter", source="cover_letter.generated")
            return base
        if key == "resume_file":
            base.update(value="resume", display_value="Resume (primary or tailored)", source="resume.upload")
            return base
        if field.required:
            base.update(needs_input=True, source="needs_input", hint="This file upload needs a document before you can approve.")
            return base
        base["_skip"] = True
        return base

    # --- EEO -----------------------------------------------------------------
    if key in EEE_KEYS:
        value, display, source, need = _map_eeo(field, key, profile)
        if source == "eeo_skipped" and not value and not field.required:
            base["_skip"] = True  # optional voluntary survey with no decline option: leave untouched
            return base
        base.update(value=value, display_value=display, source=source, needs_input=need)
        if field.type == "combobox" and source == "eeo_default":
            base["alternatives"] = list(EEO_DECLINE_TEXTS)
        if need:
            base["hint"] = "No decline option was offered — choose an option or add a preference in Profile."
        return base

    if key == "pronouns":
        # Never guess pronouns; optional fields are omitted, required ones need input.
        if not field.required:
            base["_skip"] = True
            return base
        base.update(source="needs_input", needs_input=True, hint="Select your pronouns in review.")
        return base

    # --- consent checkboxes ----------------------------------------------------
    if key == "consent" and ftype == "checkbox":
        if field.required:
            base.update(value=True, display_value="Checked", source="consent")
            return base
        base["_skip"] = True
        return base

    # --- cover letter text -------------------------------------------------------
    if key == "cover_letter_text":
        custom = _match_custom_answer(label, profile.get("custom_answers") or [])
        if custom:
            value, display, _ = _choose(field, custom[0], key)
            base.update(value=value, display_value=display, source="custom_answer")
            return base
        if cover_letter:
            value, display, _ = _choose(field, cover_letter, key)
            base.update(value=value, display_value=display, source="cover_letter.generated")
            return base
        if field.required:
            base.update(source="needs_input", needs_input=True, hint="Generate or write a cover letter for this field.")
            return base
        base["_skip"] = True
        return base

    # --- custom answers + known fields -------------------------------------------
    desired = ""
    source = ""
    if key in KEY_LABELS or key in EEE_KEYS:
        desired = _profile_desired(key, profile, label)
        source = f"profile.{key}"
        # work_preference "any" intentionally yields no value
    if key == "visa_sponsorship" and not desired:
        source = "profile.visa_sponsorship"
    if key == "custom" or (key not in KEY_LABELS and key not in FILE_KEYS and key not in EEE_KEYS):
        custom = _match_custom_answer(label, profile.get("custom_answers") or [], field)
        if custom:
            desired, _ = custom
            source = "custom_answer"
            key = "custom"
        else:
            key = "custom"

    custom_matched = source == "custom_answer"

    # --- single checkbox with no profile meaning ---------------------------------
    if ftype == "checkbox" and key == "custom":
        if field.required:
            base.update(key="custom", source="needs_input", needs_input=True, value=False, hint="Tick this box in review if it applies.")
            return base
        base["_skip"] = True
        return base

    if not desired:
        if field.required:
            base.update(key=key, source="needs_input", needs_input=True,
                        hint=f"Add your {KEY_LABELS.get(key, 'answer')} in Profile (or answer here).")
            return base
        base["_skip"] = True
        return base

    value, display, opt = _choose(field, desired, key)
    if ftype in {"select", "choice", "combobox"} and not value:
        if field.required:
            base.update(key=key, source="needs_input", needs_input=True,
                        hint="None of the form's options matched your profile — choose one in review.")
            return base
        base["_skip"] = True
        return base

    base.update(key=key, value=value, display_value=display, source=source)
    if key == "work_preference" and not value:
        if field.required:
            base.update(source="needs_input", needs_input=True, hint="Choose your work-mode preference.")
        else:
            base["_skip"] = True
    return base


def build_field_plan(raw_fields: list[dict], profile: dict, job: dict | None = None, resume_text: str = "", cover_letter: str = "") -> list[dict]:
    """Turn raw extracted controls into an editable, explainable application plan."""
    groups = group_raw_fields(raw_fields)
    plan: list[dict] = []
    for g in groups:
        mapped = classify_field(g, profile or {}, cover_letter=cover_letter)
        if mapped.pop("_skip", False):
            continue
        if not mapped.get("label"):
            mapped["label"] = mapped.get("key") or "Question"
        plan.append(mapped)
    return plan


def plan_summary(plan: list[dict]) -> dict:
    required = [f for f in plan if f.get("required")]
    missing = [f for f in required if f.get("needs_input") or f.get("value") in ("", None, False, [])]
    # A required file field has value "resume"/"cover_letter" so is not missing.
    return {
        "total": len(plan),
        "required": len(required),
        "missing_required": len(missing),
        "missing_uids": [f["uid"] for f in missing],
        "filled": len([f for f in plan if not f.get("needs_input") and f.get("value") not in ("", None, [])]),
    }


def apply_user_edits(plan: list[dict], edits: list[dict]) -> list[dict]:
    """Apply value edits from the approval UI, validating against each field's options."""
    by_uid = {f["uid"]: f for f in plan}
    for edit in edits or []:
        uid = edit.get("uid")
        if uid not in by_uid:
            continue
        f = by_uid[uid]
        if f.get("type") == "file":
            continue  # files are chosen at prepare time
        raw_value = edit.get("value", f.get("value"))
        if f.get("type") in {"select", "choice"}:
            opts = f.get("options") or []
            opt = next((o for o in opts if str(o.get("value")) == str(raw_value)), None)
            if opt is None:
                continue
            f["value"] = str(opt["value"])
            f["display_value"] = str(opt["label"])
        elif f.get("type") == "checkbox":
            truthy = raw_value if isinstance(raw_value, bool) else str(raw_value).strip().lower() in {"true", "1", "yes", "on", "checked"}
            f["value"] = truthy
            f["display_value"] = "Checked" if truthy else ""
        else:
            val = raw_value if isinstance(raw_value, str) else str(raw_value if raw_value is not None else "")
            if f.get("maxlength") and len(val) > f["maxlength"]:
                val = val[: f["maxlength"]]
            f["value"] = val
            f["display_value"] = val
        if f.get("value") not in ("", None, False):
            f["needs_input"] = False
            f["source"] = "user_edit"
            f["hint"] = ""
        else:
            f["needs_input"] = bool(f.get("required"))
    return plan
