"""Playwright-based form filling. Prepare never submits; submit only runs after approval."""

from __future__ import annotations

import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from ..config import DEFAULT_USER_AGENT, Settings
from ..textutil import one_line
from .dom import CAPTCHA_JS, CLICK_APPLY_JS, ERRORS_JS, EXTRACT_JS, SUBMIT_JS
from .fields import FieldGroup, build_field_plan, group_raw_fields, plan_summary


class AutomationError(Exception):
    def __init__(self, message: str, kind: str = "failed") -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind  # failed | needs_review | needs_human


class FillError(Exception):
    pass


SUCCESS_RE = re.compile(
    r"(thank you for (?:applying|your interest|taking the time|your application|considering)|"
    r"application (?:has been |was )?(?:submitted|received|sent)|"
    r"we(?:'ve| have) received your application|successfully (?:applied|submitted)|"
    r"your application (?:is|has been) (?:complete|submitted|received|sent)|"
    r"thanks for applying|application submitted|submission received|we will be in touch)",
    re.IGNORECASE,
)
SUCCESS_URL_RE = re.compile(r"(thank[-_]?you|thanks|success|confirmation|confirmation[-_]?page|applied|submitted|application[-_]?received|complete)", re.IGNORECASE)


def resolve_url(url: str | None, base_url: str) -> str:
    if not url:
        raise AutomationError("This job has no application URL.")
    full = urljoin(base_url.rstrip("/") + "/", url)
    parsed = urlparse(full)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise AutomationError("Only http(s) application URLs can be automated.")
    return full


@contextmanager
def _session(settings: Settings) -> Iterator:
    pw = sync_playwright().start()
    browser = None
    try:
        try:
            browser = pw.chromium.launch(headless=settings.headless, args=["--disable-dev-shm-usage"])
        except PlaywrightError as exc:
            msg = str(exc)
            if "Executable doesn't exist" in msg or "playwright install" in msg:
                raise AutomationError("Chromium is not installed for Playwright. Run: python -m playwright install chromium") from exc
            raise AutomationError(f"Could not start the browser: {msg.splitlines()[0][:200]}") from exc
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            locale="en-US",
            user_agent=DEFAULT_USER_AGENT,
        )
        context.set_default_timeout(settings.browser_timeout_ms)
        context.set_default_navigation_timeout(max(settings.browser_timeout_ms, 45_000))
        page = context.new_page()
        yield page
    finally:
        try:
            if browser is not None:
                browser.close()
        finally:
            pw.stop()


def _body_text(page) -> str:  # noqa: ANN001
    try:
        return page.evaluate("() => (document.body && document.body.innerText) || ''") or ""
    except PlaywrightError:
        return ""


def _captcha_present(page) -> bool:  # noqa: ANN001
    try:
        return bool(page.evaluate(CAPTCHA_JS))
    except PlaywrightError:
        return False


def _form_controls(page) -> list[dict]:  # noqa: ANN001
    try:
        return page.evaluate(EXTRACT_JS) or []
    except PlaywrightError:
        return []


def _screenshot(page, path: Path) -> bool:  # noqa: ANN001
    if not path:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), full_page=True)
        return True
    except PlaywrightError:
        try:
            page.screenshot(path=str(path), full_page=False)
            return True
        except PlaywrightError:
            return False


