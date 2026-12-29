/* Setup views: Profile · Resume · Platforms · Automation settings */
(function () {
  'use strict';
  const AP = window.AP;
  const esc = AP.esc;
  const icon = AP.icon;
  const $ = (id) => document.getElementById(id);

  /* ====================================================================== */
  /* PROFILE                                                                */
  /* ====================================================================== */
  function pField(label, name, value, opts) {
    opts = opts || {};
    return `<div class="form-field ${opts.full ? 'full' : ''}">
      <label for="pf-${name}">${esc(label)}</label>
      <input type="${opts.type || 'text'}" id="pf-${name}" name="${name}" value="${esc(value == null ? '' : value)}" placeholder="${esc(opts.placeholder || '')}" ${opts.step ? `step="${opts.step}"` : ''} ${opts.min != null ? `min="${opts.min}"` : ''} ${opts.list ? `list="${opts.list}"` : ''} autocomplete="off">
      ${opts.help ? `<div class="help">${esc(opts.help)}</div>` : ''}
    </div>`;
  }
  function pTextarea(label, name, value, opts) {
    opts = opts || {};
    return `<div class="form-field full">
      <label for="pf-${name}">${esc(label)}</label>
      <textarea id="pf-${name}" name="${name}" rows="${opts.rows || 4}" placeholder="${esc(opts.placeholder || '')}">${esc(value || '')}</textarea>
      ${opts.help ? `<div class="help">${esc(opts.help)}</div>` : ''}
    </div>`;
  }
  function pSelect(label, name, value, options, opts) {
    opts = opts || {};
    return `<div class="form-field ${opts.full ? 'full' : ''}">
      <label for="pf-${name}">${esc(label)}</label>
      <select id="pf-${name}" name="${name}">${options.map(([v, l]) => `<option value="${esc(v)}" ${String(value) === String(v) ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>
      ${opts.help ? `<div class="help">${esc(opts.help)}</div>` : ''}
    </div>`;
  }
  function customRowHtml(item) {
    item = item || {};
    return `<div class="custom-row">
      <input type="text" class="ca-question" placeholder="Question as it appears on forms" value="${esc(item.question || '')}" aria-label="Question">
      <textarea class="ca-answer" placeholder="Your reusable answer" aria-label="Answer">${esc(item.answer || '')}</textarea>
      <button type="button" class="icon-btn" data-action="custom-remove" aria-label="Remove answer" title="Remove">${icon('trash', 16)}</button>
    </div>`;
  }

  AP.pages.profile = async function () {
    const view = $('view');
    view.innerHTML = AP.loadingHtml('Loading your profile…');
    const data = await AP.api('/api/profile');
    const p = data.profile;
    AP.state.profile = p;
    AP.state.profileLoaded = true;
    const longs = (arr) => (arr || []).join(', ');
    const custom = (p.custom_answers || []);
    view.innerHTML = `
      ${AP.viewShell('Profile', 'Powers matching and application prefills. Everything stays local — details are only sent to employers when you approve an application.', `<button type="submit" form="profile-form" class="btn primary">${icon('check', 15)} Save profile</button>`)}
      <form id="profile-form" data-form="profileForm" autocomplete="off">
        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('user', 16)} Personal details</div><div class="card-sub">Used for name, contact and location fields on forms.</div></div></div>
          <div class="form-grid">
            ${pField('Full name', 'full_name', p.full_name, { placeholder: 'Aarav Sharma', help: 'First and last name are derived automatically if left blank.' })}
            ${pField('Email', 'email', p.email, { type: 'email', placeholder: 'you@example.com' })}
            ${pField('Phone', 'phone', p.phone, { placeholder: '+91 98765 43210' })}
            ${pField('Country', 'country', p.country, { placeholder: 'India' })}
            ${pField('City', 'city', p.city, { placeholder: 'Bengaluru' })}
            ${pField('State / region', 'state', p.state, { placeholder: 'Karnataka' })}
            ${pField('Postal code', 'postal_code', p.postal_code, { placeholder: '560001' })}
            ${pField('Location (override)', 'location', p.location, { placeholder: 'Bengaluru, Karnataka, India', help: 'Leave blank to build from city, state and country.' })}
          </div>
        </section>

        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('link', 16)} Links</div><div class="card-sub">Pre-filled into portfolio and social profile fields.</div></div></div>
          <div class="form-grid">
            ${pField('LinkedIn URL', 'linkedin_url', p.linkedin_url, { type: 'url', placeholder: 'https://linkedin.com/in/…' })}
            ${pField('GitHub URL', 'github_url', p.github_url, { type: 'url', placeholder: 'https://github.com/…' })}
            ${pField('Portfolio / website', 'portfolio_url', p.portfolio_url, { type: 'url', placeholder: 'https://yourname.dev' })}
            ${pField('X / Twitter URL', 'twitter_url', p.twitter_url, { type: 'url', placeholder: 'https://x.com/…' })}
          </div>
        </section>

        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('briefcase', 16)} Professional summary</div><div class="card-sub">Used in matching, cover letters and tailored resumes.</div></div></div>
          <div class="form-grid">
            ${pField('Headline', 'headline', p.headline, { full: true, placeholder: 'Backend Engineer — Python, FastAPI, AWS' })}
            ${pField('Current job title', 'current_title', p.current_title, { placeholder: 'Senior Backend Engineer' })}
            ${pField('Current company', 'current_company', p.current_company, { placeholder: 'Indigo Cloud' })}
            ${pField('Years of experience', 'years_experience', p.years_experience == null ? '' : p.years_experience, { type: 'number', step: '0.5', min: 0, placeholder: '5' })}
            ${pField('Highest education', 'highest_education', p.highest_education, { placeholder: 'B.Tech in Computer Science' })}
            ${pTextarea('Professional summary', 'summary', p.summary, { rows: 4, placeholder: 'Two or three sentences describing your experience and strengths.' })}
            ${pTextarea('Skills', 'skills', longs(p.skills), { rows: 2, placeholder: 'Python, FastAPI, PostgreSQL, Docker, AWS', help: 'Comma separated. Include languages, frameworks, tools and domain skills — these drive skill matching.' })}
          </div>
        </section>

        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('target', 16)} Job preferences &amp; eligibility</div><div class="card-sub">Guides job ranking and answers common application questions.</div></div></div>
          <div class="form-grid">
            ${pTextarea('Target roles', 'target_roles', longs(p.target_roles), { rows: 2, placeholder: 'Backend Engineer, Software Engineer, Platform Engineer', help: 'Comma separated. Titles are compared with job titles when scoring.' })}
            ${pTextarea('Preferred locations', 'target_locations', longs(p.target_locations), { rows: 2, placeholder: 'Bengaluru, Remote, India', help: 'Comma separated cities, regions or “Remote”.' })}
            ${pSelect('Work mode preference', 'remote_preference', p.remote_preference || 'any', [['any', 'No preference'], ['remote', 'Remote'], ['hybrid', 'Hybrid'], ['onsite', 'On-site']])}
            ${pSelect('Will you require visa sponsorship?', 'requires_sponsorship', p.requires_sponsorship || '', [['no', 'No'], ['yes', 'Yes'], ['', 'Prefer not to specify']])}
            ${pSelect('Willing to relocate?', 'willing_to_relocate', p.willing_to_relocate || '', [['yes', 'Yes'], ['no', 'No'], ['', 'Prefer not to specify']])}
            ${pField('Work authorization', 'work_authorization', p.work_authorization, { full: true, placeholder: 'Authorized to work in India (no sponsorship required)', help: 'For yes/no authorization questions, any statement that is not negative is answered “Yes”. Country-specific questions you don’t match are flagged for review.' })}
            ${pField('Notice period', 'notice_period', p.notice_period, { placeholder: '30 days' })}
            ${pField('Start date / availability', 'start_date', p.start_date, { placeholder: 'Available within 30 days' })}
            ${pField('Salary expectation', 'salary_expectation', p.salary_expectation, { placeholder: 'INR 32,00,000 per annum' })}
            ${pField('How did you hear about us?', 'how_did_you_hear', p.how_did_you_hear, { placeholder: 'Company careers page' })}
            ${pField('Referred by (optional)', 'referred_by', p.referred_by, { placeholder: 'Leave blank if not applicable' })}
          </div>
        </section>

        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('inbox', 16)} Reusable answers</div><div class="card-sub">Answers to recurring questions like “Why do you want this role?”. Matched to form questions by wording; anything unmatched is highlighted for you.</div></div></div>
          <div id="custom-rows">${custom.map(customRowHtml).join('')}</div>
          <button type="button" class="btn ghost sm" data-action="custom-add">${icon('plus', 14)} Add reusable answer</button>
          <div class="banner neutral" style="margin-top:14px">${icon('shield', 16)}<div class="small">Voluntary self-identification questions (gender, race, veteran, disability) default to <strong>“decline to self-identify”</strong> whenever the form offers that option. ApplyPilot never guesses demographics.</div></div>
        </section>

        <div class="flex items-center gap-12 wrap" style="margin-top:4px">
          <button type="submit" class="btn primary lg">${icon('check', 16)} Save profile</button>
          <span class="small muted">Saving refreshes match scores for every fetched job.</span>
        </div>
      </form>`;
  };

  AP.registerActions({
    'custom-add': () => {
      const rows = $('custom-rows');
      if (!rows) return;
      rows.insertAdjacentHTML('beforeend', customRowHtml({}));
      const inputs = rows.querySelectorAll('.ca-question');
      if (inputs.length) inputs[inputs.length - 1].focus();
    },
    'custom-remove': (el) => {
      const row = el.closest('.custom-row');
      if (row) row.remove();
    },
  });

  AP.forms.profileForm = async (form) => {
    const fd = new FormData(form);
    const get = (k) => String(fd.get(k) || '').trim();
    const yearsRaw = get('years_experience');
    const custom = [];
    form.querySelectorAll('.custom-row').forEach((row) => {
      const q = row.querySelector('.ca-question').value.trim();
      const a = row.querySelector('.ca-answer').value.trim();
      if (q && a) custom.push({ question: q, answer: a });
    });
    const payload = {
      full_name: get('full_name'), email: get('email'), phone: get('phone'), country: get('country'), city: get('city'), state: get('state'),
      postal_code: get('postal_code'), location: get('location'),
      linkedin_url: get('linkedin_url'), github_url: get('github_url'), portfolio_url: get('portfolio_url'), twitter_url: get('twitter_url'),
      headline: get('headline'), current_title: get('current_title'), current_company: get('current_company'),
      years_experience: yearsRaw === '' ? null : Number(yearsRaw), highest_education: get('highest_education'),
      summary: get('summary'), skills: AP.toArray(get('skills')),
      target_roles: AP.toArray(get('target_roles')), target_locations: AP.toArray(get('target_locations')),
      remote_preference: get('remote_preference') || 'any', work_authorization: get('work_authorization'),
      requires_sponsorship: get('requires_sponsorship'), willing_to_relocate: get('willing_to_relocate'),
      notice_period: get('notice_period'), start_date: get('start_date'), salary_expectation: get('salary_expectation'),
      how_did_you_hear: get('how_did_you_hear'), referred_by: get('referred_by'),
      custom_answers: custom,
      eeo: (AP.state.profile && AP.state.profile.eeo) || { gender: 'decline', race: 'decline', veteran: 'decline', disability: 'decline' },
    };
    if (yearsRaw !== '' && (isNaN(Number(yearsRaw)) || Number(yearsRaw) < 0)) { AP.toast('Years of experience must be a number.', 'error'); return; }
    const buttons = document.querySelectorAll('button[form="profile-form"], #profile-form button[type="submit"]');
    const old = [];
    buttons.forEach((b) => { old.push(b.innerHTML); b.disabled = true; b.innerHTML = '<span class="spinner"></span>Saving…'; });
    try {
      const res = await AP.api('/api/profile', { method: 'PUT', body: payload });
      AP.state.profile = res.profile;
      AP.toast('Profile saved — match scores refreshed.', 'success');
      AP.refreshBadges();
      AP.pages.profile();
    } catch (err) {
      AP.toast(err.message, 'error');
      buttons.forEach((b, i) => { b.disabled = false; b.innerHTML = old[i]; });
    }
  };

  /* ====================================================================== */
  /* RESUME                                                                 */
  /* ====================================================================== */
  function uploadZoneHtml() {
    if (AP.state.uploadBusy) {
      return `<div class="card card-pad" style="margin-bottom:16px"><div class="flex items-center gap-12"><span class="spinner"></span><div><div class="strong">Uploading and analysing your resume…</div><div class="small muted">Extracting text, detecting skills and rescoring your matches.</div></div></div></div>`;
    }
    return `<div class="dropzone" id="resume-dropzone" data-action="resume-pick" role="button" tabindex="0" aria-label="Upload a resume">
      <div class="dropzone-icon">${icon('upload', 22)}</div>
      <strong>Drop your resume here, or click to choose a file</strong>
      <p>PDF, DOCX, TXT or MD · up to 10 MB · PDF must have selectable text (not a scan)</p>
    </div>`;
  }

  function resumeCard(r) {
    const parsed = r.parsed || {};
    const skills = parsed.skill_labels || [];
    const contact = parsed.contact || {};
    const links = parsed.links || {};
    const open = !!AP.state.resumeOpenText[r.id];
    const text = AP.state.resumeOpenText[r.id];
    return `<section class="card card-pad resume-card" data-resume-id="${r.id}">
      <div class="resume-head">
        <div class="flex gap-12" style="min-width:0">
          <span class="resume-fileicon">${icon('file', 20)}</span>
          <div style="min-width:0">
            <div class="resume-name">${esc(r.filename)} ${r.is_primary ? '<span class="badge green" style="vertical-align:2px">Primary</span>' : ''}</div>
            <div class="resume-meta">
              <span>${esc(AP.fmtBytes(r.size_bytes))}</span><span>·</span>
              <span>Uploaded ${esc(AP.fmtDateTime(r.created_at))}</span><span>·</span>
              <span>${esc(AP.pluralize(r.word_count || parsed.word_count || 0, 'word'))}</span>
              ${parsed.years_experience != null ? `<span>·</span><span>~${esc(parsed.years_experience)} yrs experience detected</span>` : ''}
            </div>
          </div>
        </div>
        <div class="flex gap-8 wrap">
          ${!r.is_primary ? `<button type="button" class="btn soft sm" data-action="resume-primary" data-id="${r.id}">${icon('star', 13)} Set as primary</button>` : ''}
          <a class="btn ghost sm" href="/api/resumes/${r.id}/file" target="_blank" rel="noopener">${icon('download', 13)} Download</a>
          <button type="button" class="btn danger sm" data-action="resume-delete" data-id="${r.id}">${icon('trash', 13)} Delete</button>
        </div>
      </div>
      <div class="chips" style="margin-top:12px">
        ${contact.email ? `<span class="chip">${icon('mail', 11)} ${esc(contact.email)}</span>` : ''}
        ${contact.phone ? `<span class="chip">${esc(contact.phone)}</span>` : ''}
        ${contact.location ? `<span class="chip">${icon('mapPin', 11)} ${esc(contact.location)}</span>` : ''}
        ${links.linkedin ? `<span class="chip brand">LinkedIn detected</span>` : ''}
        ${links.github ? `<span class="chip brand">GitHub detected</span>` : ''}
      </div>
      ${skills.length ? `<div class="drawer-section-title" style="margin-top:14px">Detected skills (${skills.length})</div><div class="chips">${skills.map((s) => `<span class="chip skill">${esc(s)}</span>`).join('')}</div>` : `<p class="small muted" style="margin-top:12px">No catalogue skills detected — add skills in your Profile to improve matching.</p>`}
      <div class="flex items-center gap-8 wrap" style="margin-top:14px">
        <button type="button" class="link-btn" data-action="resume-text" data-id="${r.id}">${open ? 'Hide extracted text' : 'View extracted text'} ${icon('chevronRight', 13)}</button>
        <span class="small muted">${open ? '' : 'Check that the PDF text was parsed cleanly.'}</span>
      </div>
      <pre class="resume-text-preview" id="resume-text-${r.id}" ${open ? '' : 'hidden'}>${esc(open ? (text || '') : '')}</pre>
    </section>`;
  }

  AP.pages.resume = async function () {
    const view = $('view');
    view.innerHTML = AP.loadingHtml('Loading your resumes…');
    const data = await AP.api('/api/resumes');
    AP.state.resumes = data.resumes || [];
    AP.state.resumesLoaded = true;
    const list = AP.state.resumes;
    view.innerHTML = `
      ${AP.viewShell('Resume & CV', 'Your primary resume drives matching and is attached to applications. Tailored per-job versions are generated from it without inventing experience.', `<button type="button" class="btn primary" data-action="resume-pick">${icon('upload', 15)} Upload resume</button>`)}
      <input type="file" id="resume-file" accept=".pdf,.docx,.txt,.md" hidden>
      ${uploadZoneHtml()}
      ${list.length ? list.map(resumeCard).join('') : `<div class="card">${AP.emptyHtml('file', 'No resume uploaded yet', 'Upload a PDF, DOCX or TXT resume. ApplyPilot extracts the text, detects your skills and immediately scores every fetched job against it.', `<button type="button" class="btn primary" data-action="resume-pick">${icon('upload', 15)} Upload resume</button><button type="button" class="btn ghost" data-action="quickstart">${icon('play', 14)} Use sample resume</button>`)}</div>`}
      <div class="banner neutral" style="margin-top:16px">${icon('info', 16)}<div class="small"><strong>How tailoring works:</strong> the optional per-job tailor reorders your real skills and experience toward a job's requirements and writes a focused summary and cover letter. It never adds skills that aren’t in this resume. You can download each tailored version as PDF or DOCX from the job panel.</div></div>`;
    const dz = $('resume-dropzone');
    if (dz) {
      ['dragenter', 'dragover'].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add('dragover'); }));
      ['dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove('dragover'); }));
      dz.addEventListener('drop', (e) => { const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; if (f) uploadResume(f); });
      dz.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('resume-file').click(); } });
    }
  };

  async function uploadResume(file) {
    if (AP.state.uploadBusy) return;
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    if (['pdf', 'docx', 'txt', 'md'].indexOf(ext) < 0) { AP.toast('Unsupported file type. Upload a PDF, DOCX, TXT or MD resume.', 'error'); return; }
    const maxMb = (AP.state.meta && AP.state.meta.limits && AP.state.meta.limits.max_upload_mb) || 10;
    if (file.size > maxMb * 1024 * 1024) { AP.toast(`That file is larger than ${maxMb} MB.`, 'error'); return; }
    AP.state.uploadBusy = true;
    AP.pages.resume();
    const fd = new FormData();
    fd.append('file', file);
    try {
      const data = await AP.api('/api/resumes', { method: 'POST', formData: fd });
      AP.state.uploadBusy = false;
      AP.state.resumes = data.resumes || [];
      const r = data.resume;
      AP.toast(`“${r.filename}” uploaded${r.is_primary ? ' and set as primary' : ''}. Matches refreshed.`, 'success');
      await AP.pages.resume();
      AP.refreshBadges();
    } catch (err) {
      AP.state.uploadBusy = false;
      AP.toast(err.message, 'error');
      AP.pages.resume();
    }
  }

  AP.registerInput(function (e) {
    const t = e.target;
    if (t instanceof Element && t.id === 'resume-file' && e.type === 'change' && t.files && t.files[0]) {
      const f = t.files[0];
      t.value = '';
      uploadResume(f);
    }
  });

  AP.registerActions({
    'resume-pick': () => { const inp = $('resume-file'); if (inp) inp.click(); },
    'resume-primary': async (el) => {
      const id = el.getAttribute('data-id');
      el.disabled = true;
      try {
        const data = await AP.api(`/api/resumes/${id}/primary`, { method: 'POST' });
        AP.state.resumes = data.resumes || [];
        AP.toast('Primary resume updated — matches refreshed.', 'success');
        await AP.pages.resume();
      } catch (err) { AP.toast(err.message, 'error'); el.disabled = false; }
    },
    'resume-delete': (el) => {
      const id = el.getAttribute('data-id');
      const r = (AP.state.resumes || []).find((x) => String(x.id) === String(id));
      AP.confirmAction({
        title: 'Delete this resume?',
        message: `“${r ? r.filename : 'This resume'}” will be removed from disk. Tailored versions generated from it are removed too. Applications that already used it keep their record, but pending drafts using it block deletion.`,
        confirmLabel: 'Delete resume',
        danger: true,
        onConfirm: async () => {
          const data = await AP.api(`/api/resumes/${id}`, { method: 'DELETE' });
          AP.state.resumes = data.resumes || [];
          AP.toast('Resume deleted.', 'success');
          await AP.pages.resume();
          AP.refreshBadges();
        },
      });
    },
    'resume-text': async (el) => {
      const id = el.getAttribute('data-id');
      const pre = $(`resume-text-${id}`);
      if (!pre) return;
      const willOpen = pre.hidden;
      if (willOpen) {
        if (!(id in AP.state.resumeOpenText)) {
          el.disabled = true;
          pre.textContent = 'Loading extracted text…';
          try {
            const data = await AP.api(`/api/resumes/${id}`);
            AP.state.resumeOpenText[id] = (data.resume && data.resume.text) || '';
          } catch (err) {
            AP.toast(err.message, 'error');
            pre.textContent = '';
            el.disabled = false;
            return;
          }
          el.disabled = false;
        }
        pre.textContent = AP.state.resumeOpenText[id] || '(no text)';
        pre.hidden = false;
        el.innerHTML = `Hide extracted text ${icon('chevronRight', 13)}`;
      } else {
        pre.hidden = true;
        el.innerHTML = `View extracted text ${icon('chevronRight', 13)}`;
      }
    },
  });

  /* ====================================================================== */
  /* PLATFORMS                                                              */
  /* ====================================================================== */
  function configSummary(acc) {
    const fields = acc.config_fields || [];
    const out = [];
    fields.forEach((f) => {
      let v = acc.config ? acc.config[f.name] : undefined;
      if (v == null || v === '' || (Array.isArray(v) && !v.length)) return;
      if (Array.isArray(v)) v = v.slice(0, 4).join(', ') + (v.length > 4 ? ` +${v.length - 4} more` : '');
      else if (f.type === 'select') { const o = (f.options || []).find((x) => x.value === v); if (o) v = o.label; }
      out.push(`${f.label}: ${v}`);
    });
    return out;
  }

  function accountCard(acc) {
    const summary = configSummary(acc);
    const cred = acc.credential_fields && acc.credential_fields.length;
    let credText = '';
    if (cred) credText = acc.has_credentials ? `${icon('lock', 12)} ${acc.credentials_set.length} credential${acc.credentials_set.length === 1 ? '' : 's'} stored · encrypted` : `${icon('alert', 12)} Credentials missing`;
    else credText = 'No credentials needed';
    const status = acc.last_status || 'Not fetched yet';
    const statusErr = /^error/i.test(acc.last_status || '');
    return `<article class="card account-card">
      <div class="account-top">
        <span class="platform-icon ${esc(acc.platform)}">${esc(AP.platformInitials(acc.platform))}</span>
        <div class="grow">
          <div class="account-title">${esc(acc.label)}</div>
          <div class="platform-tag">${esc(acc.platform_name)} · ${acc.auto_apply ? 'Auto-fill + approve' : 'Assisted apply'}</div>
        </div>
        <label class="switch" title="${acc.enabled ? 'Enabled — click to pause fetching' : 'Paused — click to enable fetching'}"><input type="checkbox" data-platform-toggle data-id="${acc.id}" ${acc.enabled ? 'checked' : ''} aria-label="Enable source"><span class="slider"></span></label>
      </div>
      <div class="account-config">${summary.length ? summary.map((s) => `<span class="chip">${esc(s)}</span>`).join('') : '<span class="chip">Default settings</span>'}</div>
      <div class="account-status ${statusErr ? 'error' : ''}">${esc(credText)}<br><strong>${acc.enabled ? '' : 'Paused · '}Last fetch:</strong> ${esc(status)}${acc.last_fetched_at ? ` · ${esc(AP.relTime(acc.last_fetched_at))}` : ''}</div>
      <div class="account-actions">
        <button type="button" class="btn ghost sm" data-action="platform-edit" data-id="${acc.id}">${icon('edit', 13)} Edit</button>
        ${acc.enabled ? `<button type="button" class="btn ghost sm" data-action="fetch-now">${icon('refresh', 13)} Fetch</button>` : ''}
        <button type="button" class="btn danger sm push-right" data-action="platform-delete" data-id="${acc.id}">${icon('trash', 13)} Remove</button>
      </div>
    </article>`;
  }

  AP.pages.platforms = async function () {
    const view = $('view');
    view.innerHTML = AP.loadingHtml('Loading job platforms…');
    const data = await AP.api('/api/platforms');
    AP.state.platforms = data;
    AP.state.platformsLoaded = true;
    const accounts = data.accounts || [];
    const catalog = data.catalog || [];
    view.innerHTML = `
      ${AP.viewShell('Job platforms', 'Connect the sources ApplyPilot fetches jobs from. Public ATS boards support full prefill + apply; aggregators link out and are tracked as assisted applications.', `<button type="button" class="btn ghost" data-action="fetch-now">${icon('refresh', 15)} Fetch now</button>`)}
      <div class="banner brand platform-intro">${icon('shield', 18)}<div><div class="banner-title">Built for public application forms</div><div class="small">Greenhouse, Lever and the built-in Demo Board are prefilled and submitted only after you approve. Login-gated networks such as LinkedIn, Naukri and Indeed prohibit automated access, so ApplyPilot doesn’t automate them — and it never bypasses CAPTCHAs. Adzuna is supported through its official API with encrypted credentials, and Instahyre through its public job feed with assisted apply.</div></div></div>

      <div class="card-head" style="margin-bottom:10px"><div><div class="card-title">${icon('plug', 16)} Connected sources <span class="badge slate">${accounts.length}</span></div><div class="card-sub">${accounts.length ? 'Enabled sources are fetched on schedule and on demand.' : 'Connect your first source below.'}</div></div></div>
      ${accounts.length ? `<div class="platform-grid" style="margin-bottom:24px">${accounts.map(accountCard).join('')}</div>` : `<div class="card card-pad" style="margin-bottom:24px"><div class="flex between items-center gap-12 wrap"><div><div class="strong">No sources connected yet</div><div class="small muted">Start with the built-in Demo Board to see the full flow safely, or connect a Greenhouse/Lever board.</div></div><button type="button" class="btn soft sm" data-action="platform-new" data-platform="demo">${icon('play', 14)} Connect Demo Board</button></div></div>`}

      <div class="card-head" style="margin-bottom:10px"><div><div class="card-title">${icon('plus', 16)} Add a source</div><div class="card-sub">You can connect multiple boards from the same platform — each card is fetched separately.</div></div></div>
      <div class="platform-grid">
        ${catalog.map((p) => `<article class="card platform-card">
          <div class="platform-top">
            <span class="platform-icon ${esc(p.key)}">${esc(AP.platformInitials(p.key))}</span>
            <div><div class="platform-name">${esc(p.name)}</div><div class="platform-tag">${esc(p.tagline)}</div></div>
          </div>
          <div class="chips" style="margin-bottom:10px"><span class="badge ${p.auto_apply ? 'green' : 'slate'}">${p.auto_apply ? icon('bolt', 11) + ' Auto-apply' : 'Assisted apply'}</span>${(p.credential_fields || []).length ? `<span class="badge brand">${icon('lock', 11)} Encrypted credentials</span>` : ''}</div>
          <p class="platform-desc">${esc(p.description)}</p>
          <div class="chips" style="margin-bottom:12px">${(p.examples || []).map((e) => `<span class="chip">${esc(e)}</span>`).join('')}</div>
          <div class="platform-foot">
            ${p.docs_url ? `<a class="text-link" href="${esc(p.docs_url)}" target="_blank" rel="noopener">API docs ${icon('external', 12)}</a>` : '<span></span>'}
            <button type="button" class="btn ${p.key === 'demo' ? 'soft' : 'primary'} sm" data-action="platform-new" data-platform="${esc(p.key)}">${icon('plus', 13)} Connect</button>
          </div>
        </article>`).join('')}
      </div>`;
  };

  function openPlatformModal(platformKey, account) {
    const entry = (AP.state.platforms.catalog || []).find((p) => p.key === platformKey);
    if (!entry) { AP.toast('Unknown platform.', 'error'); return; }
    AP.state.modalPlatform = { key: platformKey, accountId: account ? account.id : null };
    const cfg = account ? (account.config || {}) : {};
    const fieldsHtml = (entry.config_fields || []).map((f) => {
      const val = cfg[f.name] != null ? cfg[f.name] : (f.default != null ? f.default : '');
      const display = Array.isArray(val) ? val.join(', ') : val;
      const fieldId = `pf-cfg-${f.name}`;
      let control;
      if (f.type === 'select') {
        control = `<select id="${fieldId}" data-cfg-name="${esc(f.name)}" data-cfg-type="select">${(f.options || []).map((o) => `<option value="${esc(o.value)}" ${String(display) === String(o.value) ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select>`;
      } else {
        control = `<input type="${f.type === 'number' ? 'number' : 'text'}" id="${fieldId}" data-cfg-name="${esc(f.name)}" data-cfg-type="${esc(f.type || 'text')}" value="${esc(display)}" placeholder="${esc(f.placeholder || '')}" autocomplete="off" ${f.required ? 'data-required="1"' : ''}>`;
      }
      const examples = (entry.examples || []).length && ['boards', 'companies', 'tags'].indexOf(f.name) >= 0
        ? `<div class="example-row">${entry.examples.map((ex) => `<button type="button" class="example-chip" data-action="pf-example" data-field="${esc(fieldId)}" data-value="${esc(ex)}">${esc(ex)}</button>`).join('')}</div>`
        : '';
      return `<div class="form-field ${f.type === 'select' ? '' : 'full'}">
        <label for="${fieldId}">${esc(f.label)} ${f.required ? '<span class="req-star">*</span>' : ''}</label>
        ${control}${examples}
        ${f.help ? `<div class="help">${esc(f.help)}</div>` : ''}
      </div>`;
    }).join('');
    const credHtml = (entry.credential_fields || []).map((f) => {
      const saved = account && account.credentials_set && account.credentials_set.indexOf(f.name) >= 0;
      return `<div class="form-field ${(entry.credential_fields || []).length > 1 ? '' : 'full'}">
        <label for="pf-cred-${esc(f.name)}">${esc(f.label)} ${f.required && !saved ? '<span class="req-star">*</span>' : ''}</label>
        <input type="password" id="pf-cred-${esc(f.name)}" data-cred-name="${esc(f.name)}" value="" placeholder="${saved ? '•••••••• saved — leave blank to keep' : esc(f.placeholder || '')}" autocomplete="new-password">
        <div class="help">${saved ? 'A value is already stored. Type here only to replace it. ' : ''}${esc(f.help || '')}</div>
      </div>`;
    }).join('');
    const credNote = (entry.credential_fields || []).length
      ? `<div class="banner neutral" style="margin-top:12px">${icon('lock', 15)}<div class="small">Credentials are encrypted at rest with your local vault key and never sent back to the browser.</div></div>` : '';
    const labelDefault = account ? '' : (platformKey === 'demo' ? 'Demo Board' : '');
    AP.openModal(`
      <div class="modal-head">
        <div><div class="modal-title">${account ? 'Edit' : 'Connect'} ${esc(entry.name)}${account ? ' connection' : ''}</div><div class="modal-sub">${esc(entry.tagline)}</div></div>
        <button type="button" class="icon-btn" data-action="close-modal" aria-label="Close">${icon('x', 17)}</button>
      </div>
      <form id="platform-form" data-form="platformForm" autocomplete="off" novalidate>
        <div class="modal-body">
          <div class="form-field full" style="margin-bottom:13px">
            <label for="pf-label">Connection label <span class="muted" style="font-weight:400">(optional)</span></label>
            <input type="text" id="pf-label" value="${esc(account ? account.label : '')}" placeholder="${esc(labelDefault || 'e.g. ' + entry.name + ' boards')}" maxlength="80">
          </div>
          <div class="form-grid">${fieldsHtml}${credHtml}</div>
          ${credNote}
          <div class="form-error" id="pf-error" hidden></div>
        </div>
        <div class="modal-actions">
          <button type="button" class="btn ghost" data-action="close-modal">Cancel</button>
          <button type="submit" class="btn primary" id="pf-submit">${account ? 'Save changes' : icon('plug', 14) + ' Connect source'}</button>
        </div>
      </form>`, { wide: true });
  }

  AP.registerActions({
    'platform-new': (el) => openPlatformModal(el.getAttribute('data-platform'), null),
    'platform-edit': (el) => {
      const acc = (AP.state.platforms.accounts || []).find((a) => String(a.id) === String(el.getAttribute('data-id')));
      if (acc) openPlatformModal(acc.platform, acc);
    },
    'platform-delete': (el) => {
      const id = el.getAttribute('data-id');
      const acc = (AP.state.platforms.accounts || []).find((a) => String(a.id) === String(id));
      AP.confirmAction({
        title: 'Disconnect this source?',
        message: `“${acc ? acc.label : 'This source'}” will stop being fetched and its encrypted credentials will be deleted. Jobs already fetched stay in your list.`,
        confirmLabel: 'Disconnect',
        danger: true,
        onConfirm: async () => {
          await AP.api(`/api/platforms/${id}`, { method: 'DELETE' });
          AP.toast('Source disconnected.', 'success');
          await AP.pages.platforms();
          AP.refreshBadges();
        },
      });
    },
    'pf-example': (el) => {
      const input = $(el.getAttribute('data-field'));
      if (!input) return;
      const val = el.getAttribute('data-value') || '';
      const existing = AP.toArray(input.value);
      if (existing.indexOf(val) < 0) existing.push(val);
      input.value = existing.join(', ');
      input.focus();
    },
  });

  AP.registerInput(function (e) {
    const t = e.target;
    if (!(t instanceof Element)) return;
    if (t.matches && t.matches('input[data-platform-toggle]') && e.type === 'change') {
      const id = t.getAttribute('data-id');
      const on = !!t.checked;
      (async () => {
        try {
          await AP.api(`/api/platforms/${id}`, { method: 'PUT', body: { enabled: on } });
          const acc = (AP.state.platforms.accounts || []).find((a) => String(a.id) === String(id));
          if (acc) acc.enabled = on;
          AP.toast(on ? 'Source enabled — it will be fetched next time.' : 'Source paused.', 'success');
          AP.refreshBadges();
        } catch (err) {
          t.checked = !on;
          AP.toast(err.message, 'error');
        }
      })();
    }
  });

  AP.forms.platformForm = async (form) => {
    const ctx = AP.state.modalPlatform || {};
    const errEl = $('pf-error');
    const showErr = (msg) => { if (errEl) { errEl.textContent = msg; errEl.hidden = false; errEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } AP.toast(msg, 'error'); };
    const config = {};
    form.querySelectorAll('[data-cfg-name]').forEach((el) => {
      const name = el.getAttribute('data-cfg-name');
      const type = el.getAttribute('data-cfg-type');
      const raw = String(el.value || '').trim();
      if (raw === '') { if (type === 'number') config[name] = null; else config[name] = ''; return; }
      if (type === 'number') config[name] = Number(raw);
      else config[name] = raw;
    });
    const credentials = {};
    form.querySelectorAll('[data-cred-name]').forEach((el) => {
      const name = el.getAttribute('data-cred-name');
      const val = String(el.value || '').trim();
      if (val) credentials[name] = val;
    });
    const label = String(($('pf-label') || {}).value || '').trim();
    const submit = $('pf-submit');
    const old = submit ? submit.innerHTML : '';
    if (submit) { submit.disabled = true; submit.innerHTML = '<span class="spinner"></span>Saving…'; }
    if (errEl) errEl.hidden = true;
    try {
      let res;
      if (ctx.accountId) {
        res = await AP.api(`/api/platforms/${ctx.accountId}`, { method: 'PUT', body: { config, credentials, label: label || undefined } });
      } else {
        res = await AP.api('/api/platforms', { method: 'POST', body: { platform: ctx.key, label: label || undefined, config, credentials } });
      }
      AP.closeModal();
      AP.state.modalPlatform = null;
      AP.toast(ctx.accountId ? 'Source updated.' : `${res.account.platform_name} connected.${res.account.enabled ? ' Press Fetch now to pull jobs.' : ''}`, 'success');
      await AP.pages.platforms();
      AP.refreshBadges();
    } catch (err) {
      if (submit) { submit.disabled = false; submit.innerHTML = old; }
      showErr(err.message);
    }
  };

  /* ====================================================================== */
  /* SETTINGS                                                               */
  /* ====================================================================== */
  AP.pages.settings = async function () {
    const view = $('view');
    view.innerHTML = AP.loadingHtml('Loading automation settings…');
    const [sData, mData] = await Promise.all([AP.api('/api/settings'), AP.api('/api/meta')]);
    AP.state.settings = sData.settings;
    AP.state.ai = sData.ai || AP.state.ai;
    AP.state.meta = mData;
    AP.updateAiChip();
    const s = sData.settings;
    const ai = sData.ai || {};
    const presets = [[30, '30m'], [60, '1h'], [180, '3h'], [360, '6h'], [720, '12h'], [1440, '24h']];
    view.innerHTML = `
      ${AP.viewShell('Automation', 'Control how often ApplyPilot fetches jobs, what counts as a match, and whether resumes are tailored automatically.', `<button type="submit" form="settings-form" class="btn primary">${icon('check', 15)} Save settings</button>`)}
      <form id="settings-form" data-form="settingsForm" autocomplete="off">
        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('clock', 16)} Fetch schedule</div><div class="card-sub">${sData.next_run ? 'Next automatic fetch: ' + esc(AP.fmtTime(sData.next_run)) : (s.schedule_enabled ? 'Schedule active' : 'Schedule paused')}</div></div></div>
          <div class="setting-row">
            <div class="setting-info"><div class="t">Periodic fetching</div><div class="d">Fetch new listings from every enabled source on a timer. Matching and optional auto-tailoring run right after each fetch.</div></div>
            <div class="setting-ctl"><label class="switch"><input type="checkbox" id="set-enabled" ${s.schedule_enabled ? 'checked' : ''} aria-label="Enable periodic fetching"><span class="slider"></span></label></div>
          </div>
          <div class="setting-row">
            <div class="setting-info"><div class="t">Fetch interval</div><div class="d">How often the scheduler runs. Minimum 5 minutes; 180 minutes (3 hours) is a good default. You can always fetch manually.</div></div>
            <div class="setting-ctl">
              <div class="inline-form-row">
                <input type="number" id="set-interval" min="5" max="1440" step="5" value="${esc(s.interval_minutes)}" style="width:92px">
                <span class="small muted">minutes</span>
              </div>
              <div class="preset-chips">${presets.map(([m, l]) => `<button type="button" class="preset-chip" data-action="set-interval" data-min="${m}">${l}</button>`).join('')}</div>
            </div>
          </div>
        </section>

        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('target', 16)} Matching</div><div class="card-sub">Scores combine recognised skill overlap, title fit, keyword similarity and your preferences.</div></div></div>
          <div class="setting-row">
            <div class="setting-info"><div class="t">Minimum match score</div><div class="d">Roles below this score are hidden in the default Job matches view and don’t trigger auto-tailoring. Baseline matches are usually 55–65%; strong ones 75%+.</div></div>
            <div class="setting-ctl" style="min-width:230px">
              <div class="range-row" style="width:100%"><input type="range" id="set-minscore" min="0" max="100" step="5" value="${esc(s.min_match_score)}" aria-label="Minimum match score"><span class="range-value" id="set-minscore-val">${esc(s.min_match_score)}%</span></div>
            </div>
          </div>
        </section>

        <section class="card card-pad form-card">
          <div class="card-head"><div><div class="card-title">${icon('sparkles', 16)} Resume tailoring</div><div class="card-sub">Optional — every tailored resume only reorders and rephrases facts already in your primary resume.</div></div></div>
          <div class="setting-row">
            <div class="setting-info"><div class="t">Auto-tailor top new matches</div><div class="d">When a fetch finds new roles at or above your threshold, automatically tailor your primary resume for the best three. Uses AI rewrite only if it’s enabled below.</div></div>
            <div class="setting-ctl"><label class="switch"><input type="checkbox" id="set-autotailor" ${s.auto_tailor ? 'checked' : ''} aria-label="Auto-tailor new matches"><span class="slider"></span></label></div>
          </div>
          <div class="setting-row">
            <div class="setting-info"><div class="t">AI rewrite with Claude ${ai.configured ? `<span class="badge green">Ready</span>` : `<span class="badge slate">Not configured</span>`}</div><div class="d">${ai.configured ? `Reword summaries, experience bullets and cover letters with ${esc(ai.model || 'Claude')}. Output is fact-checked against your resume; any new skill or failure falls back to deterministic tailoring.` : 'Set ANTHROPIC_API_KEY and restart ApplyPilot to enable. Deterministic tailoring — reordering skills and bullets, a role-focused summary and a cover letter — always works offline.'}</div></div>
            <div class="setting-ctl"><label class="switch"><input type="checkbox" id="set-useai" ${s.use_ai_tailor && ai.configured ? 'checked' : ''} ${ai.configured ? '' : 'disabled'} aria-label="Use AI rewrite"><span class="slider"></span></label></div>
          </div>
        </section>

        <div class="flex items-center gap-12 wrap"><button type="submit" class="btn primary lg">${icon('check', 16)} Save settings</button><span class="small muted">Scheduling changes apply immediately.</span></div>
      </form>

      <div class="grid cols-2 mt-24">
        <section class="card card-pad ai-panel">
          <h3>${icon('sparkles', 18)} AI resume tailoring</h3>
          <p>${ai.configured
            ? `Claude (${esc(ai.model || 'Claude')}) is configured. Tick “Use AI rewrite” above, and tick it per job before tailoring or preparing. Claude only rewords existing facts: a validator rejects any skill that isn't in your resume, and falls back to deterministic output on error.`
            : `You're running fully offline and deterministic. Tailoring still reorders your real skills and experience for each role and writes a targeted summary and cover letter. To add optional Claude rewriting, set <span class="code">ANTHROPIC_API_KEY</span> (or run <span class="code">ant auth login</span>) and restart ApplyPilot.`}</p>
        </section>
        <section class="card card-pad">
          <div class="card-head" style="margin-bottom:8px"><div><div class="card-title">${icon('shield', 16)} Safety &amp; data</div></div></div>
          <ul style="margin:0 0 12px;padding-left:18px;color:var(--ink-2);font-size:13px;line-height:1.7">
            <li><strong>Approval gate:</strong> prepare only prefills; submit runs only after you click Approve &amp; submit.</li>
            <li><strong>No CAPTCHA bypass:</strong> challenges are handed back to you, never solved or circumvented.</li>
            <li><strong>No blind retries:</strong> an unconfirmed submit is marked “Needs attention” so you never send duplicates.</li>
            <li><strong>Credentials:</strong> encrypted at rest with the local vault key; never returned by the API.</li>
          </ul>
          <dl class="kv-grid">
            <div class="kv"><dt>Data folder</dt><dd class="mono" style="font-weight:500">${esc((AP.state.meta && AP.state.meta.data_dir) || '—')}</dd></div>
            <div class="kv"><dt>Browser mode</dt><dd>${AP.state.meta && AP.state.meta.headless === false ? 'Visible window' : 'Headless'}</dd></div>
          </dl>
          <div class="flex gap-8 wrap mt-16">
            <button type="button" class="btn ghost sm" data-action="settings-rescore">${icon('refresh', 14)} Rescore all jobs</button>
            <button type="button" class="btn ghost sm" data-action="fetch-now">${icon('refresh', 14)} Fetch now</button>
          </div>
        </section>
      </div>`;
  };

  AP.registerActions({
    'set-interval': (el) => {
      const inp = $('set-interval');
      if (inp) { inp.value = el.getAttribute('data-min'); inp.focus(); }
    },
    'settings-rescore': async (el) => {
      const old = el.innerHTML;
      el.disabled = true;
      el.innerHTML = '<span class="spinner"></span>Rescoring…';
      try {
        const res = await AP.api('/api/jobs/rescore', { method: 'POST' });
        AP.toast(`Rescored ${AP.pluralize(res.rescored, 'job')} against your primary resume.`, 'success');
        AP.refreshBadges();
      } catch (err) { AP.toast(err.message, 'error'); }
      el.disabled = false;
      el.innerHTML = old;
    },
  });

  AP.registerInput(function (e) {
    const t = e.target;
    if (t instanceof Element && t.id === 'set-minscore') {
      const v = $('set-minscore-val');
      if (v) v.textContent = t.value + '%';
    }
  });

  AP.forms.settingsForm = async (form) => {
    const enabled = !!$('set-enabled').checked;
    const intervalRaw = Number($('set-interval').value);
    const minscore = Number($('set-minscore').value);
    const auto = !!$('set-autotailor').checked;
    const useAiEl = $('set-useai');
    const useAi = !!(useAiEl && useAiEl.checked && !useAiEl.disabled);
    if (!Number.isFinite(intervalRaw) || intervalRaw < 5 || intervalRaw > 1440) { AP.toast('Fetch interval must be between 5 and 1440 minutes.', 'error'); return; }
    const payload = { schedule_enabled: enabled, interval_minutes: Math.round(intervalRaw), min_match_score: Math.round(minscore), auto_tailor: auto, use_ai_tailor: useAi };
    const buttons = document.querySelectorAll('button[form="settings-form"], #settings-form button[type="submit"]');
    const old = [];
    buttons.forEach((b) => { old.push(b.innerHTML); b.disabled = true; b.innerHTML = '<span class="spinner"></span>Saving…'; });
    try {
      const res = await AP.api('/api/settings', { method: 'PUT', body: payload });
      AP.state.settings = res.settings;
      AP.toast(`Settings saved. ${res.settings.schedule_enabled ? 'Next fetch: ' + AP.fmtTime(res.next_run) : 'Periodic fetching is paused.'}`, 'success');
      await AP.pages.settings();
      AP.refreshBadges();
    } catch (err) {
      AP.toast(err.message, 'error');
      buttons.forEach((b, i) => { b.disabled = false; b.innerHTML = old[i]; });
    }
  };
})();
