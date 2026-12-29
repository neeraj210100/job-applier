/* ApplyPilot frontend — core utilities, shell, router, global fetch polling. */
(function () {
  'use strict';
  const AP = (window.AP = window.AP || {});
  AP.actions = {};
  AP.forms = {};
  AP.inputHandlers = [];
  AP.pages = {};
  AP.views = {};

  AP.state = {
    meta: null,
    settings: null,
    ai: { configured: false, model: '' },
    dashboard: null,
    platforms: { catalog: [], accounts: [] },
    platformsLoaded: false,
    jobs: [],
    jobsTotal: 0,
    jobsLoaded: false,
    jobsFilter: { q: '', platform: '', min_score: 'default', sort: 'score', include_ignored: false },
    jobDetail: null,
    jobBusy: {},
    applications: [],
    appsLoaded: false,
    appsFilter: 'all',
    appDetail: null,
    appBusy: false,
    reviewDraft: null,
    reviewOriginal: null,
    reviewDirty: {},
    reviewTab: 'fields',
    profile: null,
    profileLoaded: false,
    resumes: [],
    resumesLoaded: false,
    resumeOpenText: {},
    fetchRunning: false,
    fetchPollTimer: null,
    wasFetchRunning: false,
    fetchStarting: false,
    appPollTimer: null,
    drawer: null,
    modal: null,
    confirm: null,
    view: 'dashboard',
    routeId: null,
    uploadBusy: false,
    resBusy: {},
  };

  /* ------------------------------ helpers ------------------------------ */
  AP.esc = function (value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  };
  const esc = AP.esc;
  AP.attr = esc;

  AP.icon = function (name, size, extraClass) {
    const body = ICONS[name] || ICONS.dot || '';
    return `<svg class="${extraClass || ''}" width="${size || 18}" height="${size || 18}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  };
  const icon = AP.icon;

  AP.api = async function (path, opts) {
    opts = opts || {};
    const init = { method: opts.method || 'GET', headers: {} };
    if (opts.formData) init.body = opts.formData;
    else if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch (e) {
      const err = new Error('Could not reach the ApplyPilot server. Is it still running?');
      err.network = true;
      throw err;
    }
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      const err = new Error((data && data.detail) || `Request failed (${res.status})`);
      err.status = res.status;
      err.data = data || {};
      throw err;
    }
    return data;
  };
  const api = AP.api;

  AP.fmtDateTime = function (iso, opts) {
    if (!iso) return '—';
    let d;
    if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
      const p = iso.split('-').map(Number);
      d = new Date(p[0], p[1] - 1, p[2]);
    } else d = new Date(iso);
    if (isNaN(d.getTime())) return '—';
    const o = opts || { day: 'numeric', month: 'short' };
    try { return new Intl.DateTimeFormat(undefined, o).format(d); } catch (e) { return d.toLocaleDateString(); }
  };
  AP.fmtTime = function (iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '—';
    try { return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }).format(d); } catch (e) { return d.toLocaleString(); }
  };
  AP.relTime = function (iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    const s = Math.max(0, Math.round((Date.now() - d.getTime()) / 1000));
    if (s < 45) return 'just now';
    if (s < 3600) return Math.round(s / 60) + 'm ago';
    if (s < 86400) return Math.round(s / 3600) + 'h ago';
    if (s < 172800) return 'yesterday';
    if (s < 86400 * 30) return Math.round(s / 86400) + 'd ago';
    return AP.fmtDateTime(iso);
  };
  AP.fmtBytes = function (n) {
    if (!n && n !== 0) return '—';
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(0) + ' KB';
    return (n / (1024 * 1024)).toFixed(1) + ' MB';
  };
  AP.range = function (from, to) {
    if (from == null && to == null) return '—';
    if (from && to) return `${from} – ${to}`;
    return String(from != null ? from : to);
  };
  AP.pluralize = function (n, one, many) { return `${n} ${n === 1 ? one : (many || one + 's')}`; };
  AP.toArray = function (value) {
    if (Array.isArray(value)) return value;
    if (value == null || value === '') return [];
    return String(value).split(',').map((s) => s.trim()).filter(Boolean);
  };
  AP.humanList = function (items) {
    const arr = (items || []).filter(Boolean);
    if (!arr.length) return '';
    if (arr.length === 1) return arr[0];
    if (arr.length === 2) return arr[0] + ' and ' + arr[1];
    return arr.slice(0, -1).join(', ') + ' and ' + arr[arr.length - 1];
  };

  AP.resolveUrl = function (url) {
    if (!url) return '#';
    try {
      const u = new URL(url, window.location.origin);
      if (u.protocol === 'http:' || u.protocol === 'https:') return u.href;
    } catch (e) {}
    return '#';
  };

  const PLATFORM_NAMES = { demo: 'Demo Board', greenhouse: 'Greenhouse', lever: 'Lever', remoteok: 'Remote OK', adzuna: 'Adzuna', instahyre: 'Instahyre' };
  AP.platformName = function (key) { return PLATFORM_NAMES[key] || (key ? key.charAt(0).toUpperCase() + key.slice(1) : 'Source'); };
  AP.platformInitials = function (key) {
    return ({ demo: 'DB', greenhouse: 'GH', lever: 'LV', remoteok: 'RO', adzuna: 'AZ', instahyre: 'IH' }[key]) || AP.platformName(key).slice(0, 2).toUpperCase();
  };

  const STATUS_LABELS = {
    preparing: 'Preparing', awaiting_approval: 'Awaiting approval', submitting: 'Submitting', submitted: 'Submitted',
    failed: 'Failed', needs_human: 'Needs attention', manual: 'Manual apply', withdrawn: 'Withdrawn',
    new: 'New', shortlisted: 'Shortlisted', ignored: 'Ignored', applied: 'Applied',
  };
  AP.statusLabel = function (s) { return STATUS_LABELS[s] || (s || '').replace(/_/g, ' '); };
  AP.statusBadge = function (s) { return `<span class="status ${esc(s)}">${esc(AP.statusLabel(s))}</span>`; };

  AP.scoreClass = function (score) {
    if (score >= 75) return 'high';
    if (score >= 60) return 'good';
    if (score >= 45) return 'fair';
    return 'weak';
  };
  AP.scoreRing = function (score) {
    const pct = Math.max(0, Math.min(100, Number(score) || 0));
    return `<div class="score-ring ${AP.scoreClass(pct)}" title="Match score ${Math.round(pct)} / 100">
      <svg viewBox="0 0 48 48"><circle class="ring-bg" cx="24" cy="24" r="20"></circle>
      <circle class="ring-fill" cx="24" cy="24" r="20" pathLength="100" stroke-dasharray="${pct} 100"></circle></svg>
      <span class="score-num">${Math.round(pct)}</span></div>`;
  };

  AP.sourceLabel = function (src) {
    if (!src) return 'Not filled';
    if (src.indexOf('profile.') === 0) return 'From profile';
    const map = {
      'resume.upload': 'Resume file', 'cover_letter.generated': 'Generated cover letter', custom_answer: 'Saved answer',
      eeo_default: 'EEO · decline', consent: 'Consent', needs_input: 'Needs input', user_edit: 'Edited by you',
      eeo_skipped: 'Skipped', unmapped: 'Unmapped',
    };
    return map[src] || src;
  };
  AP.sourceBadgeClass = function (src) {
    if (src === 'needs_input' || src === 'unmapped') return 'amber';
    if (src === 'user_edit') return 'brand';
    if (src === 'consent' || src === 'resume.upload' || src === 'cover_letter.generated') return 'green';
    return 'slate';
  };
  AP.initials = function (title) {
    const words = String(title || '?').replace(/[^A-Za-z0-9 ]/g, ' ').trim().split(/\s+/).filter(Boolean);
    return (words.slice(0, 2).map((w) => w[0]).join('') || '?').toUpperCase();
  };

  AP.splitLines = function (text) {
    return String(text || '').replace(/\r/g, '').split('\n').map((s) => s.trim()).filter(Boolean);
  };

  /* ------------------------------ toasts ------------------------------ */
  AP.toast = function (message, type) {
    type = type || 'success';
    const root = document.getElementById('toasts');
    if (!root) return;
    const t = document.createElement('div');
    t.className = 'toast ' + type;
    const ic = type === 'success' ? 'checkCircle' : type === 'error' ? 'alert' : type === 'warn' ? 'alert' : 'info';
    t.innerHTML = `${icon(ic, 17)}<div class="grow">${esc(message)}</div><button class="toast-x" aria-label="Dismiss">${icon('x', 14)}</button>`;
    t.querySelector('.toast-x').addEventListener('click', () => t.remove());
    root.appendChild(t);
    setTimeout(() => { if (t.parentNode) t.remove(); }, type === 'error' ? 8000 : 4800);
  };

  /* ------------------------------ modals ------------------------------ */
  AP.openModal = function (html, opts) {
    opts = opts || {};
    AP.state.modal = { wide: !!opts.wide };
    const root = document.getElementById('modal-root');
    root.innerHTML = `<div class="modal-overlay"><div class="modal ${opts.wide ? 'wide' : ''}" role="dialog" aria-modal="true">${html}</div></div>`;
    const first = root.querySelector('input:not([type=hidden]):not([readonly]), select, textarea');
    if (first) setTimeout(() => { try { first.focus(); } catch (e) {} }, 40);
  };
  AP.closeModal = function () {
    AP.state.modal = null;
    AP.state.confirm = null;
    const root = document.getElementById('modal-root');
    if (root) root.innerHTML = '';
  };
  AP.closeConfirm = function () { AP.closeModal(); };

  AP.confirmAction = async function (spec) {
    // spec: { title, message (html-safe string), confirmLabel, danger, onConfirm: async () => {} }
    AP.state.confirm = spec;
    AP.openModal(`
      <div class="modal-head"><div><div class="modal-title">${esc(spec.title)}</div></div>
        <button class="icon-btn" data-action="close-confirm" aria-label="Close">${icon('x', 17)}</button></div>
      <div class="modal-body"><p>${esc(spec.message)}</p></div>
      <div class="modal-actions">
        <button type="button" class="btn ghost" data-action="close-confirm">Cancel</button>
        <button type="button" class="btn ${spec.danger ? 'danger-solid' : 'primary'}" data-action="run-confirm" id="confirm-ok">${esc(spec.confirmLabel || 'Confirm')}</button>
      </div>`, { wide: false });
  };

  /* ------------------------------ drawer ------------------------------ */
  AP.openDrawer = function (html, opts) {
    opts = opts || {};
    AP.state.drawer = { base: opts.base || null, wide: !!opts.wide };
    const root = document.getElementById('drawer-root');
    root.innerHTML = `<div class="drawer-overlay"><aside class="drawer ${opts.wide ? 'wide' : ''}" role="dialog" aria-modal="true">${html}</aside></div>`;
  };
  AP.closeDrawerRoot = function () {
    AP.state.drawer = null;
    const root = document.getElementById('drawer-root');
    if (root) root.innerHTML = '';
  };
  AP.closeDrawer = function () {
    const d = AP.state.drawer;
    const base = d && d.base;
    AP.closeDrawerRoot();
    if (base && location.hash !== base) location.hash = base;
    else if (!base) AP.renderRoute();
  };

  /* ------------------------------ shell ------------------------------ */
  AP.renderSidebar = function () {
    const el = document.getElementById('sidebar');
    if (!el) return;
    const item = (key, href, ic, label, badgeId, badgeClass) => `
      <a class="nav-item" data-nav="${key}" href="${href}">${icon(ic, 18)}<span class="nav-label">${label}</span>${badgeId ? `<span class="nav-badge ${badgeClass || ''}" id="${badgeId}" hidden></span>` : ''}</a>`;
    el.innerHTML = `
      <a class="brand" href="#/dashboard">
        <span class="brand-mark">${icon('send', 19)}</span>
        <span><span class="brand-name">ApplyPilot</span><div class="brand-sub">Job search, on autopilot</div></span>
      </a>
      <nav aria-label="Main">
        ${item('dashboard', '#/dashboard', 'dashboard', 'Dashboard')}
        ${item('jobs', '#/jobs', 'briefcase', 'Job matches', 'nav-jobs-badge', 'brand')}
        ${item('applications', '#/applications', 'send', 'Applications', 'nav-apps-badge', 'accent')}
        <div class="nav-section">Setup</div>
        ${item('profile', '#/profile', 'user', 'Profile')}
        ${item('resume', '#/resume', 'file', 'Resume & CV')}
        ${item('platforms', '#/platforms', 'plug', 'Job platforms')}
        ${item('settings', '#/settings', 'settings', 'Automation')}
      </nav>
      <div class="sidebar-spacer"></div>
      <div class="side-card">
        <div class="side-card-title">${icon('shield', 14)} Human in the loop</div>
        <p>Every application is prefilled first. Nothing is submitted until you review it and press Approve.</p>
      </div>
      <div class="ai-chip"><span class="ai-dot" id="ai-dot"></span><span id="ai-chip-text">Checking AI status…</span></div>`;
  };
  AP.updateAiChip = function () {
    const ai = AP.state.ai || {};
    const dot = document.getElementById('ai-dot');
    const text = document.getElementById('ai-chip-text');
    if (dot) dot.classList.toggle('on', !!ai.configured);
    if (text) text.textContent = ai.configured ? `Claude rewrite ready · ${ai.model || 'Claude'}` : 'Deterministic tailoring · no AI key';
  };
  AP.updateNav = function (view) {
    document.querySelectorAll('.nav-item[data-nav]').forEach((a) => a.classList.toggle('active', a.getAttribute('data-nav') === view));
  };
  AP.setTopbar = function (title, eyebrow) {
    const t = document.getElementById('page-title');
    const e = document.getElementById('page-eyebrow');
    if (t) t.textContent = title;
    if (e) e.textContent = eyebrow || 'ApplyPilot';
    document.title = `${title} · ApplyPilot`;
  };
  AP.openSidebar = function () {
    document.getElementById('sidebar').classList.add('open');
    document.getElementById('sidebar-scrim').classList.add('show');
  };
  AP.closeSidebar = function () {
    const s = document.getElementById('sidebar');
    const sc = document.getElementById('sidebar-scrim');
    if (s) s.classList.remove('open');
    if (sc) sc.classList.remove('show');
  };

  AP.refreshBadges = async function () {
    try {
      const d = await api('/api/dashboard');
      AP.state.dashboard = d;
      AP.state.settings = d.settings;
      AP.state.ai = d.ai;
      AP.updateAiChip();
      const jobsBadge = document.getElementById('nav-jobs-badge');
      const appsBadge = document.getElementById('nav-apps-badge');
      const jobsN = d.stats.matched_jobs || 0;
      const appsN = (d.stats.awaiting_approval || 0) + (d.stats.needs_human || 0);
      if (jobsBadge) { jobsBadge.hidden = jobsN === 0; jobsBadge.textContent = jobsN > 99 ? '99+' : String(jobsN); }
      if (appsBadge) { appsBadge.hidden = appsN === 0; appsBadge.textContent = appsN > 99 ? '99+' : String(appsN); }
    } catch (e) { /* non-critical */ }
  };

  /* ------------------------------ router ------------------------------ */
  const PAGE_META = {
    dashboard: { title: 'Dashboard', eyebrow: 'Overview' },
    jobs: { title: 'Job matches', eyebrow: 'Find roles' },
    applications: { title: 'Applications', eyebrow: 'Review & approve' },
    profile: { title: 'Profile', eyebrow: 'Setup' },
    resume: { title: 'Resume & CV', eyebrow: 'Setup' },
    platforms: { title: 'Job platforms', eyebrow: 'Setup' },
    settings: { title: 'Automation', eyebrow: 'Setup' },
  };
  AP.parseHash = function () {
    const raw = (location.hash || '').replace(/^#\/?/, '');
    const [pathPart] = raw.split('?');
    const parts = pathPart.split('/').filter(Boolean);
    return { view: parts[0] || 'dashboard', id: parts[1] || null };
  };
  AP.navigate = function (hash) {
    if (location.hash === hash) AP.renderRoute();
    else location.hash = hash;
  };
  AP.renderRoute = async function (opts) {
    opts = opts || {};
    const { view, id } = AP.parseHash();
    if (!PAGE_META[view] || !AP.pages[view]) { location.hash = '#/dashboard'; return; }
    AP.state.view = view;
    AP.state.routeId = id;
    AP.updateNav(view);
    AP.closeSidebar();
    const meta = PAGE_META[view];
    AP.setTopbar(meta.title, meta.eyebrow);
    if (AP.state.drawer && !id) AP.closeDrawerRoot();
    if (!opts.keepScroll) window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
    try {
      await AP.pages[view](id);
    } catch (err) {
      AP.renderRouteError(err);
    }
    AP.refreshBadges();
  };
  AP.viewShell = function (title, subtitle, actionsHtml) {
    return `<div class="view-head"><div><h1>${esc(title)}</h1><p>${subtitle || ''}</p></div>${actionsHtml ? `<div class="view-actions">${actionsHtml}</div>` : ''}</div>`;
  };
  AP.loadingHtml = function (label) {
    return `<div class="loading-state"><span class="spinner lg"></span><strong>${esc(label || 'Loading…')}</strong></div>`;
  };
  AP.emptyHtml = function (iconName, title, text, actionsHtml) {
    return `<div class="empty"><div class="empty-icon">${icon(iconName, 25)}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${actionsHtml ? `<div class="actions">${actionsHtml}</div>` : ''}</div>`;
  };
  AP.renderRouteError = function (err) {
    const view = document.getElementById('view');
    if (!view) return;
    view.innerHTML = `<div class="card card-pad" style="margin-top:16px">${AP.emptyHtml('alert', 'Something went wrong', err && err.message ? err.message : 'Unknown error', `<button type="button" class="btn primary" data-action="retry-route">${icon('refresh', 16)} Try again</button>`)}</div>`;
  };

  /* ------------------------------ global fetch ------------------------------ */
  AP.setFetchButton = function (running) {
    const btn = document.getElementById('global-fetch-btn');
    if (!btn) return;
    AP.state.fetchRunning = !!running;
    btn.disabled = !!running;
    btn.innerHTML = running ? `<span class="spinner"></span><span class="btn-label">Fetching…</span>` : `${icon('refresh', 15)}<span class="btn-label">Fetch now</span>`;
  };
  AP.startFetch = async function (opts) {
    opts = opts || {};
    if (AP.state.fetchStarting) return;
    AP.state.fetchStarting = true;
    try {
      const res = await api('/api/fetch', { method: 'POST' });
      if (res.started) AP.toast('Fetch started — scanning your enabled sources.', 'info');
      else if (!opts.quiet) AP.toast('A fetch is already running.', 'info');
      AP.setFetchButton(true);
      AP.pollFetch();
    } catch (err) {
      AP.toast(err.message, 'error');
    } finally {
      AP.state.fetchStarting = false;
    }
  };
  const TRIGGER_LABELS = { manual: 'Manual fetch', schedule: 'Scheduled fetch', quickstart: 'Sample fetch' };
  AP.describeFetchRun = function (run) {
    if (!run) return 'No fetch has run yet.';
    const head = TRIGGER_LABELS[run.details && run.details.trigger] || 'Fetch';
    const parts = [`${run.scanned} job${run.scanned === 1 ? '' : 's'} scanned`, `${run.new_jobs} new`, `${run.matched} above ${run.details && run.details.min_match_score != null ? run.details.min_match_score : ''}%`];
    return `${head}: ${parts.join(' · ')}`;
  };
  AP.pollFetch = async function (silent) {
    if (AP.state.fetchPollTimer) { clearTimeout(AP.state.fetchPollTimer); AP.state.fetchPollTimer = null; }
    let st;
    try {
      st = await api('/api/fetch/status');
    } catch (e) {
      AP.setFetchButton(false);
      return;
    }
    if (st.running) {
      AP.state.wasFetchRunning = true;
      AP.setFetchButton(true);
      AP.state.fetchPollTimer = setTimeout(() => AP.pollFetch(), 1500);
      return;
    }
    AP.setFetchButton(false);
    const finished = AP.state.wasFetchRunning;
    AP.state.wasFetchRunning = false;
    if (finished) {
      const run = st.latest_run;
      if (run) {
        const type = run.status === 'completed' ? 'success' : run.status === 'failed' ? 'error' : 'warn';
        let msg = `Fetch finished — ${run.new_jobs} new job${run.new_jobs === 1 ? '' : 's'}, ${run.matched} above your match threshold.`;
        if (run.errors && run.errors.length) msg += ` ${run.errors.length} source warning${run.errors.length === 1 ? '' : 's'}.`;
        AP.toast(msg, type);
      }
      const v = AP.state.view;
      if (v === 'dashboard' || v === 'jobs' || v === 'platforms') {
        if (!AP.parseHash().id) AP.renderRoute({ keepScroll: true });
        else if (v === 'jobs' && AP.views.refreshJobDrawer) AP.views.refreshJobDrawer();
      }
    } else if (!silent) {
      // initial status check with nothing running: nothing to do
    }
  };

  /* ------------------------------ global events ------------------------------ */
  AP.registerActions = function (map) { Object.assign(AP.actions, map); };
  AP.registerInput = function (fn) { AP.inputHandlers.push(fn); };

  function bindEvents() {
    document.addEventListener('click', (e) => {
      const t = e.target;
      if (!(t instanceof Element)) return;
      if (t.classList.contains('modal-overlay')) { AP.closeModal(); return; }
      if (t.classList.contains('drawer-overlay')) { AP.closeDrawer(); return; }
      const el = t.closest('[data-action]');
      if (!el) return;
      const action = el.getAttribute('data-action');
      if (action === 'noop') { e.preventDefault(); return; }
      const handler = AP.actions[action];
      if (handler) {
        e.preventDefault();
        try { handler(el, e); } catch (err) { AP.toast(err.message || 'Action failed', 'error'); }
      }
    });
    document.addEventListener('input', (e) => { AP.inputHandlers.forEach((fn) => { try { fn(e); } catch (err) {} }); });
    document.addEventListener('change', (e) => { AP.inputHandlers.forEach((fn) => { try { fn(e); } catch (err) {} }); });
    document.addEventListener('submit', (e) => {
      const form = e.target instanceof Element ? e.target.closest('form[data-form]') : null;
      if (!form) return;
      const handler = AP.forms[form.getAttribute('data-form')];
      if (handler) { e.preventDefault(); handler(form, e); }
    });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if (AP.state.modal) { AP.closeModal(); return; }
      if (AP.state.drawer) AP.closeDrawer();
    });
    window.addEventListener('hashchange', () => AP.renderRoute());
  }

  AP.boot = async function () {
    AP.renderSidebar();
    const mm = document.querySelector('.mobile-menu');
    if (mm) mm.innerHTML = icon('menu', 20);
    bindEvents();
    try {
      const meta = await api('/api/meta');
      AP.state.meta = meta;
      AP.state.ai = meta.ai || AP.state.ai;
    } catch (e) { /* server may still be waking */ }
    try {
      const s = await api('/api/settings');
      AP.state.settings = s.settings;
      AP.state.ai = s.ai || AP.state.ai;
    } catch (e) {}
    AP.updateAiChip();
    if (!location.hash) history.replaceState(null, '', '#/dashboard');
    await AP.renderRoute();
    AP.pollFetch(true);
  };

  /* ------------------------------ icons ------------------------------ */
  const ICONS = {
    dashboard: '<rect x="3" y="3" width="7" height="7" rx="1.6"/><rect x="14" y="3" width="7" height="7" rx="1.6"/><rect x="3" y="14" width="7" height="7" rx="1.6"/><rect x="14" y="14" width="7" height="7" rx="1.6"/>',
    briefcase: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M3 13h18"/>',
    send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h8"/>',
    plug: '<path d="M12 22v-5"/><path d="M9 8V2h6v6"/><path d="M6 8h12v5a6 6 0 0 1-12 0Z"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 8.9 19.3a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.7 15a1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.7 8.9a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.7a1.7 1.7 0 0 0 1.03-1.56V3a2 2 0 1 1 4 0v.09A1.7 1.7 0 0 0 15 4.7a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.3 9c.14.35.42.63.77.77H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1.23Z"/>',
    refresh: '<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16"/><path d="M3 21v-5h5"/><path d="M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5"/>',
    sparkles: '<path d="m12 3-1.9 5.1a2 2 0 0 1-1.2 1.2L4 11l4.9 1.7a2 2 0 0 1 1.2 1.2L12 19l1.9-5.1a2 2 0 0 1 1.2-1.2L20 11l-4.9-1.7a2 2 0 0 1-1.2-1.2Z"/><path d="M5 3v4M3 5h4M19 17v4M17 19h4"/>',
    building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01M12 6h.01M16 6h.01M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01"/>',
    mapPin: '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    external: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    check: '<path d="m20 6-11 11-5-5"/>',
    checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 4.8-5.2"/>',
    x: '<path d="M18 6 6 18M6 6l12 12"/>',
    alert: '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    trash: '<path d="M3 6h18"/><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    chevronRight: '<path d="m9 18 6-6-6-6"/>',
    arrowLeft: '<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>',
    arrowRight: '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    star: '<path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21 7 14.2 2 9.3l6.9-1Z"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
    play: '<path d="m6 3 14 9-14 9Z"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7Z"/>',
    lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    dot: '<circle cx="12" cy="12" r="3"/>',
    inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6Z"/>',
    sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    wand: '<path d="m15 4 5 5"/><path d="M3 21 17.5 6.5a2.1 2.1 0 0 1 3 3L6 24"/><path d="M9 3v3M7.5 4.5h3M19 13v3M17.5 14.5h3"/>',
  };
  AP.ICONS = ICONS;

  /* ------------------------------ core actions ------------------------------ */
  AP.registerActions({
    'fetch-now': () => AP.startFetch(),
    'toggle-sidebar': () => AP.openSidebar(),
    'close-sidebar': () => AP.closeSidebar(),
    'close-drawer': () => AP.closeDrawer(),
    'close-modal': () => AP.closeModal(),
    'close-confirm': () => AP.closeConfirm(),
    'run-confirm': async (el) => {
      const spec = AP.state.confirm;
      if (!spec) return;
      const btn = document.getElementById('confirm-ok');
      if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>Working…'; }
      try {
        await spec.onConfirm();
        AP.closeModal();
      } catch (err) {
        AP.closeModal();
        AP.toast(err.message || 'Action failed', 'error');
      }
    },
    'retry-route': () => AP.renderRoute(),
  });

  document.addEventListener('DOMContentLoaded', () => AP.boot());
})();