def _open_form(page, url: str, settings: Settings) -> list[dict]:  # noqa: ANN001
    try:
        resp = page.goto(url, wait_until="domcontentloaded")
    except PlaywrightTimeoutError as exc:
        raise AutomationError("The application page took too long to load.") from exc
    except PlaywrightError as exc:
        raise AutomationError(f"Could not open the application page: {_short_error(exc)}") from exc
    if resp is not None and resp.status >= 400:
        raise AutomationError(f"The application page returned HTTP {resp.status}. The posting may have closed or the link may have moved.")

    clicked = False
    start = time.monotonic()
    deadline = start + 14.0
    raw: list[dict] = []
    while time.monotonic() < deadline:
        page.wait_for_timeout(450)
        raw = _form_controls(page)
        if len(raw) >= 2:
            return raw
        if not clicked and time.monotonic() - start > 1.0:
            try:
                clicked_text = page.evaluate(CLICK_APPLY_JS) or ""
            except PlaywrightError:
                clicked_text = ""
            if clicked_text:
                clicked = True
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=8000)
                except PlaywrightTimeoutError:
                    pass
                page.wait_for_timeout(800)
                deadline = time.monotonic() + 12.0
    if len(raw) == 1:
        return raw
    raise AutomationError(
        "No application form was found at this URL. It may be an embedded or login-gated form, "
        "or the role may no longer be accepting applications.",
        kind="needs_review",
    )


