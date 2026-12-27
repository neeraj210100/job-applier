"""JavaScript snippets evaluated inside the application page."""

EXTRACT_JS = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const cssEscape = (s) => (window.CSS && CSS.escape) ? CSS.escape(s) : String(s).replace(/["\\]/g, '\\$&');

  const isVisible = (el) => {
    if (!el || !el.isConnected) return false;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return true;
    if (el.labels && el.labels.length) {
      for (const l of el.labels) {
        const lr = l.getBoundingClientRect();
        if (lr.width > 0 && lr.height > 0) return true;
      }
    }
    const wrap = el.closest('label');
    if (wrap) {
      const wr = wrap.getBoundingClientRect();
      if (wr.width > 0 && wr.height > 0) return true;
    }
    return false;
  };

  const labelFor = (el) => {
    const type = ((el.getAttribute('type') || '') + '').toLowerCase();
    const isChoice = type === 'radio' || type === 'checkbox';
    // A choice input is often nested inside an outer question <label>; prefer the innermost label.
    if (isChoice) {
      const inner = el.closest('label');
      if (inner) {
        const t = clean(inner.innerText || inner.textContent || '');
        if (t && t.length <= 140) return t;
      }
    }
    const candidates = [];
    if (el.labels && el.labels.length) {
      for (const l of el.labels) { const t = clean(l.innerText || l.textContent || ''); if (t) candidates.push(t); }
    }
    const aria = el.getAttribute('aria-label');
    if (aria && clean(aria)) candidates.push(clean(aria));
    const alb = el.getAttribute('aria-labelledby');
    if (alb) {
      const t = clean(alb.split(/\s+/).map(id => { const n = document.getElementById(id); return n ? (n.innerText || n.textContent || '') : ''; }).join(' '));
      if (t) candidates.push(t);
    }
    if (!candidates.length && el.id) {
      try {
        const l = document.querySelector('label[for="' + cssEscape(el.id) + '"]');
        if (l) { const t = clean(l.innerText || l.textContent || ''); if (t) candidates.push(t); }
      } catch (e) {}
    }
    if (!candidates.length) {
      const l = el.closest('label');
      if (l) { const t = clean(l.innerText || l.textContent || ''); if (t) candidates.push(t); }
    }
    if (!candidates.length) return '';
    // Prefer the most concise candidate: avoids option lists and duplicated accessible names.
    candidates.sort((a, b) => a.length - b.length);
    return candidates[0];
  };

  const shortenSelectLabel = (label, el) => {
    let t = clean(label || '');
    if (el.tagName !== 'SELECT' || t.length <= 60) return t;
    let cut = t.length;
    for (const o of Array.from(el.options || [])) {
      const ot = clean(o.textContent || '');
      if (ot.length < 2 || /^(select|choose|please)/i.test(ot)) continue;
      const idx = t.indexOf(ot);
      if (idx > 0 && idx < cut) cut = idx;
    }
    t = clean(t.slice(0, cut)).replace(/[\s:–—-]*(select|choose|please select)\s*\.{0,3}\s*$/i, '').replace(/[\s:–—-]+$/, '');
    return t || clean(label || '');
  };

  const fileLabelFor = (el) => {
    const direct = labelFor(el);
    if (direct && !/^(attach|attach resume|cv|upload|choose file)$/i.test(direct)) {
      if (/resume|cover|cv|curriculum|upload|attach/i.test(direct)) return direct;
    }
    let p = el.parentElement;
    for (let i = 0; i < 7 && p; i++, p = p.parentElement) {
      const t = clean(p.innerText || '');
      if (!t || t.length > 420) continue;
      if (/resume|cover letter|\bcv\b|curriculum|upload.*document/i.test(t)) {
        return clean(t.replace(/accepted file types?:[^]*?(?=(attach|enter manually|upload|$))/gi, ' ')).slice(0, 220);
      }
    }
    return direct || '';
  };

  const groupLabelFor = (el) => {
    const fs = el.closest('fieldset');
    if (fs) {
      const lg = fs.querySelector('legend');
      if (lg && clean(lg.innerText)) return clean(lg.innerText).slice(0, 320);
    }
    const rg = el.closest('[role="radiogroup"], [role="group"]');
    if (rg) {
      const al = rg.getAttribute('aria-label');
      if (al) return clean(al).slice(0, 320);
      const lb = rg.getAttribute('aria-labelledby');
      if (lb) {
        const t = lb.split(/\s+/).map(id => { const n = document.getElementById(id); return n ? (n.innerText || '') : ''; }).join(' ');
        if (clean(t)) return clean(t).slice(0, 320);
      }
    }
    let p = el.parentElement;
    for (let depth = 0; p && depth < 10; depth++, p = p.parentElement) {
      const tag = p.tagName;
      if (tag === 'FORM' || tag === 'BODY' || tag === 'MAIN' || tag === 'HTML') break;
      const cls = (typeof p.className === 'string') ? p.className : '';
      const isContainer = /question|field|form-group|form-item|input-container|application-form|section|card|radio-group|checkbox-group/i.test(cls) || tag === 'LI' || tag === 'FIELDSET';
      if (!isContainer) continue;
      const raw = clean(p.innerText || '');
      if (!raw || raw.length > 700) continue;
      let q = raw;
      const labels = Array.from(p.querySelectorAll('label')).map(l => clean(l.innerText || ''));
      for (const lab of labels) {
        if (lab && lab.length <= 70) q = q.split(lab).join(' ');
      }
      q = clean(q).replace(/^[\s*✱•\-–—]+/, '');
      if (q.length >= 5) return q.slice(0, 320);
      // Container only held option labels (e.g. an <li> wrapping one choice) — keep climbing.
    }
    return '';
  };

  const uniqueMatch = (sel, el) => {
    try {
      const list = document.querySelectorAll(sel);
      return list.length === 1 && list[0] === el;
    } catch (e) { return false; }
  };

  const selectorFor = (el) => {
    if (el.id && /^[A-Za-z][\w:\-]*$/.test(el.id)) {
      const sel = '#' + cssEscape(el.id);
      if (uniqueMatch(sel, el)) return sel;
    }
    if (el.name) {
      const sel = el.tagName.toLowerCase() + '[name="' + String(el.name).replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"]';
      if (uniqueMatch(sel, el)) return sel;
    }
    const path = [];
    let node = el;
    while (node && node.nodeType === 1 && node !== document.body && path.length < 9) {
      if (node.id && /^[A-Za-z][\w:\-]*$/.test(node.id)) {
        path.unshift('#' + cssEscape(node.id));
        break;
      }
      let part = node.tagName.toLowerCase();
      const parent = node.parentElement;
      if (parent) {
        const sibs = Array.from(parent.children).filter(c => c.tagName === node.tagName);
        if (sibs.length > 1) part += ':nth-of-type(' + (sibs.indexOf(node) + 1) + ')';
      }
      path.unshift(part);
      node = node.parentElement;
    }
    return path.join(' > ');
  };

  const CTRL = 'input:not([type="hidden"]):not([type="submit"]):not([type="button"]):not([type="reset"]):not([type="image"]):not([type="password"]), textarea, select';

  const scoreRoot = (root) => {
    let count = 0, hasFile = false, hasEmail = false, hasText = false;
    for (const el of Array.from(root.querySelectorAll(CTRL))) {
      const type = (el.getAttribute('type') || (el.tagName === 'INPUT' ? 'text' : el.tagName.toLowerCase())).toLowerCase();
      if (type === 'file') { hasFile = true; count += 1; continue; }
      if (el.disabled) continue;
      if (type === 'radio' || type === 'checkbox') { if (isVisible(el)) count += 1; continue; }
      if (!isVisible(el)) continue;
      count += 1;
      if (type === 'email' || /e-?mail/i.test((el.name || '') + ' ' + (el.id || ''))) hasEmail = true;
      if (el.tagName === 'TEXTAREA') hasText = true;
    }
    return count + (hasFile ? 4 : 0) + (hasEmail ? 2 : 0) + (hasText ? 1 : 0);
  };

  let root = null;
  let bestScore = 0;
  for (const f of Array.from(document.querySelectorAll('form'))) {
    const s = scoreRoot(f);
    if (s > bestScore) { bestScore = s; root = f; }
  }
  if (!root || bestScore < 4) {
    const main = document.querySelector('main, [role="main"]');
    if (main && scoreRoot(main) >= 4) root = main; else root = document.body;
  }

  const out = [];
  let idx = 0;
  for (const el of Array.from(root.querySelectorAll(CTRL))) {
    const tag = el.tagName.toLowerCase();
    const rawType = tag === 'input' ? (el.getAttribute('type') || 'text').toLowerCase() : (tag === 'select' ? 'select-one' : tag);
    if (['hidden', 'submit', 'button', 'reset', 'image', 'password', 'search'].includes(rawType)) continue;
    if (el.disabled) continue;
    const isFile = rawType === 'file';
    const isChoice = rawType === 'radio' || rawType === 'checkbox';
    if (!isFile && !isVisible(el)) continue;
    const role = el.getAttribute('role') || '';
    const isCombo = role === 'combobox' || !!el.closest('.select__control') || !!el.closest('[class*="select__control"]');
    if (el.readOnly && !isCombo) continue;

    const label = isFile ? fileLabelFor(el) : (tag === 'select' ? shortenSelectLabel(labelFor(el), el) : labelFor(el));
    if (!isFile && !isChoice && !isCombo) {
      const hasIdentity = el.id || el.name || el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || label;
      if (!hasIdentity) continue;
    }
    // Skip react-select's internal hidden required mirrors / anonymous helper inputs
    if (isCombo && !el.id && !el.name && !label && !el.getAttribute('aria-label')) continue;
    // Skip controls inside an unopened dropdown/menu
    if (el.closest('[role="listbox"]') && !isCombo) continue;

    let options = [];
    if (tag === 'select') {
      options = Array.from(el.options || []).map(o => ({ value: o.value, label: clean(o.textContent || o.label || '') }));
    }
    const labelStar = Array.from(el.labels || []).some(l => /[*✱]\s*$/.test(clean(l.innerText || ''))) || /[*✱]\s*$/.test(el.getAttribute('aria-label') || '') || /[*✱]\s*$/.test(label || '');
    const reqLabel = labelStar;
    const required = !!(el.required || el.getAttribute('aria-required') === 'true' || reqLabel);
    const groupLabel = isChoice ? groupLabelFor(el) : '';
    const maxattr = el.getAttribute('maxlength');
    const maxlength = maxattr && /^\d+$/.test(maxattr) ? parseInt(maxattr, 10) : null;
    let type = rawType;
    if (isCombo) type = 'combobox';
    else if (tag === 'select') type = 'select-one';
    out.push({
      idx: idx++,
      tag: tag,
      type: type,
      name: el.name || '',
      id: el.id || '',
      placeholder: el.getAttribute('placeholder') || '',
      aria: el.getAttribute('aria-label') || '',
      autocomplete: el.getAttribute('autocomplete') || '',
      label: clean(label),
      group_label: clean(groupLabel),
      required: required,
      options: options,
      selector: selectorFor(el),
      widget: isCombo ? 'react-select' : null,
      checked: !!el.checked,
      value: el.value || '',
      maxlength: maxlength,
    });
  }
  return out;
}
"""

SUBMIT_JS = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    if (!el || !el.isConnected) return false;
    const st = window.getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const bad = /(apply with|autofill|auto-fill|upload|attach|enter manually|save|draft|cancel|go back|\bback\b|accept|deny|decline|cookie|privacy|submit another|preview|edit|add another|remove|sign in|log in|login|register|subscribe|send message|contact)/i;
  const exactGood = {
    'submit application': 20, 'submit your application': 20, 'submit': 18,
    'send application': 17, 'send my application': 17, 'send your application': 17,
    'complete application': 16, 'complete your application': 16,
    'apply now': 11, 'apply': 7, 'apply for this job': 11, 'send': 9,
  };
  const candidates = [];
  const els = Array.from(document.querySelectorAll('button, input[type="submit"], input[type="button"], [role="button"]'));
  for (const el of els) {
    if (el.disabled) continue;
    if (!visible(el)) continue;
    const tag = el.tagName.toLowerCase();
    if (tag === 'a') continue;
    const text = clean(el.innerText || el.value || el.getAttribute('aria-label') || '');
    const low = text.toLowerCase();
    if (!low) continue;
    let score = 0;
    if (Object.prototype.hasOwnProperty.call(exactGood, low)) score = exactGood[low];
    else if (/^submit\b/.test(low)) score = 15;
    else if (/^send (my |your )?application\b/.test(low)) score = 14;
    else if (/submit|send application|complete application/.test(low)) score = 9;
    else if (/apply/.test(low)) score = 3;
    else continue;
    if ((el.getAttribute('type') || '').toLowerCase() === 'submit') score += 3;
    if (/^(btn-submit|submit|submit-application|submit_application)$/i.test(el.id || '')) score += 4;
    if (bad.test(low)) score -= 30;
    let sel = null;
    if (el.id) sel = '#' + (window.CSS && CSS.escape ? CSS.escape(el.id) : el.id);
    if (!sel) {
      const path = [];
      let node = el;
      while (node && node.nodeType === 1 && node !== document.body && path.length < 8) {
        let part = node.tagName.toLowerCase();
        if (node.id) { path.unshift('#' + (window.CSS && CSS.escape ? CSS.escape(node.id) : node.id)); break; }
        const parent = node.parentElement;
        if (parent) {
          const sibs = Array.from(parent.children).filter(c => c.tagName === node.tagName);
          if (sibs.length > 1) part += ':nth-of-type(' + (sibs.indexOf(node) + 1) + ')';
        }
        path.unshift(part);
        node = node.parentElement;
      }
      sel = path.join(' > ');
    }
    if (score > 0) candidates.push({ selector: sel, text: text, score: score, id: el.id || '' });
  }
  candidates.sort((a, b) => b.score - a.score);
  return candidates.slice(0, 6);
}
"""

CAPTCHA_JS = r"""
() => {
  const frames = Array.from(document.querySelectorAll('iframe'));
  for (const f of frames) {
    const src = (f.src || '').toLowerCase();
    const r = f.getBoundingClientRect();
    const st = window.getComputedStyle(f);
    const vis = r.width > 24 && r.height > 24 && st.display !== 'none' && st.visibility !== 'hidden';
    if (!vis) continue;
    const isChallenge =
      (src.includes('recaptcha') && src.includes('bframe')) ||
      (src.includes('hcaptcha') && src.includes('challenge')) ||
      src.includes('challenges.cloudflare.com');
    if (isChallenge) return true;
  }
  const text = ((document.body && document.body.innerText) || '').toLowerCase();
  return /verify (that )?you are (a )?human|complete the captcha|prove you are human|human verification|solve the captcha/.test(text);
}
"""

ERRORS_JS = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const sel = '[role="alert"], .error, .error-message, .field-error, .form-error, [class*="error-message"], [class*="form-error"], [data-testid*="error"]';
  const out = [];
  for (const el of Array.from(document.querySelectorAll(sel))) {
    const r = el.getBoundingClientRect();
    const st = window.getComputedStyle(el);
    if (r.width <= 0 || r.height <= 0 || st.display === 'none' || st.visibility === 'hidden') continue;
    const t = clean(el.innerText || '');
    if (t && t.length <= 240 && !out.includes(t)) out.push(t);
    if (out.length >= 4) break;
  }
  return out;
}
"""

CLICK_APPLY_JS = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const names = ['apply', 'apply now', 'apply for this job', 'apply for this position', 'start application'];
  const els = Array.from(document.querySelectorAll('button, a, [role="button"]'));
  for (const el of els) {
    if (el.disabled) continue;
    const r = el.getBoundingClientRect();
    const st = window.getComputedStyle(el);
    if (r.width <= 0 || r.height <= 0 || st.display === 'none' || st.visibility === 'hidden') continue;
    const text = clean(el.innerText || el.getAttribute('aria-label') || el.value || '').toLowerCase();
    if (!names.includes(text)) continue;
    if (el.closest('nav, header, footer')) continue;
    // Don't navigate away from the application host; a hosted apply page uses a button or same-page link.
    if (el.tagName.toLowerCase() === 'a') {
      const href = el.getAttribute('href') || '';
      if (href && !/^#|javascript:/i.test(href) && !/apply/i.test(href)) continue;
    }
    el.click();
    return text;
  }
  return '';
}
"""
