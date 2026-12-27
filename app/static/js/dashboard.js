/* Dashboard view */
(function () {
  'use strict';
  const AP = window.AP;
  const esc = AP.esc;
  const icon = AP.icon;

  function greeting() {
    const h = new Date().getHours();
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  }

  function statCard(opts) {
    return `<a class="stat-card" href="${opts.href}">
      <span class="stat-icon ${opts.tone}">${icon(opts.icon, 20)}</span>
      <span class="grow"><div class="stat-value">${esc(opts.value)}</div><div class="stat-label">${esc(opts.label)}</div>${opts.note ? `<div class="stat-note">${esc(opts.note)}</div>` : ''}</span>
    </a>`;
  }

  function timeline(events) {
    if (!events || !events.length) return `<p class="muted small mb-0">No activity yet. Fetch jobs or prepare an application and it will show up here.</p>`;
    const iconFor = { application: 'send', fetch: 'refresh', tailor: 'sparkles', resume: 'file', platform: 'plug', profile: 'user', job: 'briefcase', settings: 'sliders', fetch_warning: 'alert' };
    return `<ul class="timeline">${events.map((ev) => `
      <li class="timeline-item">
        <span class="tl-dot ${esc(ev.type)}">${icon(iconFor[ev.type] || 'dot', 14)}</span>
        <div class="grow"><div class="tl-msg">${esc(ev.message)}</div><div class="tl-time">${esc(AP.relTime(ev.created_at))}</div></div>
      </li>`).join('')}</ul>`;
  }

  AP.pages.dashboard = async function () {
    const view = document.getElementById('view');
    view.innerHTML = AP.loadingHtml('Loading your dashboard…');
    const d = await AP.api('/api/dashboard');
    AP.state.dashboard = d;
    AP.state.settings = d.settings;
    AP.state.ai = d.ai;
    AP.updateAiChip();
    render(d);
    if (d.fetch && d.fetch.running) { AP.setFetchButton(true); AP.pollFetch(); }
  };

  function render(d) {
    const view = document.getElementById('view');
    const s = d.stats;
    const settings = d.settings || {};
    const first = String(d.profile_name || '').trim().split(/\s+/)[0] || 'there';
    const threshold = settings.min_match_score;
    const onb = d.onboarding || {};
    const incomplete = !(onb.has_profile && onb.has_resume && onb.has_source);
    const nextRun = d.next_run ? AP.fmtTime(d.next_run) : (settings.schedule_enabled ? 'Scheduling…' : 'Paused');
    const lastRun = d.fetch && d.fetch.latest_run;
    const heroText = s.awaiting_approval > 0
      ? `${AP.pluralize(s.awaiting_approval, 'application is', 'applications are')} prefilled and waiting for your approval.`
      : s.needs_human > 0
        ? `${AP.pluralize(s.needs_human, 'application needs', 'applications need')} your attention before they can go ahead.`
        : s.matched_jobs > 0
          ? `${AP.pluralize(s.matched_jobs, 'role matches', 'roles match')} your resume at ${threshold}% or higher. Open a match to prepare an application in one click.`
          : 'Upload your resume, connect a source and ApplyPilot will start finding roles that fit.';

    const hero = `
      <section class="hero">
        <div class="hero-main">
          <div class="hero-kicker">${icon('sparkles', 13)} ${esc(greeting())}, ${esc(first)}</div>
          <h1>Your job search, on autopilot.</h1>
          <p>${esc(heroText)}</p>
          <div class="hero-actions">
            ${s.awaiting_approval > 0
              ? `<a class="btn primary" href="#/applications" data-action="dashboard-review">${icon('shield', 16)} Review &amp; approve (${s.awaiting_approval})</a>`
              : `<a class="btn primary" href="#/jobs">${icon('briefcase', 16)} View job matches</a>`}
            <button type="button" class="btn ghost" data-action="fetch-now">${icon('refresh', 15)} Fetch now</button>
            ${s.submitted > 0 ? `<a class="btn ghost" href="#/applications">${icon('send', 15)} Applications</a>` : ''}
          </div>
        </div>
        <div class="hero-side">
          <div class="hero-side-row"><span>Sources online</span><strong>${s.sources} of ${s.sources_total}</strong></div>
          <div class="hero-side-row"><span>Match threshold</span><strong>${threshold}%</strong></div>
          <div class="hero-side-row"><span>Next auto-fetch</span><strong>${esc(nextRun)}</strong></div>
          <div class="hero-side-row"><span>AI rewrite</span><strong>${d.ai && d.ai.configured ? 'On · ' + esc(d.ai.model) : 'Deterministic'}</strong></div>
          <div class="hero-side-row"><span>Last fetch</span><strong>${lastRun ? esc(AP.relTime(lastRun.finished_at || lastRun.started_at)) : 'Not yet'}</strong></div>
        </div>
      </section>`;

    const onboarding = incomplete ? `
      <section class="card onboard-card">
        <div class="flex between items-center gap-12 wrap">
          <div>
            <div class="card-title">${icon('bolt', 17)} Three steps to your first application</div>
            <div class="card-sub">ApplyPilot is local-first: your profile, resume and credentials stay on this machine.</div>
          </div>
          <button type="button" class="btn soft sm" data-action="quickstart">${icon('play', 13)} Explore with sample data</button>
        </div>
        <div class="onboard-steps">
          <a class="onboard-step ${onb.has_profile ? 'done' : ''}" href="#/profile"><span class="step-dot">${icon(onb.has_profile ? 'check' : 'user', 13)}</span><span>${onb.has_profile ? 'Profile added' : 'Add your profile'}</span></a>
          <a class="onboard-step ${onb.has_resume ? 'done' : ''}" href="#/resume"><span class="step-dot">${icon(onb.has_resume ? 'check' : 'file', 13)}</span><span>${onb.has_resume ? 'Resume uploaded' : 'Upload your resume'}</span></a>
          <a class="onboard-step ${onb.has_source ? 'done' : ''}" href="#/platforms"><span class="step-dot">${icon(onb.has_source ? 'check' : 'plug', 13)}</span><span>${onb.has_source ? 'Source connected' : 'Connect a job source'}</span></a>
        </div>
        <p class="small muted mb-0">${icon('info', 13)} “Explore with sample data” loads a sample profile, resume and the built-in Demo Board (10 sandbox jobs) — it only fills empty slots.</p>
      </section>` : '';

    const stats = `
      <section class="stat-grid">
        ${statCard({ href: '#/jobs', tone: 'brand', icon: 'target', value: s.matched_jobs, label: `Matched jobs · ${threshold}%+`, note: `of ${s.jobs} fetched` })}
        ${statCard({ href: '#/applications', tone: 'amber', icon: 'shield', value: s.awaiting_approval, label: 'Awaiting your approval', note: s.needs_input > 0 ? `${s.needs_input} need input` : '' })}
        ${statCard({ href: '#/applications', tone: 'green', icon: 'checkCircle', value: s.submitted, label: 'Applications submitted', note: s.needs_human > 0 ? `${s.needs_human} need attention` : '' })}
        ${statCard({ href: '#/platforms', tone: 'sky', icon: 'plug', value: `${s.sources}/${s.sources_total}`, label: 'Sources online', note: lastRun ? `Last fetch ${AP.relTime(lastRun.finished_at || lastRun.started_at)}` : 'No fetch yet' })}
      </section>`;

    const topJobs = d.top_jobs || [];
    const topList = topJobs.length ? topJobs.map((j) => {
      const matched = (j.match_data && j.match_data.matched_skills) || [];
      const app = j.application ? AP.statusBadge(j.application.status) : '';
      return `<a class="mini-job" href="#/jobs/${j.id}">
        ${AP.scoreRing(j.match_score)}
        <div class="grow">
          <div class="mj-title">${esc(j.title)}</div>
          <div class="mj-sub">${esc(j.company)} · ${esc(j.location || (j.remote ? 'Remote' : 'Location not listed'))}</div>
          <div class="chips" style="margin-top:5px">${matched.slice(0, 3).map((m) => `<span class="chip skill">${esc(m.label)}</span>`).join('')}${app}</div>
        </div>
        <span class="muted">${icon('chevronRight', 17)}</span>
      </a>`;
    }).join('') : AP.emptyHtml('briefcase', 'No matches yet', 'Connect a job source and fetch jobs, or load the sample data to see ApplyPilot in action.', `<a class="btn primary" href="#/platforms">${icon('plug', 15)} Connect a source</a><button type="button" class="btn ghost" data-action="quickstart">${icon('play', 14)} Load sample data</button>`);

    const automationCard = `
      <section class="card card-pad" style="margin-top:18px">
        <div class="card-head"><div><div class="card-title">${icon('clock', 16)} Automation</div><div class="card-sub">Periodic fetching and matching run inside this app.</div></div></div>
        <div class="kv-grid">
          <div class="kv"><dt>Schedule</dt><dd>${settings.schedule_enabled ? `Every ${settings.interval_minutes} minutes` : 'Paused'}</dd></div>
          <div class="kv"><dt>Next fetch</dt><dd>${esc(nextRun)}</dd></div>
          <div class="kv"><dt>Last fetch</dt><dd>${lastRun ? esc(AP.describeFetchRun(lastRun)) : 'Not run yet'}</dd></div>
          <div class="kv"><dt>Auto-tailor on new matches</dt><dd>${settings.auto_tailor ? (settings.use_ai_tailor ? 'On · AI rewrite' : 'On · deterministic') : 'Off'}</dd></div>
        </div>
        ${lastRun && lastRun.errors && lastRun.errors.length ? `<div class="banner warn mt-12">${icon('alert', 16)}<div><div class="banner-title">Some sources reported issues</div><div class="small">${esc(lastRun.errors.slice(0, 2).join(' · '))}</div></div></div>` : ''}
        <div class="quick-row mt-16"><a class="btn ghost sm" href="#/settings">${icon('sliders', 14)} Automation settings</a><button type="button" class="btn ghost sm" data-action="fetch-now">${icon('refresh', 14)} Fetch now</button></div>
      </section>`;

    view.innerHTML = hero + onboarding + stats + `
      <div class="dash-grid">
        <section class="card card-pad">
          <div class="card-head">
            <div><div class="card-title">${icon('star', 16)} Top matches right now</div><div class="card-sub">Ranked against your primary resume and profile.</div></div>
            <a class="text-link" href="#/jobs">View all ${icon('arrowRight', 14)}</a>
          </div>
          ${topList}
        </section>
        <div>
          <section class="card card-pad">
            <div class="card-head"><div><div class="card-title">${icon('bolt', 16)} Recent activity</div><div class="card-sub">Everything ApplyPilot did recently.</div></div></div>
            ${timeline(d.events)}
          </section>
          ${automationCard}
        </div>
      </div>`;
  }

  AP.registerActions({
    quickstart: async (el) => {
      if (el.disabled) return;
      const old = el.innerHTML;
      el.disabled = true;
      el.innerHTML = '<span class="spinner"></span>Preparing sample data…';
      try {
        const res = await AP.api('/api/quickstart', { method: 'POST' });
        const bits = [];
        if (res.platform_added) bits.push('Demo Board connected');
        if (res.profile_filled) bits.push('sample profile loaded');
        if (res.resume_added) bits.push('sample resume added');
        AP.toast((bits.length ? bits.join(' · ') : 'Sample data is already set up') + '.', 'info');
        AP.state.wasFetchRunning = true;
        AP.setFetchButton(true);
        AP.pollFetch();
        setTimeout(() => AP.renderRoute({ keepScroll: true }), 450);
      } catch (err) {
        AP.toast(err.message, 'error');
        el.disabled = false;
        el.innerHTML = old;
      }
    },
  });
})();