def _short_error(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    return text.splitlines()[0][:180]


# ---------------------------------------------------------------------------
# Filling
# ---------------------------------------------------------------------------


def _norm(text: str | None) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def _is_empty(field: dict) -> bool:
    val = field.get("value")
    if isinstance(val, bool):
        return not val
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip() == ""
    if isinstance(val, (list, tuple, dict)):
        return len(val) == 0
    return False


def _compatible(plan_field: dict, group: FieldGroup) -> bool:
    fl = _norm(plan_field.get("label"))
    gl = _norm(group.label or group.group_label)
    if fl and gl and (fl == gl or fl in gl or gl in fl):
        return True
    if plan_field.get("name") and group.name and plan_field["name"] == group.name:
        return True
    if plan_field.get("selector") and group.selector and plan_field["selector"] == group.selector:
        return True
    return False


def _match_raw_option(raw_options: list[dict], wanted_label: str, wanted_token: str | None = None) -> dict | None:
    if not raw_options:
        return None
    if wanted_token is not None:
        for o in raw_options:
            if str(o.get("value")) == str(wanted_token):
                return o
    wl = _norm(wanted_label)
    if not wl:
        return None
    for o in raw_options:
        if _norm(o.get("label")) == wl:
            return o
    for o in raw_options:
        ol = _norm(o.get("label"))
        if ol and len(ol) >= 3 and (ol in wl or wl in ol):
            return o
    return None


_COMBO_PICK_JS = r"""
(want) => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const norm = (s) => clean(s).toLowerCase().replace(/&/g, ' and ').replace(/on[- ]site/g, 'onsite').replace(/in[- ]office/g, 'onsite').replace(/[^a-z0-9+#]+/g, ' ').trim();
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.display !== 'none' && st.visibility !== 'hidden';
  };
  const w = norm(want);
  const opts = Array.from(document.querySelectorAll('[role="option"], .select__option'))
    .filter(vis).filter(el => !el.closest('[aria-hidden="true"]'));
  if (!opts.length) return null;
  const items = opts.map(el => ({ el, t: norm(el.innerText || '') }));
  let pick = items.find(x => x.t === w);
  if (!pick) pick = items.find(x => x.t.startsWith(w + ' ') || x.t.startsWith(w + ',') || x.t.startsWith(w + ' -'));
  if (!pick && w) pick = items.find(x => (' ' + x.t + ' ').includes(' ' + w + ' '));
  if (!pick && items.length === 1) pick = items[0];
  if (!pick) return null;
  pick.el.scrollIntoView({ block: 'nearest' });
  pick.el.click();
  return clean(pick.el.innerText || '');
}
"""


def _try_pick(page, value: str) -> str | None:  # noqa: ANN001
    try:
        return page.evaluate(_COMBO_PICK_JS, value)
    except PlaywrightError:
        return None


def _fill_combobox(page, group: FieldGroup, value: str) -> None:  # noqa: ANN001
    """Open a react-select/ARIA combobox, type to filter if needed, and click the matching option."""
    loc = page.locator(group.selector).first
    try:
        loc.scroll_into_view_if_needed(timeout=5000)
        loc.click(timeout=5000)
    except PlaywrightError:
        # Some custom widgets hide the input; click the visible control wrapper instead.
        try:
            page.locator(group.selector).first.evaluate("el => { const c = el.closest('.select__control, [role=\"combobox\"]') || el; c.click(); }")
        except PlaywrightError as exc:
            raise FillError("could not open the dropdown") from exc
    page.wait_for_timeout(300)

    # 1) The option list may already contain the answer (short lists like Yes/No or EEO choices).
    picked = _try_pick(page, value)
    if picked:
        page.wait_for_timeout(250)
        return

    # 2) Type to filter long / searchable lists. Keyboard input avoids fighting widgets that
    #    detach or replace the input node while the menu is open.
    try:
        page.keyboard.type(value, delay=25)
    except PlaywrightError:
        pass
    deadline = time.monotonic() + 4.0
    while time.monotonic() < deadline:
        page.wait_for_timeout(250)
        picked = _try_pick(page, value)
        if picked:
            page.wait_for_timeout(250)
            return

    # 3) Keyboard-only comboboxes: ArrowDown reveals options, then pick by text.
    try:
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(300)
        picked = _try_pick(page, value)
    except PlaywrightError:
        picked = None
    if picked:
        page.wait_for_timeout(250)
        return
    try:
        page.keyboard.press("Escape")
    except PlaywrightError:
        pass
    raise FillError(f"no option matched “{value}”")


def _set_choice(page, selector: str, radio: bool = False) -> None:  # noqa: ANN001
    loc = page.locator(selector).first
    loc.scroll_into_view_if_needed(timeout=5000)
    try:
        loc.check(force=True, timeout=5000)
    except PlaywrightError:
        try:
            loc.evaluate("el => el.click()")
        except PlaywrightError:
            pass
    page.wait_for_timeout(100)
    try:
        checked = bool(loc.evaluate("el => !!el.checked"))
    except PlaywrightError:
        checked = False
    if not checked:
        try:
            loc.evaluate(
                """el => {
                    const l = el.closest('label') || (el.id ? document.querySelector('label[for="' + CSS.escape(el.id) + '"]') : null);
                    if (l) l.click(); else el.click();
                }"""
            )
            page.wait_for_timeout(120)
            checked = bool(loc.evaluate("el => !!el.checked"))
        except PlaywrightError:
            checked = False
    if not checked and radio:
        raise FillError("could not select this option")


def _fill_group(page, group: FieldGroup, field: dict) -> None:  # noqa: ANN001
    ftype = field.get("type")
    value = field.get("value")

    if ftype in {"text", "email", "tel", "url", "number", "date", "textarea", "search"}:
        text = str(value if value is not None else "")
        if field.get("maxlength") and len(text) > field["maxlength"]:
            text = text[: field["maxlength"]]
        loc = page.locator(group.selector).first
        loc.scroll_into_view_if_needed(timeout=5000)
        try:
            loc.fill(text, timeout=8000)
        except PlaywrightError as exc:
            # Some masked inputs need a click + keyboard insert
            try:
                loc.click(timeout=4000)
                loc.fill("")
                loc.type(text, delay=8)
            except PlaywrightError:
                raise FillError("could not type into this field") from exc
        try:
            actual = loc.input_value(timeout=3000)
            if _norm(actual) != _norm(text) and len(text) > 0:
                raise FillError("the field did not accept the value")
        except PlaywrightError:
            pass
        return

    if ftype == "select":
        raw_opt = _match_raw_option(group.options, str(field.get("display_value") or ""), str(value))
        if raw_opt is None:
            raise FillError("the selected option is not available on the form")
        try:
            page.select_option(group.selector, value=str(raw_opt["value"]), timeout=6000)
        except PlaywrightError as exc:
            raise FillError("could not select the option") from exc
        return

    if ftype == "checkbox":
        if bool(value):
            _set_choice(page, group.controls[0].get("selector") or group.selector)
        return

    if ftype == "choice":
        plan_opts = field.get("options") or []
        chosen_plan = next((o for o in plan_opts if str(o.get("value")) == str(value)), None)
        wanted_label = str(chosen_plan["label"]) if chosen_plan else str(field.get("display_value") or "")
        raw_opt = None
        if chosen_plan:
            raw_opt = next(
                (o for o in group.options if str(o.get("value")) == str(chosen_plan["value"]) and _norm(o.get("label")) == _norm(wanted_label)),
                None,
            )
        if raw_opt is None:
            raw_opt = _match_raw_option(group.options, wanted_label, None)
        if raw_opt is None or not raw_opt.get("selector"):
            raise FillError("the selected option is not available on the form")
        radio = any((c.get("type") or "").lower() == "radio" for c in group.controls)
        _set_choice(page, raw_opt["selector"], radio=radio)
        return

    if ftype == "combobox":
        primary = str(field.get("display_value") or value or "")
        candidates = [primary] + [str(x) for x in (field.get("alternatives") or []) if str(x) != primary]
        last_err: FillError | None = None
        for cand in candidates:
            try:
                _fill_combobox(page, group, cand)
                return
            except FillError as exc:
                last_err = exc
                page.wait_for_timeout(150)
        raise last_err or FillError("could not choose an option")

    raise FillError(f"unsupported field type “{ftype}”")


def _fill_pairs(page, pairs: list[tuple[dict, FieldGroup]], files: dict[str, str | None]) -> list[str]:  # noqa: ANN001
    errors: list[str] = []
    for field, group in pairs:
        if group is None:
            if field.get("required") and not _is_empty(field):
                errors.append(f"{field.get('label')}: field not found on the page")
            continue
        if field.get("type") == "file":
            kind = str(field.get("value") or "")
            path = files.get(kind)
            if kind not in files:
                if field.get("required"):
                    errors.append(f"{field.get('label')}: no file configured")
                continue
            if not path or not Path(path).exists():
                if field.get("required"):
                    errors.append(f"{field.get('label')}: file is missing")
                continue
            try:
                page.locator(group.selector).first.set_input_files(str(path), timeout=10000)
                page.wait_for_timeout(500)
            except PlaywrightError:
                try:
                    page.locator(group.controls[0].get("selector") or group.selector).first.set_input_files(str(path), timeout=10000)
                    page.wait_for_timeout(500)
                except PlaywrightError as exc:
                    errors.append(f"{field.get('label')}: could not upload the file")
                    continue
            continue
        if _is_empty(field):
            continue
        try:
            _fill_group(page, group, field)
        except FillError as exc:
            errors.append(f"{field.get('label')}: {exc}")
        except PlaywrightError as exc:
            errors.append(f"{field.get('label')}: {_short_error(exc)}")
    return errors


# ---------------------------------------------------------------------------
# Prepare (fill only, never submit)
# ---------------------------------------------------------------------------


def prepare_application(
    *,
    url: str,
    settings: Settings,
    profile: dict,
    job: dict,
    resume_text: str,
    cover_letter: str,
    resume_path: Path | str | None,
    cover_letter_path: Path | str | None,
    screenshot_path: Path,
) -> dict:
    """Open the form, build the field plan, prefill it, and capture a screenshot."""
    with _session(settings) as page:
        raw = _open_form(page, resolve_url(url, settings.public_base_url), settings)
        plan = build_field_plan(raw, profile, job, resume_text, cover_letter)
        groups = group_raw_fields(raw)
        by_uid = {g.uid: g for g in groups}
        pairs = [(f, by_uid[f["uid"]]) for f in plan if f["uid"] in by_uid]
        files = {
            "resume": str(resume_path) if resume_path else None,
            "cover_letter": str(cover_letter_path) if cover_letter_path else None,
        }
        errors = _fill_pairs(page, pairs, files)
        if errors:
            # Mark affected fields so the reviewer can see exactly what failed.
            for err in errors:
                label = err.split(": ", 1)[0]
                for f in plan:
                    if f.get("label") == label:
                        f["fill_error"] = err.split(": ", 1)[1] if ": " in err else err
                        if f.get("required"):
                            f["needs_input"] = True
                            f["hint"] = "Automatic prefill failed for this field — fill it in review."
        page.wait_for_timeout(900)
        _screenshot(page, Path(screenshot_path))
        summary = plan_summary(plan)
        try:
            candidates = page.evaluate(SUBMIT_JS) or []
        except PlaywrightError:
            candidates = []
        meta = {
            "final_url": page.url,
            "page_title": (page.title() or "")[:160],
            "summary": summary,
            "fill_errors": errors,
            "submit_candidates": candidates[:3],
            "captcha_visible": _captcha_present(page),
        }
        return {"fields": plan, "meta": meta}


# ---------------------------------------------------------------------------
# Submit (only after approval)
# ---------------------------------------------------------------------------


def _pair_for_submit(plan: list[dict], groups: list[FieldGroup]) -> tuple[list[tuple[dict, FieldGroup | None]], list[FieldGroup], list[FieldGroup]]:
    by_uid = {g.uid: g for g in groups}
    used: set[str] = set()
    pairs: list[tuple[dict, FieldGroup | None]] = []
    for f in plan:
        g = by_uid.get(f["uid"])
        if g is not None and g.uid not in used and _compatible(f, g):
            pairs.append((f, g))
            used.add(g.uid)
            continue
        g = next((x for x in groups if x.uid not in used and _compatible(f, x)), None)
        if g is not None:
            pairs.append((f, g))
            used.add(g.uid)
        else:
            pairs.append((f, None))
    extras = [g for g in groups if g.uid not in used]
    return pairs, extras, list(by_uid.values())


def _choose_submit(candidates: list[dict], meta: dict | None) -> dict:
    meta = meta or {}
    stored = (meta.get("submit_candidates") or [{}])[0].get("selector") if meta.get("submit_candidates") else None
    if stored:
        for c in candidates:
            if c.get("selector") == stored:
                return c
    return candidates[0]


def _click_submit(page, chosen: dict) -> bool:  # noqa: ANN001
    try:
        page.locator(chosen["selector"]).first.click(timeout=10_000)
        return True
    except PlaywrightError:
        pass
    try:
        clicked = page.evaluate(
            """(text) => {
                const norm = s => (s || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                const want = norm(text);
                for (const el of Array.from(document.querySelectorAll('button, input[type="submit"], [role="button"]'))) {
                    const r = el.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0 || el.disabled) continue;
                    if (norm(el.innerText || el.value || el.getAttribute('aria-label') || '') === want) { el.click(); return true; }
                }
                return false;
            }""",
            chosen.get("text", ""),
        )
        return bool(clicked)
    except PlaywrightError:
        return False


def _find_success(before_text: str, after_text: str, before_url: str, after_url: str) -> str | None:
    lowered_before = before_text.lower()
    for m in SUCCESS_RE.finditer(after_text):
        phrase = m.group(0)
        already = phrase.lower() in lowered_before and after_url == before_url
        if already:
            continue
        start = max(0, m.start() - 10)
        end = min(len(after_text), m.end() + 190)
        return one_line(after_text[start:end])[:240]
    if after_url != before_url and SUCCESS_URL_RE.search(after_url):
        # A success-looking URL is enough if the form is gone or the path clearly says thanks/submitted.
        return "Application submitted — confirmation page reached."
    return None


def _await_submission(page, before_text: str, before_url: str) -> dict:  # noqa: ANN001
    deadline = time.monotonic() + 28.0
    started = time.monotonic()
    while time.monotonic() < deadline:
        try:
            page.wait_for_timeout(500)
        except PlaywrightError:
            pass
        if _captcha_present(page):
            return {
                "outcome": "needs_human",
                "error": "A CAPTCHA or human-verification challenge appeared. ApplyPilot does not bypass these — finish the application manually on the employer's site, then mark it withdrawn here if you submitted it.",
                "confirmation": "",
            }
        after_text = _body_text(page)
        url_now = page.url
        confirmation = _find_success(before_text, after_text, before_url, url_now)
        if confirmation:
            # Avoid a false positive from a URL change alone when the form is still sitting there.
            if confirmation.startswith("Application submitted — confirmation page") and _form_controls(page):
                pass
            else:
                return {"outcome": "submitted", "error": "", "confirmation": confirmation}
        # Validation errors usually appear within a couple of seconds; fail fast instead of waiting.
        if time.monotonic() - started > 2.0:
            errors = []
            try:
                errors = page.evaluate(ERRORS_JS) or []
            except PlaywrightError:
                pass
            if errors:
                return {"outcome": "failed", "error": "The form was not accepted: " + "; ".join(errors)[:300], "confirmation": ""}
        # If the form and any submit button vanished, look once more for a success signal.
        if time.monotonic() - started > 4.0 and not _form_controls(page):
            after_text = _body_text(page)
            confirmation = _find_success(before_text, after_text, before_url, page.url)
            if confirmation:
                return {"outcome": "submitted", "error": "", "confirmation": confirmation}
    # Timeout: never report submitted without evidence, and never invite a blind retry.
    errors = []
    try:
        errors = page.evaluate(ERRORS_JS) or []
    except PlaywrightError:
        pass
    if errors:
        return {"outcome": "failed", "error": "The form was not accepted: " + "; ".join(errors)[:300], "confirmation": ""}
    return {
        "outcome": "needs_human",
        "error": "The page did not show a clear confirmation after submitting. Check the employer's site or your email before re-applying.",
        "confirmation": "",
    }


def submit_application(
    *,
    url: str,
    settings: Settings,
    plan: list[dict],
    meta: dict | None,
    resume_path: Path | str | None,
    cover_letter_path: Path | str | None,
    screenshot_path: Path | None = None,
) -> dict:
    """Re-open the form, refill the approved values, submit, and detect the outcome."""
    with _session(settings) as page:
        raw = _open_form(page, resolve_url(url, settings.public_base_url), settings)
        groups = group_raw_fields(raw)
        pairs, extras, _ = _pair_for_submit(plan, groups)

        missing = [f.get("label") or f.get("uid", "") for f in plan if f.get("required") and _is_empty(f)]
        if missing:
            raise AutomationError("These required fields are empty: " + ", ".join(missing[:8]), kind="needs_review")
        unseen_required = [g.label or g.name or g.id or "unnamed field" for g in extras if g.required]
        if unseen_required:
            raise AutomationError(
                "The form now has required fields that were not in the reviewed draft: " + ", ".join(unseen_required[:6]) + ". Prepare the application again.",
                kind="needs_review",
            )

        files = {
            "resume": str(resume_path) if resume_path else None,
            "cover_letter": str(cover_letter_path) if cover_letter_path else None,
        }
        errors = _fill_pairs(page, pairs, files)
        if errors:
            raise AutomationError("The approved values could not be filled: " + "; ".join(errors[:5]), kind="needs_review")
        page.wait_for_timeout(800)

        if _captcha_present(page):
            if screenshot_path:
                _screenshot(page, Path(screenshot_path))
            return {
                "outcome": "needs_human",
                "error": "A CAPTCHA or human-verification challenge is present on the form. ApplyPilot does not bypass these — complete the application manually on the employer's site.",
                "confirmation": "",
                "screenshot_taken": bool(screenshot_path),
            }

        try:
            candidates = page.evaluate(SUBMIT_JS) or []
        except PlaywrightError:
            candidates = []
        if not candidates:
            raise AutomationError("Could not find the submit button on the form. Open the job link and apply manually.", kind="needs_human")
        chosen = _choose_submit(candidates, meta)
        before_text = _body_text(page)
        before_url = page.url
        if not _click_submit(page, chosen):
            raise AutomationError("The submit button could not be clicked. Open the job link and apply manually.", kind="needs_human")

        result = _await_submission(page, before_text, before_url)
        shot_ok = _screenshot(page, Path(screenshot_path)) if screenshot_path else False
        result["screenshot_taken"] = shot_ok
        result["final_url"] = page.url
        return result
