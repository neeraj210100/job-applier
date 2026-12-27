/* Job matches view + job detail drawer */
(function () {
  'use strict';
  const AP = window.AP;
  const esc = AP.esc;
  const icon = AP.icon;
  const ACTIVE_APP = ['preparing', 'awaiting_approval', 'submitting', 'submitted', 'needs_human', 'manual'];
  let jobsReqSeq = 0;
  let searchTimer = null;

  function eventLabel(ev) {
    return ({ posted: 'Posted', fetched: 'Fetched' }[ev]) || ev || '';
  }

  function autoApplyFor(platform) {
    const entry = (AP.state.platforms.catalog || []).find((p) => p.key === platform);
    if (entry) return !!entry.auto_apply;
    return ['demo', 'greenhouse', 'lever'].indexOf(platform) >= 0;
  }

  /* ------------------------------ list view ------------------------------ */
  function threshold() {
    return AP.state.settings && AP.state.settings.min_match_score != null ? AP.state.settings.min_match_score : 55;
  }

  function jobsShell() {
    const f = AP.state.jobsFilter;
    const catalog = AP.state.platforms.catalog || [];
    const known = catalog.length ? catalog : [{ key: 'demo', name: 'Demo Board' }, { key: 'greenhouse', name: 'Greenhouse' }, { key: 'lever', name: 'Lever' }, { key: 'remoteok', name: 'Remote OK' }, { key: 'adzuna', name: 'Adzuna' }];
    const th = threshold();
    const platformOpts = [`<option value="">All sources</option>`].concat(known.map((p) => `<option value="${esc(p.key)}" ${f.platform === p.key ? 'selected' : ''}>${esc(p.name)}</option>`)).join('');
    const minOpts = [
      ['default', `Threshold · ≥${th}%`], ['0', 'Any score'], ['45', '≥ 45%'], ['60', '≥ 60%'], ['70', '≥ 70%'], ['85', '≥ 85%'],
    ].map(([v, l]) => `<option value="${v}" ${String(f.min_score) === v ? 'selected' : ''}>${l}</option>`).join('');
    return `
      ${AP.viewShell('Job matches', `Roles fetched from your sources, scored against your primary resume. Nothing is applied to automatically.`,
        `<button type="button" class="btn ghost" data-action="fetch-now">${icon('refresh', 15)} Fetch now</button>`)}
      <form class="filter-bar card" id="jobs-filter-form" data-form="jobsFilter" autocomplete="off">
        <div class="filter-group grow">
          <label for="jobs-q">Search</label>
          <div class="search-wrap">${icon('search', 15)}<input type="search" id="jobs-q" name="q" placeholder="Title, company or location…" value="${esc(f.q)}"></div>
        </div>
        <div class="filter-group">
          <label for="jobs-platform">Source</label>
          <select id="jobs-platform" name="platform">${platformOpts}</select>
        </div>
        <div class="filter-group">
          <label for="jobs-min">Match score</label>
          <select id="jobs-min" name="min_score">${minOpts}</select>
        </div>
        <div class="filter-group">
          <label for="jobs-sort">Sort by</label>
          <select id="jobs-sort" name="sort">
            <option value="score" ${f.sort === 'score' ? 'selected' : ''}>Best match</option>
            <option value="date" ${f.sort === 'date' ? 'selected' : ''}>Newest first</option>
          </select>
        </div>
        <div class="filter-group" style="min-width:auto">
          <label>&nbsp;</label>
          <label class="check-line" style="padding:7px 4px;white-space:nowrap"><input type="checkbox" id="jobs-ignored" ${f.include_ignored ? 'checked' : ''}> Show ignored</label>
        </div>
      </form>
      <div class="jobs-meta"><span id="jobs-count">Loading matches…</span><span id="jobs-hint"></span></div>
      <div id="jobs-list" class="job-list"><div class="card card-pad">${AP.loadingHtml('Loading job matches…')}</div></div>`;
  }

  function syncFilterFromForm() {
    const q = document.getElementById('jobs-q');
    const p = document.getElementById('jobs-platform');
    const m = document.getElementById('jobs-min');
    const s = document.getElementById('jobs-sort');
    const ig = document.getElementById('jobs-ignored');
    AP.state.jobsFilter = {
      q: q ? q.value : '',
      platform: p ? p.value : '',
      min_score: m ? m.value : 'default',
      sort: s ? s.value : 'score',
      include_ignored: ig ? ig.checked : false,
    };
  }

  function jobsQuery() {
    const f = AP.state.jobsFilter;
    const min = f.min_score === 'default' ? threshold() : Number(f.min_score || 0);
    const params = new URLSearchParams();
    params.set('min_score', String(min));
    params.set('sort', f.sort || 'score');
    if (f.q && f.q.trim()) params.set('q', f.q.trim());
    if (f.platform) params.set('platform', f.platform);
    if (f.include_ignored) params.set('include_ignored', 'true');
    params.set('limit', '300');
    return params.toString();
  }

  async function refreshJobsList() {
    const seq = ++jobsReqSeq;
    const listEl = document.getElementById('jobs-list');
    if (listEl && !AP.state.jobsLoaded) listEl.style.opacity = '0.55';
    try {
      const data = await AP.api('/api/jobs?' + jobsQuery());
      if (seq !== jobsReqSeq) return;
      AP.state.jobs = data.jobs || [];
      AP.state.jobsTotal = data.total || 0;
      AP.state.jobsLoaded = true;
      renderJobsList();
    } catch (err) {
      if (seq !== jobsReqSeq) return;
      const el = document.getElementById('jobs-list');
      if (el) el.innerHTML = `<div class="card card-pad">${AP.emptyHtml('alert', 'Could not load jobs', err.message, `<button type="button" class="btn primary" data-action="retry-jobs">Try again</button>`)}</div>`;
    }
  }

  function jobCard(j) {
    const m = j.match_data || {};
    const matched = m.matched_skills || [];
    const missing = m.missing_skills || [];
    const app = j.application;
    const subBits = [esc(j.company || 'Unknown company'), esc(j.location || (j.remote ? 'Remote' : 'Location not listed'))];
    const tags = [];
    if (j.remote) tags.push('<span class="chip blue">Remote</span>');
    if (j.salary) tags.push(`<span class="chip">${esc(j.salary)}</span>`);
    if (j.employment_type) tags.push(`<span class="chip">${esc(j.employment_type)}</span>`);
    tags.push(`<span class="chip brand">${esc(AP.platformName(j.platform))}</span>`);
    const statusBits = [];
    if (j.status === 'shortlisted') statusBits.push('<span class="status shortlisted">Shortlisted</span>');
    if (j.status === 'ignored') statusBits.push('<span class="status ignored">Ignored</span>');
    if (j.status === 'applied') statusBits.push('<span class="status applied">Applied</span>');
    if (app && j.status !== 'applied') statusBits.push(AP.statusBadge(app.status));
    const dateText = j.posted_at ? `Posted ${AP.fmtDateTime(j.posted_at)}` : `Fetched ${AP.relTime(j.fetched_at)}`;
    const skillsHtml = matched.slice(0, 4).map((s) => `<span class="chip skill">${esc(s.label)}</span>`).join('')
      + (matched.length > 4 ? `<span class="chip">+${matched.length - 4} more</span>` : '')
      + (missing.length ? `<span class="chip missing" title="Not found in your resume">Missing: ${esc(missing.slice(0, 2).map((s) => s.label).join(', '))}${missing.length > 2 ? '…' : ''}</span>` : '');
    const sideBtn = app && (app.status === 'awaiting_approval' || app.status === 'needs_human')
      ? `<button type="button" class="btn soft sm" data-action="open-app" data-id="${app.id}">${icon('shield', 13)} Review application</button>`
      : app && ['preparing', 'submitting', 'submitted', 'manual'].indexOf(app.status) >= 0
        ? `<button type="button" class="btn soft sm" data-action="open-app" data-id="${app.id}">${icon('send', 13)} Open application</button>`
        : '';
    return `<article class="job-card ${j.status === 'ignored' ? 'ignored' : ''}">
      ${AP.scoreRing(j.match_score)}
      <div class="job-main">
        <div class="job-title-row">
          <button type="button" class="job-title" data-action="open-job" data-id="${j.id}">${esc(j.title)}</button>
          ${statusBits.join('')}
        </div>
        <div class="job-sub"><span>${subBits.join('</span><span class="sep">·</span><span>')}</span></div>
        <p class="job-why">${esc(m.summary || '')}</p>
        <div class="job-chips">${skillsHtml}${tags.join('')}</div>
      </div>
      <div class="job-side">
        <span class="job-date">${esc(dateText)}</span>
        <div class="job-side-actions">
          ${sideBtn}
          <button type="button" class="btn ghost sm" data-action="open-job" data-id="${j.id}">View match ${icon('chevronRight', 13)}</button>
        </div>
      </div>
    </article>`;
  }

  function renderJobsList() {
    const listEl = document.getElementById('jobs-list');
    const countEl = document.getElementById('jobs-count');
    const hintEl = document.getElementById('jobs-hint');
    if (!listEl) return;
    listEl.style.opacity = '';
    const jobs = AP.state.jobs;
    const f = AP.state.jobsFilter;
    const th = threshold();
    const total = AP.state.jobsTotal;
    if (countEl) {
      const filterBits = [];
      if (f.min_score === 'default') filterBits.push(`score ≥ ${th}%`);
      else if (String(f.min_score) !== '0') filterBits.push(`score ≥ ${f.min_score}%`);
      if (f.platform) filterBits.push(AP.platformName(f.platform));
      if (f.q && f.q.trim()) filterBits.push(`“${f.q.trim()}”`);
      countEl.textContent = `${AP.pluralize(total, 'role')}${filterBits.length ? ' · ' + filterBits.join(' · ') : ''}`;
    }
    if (hintEl) hintEl.textContent = f.min_score === 'default' ? `Threshold from Automation settings` : '';
    const hasSources = (AP.state.platforms.accounts || []).length > 0;
    if (!jobs.length) {
      if (!hasSources) {
        listEl.innerHTML = `<div class="card">${AP.emptyHtml('plug', 'Connect a job source first', 'Add Greenhouse, Lever, Remote OK, Adzuna or the built-in Demo Board, then fetch roles to see matches here.', `<a class="btn primary" href="#/platforms">${icon('plug', 15)} Connect a source</a><button type="button" class="btn ghost" data-action="quickstart">${icon('play', 14)} Try the demo</button>`)}</div>`;
      } else if (f.q || f.platform || f.include_ignored || f.min_score !== 'default') {
        listEl.innerHTML = `<div class="card">${AP.emptyHtml('search', 'No roles match these filters', 'Try a broader score range, another source, or clear the search.', `<button type="button" class="btn primary" data-action="reset-job-filters">${icon('refresh', 15)} Reset filters</button><button type="button" class="btn ghost" data-action="fetch-now">${icon('refresh', 14)} Fetch now</button>`)}</div>`;
      } else {
        listEl.innerHTML = `<div class="card">${AP.emptyHtml('inbox', 'No matches above your threshold yet', `No fetched role scores ${th}% or higher right now. Fetch again, or switch “Match score” to “Any score” to see everything.`, `<button type="button" class="btn primary" data-action="fetch-now">${icon('refresh', 15)} Fetch now</button><button type="button" class="btn ghost" data-action="jobs-show-all">${icon('search', 14)} Show any score</button>`)}</div>`;
      }
      return;
    }
    listEl.innerHTML = jobs.map(jobCard).join('');
  }

  AP.pages.jobs = async function (id) {
    const view = document.getElementById('view');
    view.innerHTML = AP.loadingHtml('Loading job matches…');
    try {
      if (!AP.state.platformsLoaded) {
        const p = await AP.api('/api/platforms');
        AP.state.platforms = p;
        AP.state.platformsLoaded = true;
      }
      if (!AP.state.settings) {
        const s = await AP.api('/api/settings');
        AP.state.settings = s.settings;
        AP.state.ai = s.ai || AP.state.ai;
      }
    } catch (e) { /* the list can still render with fallbacks */ }
    view.innerHTML = jobsShell();
    await refreshJobsList();
    if (id) await openJobDrawer(id);
    else AP.closeDrawerRoot();
  };

  /* ------------------------------ filter events ------------------------------ */
  AP.forms.jobsFilter = function () {
    syncFilterFromForm();
    refreshJobsList();
  };
  AP.registerInput(function (e) {
    const t = e.target;
    if (!(t instanceof Element) || !t.closest('#jobs-filter-form')) return;
    if (t.id === 'jobs-q') {
      AP.state.jobsFilter.q = t.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => refreshJobsList(), 300);
      return;
    }
    syncFilterFromForm();
    refreshJobsList();
  });

  function syncFilterControls() {
    const f = AP.state.jobsFilter;
    const set = (id, val, prop) => { const el = document.getElementById(id); if (el) el[prop || 'value'] = val; };
    set('jobs-q', f.q);
    set('jobs-platform', f.platform);
    set('jobs-min', String(f.min_score));
    set('jobs-sort', f.sort);
    set('jobs-ignored', !!f.include_ignored, 'checked');
  }

  AP.registerActions({
    'reset-job-filters': () => {
      AP.state.jobsFilter = { q: '', platform: '', min_score: 'default', sort: 'score', include_ignored: false };
      syncFilterControls();
      refreshJobsList();
    },
    'jobs-show-all': () => {
      AP.state.jobsFilter.min_score = '0';
      syncFilterControls();
      refreshJobsList();
    },
    'retry-jobs': () => refreshJobsList(),
    'open-job': (el) => AP.navigate(`#/jobs/${el.getAttribute('data-id')}`),
    'open-app': (el) => AP.navigate(`#/applications/${el.getAttribute('data-id')}`),
    'toggle-desc': (el) => {
      const d = document.getElementById('job-desc');
      if (!d) return;
      const clamped = d.classList.toggle('clamped');
      el.innerHTML = clamped ? 'Show full description' : 'Show less';
    },
    'job-status': async (el) => {
      const id = el.getAttribute('data-id');
      const status = el.getAttribute('data-status');
      el.disabled = true;
      try {
        await AP.api(`/api/jobs/${id}`, { method: 'PATCH', body: { status } });
        AP.toast(`Marked as ${status}.`, 'success');
        if (AP.state.jobDetail && String(AP.state.jobDetail.id) === String(id)) {
          AP.state.jobDetail.status = status;
          renderJobDrawer(AP.state.jobDetail, { preserveScroll: true });
        }
        AP.state.jobsLoaded = false;
      } catch (err) { AP.toast(err.message, 'error'); el.disabled = false; }
    },
    'job-tailor': async (el) => {
      const id = el.getAttribute('data-id');
      const ai = document.getElementById('opt-use-ai');
      const useAi = !!(ai && ai.checked && !ai.disabled);
      AP.state.jobBusy[id] = { tailor: true };
      if (AP.state.jobDetail) renderJobDrawer(AP.state.jobDetail, { preserveScroll: true });
      try {
        const res = await AP.api(`/api/jobs/${id}/tailor`, { method: 'POST', body: { use_ai: useAi } });
        const t = res.tailored;
        if (t.note) AP.toast(t.note, 'info');
        else AP.toast(t.mode === 'ai' ? 'AI-tailored resume and cover letter are ready.' : 'Tailored resume and cover letter are ready.', 'success');
        const data = await AP.api(`/api/jobs/${id}`);
        AP.state.jobDetail = data.job;
        AP.state.jobBusy[id] = {};
        renderJobDrawer(data.job, { preserveScroll: true });
      } catch (err) {
        AP.state.jobBusy[id] = {};
        AP.toast(err.message, 'error');
        if (AP.state.jobDetail) renderJobDrawer(AP.state.jobDetail, { preserveScroll: true });
      }
    },
    'job-prepare': async (el) => {
      const id = el.getAttribute('data-id');
      if (AP.state.jobBusy[id] && AP.state.jobBusy[id].prepare) return;
      const useTailoredEl = document.getElementById('opt-use-tailored');
      const tailorFirstEl = document.getElementById('opt-tailor-first');
      const useAiEl = document.getElementById('opt-use-ai');
      const payload = {
        tailor_first: !!(tailorFirstEl && tailorFirstEl.checked),
        use_tailored: useTailoredEl ? useTailoredEl.checked : true,
        use_ai: !!(useAiEl && useAiEl.checked && !useAiEl.disabled),
      };
      AP.state.jobBusy[id] = { prepare: true };
      if (AP.state.jobDetail) renderJobDrawer(AP.state.jobDetail, { preserveScroll: true });
      try {
        const res = await AP.api(`/api/jobs/${id}/prepare`, { method: 'POST', body: payload });
        AP.toast('Application preparation started — filling the real form now.', 'info');
        AP.state.jobBusy[id] = {};
        AP.navigate(`#/applications/${res.application.id}`);
      } catch (err) {
        AP.state.jobBusy[id] = {};
        if (err.status === 409 && err.data && err.data.application_id) {
          AP.toast(err.message, 'info');
          AP.navigate(`#/applications/${err.data.application_id}`);
          return;
        }
        AP.toast(err.message, 'error');
        if (AP.state.jobDetail) renderJobDrawer(AP.state.jobDetail, { preserveScroll: true });
      }
    },
    'job-manual-track': async (el) => {
      const id = el.getAttribute('data-id');
      el.disabled = true;
      try {
        const res = await AP.api(`/api/jobs/${id}/manual`, { method: 'POST' });
        AP.navigate(`#/applications/${res.application.id}`);
      } catch (err) { AP.toast(err.message, 'error'); el.disabled = false; }
    },
  });

  /* ------------------------------ job drawer ------------------------------ */
  async function openJobDrawer(id) {
    AP.openDrawer(`<div class="drawer-head"><div class="drawer-head-main"><div class="skeleton" style="width:38%;height:12px"></div><div class="skeleton mt-8" style="width:82%;height:22px"></div></div><button type="button" class="icon-btn drawer-close" data-action="close-drawer" aria-label="Close">${icon('x', 18)}</button></div><div class="drawer-body">${AP.loadingHtml('Loading job details…')}</div>`, { base: '#/jobs', wide: true });
    try {
      const data = await AP.api(`/api/jobs/${id}`);
      AP.state.jobDetail = data.job;
      renderJobDrawer(data.job);
    } catch (err) {
      AP.openDrawer(`<div class="drawer-head"><div class="drawer-head-main"><h2>Job unavailable</h2></div><button type="button" class="icon-btn" data-action="close-drawer" aria-label="Close">${icon('x', 18)}</button></div><div class="drawer-body">${AP.emptyHtml('alert', 'Could not load this job', err.message, `<button type="button" class="btn primary" data-action="close-drawer">Back to jobs</button>`)}</div>`, { base: '#/jobs', wide: true });
    }
  }

  function bar(label, value, tone) {
    const pct = Math.round(Math.max(0, Math.min(1, Number(value) || 0)) * 100);
    return `<div class="bar-row"><div class="bar-row-top"><span>${esc(label)}</span><strong>${pct}%</strong></div><div class="bar ${tone || ''}"><span style="width:${pct}%"></span></div></div>`;
  }

  function appStatusCopy(a) {
    if (a.status === 'preparing') return 'ApplyPilot is opening the form and prefilling it now.';
    if (a.status === 'awaiting_approval') return 'Prefilled and waiting for your review.';
    if (a.status === 'submitting') return 'Approved — submitting your application now.';
    if (a.status === 'submitted') return 'Application submitted' + (a.submitted_at ? ' · ' + AP.fmtTime(a.submitted_at) : '') + '.';
    if (a.status === 'needs_human') return 'Needs your attention on the employer site.';
    if (a.status === 'failed') return 'The last attempt failed.';
    if (a.status === 'manual') return 'Tracked for manual application.';
    if (a.status === 'withdrawn') return 'Withdrawn — you can prepare a fresh application.';
    return '';
  }

  function renderJobDrawer(job, opts) {
    opts = opts || {};
    const m = job.match_data || {};
    const comp = m.components || {};
    const matched = m.matched_skills || [];
    const missing = m.missing_skills || [];
    const apps = (job.applications || []).slice().sort((a, b) => b.id - a.id);
    const active = apps.find((a) => ACTIVE_APP.indexOf(a.status) >= 0) || null;
    const latest = apps[0] || null;
    const tailoredList = job.tailored_resumes || [];
    const latestTailored = tailoredList[0] || null;
    const busy = AP.state.jobBusy[job.id] || {};
    const isAuto = job.apply_mode === 'auto';
    const ai = AP.state.ai || {};
    const applyUrl = AP.resolveUrl(job.apply_url || job.url);
    const jobUrl = AP.resolveUrl(job.url || job.apply_url);
    const desc = job.description || '';
    const longDesc = desc.length > 520;
    const statusBits = [];
    if (job.status === 'shortlisted') statusBits.push('<span class="status shortlisted">Shortlisted</span>');
    if (job.status === 'ignored') statusBits.push('<span class="status ignored">Ignored</span>');
    if (job.status === 'applied') statusBits.push('<span class="status applied">Applied</span>');
    const metaChips = [];
    metaChips.push(`<span class="chip brand">${esc(AP.platformName(job.platform))}</span>`);
    if (job.remote) metaChips.push('<span class="chip blue">Remote</span>');
    if (job.salary) metaChips.push(`<span class="chip">${esc(job.salary)}</span>`);
    if (job.employment_type) metaChips.push(`<span class="chip">${esc(job.employment_type)}</span>`);
    (job.tags || []).slice(0, 4).forEach((t) => metaChips.push(`<span class="chip">${esc(t)}</span>`));

    let applicationHtml = '';
    if (active) {
      const canOpen = ['awaiting_approval', 'needs_human', 'preparing', 'submitting', 'submitted', 'manual'].indexOf(active.status) >= 0;
      applicationHtml = `
        <div class="drawer-section">
          <div class="drawer-section-title">${icon('send', 13)} Your application</div>
          <div class="option-box">
            <div class="flex between items-center gap-8 wrap">
              <div class="flex items-center gap-8 wrap">${AP.statusBadge(active.status)}${active.tailored ? `<span class="chip brand">${icon('sparkles', 11)} Tailored resume</span>` : ''}</div>
              <span class="small muted">${AP.relTime(active.updated_at || active.created_at)}</span>
            </div>
            <div class="small mt-8" style="color:var(--ink-2)">${esc(appStatusCopy(active))}</div>
            ${active.error ? `<div class="small mt-8" style="color:var(--red-700)">${esc(active.error)}</div>` : ''}
            <div class="flex gap-8 wrap mt-12">
              ${canOpen ? `<button type="button" class="btn primary sm" data-action="open-app" data-id="${active.id}">${icon('shield', 14)} ${active.status === 'awaiting_approval' ? 'Review &amp; approve' : 'Open application'}</button>` : ''}
              ${active.status === 'manual' ? `<a class="btn ghost sm" href="${esc(applyUrl)}" target="_blank" rel="noopener">Open employer site ${icon('external', 12)}</a>` : ''}
            </div>
          </div>
        </div>`;
    } else if (latest && (latest.status === 'failed' || latest.status === 'withdrawn')) {
      applicationHtml += `
        <div class="drawer-section">
          <div class="drawer-section-title">${icon('clock', 13)} Previous attempt</div>
          <div class="option-box">
            <div class="flex items-center gap-8 wrap">${AP.statusBadge(latest.status)}<span class="small muted">${AP.relTime(latest.updated_at || latest.created_at)}</span></div>
            ${latest.error ? `<div class="small mt-8" style="color:var(--red-700)">${esc(latest.error)}</div>` : `<div class="small muted mt-8">Withdrawn. Nothing was submitted.</div>`}
            <div class="flex gap-8 wrap mt-10"><button type="button" class="btn ghost sm" data-action="open-app" data-id="${latest.id}">View previous attempt</button></div>
          </div>
        </div>`;
    }

    if (!active) {
      if (isAuto) {
        let optionsHtml = '';
        if (latestTailored) {
          optionsHtml = `
            <div class="option-box">
              <label class="check-line"><input type="checkbox" id="opt-use-tailored" checked> Use the latest tailored resume <span class="badge brand">${esc(latestTailored.mode === 'ai' ? 'AI tailored' : 'Tailored')}</span> <span class="badge slate">${esc(AP.fmtDateTime(latestTailored.created_at))}</span></label>
              <div class="help">${esc(latestTailored.summary || 'Tailored to this role.')}</div>
              <div class="flex gap-10 wrap" style="margin:8px 0 0 25px">
                ${latestTailored.downloads && latestTailored.downloads.pdf ? `<a class="link-btn" href="${esc(latestTailored.downloads.pdf)}" target="_blank" rel="noopener">${icon('download', 13)} PDF</a>` : ''}
                ${latestTailored.downloads && latestTailored.downloads.docx ? `<a class="link-btn" href="${esc(latestTailored.downloads.docx)}" target="_blank" rel="noopener">${icon('download', 13)} DOCX</a>` : ''}
              </div>
            </div>`;
        } else {
          optionsHtml = `
            <div class="option-box">
              <label class="check-line"><input type="checkbox" id="opt-tailor-first"> Tailor my resume for this role before preparing</label>
              <div class="help">Reorders your real skills and experience toward this job and drafts a matching cover letter. It never invents experience.</div>
            </div>`;
        }
        const aiBox = ai.configured
          ? `<div class="option-box"><label class="check-line"><input type="checkbox" id="opt-use-ai"> Use AI rewrite (Claude · ${esc(ai.model || 'opus')}) when tailoring</label><div class="help">Claude rewords the tailored summary, bullets and cover letter. Fact-checks reject any new skills; failures fall back to deterministic tailoring.</div></div>`
          : `<div class="option-box"><label class="check-line" style="color:var(--muted)"><input type="checkbox" id="opt-use-ai" disabled> Use AI rewrite when tailoring</label><div class="help">Optional. Set <span class="mono">ANTHROPIC_API_KEY</span> and restart to enable Claude rewriting. Deterministic tailoring works without it.</div></div>`;
        applicationHtml += `
          <div class="drawer-section">
            <div class="drawer-section-title">${icon('shield', 13)} Prepare application</div>
            ${optionsHtml}
            ${aiBox}
            <div class="flex gap-8 wrap mt-12">
              <button type="button" class="btn primary" data-action="job-prepare" data-id="${job.id}" ${busy.prepare ? 'disabled' : ''}>${busy.prepare ? '<span class="spinner"></span>Preparing…' : icon('play', 15) + ' Prepare application'}</button>
              <button type="button" class="btn ghost" data-action="job-tailor" data-id="${job.id}" ${busy.tailor ? 'disabled' : ''}>${busy.tailor ? '<span class="spinner"></span>Tailoring…' : icon('sparkles', 15) + (latestTailored ? ' Tailor again' : ' Tailor resume only')}</button>
            </div>
            <p class="small muted" style="margin:10px 0 0">ApplyPilot opens the real application form, prefills it with your profile, and <strong>stops for your approval</strong>. You can edit every field before submitting.</p>
          </div>`;
      } else {
        applicationHtml += `
          <div class="drawer-section">
            <div class="drawer-section-title">${icon('external', 13)} Apply on the employer's site</div>
            <div class="banner neutral">${icon('info', 16)}<div><div class="banner-title">Assisted apply for ${esc(AP.platformName(job.platform))}</div><div class="small">This source links out to the employer's own site, so ApplyPilot can't fill or submit the form. Open the posting, apply there, and track it here so it still appears in your pipeline.</div></div></div>
            <div class="flex gap-8 wrap mt-12">
              <a class="btn primary" href="${esc(applyUrl)}" target="_blank" rel="noopener">${icon('external', 15)} Open application</a>
              <button type="button" class="btn ghost" data-action="job-manual-track" data-id="${job.id}">${icon('inbox', 15)} Track as manual</button>
            </div>
          </div>`;
      }
    }

    const tailoredSection = tailoredList.length ? `
      <div class="drawer-section">
        <div class="drawer-section-title">${icon('sparkles', 13)} Tailored versions (${tailoredList.length})</div>
        ${tailoredList.map((t) => `<div class="tailored-item">
          <div class="grow"><div class="flex items-center gap-6 wrap"><span class="badge ${t.mode === 'ai' ? 'brand' : 'green'}">${esc(t.mode === 'ai' ? 'AI tailored' : 'Tailored')}</span><span class="small muted">${esc(AP.fmtDateTime(t.created_at))}</span></div><div class="small muted" style="margin-top:3px">${esc(t.summary || '')}</div></div>
          <div class="flex gap-8 nowrap">
            ${t.downloads && t.downloads.pdf ? `<a class="btn ghost sm" href="${esc(t.downloads.pdf)}" target="_blank" rel="noopener">${icon('download', 13)} PDF</a>` : ''}
            ${t.downloads && t.downloads.docx ? `<a class="btn ghost sm" href="${esc(t.downloads.docx)}" target="_blank" rel="noopener">${icon('download', 13)} DOCX</a>` : ''}
          </div>
        </div>`).join('')}
      </div>` : '';

    const footerStatus = job.status === 'shortlisted'
      ? `<button type="button" class="btn ghost sm" data-action="job-status" data-id="${job.id}" data-status="new">${icon('star', 13)} Remove shortlist</button>`
      : `<button type="button" class="btn ghost sm" data-action="job-status" data-id="${job.id}" data-status="shortlisted">${icon('star', 13)} Shortlist</button>`;
    const ignoreStatus = job.status === 'ignored'
      ? `<button type="button" class="btn ghost sm" data-action="job-status" data-id="${job.id}" data-status="new">${icon('refresh', 13)} Restore</button>`
      : `<button type="button" class="btn ghost sm" data-action="job-status" data-id="${job.id}" data-status="ignored">${icon('x', 13)} Ignore</button>`;

    const html = `
      <div class="drawer-head">
        ${AP.scoreRing(job.match_score)}
        <div class="drawer-head-main">
          <div class="flex items-center gap-6 wrap" style="margin-bottom:4px">${statusBits.join('')}</div>
          <h2>${esc(job.title)}</h2>
          <div class="sub">${icon('building', 13)} ${esc(job.company)} <span class="sep">·</span> ${icon('mapPin', 13)} ${esc(job.location || (job.remote ? 'Remote' : 'Location not listed'))}</div>
        </div>
        <button type="button" class="icon-btn drawer-close" data-action="close-drawer" aria-label="Close">${icon('x', 19)}</button>
      </div>
      <div class="drawer-body">
        <div class="drawer-section">
          <div class="chips" style="margin-bottom:12px">${metaChips.join('')}</div>
          <div class="option-box">
            <div class="strong" style="font-size:13.5px;margin-bottom:8px">${esc(m.summary || 'Match analysis')}</div>
            <div class="breakdown">
              ${bar('Skill coverage', comp.skills, 'green')}
              ${bar('Title fit', comp.title, '')}
              ${bar('Keyword similarity', comp.keywords, '')}
              ${bar('Preferences', comp.preferences, 'amber')}
            </div>
          </div>
          ${matched.length ? `<div class="drawer-section-title" style="margin-top:14px">Matched skills</div><div class="chips">${matched.map((s) => `<span class="chip skill">${icon('check', 11)} ${esc(s.label)}</span>`).join('')}</div>` : ''}
          ${missing.length ? `<div class="drawer-section-title" style="margin-top:14px">Not found in your resume</div><div class="chips">${missing.map((s) => `<span class="chip missing">${esc(s.label)}</span>`).join('')}</div>` : ''}
          <div class="flex gap-8 wrap mt-16">
            <a class="btn ghost sm" href="${esc(jobUrl)}" target="_blank" rel="noopener">${icon('external', 13)} View original posting</a>
            <a class="btn ghost sm" href="${esc(applyUrl)}" target="_blank" rel="noopener">${icon('link', 13)} Open application page</a>
          </div>
        </div>
        ${applicationHtml}
        ${tailoredSection}
        <div class="drawer-section">
          <div class="drawer-section-title">${icon('file', 13)} Job description</div>
          <div id="job-desc" class="job-description ${longDesc ? 'clamped' : ''}">${esc(desc || 'No description was provided by the source.')}</div>
          ${longDesc ? `<button type="button" class="link-btn mt-8" data-action="toggle-desc">Show full description</button>` : ''}
        </div>
        <div class="drawer-section">
          <div class="drawer-section-title">${icon('info', 13)} Listing details</div>
          <dl class="kv-grid">
            <div class="kv"><dt>Company</dt><dd>${esc(job.company)}</dd></div>
            <div class="kv"><dt>Source</dt><dd>${esc(AP.platformName(job.platform))}</dd></div>
            <div class="kv"><dt>Location</dt><dd>${esc(job.location || '—')}${job.remote ? ' · Remote' : ''}</dd></div>
            <div class="kv"><dt>Posted</dt><dd>${job.posted_at ? esc(AP.fmtDateTime(job.posted_at)) : '—'}</dd></div>
            <div class="kv"><dt>Fetched</dt><dd>${esc(AP.fmtTime(job.fetched_at))}</dd></div>
            <div class="kv"><dt>Application mode</dt><dd>${isAuto ? 'Auto-fill + approve' : 'Assisted (manual)'}</dd></div>
          </dl>
        </div>
      </div>
      <div class="drawer-foot">
        <div class="flex gap-8 wrap">${footerStatus}${ignoreStatus}</div>
        <div class="drawer-foot-right"><button type="button" class="btn ghost sm" data-action="close-drawer">Close</button></div>
      </div>`;

    const oldBody = document.querySelector('#drawer-root .drawer-body');
    const oldScroll = oldBody ? oldBody.scrollTop : 0;
    AP.openDrawer(html, { base: '#/jobs', wide: true });
    if (opts.preserveScroll) {
      const nb = document.querySelector('#drawer-root .drawer-body');
      if (nb) nb.scrollTop = oldScroll;
    }
  }

  AP.views.refreshJobDrawer = async function () {
    if (AP.state.view !== 'jobs' || !AP.state.routeId) return;
    try {
      const data = await AP.api(`/api/jobs/${AP.state.routeId}`);
      AP.state.jobDetail = data.job;
      if (AP.state.routeId && document.getElementById('drawer-root').children.length) renderJobDrawer(data.job, { preserveScroll: true });
    } catch (e) {}
  };
})();
