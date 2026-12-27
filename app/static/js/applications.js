/* Applications list + review-and-approve panel */
(function () {
  'use strict';
  const AP = window.AP;
  const esc = AP.esc;
  const icon = AP.icon;
  const IN_PROGRESS = ['preparing', 'submitting'];
  const FILTERS = [
    { key: 'all', label: 'All', match: () => true },
    { key: 'awaiting_approval', label: 'Awaiting approval', match: (a) => a.status === 'awaiting_approval' },
    { key: 'attention', label: 'Needs attention', match: (a) => a.status === 'needs_human' || a.status === 'failed' },
    { key: 'progress', label: 'In progress', match: (a) => IN_PROGRESS.indexOf(a.status) >= 0 },
    { key: 'submitted', label: 'Submitted', match: (a) => a.status === 'submitted' },
    { key: 'manual', label: 'Manual', match: (a) => a.status === 'manual' },
    { key: 'withdrawn', label: 'Withdrawn', match: (a) => a.status === 'withdrawn' },
  ];

  /* ------------------------------ list ------------------------------ */
  function appCard(a) {
    const job = a.job || {};
    const title = job.title || `Job #${a.job_id}`;
    const company = job.company || '';
    const score = job.match_score;
    const sub = [];
    if (company) sub.push(esc(company));
    if (job.platform) sub.push(esc(AP.platformName(job.platform)));
    if (a.resume_filename) sub.push(esc(a.resume_filename));
    if (a.tailored) sub.push('<span class="chip brand" style="padding:1px 6px">Tailored</span>');
    const missing = a.summary && a.summary.missing_required > 0 ? `${a.summary.missing_required} required field${a.summary.missing_required === 1 ? '' : 's'} need input` : '';
    const errorLine = a.status === 'failed' || a.status === 'needs_human' ? (a.error || '') : '';
    const cta = a.status === 'awaiting_approval'
      ? `<button type="button" class="btn primary sm" data-action="open-app" data-id="${a.id}">${icon('shield', 13)} Review &amp; approve</button>`
      : `<button type="button" class="btn ghost sm" data-action="open-app" data-id="${a.id}">Open ${icon('chevronRight', 13)}</button>`;
    return `<article class="app-card">
      <div class="app-logo">${esc(AP.initials(company || title))}</div>
      <div class="grow">
        <div class="flex items-center gap-8 wrap"><span class="app-title">${esc(title)}</span>${AP.statusBadge(a.status)}${score != null ? `<span class="chip ${AP.scoreClass(score) === 'high' ? 'green' : AP.scoreClass(score) === 'good' ? 'brand' : 'amber'}">${Math.round(score)}% match</span>` : ''}</div>
        <div class="app-sub">${sub.join('<span class="sep">·</span>')}</div>
        ${missing ? `<div class="small" style="color:var(--amber-700);margin-top:4px;font-weight:600">${esc(missing)}</div>` : ''}
        ${errorLine ? `<div class="app-error">${esc(errorLine.length > 150 ? errorLine.slice(0, 150) + '…' : errorLine)}</div>` : ''}
      </div>
      <div class="app-side"><span class="job-date">${esc(AP.relTime(a.updated_at || a.created_at))}</span>${cta}</div>
    </article>`;
  }

  function renderAppsChrome() {
    const filtersEl = document.getElementById('app-filters');
    const listEl = document.getElementById('apps-list');
    if (!filtersEl || !listEl) return;
    const apps = AP.state.applications || [];
    filtersEl.innerHTML = FILTERS.map((f) => {
      const n = apps.filter(f.match).length;
      if (f.key === 'progress' && n === 0) return '';
      if (f.key === 'manual' && n === 0) return '';
      if (f.key === 'withdrawn' && n === 0) return '';
      const active = AP.state.appsFilter === f.key ? 'active' : '';
      return `<button type="button" class="filter-pill ${active}" data-action="apps-filter" data-filter="${f.key}">${esc(f.label)} <span class="n">${n}</span></button>`;
    }).join('');
    const active = FILTERS.find((f) => f.key === AP.state.appsFilter) || FILTERS[0];
    const visible = apps.filter(active.match);
    if (!visible.length) {
      if (!apps.length) {
        listEl.innerHTML = `<div class="card">${AP.emptyHtml('send', 'No applications yet', 'Find a role you like in Job matches, open it, and press “Prepare application”. ApplyPilot will prefill the real form and bring it here for your approval.', `<a class="btn primary" href="#/jobs">${icon('briefcase', 15)} Browse job matches</a>`)}</div>`;
      } else {
        listEl.innerHTML = `<div class="card">${AP.emptyHtml('inbox', 'Nothing in this view', 'Applications with another status are under a different tab.', `<button type="button" class="btn ghost" data-action="apps-filter" data-filter="all">Show all applications</button>`)}</div>`;
      }
      return;
    }
    listEl.innerHTML = visible.map(appCard).join('');
  }

  function scheduleAppsPoll() {
    if (AP.state.appPollTimer) { clearTimeout(AP.state.appPollTimer); AP.state.appPollTimer = null; }
    const hasProgress = (AP.state.applications || []).some((a) => IN_PROGRESS.indexOf(a.status) >= 0);
    if (!hasProgress || AP.state.view !== 'applications') return;
    AP.state.appPollTimer = setTimeout(async () => {
      if (AP.state.view !== 'applications') return;
      await AP.views.reloadAppsList();
    }, 2000);
  }

  AP.views.reloadAppsList = async function () {
    try {
      const data = await AP.api('/api/applications');
      AP.state.applications = data.applications || [];
      AP.state.appsLoaded = true;
      if (AP.state.view === 'applications') renderAppsChrome();
      scheduleAppsPoll();
    } catch (e) { /* non-critical */ }
  };

  AP.pages.applications = async function (id) {
    const view = document.getElementById('view');
    view.innerHTML = AP.loadingHtml('Loading applications…');
    const data = await AP.api('/api/applications');
    AP.state.applications = data.applications || [];
    AP.state.appsLoaded = true;
    view.innerHTML = `
      ${AP.viewShell('Applications', 'Every prefilled application waits here for your approval. Nothing is submitted until you approve it.', `<a class="btn ghost" href="#/jobs">${icon('briefcase', 15)} Browse job matches</a>`)}
      <div class="tab-filters" id="app-filters"></div>
      <div id="apps-list" class="app-list"></div>`;
    renderAppsChrome();
    if (id) await openReview(id);
    else { AP.closeDrawerRoot(); stopReviewPoll(); scheduleAppsPoll(); }
  };

  AP.registerActions({
    'apps-filter': (el) => {
      AP.state.appsFilter = el.getAttribute('data-filter') || 'all';
      renderAppsChrome();
    },
  });

  /* ------------------------------ review: polling / loading ------------------------------ */
  function stopReviewPoll() {
    if (AP.state.reviewPollTimer) { clearTimeout(AP.state.reviewPollTimer); AP.state.reviewPollTimer = null; }
  }

  function startReviewPoll(appId) {
    stopReviewPoll();
    const app = AP.state.appDetail;
    if (!app || IN_PROGRESS.indexOf(app.status) < 0) return;
    AP.state.reviewPollTimer = setTimeout(async () => {
      if (AP.state.view !== 'applications' || String(AP.state.routeId) !== String(appId)) return;
      try {
        const data = await AP.api(`/api/applications/${appId}`);
        const prev = AP.state.appDetail;
        const next = data.application;
        if (prev && prev.status !== next.status) {
          AP.state.appDetail = next;
          initReviewDraft(next);
          AP.state.reviewTab = 'fields';
          renderReviewPanel(next);
          AP.views.reloadAppsList();
          if (next.status === 'awaiting_approval') AP.toast('Form prefilled — ready for your review.', 'success');
          else if (next.status === 'submitted') AP.toast('Application submitted.', 'success');
          else if (next.status === 'needs_human') AP.toast('Application needs your attention — open the review for details.', 'warn');
          else if (next.status === 'failed') AP.toast(next.error || 'The application attempt failed.', 'error');
        }
      } catch (e) { /* keep trying while in progress */ }
      if (AP.state.appDetail && IN_PROGRESS.indexOf(AP.state.appDetail.status) >= 0) startReviewPoll(appId);
    }, 1400);
  }

  async function openReview(id) {
    stopReviewPoll();
    AP.state.appDetail = null;
    AP.state.reviewDraft = null;
    AP.state.reviewTab = 'fields';
    AP.openDrawer(`<div class="drawer-head"><div class="drawer-head-main"><div class="skeleton" style="width:35%;height:12px"></div><div class="skeleton mt-8" style="width:78%;height:22px"></div></div><button type="button" class="icon-btn drawer-close" data-action="close-drawer" aria-label="Close">${icon('x', 18)}</button></div><div class="drawer-body">${AP.loadingHtml('Loading application…')}</div>`, { base: '#/applications', wide: true });
    try {
      const data = await AP.api(`/api/applications/${id}`);
      AP.state.appDetail = data.application;
      initReviewDraft(data.application);
      renderReviewPanel(data.application);
      startReviewPoll(id);
    } catch (err) {
      AP.openDrawer(`<div class="drawer-head"><div class="drawer-head-main"><h2>Application unavailable</h2></div><button type="button" class="icon-btn" data-action="close-drawer" aria-label="Close">${icon('x', 18)}</button></div><div class="drawer-body">${AP.emptyHtml('alert', 'Could not load this application', err.message, `<button type="button" class="btn primary" data-action="close-drawer">Back to applications</button>`)}</div>`, { base: '#/applications', wide: true });
    }
  }

  /* ------------------------------ review: draft helpers ------------------------------ */
  function isEditable(f) { return f.type !== 'file'; }

  function normalizeValue(f, v) {
    if (f.type === 'checkbox') return !!v;
    if (f.type === 'select' || f.type === 'choice') return v == null ? '' : String(v);
    return v == null ? '' : String(v);
  }

  function initReviewDraft(app) {
    const draft = {}, original = {};
    (app.fields || []).forEach((f) => {
      draft[f.uid] = normalizeValue(f, f.value);
      original[f.uid] = normalizeValue(f, f.value);
    });
    AP.state.reviewDraft = draft;
    AP.state.reviewOriginal = original;
    AP.state.reviewDirty = {};
  }

  function isFieldEmpty(f, value) {
    if (f.type === 'checkbox') return !value;
    return value == null || String(value).trim() === '';
  }

  function fieldMissing(f) {
    if (!f.required) return false;
    const v = AP.state.reviewDraft ? AP.state.reviewDraft[f.uid] : f.value;
    return isFieldEmpty(f, v);
  }

  function missingRequiredList() {
    const app = AP.state.appDetail;
    if (!app) return [];
    return (app.fields || []).filter(fieldMissing);
  }

  function collectEdits() {
    const app = AP.state.appDetail;
    if (!app || !AP.state.reviewDraft || !AP.state.reviewOriginal) return [];
    const edits = [];
    (app.fields || []).forEach((f) => {
      if (!isEditable(f)) return;
      const cur = normalizeValue(f, AP.state.reviewDraft[f.uid]);
      const orig = AP.state.reviewOriginal[f.uid];
      if (String(cur) !== String(orig)) edits.push({ uid: f.uid, value: cur });
    });
    return edits;
  }

  function isFieldDirty(uid) {
    const orig = AP.state.reviewOriginal ? AP.state.reviewOriginal[uid] : undefined;
    const cur = AP.state.reviewDraft ? AP.state.reviewDraft[uid] : undefined;
    return String(normalizeValue({ type: typeof cur === 'boolean' ? 'checkbox' : 'text' }, cur)) !== String(normalizeValue({ type: typeof orig === 'boolean' ? 'checkbox' : 'text' }, orig));
  }

  AP.views.updateReviewFooter = function () {
    const saveBtn = document.getElementById('review-save-btn');
    const approveBtn = document.getElementById('review-approve-btn');
    const edits = collectEdits();
    if (saveBtn) saveBtn.disabled = edits.length === 0 || !!AP.state.appBusy;
    const missing = missingRequiredList();
    if (approveBtn) approveBtn.disabled = missing.length > 0 || !!AP.state.appBusy;
    const missCount = document.getElementById('review-missing-count');
    if (missCount) { missCount.textContent = String(missing.length); missCount.hidden = missing.length === 0; }
    const banner = document.getElementById('review-missing-banner');
    if (banner) {
      banner.hidden = missing.length === 0;
      const txt = document.getElementById('review-missing-text');
      if (txt) txt.textContent = `${AP.pluralize(missing.length, 'required field still needs', 'required fields still need')} your input — highlighted below.`;
    }
    const dirtyNote = document.getElementById('review-dirty-note');
    if (dirtyNote) dirtyNote.hidden = edits.length === 0;
  };

  function refreshFieldRow(uid) {
    const app = AP.state.appDetail;
    if (!app) return;
    const f = (app.fields || []).find((x) => x.uid === uid);
    const row = document.querySelector(`.field-row[data-row-uid="${CSS.escape(uid)}"]`);
    if (!f || !row) return;
    const value = AP.state.reviewDraft[uid];
    const empty = isFieldEmpty(f, value);
    row.classList.toggle('needs', !!(f.required && empty));
    row.classList.toggle('error', !!(f.fill_error && empty));
    const sb = row.querySelector('.field-state-badge');
    if (sb) sb.hidden = !(f.required && empty);
    const src = row.querySelector('.field-source-badge');
    if (src) {
      if (isFieldDirty(uid)) { src.textContent = 'Edited by you'; src.className = 'badge brand field-source-badge'; }
      else { src.textContent = AP.sourceLabel(f.source); src.className = 'badge ' + AP.sourceBadgeClass(f.source) + ' field-source-badge'; }
    }
    const cbText = row.querySelector('.cb-text');
    if (cbText) cbText.textContent = value ? 'Checked' : 'Not checked';
    const hint = row.querySelector('.field-live-hint');
    if (hint) hint.hidden = !(f.required && empty);
  }

  AP.registerInput(function (e) {
    const t = e.target;
    if (!(t instanceof Element) || !t.hasAttribute || !t.hasAttribute('data-field-uid')) return;
    if (!AP.state.appDetail || AP.state.appDetail.status !== 'awaiting_approval') return;
    const uid = t.getAttribute('data-field-uid');
    if (!(uid in AP.state.reviewDraft)) return;
    if (t.type === 'checkbox') {
      if (e.type === 'input') return; // handled on change
      AP.state.reviewDraft[uid] = !!t.checked;
    } else {
      AP.state.reviewDraft[uid] = t.value;
    }
    refreshFieldRow(uid);
    AP.views.updateReviewFooter();
  });

  /* ------------------------------ review: rendering ------------------------------ */
  function fieldControl(f) {
    const val = AP.state.reviewDraft[f.uid];
    const uid = esc(f.uid);
    if (f.type === 'file') {
      const kind = String(f.value || '');
      const fileLabel = kind === 'cover_letter' ? 'Generated cover letter (PDF)' : (f.display_value || 'Resume PDF') + (AP.state.appDetail && AP.state.appDetail.tailored ? ' · tailored for this job' : '');
      return `<div class="file-chip">${icon('file', 14)} ${esc(kind === 'resume' && AP.state.appDetail && AP.state.appDetail.resume_filename ? AP.state.appDetail.resume_filename : fileLabel)}</div><div class="field-hint">This file is uploaded again automatically when you approve.</div>`;
    }
    if (f.type === 'select' || f.type === 'choice') {
      const opts = f.options || [];
      return `<select data-field-uid="${uid}"><option value="">— Select an option —</option>${opts.map((o) => `<option value="${esc(o.value)}" ${String(val) === String(o.value) ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select>`;
    }
    if (f.type === 'checkbox') {
      return `<label class="check-line"><input type="checkbox" data-field-uid="${uid}" ${val ? 'checked' : ''}><span class="cb-text">${val ? 'Checked' : 'Not checked'}</span></label>`;
    }
    if (f.type === 'textarea') {
      const long = String(val || '').length > 260 || f.key === 'cover_letter_text';
      return `<textarea data-field-uid="${uid}" rows="${long ? 8 : 3}">${esc(val)}</textarea>`;
    }
    if (f.type === 'combobox') {
      return `<input type="text" data-field-uid="${uid}" value="${esc(val)}" placeholder="Type the option label, e.g. Yes / No / India"><div class="field-hint">Custom dropdown on the employer's form — enter the option text exactly as it appears there.</div>`;
    }
    const inputType = ['email', 'url', 'number', 'date'].indexOf(f.type) >= 0 ? f.type : 'text';
    return `<input type="${inputType}" data-field-uid="${uid}" value="${esc(val)}" ${f.maxlength ? `maxlength="${Number(f.maxlength)}"` : ''} autocomplete="off">`;
  }

  function fieldRow(f) {
    const missing = fieldMissing(f);
    const cls = ['field-row'];
    if (f.required && missing) cls.push('needs');
    if (f.fill_error && missing) cls.push('error');
    const badges = [];
    if (f.required) badges.push('<span class="badge amber">Required</span>');
    badges.push(`<span class="badge ${AP.sourceBadgeClass(f.source)} field-source-badge">${esc(AP.sourceLabel(f.source))}</span>`);
    badges.push(`<span class="badge amber field-state-badge" ${missing ? '' : 'hidden'}>Needs input</span>`);
    const hints = [];
    if (f.hint) hints.push(esc(f.hint));
    if (f.fill_error) hints.push('Automatic prefill failed: ' + f.fill_error);
    const hintHtml = hints.length ? `<div class="field-hint">${hints.join(' ')}</div>` : '';
    const liveHint = f.required ? `<div class="field-hint field-live-hint" ${missing ? '' : 'hidden'}>This field is required before you can approve.</div>` : '';
    return `<div class="${cls.join(' ')}" data-row-uid="${esc(f.uid)}">
      <div class="field-label-row"><span class="field-label">${esc(f.label || 'Question')}</span><span class="field-badges">${badges.join('')}</span></div>
      <div class="field-control">${fieldControl(f)}</div>
      ${hintHtml}${liveHint}
    </div>`;
  }

  function tabButton(key, label, count) {
    const active = AP.state.reviewTab === key ? 'active' : '';
    return `<button type="button" class="tab ${active}" data-action="review-tab" data-tab="${key}">${esc(label)}${count != null ? ` <span class="count">${count}</span>` : ''}</button>`;
  }

  function renderFieldsTab(app) {
    const fields = app.fields || [];
    const missing = missingRequiredList().length;
    return `
      <div class="banner brand" style="margin-bottom:12px">${icon('shield', 17)}<div><div class="banner-title">Review before submitting</div><div class="small">This mirrors the real employer form after ApplyPilot prefilled it. Fix anything that's off, complete the highlighted fields, then approve. <strong>Nothing is sent until you press Approve &amp; submit.</strong></div></div></div>
      <div class="banner warn" id="review-missing-banner" ${missing ? '' : 'hidden'} style="margin-bottom:12px">${icon('alert', 16)}<div><div class="banner-title">Your input is needed</div><div class="small" id="review-missing-text">${esc(AP.pluralize(missing, 'required field still needs', 'required fields still need'))} your input — highlighted below.</div></div></div>
      ${(app.meta && app.meta.fill_errors && app.meta.fill_errors.length) ? `<div class="banner warn" style="margin-bottom:12px">${icon('alert', 16)}<div><div class="banner-title">Some fields could not be prefilled automatically</div><div class="small">${esc(app.meta.fill_errors.slice(0, 3).join(' · '))}</div></div></div>` : ''}
      ${(app.meta && app.meta.captcha_visible) ? `<div class="banner warn" style="margin-bottom:12px">${icon('alert', 16)}<div><div class="banner-title">CAPTCHA on the form</div><div class="small">ApplyPilot does not solve CAPTCHAs. If one blocks submission, you'll be handed off to finish on the employer's site.</div></div></div>` : ''}
      ${fields.map(fieldRow).join('')}`;
  }

  function renderScreenshotTab(app) {
    const before = app.screenshot_before_url ? `<div class="screenshot-frame"><img src="${esc(app.screenshot_before_url)}?t=${Date.now()}" alt="Prefilled application form"><div class="screenshot-caption"><span>Actual employer form after ApplyPilot prefilled it${app.meta && app.meta.page_title ? ' · ' + esc(app.meta.page_title) : ''}</span><a href="${esc(app.screenshot_before_url)}" target="_blank" rel="noopener">Open full image ↗</a></div></div>` : `<div class="banner neutral">${icon('info', 16)}<div>No screenshot was captured for this application.</div></div>`;
    const after = app.screenshot_after_url ? `<div class="drawer-section-title" style="margin-top:16px">After submission</div><div class="screenshot-frame"><img src="${esc(app.screenshot_after_url)}?t=${Date.now()}" alt="Page after submission"><div class="screenshot-caption"><span>Page after ApplyPilot clicked submit</span><a href="${esc(app.screenshot_after_url)}" target="_blank" rel="noopener">Open full image ↗</a></div></div>` : '';
    return before + after;
  }

  function renderJobTab(app) {
    const job = app.job || {};
    const desc = job.description || '';
    return `
      <dl class="kv-grid" style="margin-bottom:14px">
        <div class="kv"><dt>Role</dt><dd>${esc(job.title || '—')}</dd></div>
        <div class="kv"><dt>Company</dt><dd>${esc(job.company || '—')}</dd></div>
        <div class="kv"><dt>Location</dt><dd>${esc(job.location || '—')}${job.remote ? ' · Remote' : ''}</dd></div>
        <div class="kv"><dt>Source</dt><dd>${esc(AP.platformName(job.platform))}</dd></div>
        <div class="kv"><dt>Match score</dt><dd>${job.match_score != null ? Math.round(job.match_score) + '%' : '—'}</dd></div>
        <div class="kv"><dt>Resume used</dt><dd>${esc(app.resume_filename || '—')}${app.tailored ? ' · tailored' : ''}</dd></div>
      </dl>
      <div class="flex gap-8 wrap" style="margin-bottom:14px">
        ${job.url ? `<a class="btn ghost sm" href="${esc(AP.resolveUrl(job.url))}" target="_blank" rel="noopener">${icon('external', 13)} View original posting</a>` : ''}
        <button type="button" class="btn ghost sm" data-action="review-open-job">${icon('briefcase', 13)} Open full match details</button>
      </div>
      <div class="drawer-section-title">Description</div>
      <div class="job-description">${esc(desc ? (desc.length > 2200 ? desc.slice(0, 2200) + '…' : desc) : 'No description stored.')}</div>`;
  }

  function reviewHead(app) {
    const job = app.job || {};
    return `<div class="drawer-head">
      ${job.match_score != null ? AP.scoreRing(job.match_score) : ''}
      <div class="drawer-head-main">
        <div class="flex items-center gap-8 wrap" style="margin-bottom:4px">${AP.statusBadge(app.status)}${app.tailored ? `<span class="chip brand">${icon('sparkles', 11)} Tailored resume</span>` : ''}</div>
        <h2>${esc(job.title || 'Application #' + app.id)}</h2>
        <div class="sub">${icon('building', 13)} ${esc(job.company || '')}${app.created_at ? `<span class="sep">·</span> started ${esc(AP.relTime(app.created_at))}` : ''}</div>
      </div>
      <button type="button" class="icon-btn drawer-close" data-action="close-drawer" aria-label="Close">${icon('x', 19)}</button>
    </div>`;
  }

  function renderReviewPanel(app) {
    const job = app.job || {};
    const status = app.status;
    let body = '';
    let foot = '';
    const backBtn = `<button type="button" class="btn ghost sm" data-action="close-drawer">${icon('arrowLeft', 14)} Back to applications</button>`;
    const applyUrl = AP.resolveUrl(job.apply_url || job.url);

    if (status === 'preparing') {
      body = `<div class="loading-state"><span class="spinner lg"></span><strong>Prefilling the application form…</strong><p class="small muted" style="max-width:420px">ApplyPilot is opening the real employer form in a headless browser, matching its fields to your profile and resume, and taking a screenshot. This usually takes 10–25 seconds.</p><div class="loading-steps"><span>1 · Launching browser and opening the form</span><span>2 · Classifying fields and mapping your profile</span><span>3 · Uploading resume and capturing a screenshot</span></div></div>`;
      foot = `<div class="drawer-foot-right">${backBtn}</div>`;
    } else if (status === 'submitting') {
      body = `<div class="loading-state"><span class="spinner lg"></span><strong>Submitting your approved application…</strong><p class="small muted" style="max-width:420px">ApplyPilot is reopening the employer form, filling it with exactly the values you approved, and clicking submit. Please keep this app running for a few more seconds.</p><div class="loading-steps"><span>1 · Re-filling the fields you approved</span><span>2 · Uploading your resume</span><span>3 · Clicking submit and waiting for confirmation</span></div></div>`;
      foot = `<div class="drawer-foot-right">${backBtn}</div>`;
    } else if (status === 'awaiting_approval') {
      const fields = app.fields || [];
      const sm = app.summary || {};
      const missing = missingRequiredList();
      const tab = AP.state.reviewTab || 'fields';
      let tabBody;
      if (tab === 'screenshot') tabBody = renderScreenshotTab(app);
      else if (tab === 'job') tabBody = renderJobTab(app);
      else tabBody = renderFieldsTab(app);
      body = `
        <div class="review-summary-row">
          <span class="chip green">${icon('check', 11)} ${sm.filled || 0} of ${sm.total || fields.length} fields prefilled</span>
          <span class="chip ${missing.length ? 'amber' : 'green'}">${missing.length ? icon('alert', 11) + ' ' + missing.length + ' required need input' : icon('check', 11) + ' All required fields ready'}</span>
          ${app.resume_filename ? `<span class="chip">${icon('file', 11)} ${esc(app.resume_filename)}</span>` : ''}
          ${app.tailored ? `<span class="chip brand">${icon('sparkles', 11)} Tailored resume</span>` : ''}
          <span class="chip brand">${esc(AP.platformName(job.platform))}</span>
        </div>
        <div class="tabs">
          ${tabButton('fields', 'Form fields', fields.length)}
          ${tabButton('screenshot', 'Screenshot')}
          ${tabButton('job', 'Job details')}
        </div>
        ${tabBody}`;
      foot = `
        <button type="button" class="btn danger sm" data-action="review-withdraw">${icon('x', 13)} Withdraw</button>
        <div class="drawer-foot-right">
          <span class="small muted" id="review-dirty-note" hidden>Unsaved edits</span>
          <button type="button" class="btn ghost" id="review-save-btn" data-action="review-save" disabled>Save changes</button>
          <button type="button" class="btn primary" id="review-approve-btn" data-action="review-approve" ${missing.length ? 'disabled' : ''}>${icon('shield', 15)} Approve &amp; submit <span class="badge amber" id="review-missing-count" style="margin-left:2px;background:rgba(255,255,255,.2);color:#fff" ${missing.length ? '' : 'hidden'}>${missing.length}</span></button>
        </div>`;
    } else if (status === 'submitted') {
      const after = app.screenshot_after_url ? `<div class="screenshot-frame" style="margin-top:14px"><img src="${esc(app.screenshot_after_url)}?t=${Date.now()}" alt="After submission"><div class="screenshot-caption"><span>Page after submission</span><a href="${esc(app.screenshot_after_url)}" target="_blank" rel="noopener">Open full image ↗</a></div></div>` : '';
      body = `
        <div class="result-box success">
          <div class="result-icon">${icon('checkCircle', 26)}</div>
          <h3>Application submitted</h3>
          <p>${esc(app.confirmation || 'The employer confirmed your application.')}</p>
          <div class="small muted">${app.submitted_at ? 'Submitted ' + esc(AP.fmtTime(app.submitted_at)) : ''}${app.approved_at ? ' · approved ' + esc(AP.fmtTime(app.approved_at)) : ''}</div>
        </div>
        ${after}
        <dl class="kv-grid" style="margin-top:16px">
          <div class="kv"><dt>Role</dt><dd>${esc(job.title || '—')}</dd></div>
          <div class="kv"><dt>Company</dt><dd>${esc(job.company || '—')}</dd></div>
          <div class="kv"><dt>Resume sent</dt><dd>${esc(app.resume_filename || '—')}${app.tailored ? ' (tailored)' : ''}</dd></div>
          <div class="kv"><dt>Source</dt><dd>${esc(AP.platformName(job.platform))}</dd></div>
        </dl>`;
      foot = `<div class="drawer-foot-right">${backBtn}${job.id ? `<button type="button" class="btn ghost" data-action="review-open-job">${icon('briefcase', 14)} View job</button>` : ''}${applyUrl !== '#' ? `<a class="btn primary" href="${esc(applyUrl)}" target="_blank" rel="noopener">Open posting ${icon('external', 13)}</a>` : ''}</div>`;
    } else if (status === 'needs_human') {
      const after = app.screenshot_after_url ? `<div class="screenshot-frame" style="margin-top:14px"><img src="${esc(app.screenshot_after_url)}?t=${Date.now()}" alt="After submission attempt"><div class="screenshot-caption"><span>Page after the submission attempt</span><a href="${esc(app.screenshot_after_url)}" target="_blank" rel="noopener">Open full image ↗</a></div></div>` : '';
      body = `
        <div class="result-box warn">
          <div class="result-icon">${icon('alert', 25)}</div>
          <h3>Your attention is needed</h3>
          <p>${esc(app.error || 'ApplyPilot could not confirm the submission automatically.')}</p>
          <div class="small" style="color:var(--amber-700);font-weight:600">Check the employer's site or your email first. If the application went through, mark it submitted. If not, finish it on the employer's site, or withdraw to try again.</div>
        </div>
        ${after}
        <div class="prep-note small muted" style="margin-top:14px">ApplyPilot never retries automatically when the outcome is unknown, so you won't send a duplicate application.</div>`;
      foot = `<button type="button" class="btn danger sm" data-action="review-withdraw">Withdraw draft</button><div class="drawer-foot-right">${backBtn}${applyUrl !== '#' ? `<a class="btn ghost" href="${esc(applyUrl)}" target="_blank" rel="noopener">Open form ${icon('external', 13)}</a>` : ''}<button type="button" class="btn primary" data-action="review-mark-applied">${icon('check', 14)} I submitted it — mark applied</button></div>`;
    } else if (status === 'failed') {
      body = `
        <div class="result-box danger">
          <div class="result-icon">${icon('alert', 25)}</div>
          <h3>Application attempt failed</h3>
          <p>${esc(app.error || 'ApplyPilot could not complete this application automatically.')}</p>
          <div class="small muted">Nothing was submitted by ApplyPilot unless the employer's site shows otherwise. You can try again or apply manually using the posting link.</div>
        </div>
        <div class="banner neutral" style="margin-top:14px">${icon('info', 16)}<div class="small">Frequent causes: the posting closed, the form uses an embedded or login-gated frame, or a field changed. Opening the job page helps you apply manually if needed.</div></div>`;
      foot = `<button type="button" class="btn danger sm" data-action="review-withdraw">Dismiss</button><div class="drawer-foot-right">${backBtn}${applyUrl !== '#' ? `<a class="btn ghost" href="${esc(applyUrl)}" target="_blank" rel="noopener">Open form ${icon('external', 13)}</a>` : ''}<button type="button" class="btn primary" data-action="review-retry">${icon('refresh', 14)} Try again</button></div>`;
    } else if (status === 'manual') {
      body = `
        <div class="result-box">
          <div class="result-icon" style="background:var(--brand-50);color:var(--brand)">${icon('external', 24)}</div>
          <h3>Apply on the employer's site</h3>
          <p>This role comes from ${esc(AP.platformName(job.platform))}, which sends applicants to the employer's own site. Open the posting, submit your application there, then mark it as applied so your pipeline stays accurate.</p>
          ${applyUrl !== '#' ? `<a class="btn primary" href="${esc(applyUrl)}" target="_blank" rel="noopener">${icon('external', 15)} Open application</a>` : ''}
        </div>
        <div class="banner neutral" style="margin-top:14px">${icon('info', 16)}<div class="small">Tip: use a tailored resume from the job's detail panel before you apply manually.</div></div>`;
      foot = `<button type="button" class="btn danger sm" data-action="review-withdraw">Remove from pipeline</button><div class="drawer-foot-right">${backBtn}<button type="button" class="btn primary" data-action="review-mark-applied">${icon('check', 14)} Mark as applied</button></div>`;
    } else if (status === 'withdrawn') {
      body = `
        <div class="result-box">
          <div class="result-icon" style="background:var(--surface-3);color:#475467">${icon('x', 24)}</div>
          <h3>Application withdrawn</h3>
          <p>This draft was withdrawn and nothing was submitted through ApplyPilot. You can prepare a fresh application for this role at any time.</p>
        </div>`;
      foot = `<div class="drawer-foot-right">${backBtn}<button type="button" class="btn primary" data-action="review-retry">${icon('refresh', 14)} Prepare again</button></div>`;
    } else {
      body = `<div class="result-box"><h3>${esc(AP.statusLabel(status))}</h3><p>This application is in an unexpected state.</p></div>`;
      foot = `<div class="drawer-foot-right">${backBtn}</div>`;
    }

    const html = `${reviewHead(app)}<div class="drawer-body">${body}</div><div class="drawer-foot">${foot}</div>`;
    const oldBody = document.querySelector('#drawer-root .drawer-body');
    const oldScroll = oldBody && status === 'awaiting_approval' ? oldBody.scrollTop : 0;
    AP.openDrawer(html, { base: '#/applications', wide: true });
    if (status === 'awaiting_approval' && AP.state.reviewTab === 'fields') {
      const nb = document.querySelector('#drawer-root .drawer-body');
      if (nb && oldScroll) nb.scrollTop = oldScroll;
    }
    if (status === 'awaiting_approval') AP.views.updateReviewFooter();
  }

  /* ------------------------------ review: actions ------------------------------ */
  async function refreshCurrentApp(id) {
    const data = await AP.api(`/api/applications/${id}`);
    AP.state.appDetail = data.application;
    initReviewDraft(data.application);
    renderReviewPanel(data.application);
    startReviewPoll(id);
    AP.views.reloadAppsList();
    return data.application;
  }

  AP.registerActions({
    'review-tab': (el) => {
      if (!AP.state.appDetail) return;
      AP.state.reviewTab = el.getAttribute('data-tab') || 'fields';
      renderReviewPanel(AP.state.appDetail);
    },
    'review-save': async () => {
      const app = AP.state.appDetail;
      if (!app || AP.state.appBusy) return;
      const edits = collectEdits();
      if (!edits.length) { AP.toast('No changes to save.', 'info'); return; }
      AP.state.appBusy = true;
      const btn = document.getElementById('review-save-btn');
      if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>Saving…'; }
      try {
        const res = await AP.api(`/api/applications/${app.id}/fields`, { method: 'PUT', body: { fields: edits } });
        AP.state.appBusy = false;
        AP.state.appDetail = res.application;
        initReviewDraft(res.application);
        renderReviewPanel(res.application);
        AP.toast('Changes saved.', 'success');
        AP.views.reloadAppsList();
      } catch (err) {
        AP.state.appBusy = false;
        AP.toast(err.message, 'error');
        renderReviewPanel(app);
      }
    },
    'review-approve': () => {
      const app = AP.state.appDetail;
      if (!app || AP.state.appBusy) return;
      const missing = missingRequiredList();
      if (missing.length) { AP.toast(`Fill ${AP.pluralize(missing.length, 'required field', 'required fields')} first: ${missing.map((f) => f.label).join(', ')}`, 'warn'); return; }
      const job = app.job || {};
      AP.confirmAction({
        title: 'Submit this application?',
        message: `ApplyPilot will open the real ${job.company || 'employer'} application form again, fill it with the ${app.fields.length} reviewed values, and submit it for “${job.title || 'this role'}”. This sends your details to the employer and can't be undone.`,
        confirmLabel: 'Approve & submit',
        danger: false,
        onConfirm: async () => {
          AP.state.appBusy = true;
          try {
            const edits = collectEdits();
            const res = await AP.api(`/api/applications/${app.id}/approve`, { method: 'POST', body: { fields: edits } });
            AP.state.appBusy = false;
            AP.state.appDetail = res.application;
            initReviewDraft(res.application);
            renderReviewPanel(res.application);
            startReviewPoll(app.id);
            scheduleAppsPoll();
            AP.toast('Approved — submitting your application now.', 'info');
            AP.views.reloadAppsList();
          } catch (err) {
            AP.state.appBusy = false;
            AP.toast(err.message, 'error');
            throw err;
          }
        },
      });
    },
    'review-withdraw': () => {
      const app = AP.state.appDetail;
      if (!app) return;
      const msg = app.status === 'needs_human'
        ? 'Withdraw this application draft? First make sure you did not already submit it on the employer\'s site — withdrawing here does not cancel anything there.'
        : 'Withdraw this application draft? Nothing has been submitted to the employer. You can prepare a fresh application later.';
      AP.confirmAction({
        title: 'Withdraw application?',
        message: msg,
        confirmLabel: 'Withdraw',
        danger: true,
        onConfirm: async () => {
          const res = await AP.api(`/api/applications/${app.id}/withdraw`, { method: 'POST' });
          AP.state.appDetail = res.application;
          initReviewDraft(res.application);
          renderReviewPanel(res.application);
          stopReviewPoll();
          AP.toast('Application withdrawn.', 'success');
          AP.views.reloadAppsList();
        },
      });
    },
    'review-mark-applied': () => {
      const app = AP.state.appDetail;
      if (!app) return;
      AP.confirmAction({
        title: 'Mark as submitted?',
        message: 'Only confirm if you actually submitted this application on the employer\'s site. ApplyPilot will record it as submitted and stop tracking it as pending.',
        confirmLabel: 'Yes, mark as submitted',
        danger: false,
        onConfirm: async () => {
          const res = await AP.api(`/api/applications/${app.id}/mark-applied`, { method: 'POST' });
          AP.state.appDetail = res.application;
          initReviewDraft(res.application);
          renderReviewPanel(res.application);
          AP.toast('Marked as submitted.', 'success');
          AP.views.reloadAppsList();
        },
      });
    },
    'review-retry': async () => {
      const app = AP.state.appDetail;
      if (!app || AP.state.appBusy) return;
      if (IN_PROGRESS.indexOf(app.status) >= 0) return;
      AP.state.appBusy = true;
      AP.toast('Preparing a fresh application…', 'info');
      try {
        const res = await AP.api(`/api/jobs/${app.job_id}/prepare`, { method: 'POST', body: { use_tailored: true, tailor_first: false } });
        AP.state.appBusy = false;
        AP.navigate(`#/applications/${res.application.id}`);
        AP.views.reloadAppsList();
      } catch (err) {
        AP.state.appBusy = false;
        if (err.status === 409 && err.data && err.data.application_id) { AP.toast(err.message, 'info'); AP.navigate(`#/applications/${err.data.application_id}`); return; }
        AP.toast(err.message, 'error');
      }
    },
    'review-open-job': () => {
      const app = AP.state.appDetail;
      if (app && app.job_id) AP.navigate(`#/jobs/${app.job_id}`);
    },
  });

  AP.views.renderReviewPanel = renderReviewPanel;
  AP.views.openReview = openReview;
})();
