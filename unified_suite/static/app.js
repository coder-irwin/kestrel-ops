'use strict';

const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));

function selectTab(targetTab, focusTab = false) {
  tabs.forEach((tab) => {
    const selected = tab === targetTab;
    tab.setAttribute('aria-selected', selected ? 'true' : 'false');
    tab.tabIndex = selected ? 0 : -1;
  });
  panels.forEach((panel) => {
    const match = panel.getAttribute('aria-labelledby') === targetTab.id;
    panel.hidden = !match;
    if (match) {
      panel.tabIndex = 0;
    } else {
      panel.removeAttribute('tabindex');
    }
  });
  if (focusTab) {
    targetTab.focus();
  }
}

tabs.forEach((tab, idx) => {
  tab.addEventListener('click', () => selectTab(tab, false));
  tab.addEventListener('keydown', (e) => {
    let next = null;
    if (e.key === 'ArrowRight') next = tabs[(idx + 1) % tabs.length];
    else if (e.key === 'ArrowLeft') next = tabs[(idx - 1 + tabs.length) % tabs.length];
    else if (e.key === 'Home') next = tabs[0];
    else if (e.key === 'End') next = tabs[tabs.length - 1];
    if (next) {
      e.preventDefault();
      selectTab(next, true);
    }
  });
});

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

function setFeedback(id, text, kind = '') {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.className = 'feedback' + (kind ? ' ' + kind : '');
}

function appendEvent(evt) {
  const box = document.getElementById('sse-feed');
  if (!box) return;
  const line = document.createElement('div');
  const plat = (evt.platform || 'system').toUpperCase();
  const ts = evt.timestamp || new Date().toLocaleTimeString();
  line.textContent = `[${ts}] [${plat}] ${evt.title || evt.level || ''}: ${evt.message || ''}`;
  box.appendChild(line);
  while (box.childElementCount > 120) {
    box.removeChild(box.firstElementChild);
  }
  box.scrollTop = box.scrollHeight;
}

async function postJson(url, body = {}) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return res.json();
}

async function refreshOverview(forceNetwork = false) {
  try {
    const res = await fetch('/api/overview?refresh=' + (forceNetwork ? 'true' : 'false'));
    const data = await res.json();

    const yt = data.youtube || {};
    const ytHist = yt.history_summary || {};
    const ytStats = yt.stats || {};
    setText('ov-yt-badge', yt.is_running ? 'Running' : 'Idle');
    setText('ov-yt-daemon', yt.standalone_daemon && yt.standalone_daemon.active ? 'Online (:5055)' : 'Embedded');
    setText('ov-yt-total', String(ytHist.total_attempts ?? 0));
    setText('ov-yt-rate', String(ytHist.success_rate_percent ?? 0) + '%');
    setText('ov-yt-bw', String(ytHist.estimated_bandwidth_saved_mb ?? 0) + ' MB');

    setText('yt-daemon-pill', yt.standalone_daemon && yt.standalone_daemon.active ? 'Daemon :5055 Active' : 'In-Process Ready');
    setText('yt-stat-status', ytStats.status || 'idle');
    setText('yt-stat-progress', `${ytStats.completed_views ?? 0} / ${ytStats.target_views ?? 0}`);
    setText('yt-hist-total', String(ytHist.total_attempts ?? 0));
    setText('yt-hist-rate', String(ytHist.success_rate_percent ?? 0) + '%');
    setText('yt-hist-avg', String(ytHist.average_watch_seconds ?? 0) + 's');
    setText('yt-hist-bw', String(ytHist.estimated_bandwidth_saved_mb ?? 0) + ' MB');

    const ig = data.instagram || {};
    const sg = ig.safety_gate || {};
    const net = ig.network || {};
    const br = ig.browser || {};
    const rl = ig.rate_limiter || {};
    const cbOpen = Object.values(rl.circuit_breakers || {}).some((c) => c.state === 'OPEN');

    setText('ov-ig-badge', sg.label || '-');
    setText('ov-ig-score', `${sg.score ?? '-'} / 100`);
    setText('ov-ig-ip', net.exit_ip || net.status || '-');
    setText('ov-ig-lat', net.latency_ms ? `${net.latency_ms}ms` : '-');
    setText('ov-ig-cb', cbOpen ? 'OPEN' : 'CLOSED');

    setText('ig-tier', sg.label || sg.tier || '-');
    setText('ig-score', `${sg.score ?? '-'} / 100`);
    setText('ig-proxy', ig.proxy_display || '-');
    setText('ig-net', `${net.status || '-'} | IP: ${net.exit_ip || '-'} (${net.latency_ms ?? '-'}ms)`);
    setText('ig-runtime', br.desc || (br.runtime_available ? 'Ready' : 'Missing'));

    const igCreate = ig.account_creation || {};
    const igTask = igCreate.current_task || {};
    setText('ig-create-status', igCreate.is_running ? `Running (@${igTask.username || '...'})` : (igTask.status || 'Idle'));

    const factorsUl = document.getElementById('ig-factors');
    if (factorsUl) {
      factorsUl.textContent = '';
      (sg.observable_factors || []).forEach((f) => {
        const li = document.createElement('li');
        li.textContent = f;
        factorsUl.appendChild(li);
      });
    }

    const pxDot = document.getElementById('dot-proxy');
    if (pxDot) pxDot.className = 'dot ' + (net.status === 'online' ? 'ok' : 'warn');
    setText('txt-proxy', net.status === 'online' ? `DataImpulse: ${net.exit_ip || 'Connected'}` : 'DataImpulse: Check');

    const brDot = document.getElementById('dot-browser');
    if (brDot) brDot.className = 'dot ' + (br.is_running ? 'ok' : '');
    setText('txt-browser', br.is_running ? `Browser: ${br.active_browser || 'Active'}` : 'Browser: Idle');

    const tt = data.tiktok || {};
    const ttCfg = tt.config || {};
    const ttSnap = tt.diagnostic_snapshot || {};
    const ttRep = tt.unified_report || {};
    const ttHar = tt.har_summary || {};
    const regTotals = data.registry_totals || {};

    setText('ov-tt-badge', `Schema ${tt.schema_version || '2.0'}`);
    setText('ov-tt-engine', ttCfg.browser_engine || 'chrome');
    setText('ov-tt-region', `${ttCfg.country || 'US'} / ${ttCfg.sticky_ttl_min || 30}m`);
    setText('ov-tt-events', String((ttSnap.recent_network_events || []).length));
    setText('ov-tt-records', String(regTotals.tiktok_records ?? 0));

    setText('tt-cfg', `${ttCfg.browser_engine || 'chrome'} | Country: ${ttCfg.country || 'US'} | TZ: ${ttCfg.timezone || '-'}`);
    setText('tt-cb', `Cooldown=${ttRep.cooldown_active ? 'ACTIVE' : 'None'} | CB=${ttRep.circuit_breaker_state || 'CLOSED'}`);
    setText('tt-har', ttHar.available ? `${ttHar.entry_count} scrubbed entries` : (ttHar.note || 'No capture'));
    setText('tt-http', JSON.stringify(ttSnap.http_status_counts || {}));
  } catch (err) {
    setText('txt-service', 'Reconnecting...');
  }
}

async function reloadAccounts() {
  const filter = document.getElementById('registry-filter')?.value || 'all';
  const res = await fetch('/api/accounts?platform=' + encodeURIComponent(filter));
  const data = await res.json();
  const tbody = document.getElementById('registry-tbody');
  if (!tbody) return;
  tbody.textContent = '';

  const rows = data.accounts || [];
  if (!rows.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 8;
    td.textContent = 'No records captured yet.';
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }

  rows.forEach((row) => {
    const tr = document.createElement('tr');
    [
      row.platform,
      row.timestamp,
      row.mode,
      row.username,
      row.contact_masked,
      row.status,
      row.outcome,
      `${row.browser} / ${row.exit_ip}`,
    ].forEach((val) => {
      const td = document.createElement('td');
      td.textContent = String(val || '-');
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

async function loadTaxonomy() {
  const res = await fetch('/api/tiktok/taxonomy');
  const data = await res.json();
  const tbody = document.getElementById('tt-taxonomy-tbody');
  if (!tbody) return;
  tbody.textContent = '';
  const cats = data.categories || {};
  Object.entries(cats).forEach(([name, meta]) => {
    const tr = document.createElement('tr');
    [name, meta.severity, meta.source, meta.retry_policy, meta.hard_stop ? 'YES' : 'no'].forEach((v) => {
      const td = document.createElement('td');
      td.textContent = String(v);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

async function openBrowser(platform, captureHar = false) {
  const browser = document.getElementById('quick-browser-select')?.value || 'chromium';
  setFeedback('quick-action-feedback', `Launching ${platform} (${browser})...`);
  const data = await postJson('/api/browser/open', { platform, browser, capture_har: captureHar });
  setFeedback('quick-action-feedback', data.message || 'Done', data.success ? 'ok' : 'err');
  refreshOverview(false);
}

document.getElementById('btn-refresh-all')?.addEventListener('click', () => {
  refreshOverview(true);
  reloadAccounts();
});
document.getElementById('btn-launch-ig')?.addEventListener('click', () => openBrowser('instagram_signup'));
document.getElementById('btn-launch-tt')?.addEventListener('click', () => openBrowser('tiktok_signup'));
document.getElementById('btn-launch-ip')?.addEventListener('click', () => openBrowser('ip_check'));
document.getElementById('btn-ig-open')?.addEventListener('click', () => openBrowser('instagram_signup'));
document.getElementById('btn-tt-open')?.addEventListener('click', () => {
  const har = Boolean(document.getElementById('tt-capture-har')?.checked);
  openBrowser('tiktok_signup', har);
});
document.getElementById('btn-close-browser')?.addEventListener('click', async () => {
  const data = await postJson('/api/browser/close');
  setFeedback('quick-action-feedback', data.message || 'Close requested', 'ok');
  setTimeout(() => refreshOverview(false), 600);
});
document.getElementById('btn-tt-close')?.addEventListener('click', async () => {
  await postJson('/api/browser/close');
  setTimeout(() => refreshOverview(false), 600);
});

document.getElementById('btn-probe-proxy')?.addEventListener('click', async () => {
  const proxy = document.getElementById('proxy-probe-input')?.value || '';
  setFeedback('quick-action-feedback', 'Probing DataImpulse residential gateway...');
  const data = await postJson('/api/proxy/probe', { proxy });
  setFeedback('quick-action-feedback', data.message || 'Done', data.connected ? 'ok' : 'err');
  refreshOverview(false);
});

document.getElementById('btn-clear-events')?.addEventListener('click', () => {
  const box = document.getElementById('sse-feed');
  if (box) box.textContent = '';
});
document.getElementById('registry-filter')?.addEventListener('change', reloadAccounts);
document.getElementById('btn-reload-accounts')?.addEventListener('click', reloadAccounts);

document.getElementById('btn-yt-start')?.addEventListener('click', async () => {
  const payload = {
    url: document.getElementById('yt-url').value,
    target_views: Number(document.getElementById('yt-views').value),
    concurrency: Number(document.getElementById('yt-concurrency').value),
    min_watch: Number(document.getElementById('yt-min-watch').value),
    max_watch: Number(document.getElementById('yt-max-watch').value),
    playback_rate: Number(document.getElementById('yt-rate').value),
    force_144p: Boolean(document.getElementById('yt-144p').checked),
    headless: Boolean(document.getElementById('yt-headless').checked),
  };
  const data = await postJson('/api/youtube/campaign/start', payload);
  setFeedback('yt-feedback', data.message || 'Submitted', data.success ? 'ok' : 'err');
  refreshOverview(false);
});

document.getElementById('btn-yt-stop')?.addEventListener('click', async () => {
  const data = await postJson('/api/youtube/campaign/stop');
  setFeedback('yt-feedback', data.message || 'Stop requested', data.success ? 'ok' : 'err');
  refreshOverview(false);
});

document.getElementById('btn-ig-safety')?.addEventListener('click', async () => {
  setFeedback('ig-feedback', 'Evaluating Safety Gate...');
  const data = await postJson('/api/instagram/safety-check');
  setFeedback('ig-feedback', `Safety Gate: ${data.safety_gate?.label || 'Updated'}`, 'ok');
  refreshOverview(false);
});

document.getElementById('btn-ig-clear')?.addEventListener('click', async () => {
  const data = await postJson('/api/browser/clear');
  setFeedback('ig-feedback', data.message || 'Cleared', data.success ? 'ok' : 'err');
  refreshOverview(false);
});

document.getElementById('btn-ig-test-imap')?.addEventListener('click', async () => {
  setFeedback('ig-feedback', 'Testing MXroute IMAP...');
  const data = await postJson('/api/instagram/test-mailbox', {
    server: document.getElementById('ig-imap-server').value,
    email: document.getElementById('ig-imap-email').value,
    password: document.getElementById('ig-imap-pass').value,
  });
  setFeedback('ig-feedback', data.message || 'Done', data.success ? 'ok' : 'err');
});

document.getElementById('btn-ig-randomize')?.addEventListener('click', async () => {
  const res = await fetch('/api/instagram/account/randomize');
  const data = await res.json();
  if (document.getElementById('ig-create-fullname')) document.getElementById('ig-create-fullname').value = data.full_name || '';
  if (document.getElementById('ig-create-username')) document.getElementById('ig-create-username').value = data.username || '';
  if (document.getElementById('ig-create-password')) document.getElementById('ig-create-password').value = data.password || '';
  if (document.getElementById('ig-create-birthday')) document.getElementById('ig-create-birthday').value = data.birthday || '1997-04-15';
  setFeedback('ig-create-feedback', `Generated profile @${data.username || 'user'}.`, 'ok');
});

document.getElementById('btn-ig-create')?.addEventListener('click', async () => {
  const payload = {
    email: document.getElementById('ig-create-email')?.value || '',
    email_password: document.getElementById('ig-create-email-pass')?.value || '',
    username: document.getElementById('ig-create-username')?.value || '',
    password: document.getElementById('ig-create-password')?.value || '',
    full_name: document.getElementById('ig-create-fullname')?.value || '',
    birthday: document.getElementById('ig-create-birthday')?.value || '1997-04-15',
    imap_server: document.getElementById('ig-create-imap')?.value || 'tuesday.mxrouting.net',
    browser_type: document.getElementById('ig-create-browser')?.value || 'chromium',
    auto_resolve_username: Boolean(document.getElementById('ig-create-autoresolve')?.checked),
    slow_mode: Boolean(document.getElementById('ig-create-slow')?.checked),
    headless: Boolean(document.getElementById('ig-create-headless')?.checked),
  };
  setFeedback('ig-create-feedback', 'Starting Instagram account creation workflow...');
  const data = await postJson('/api/instagram/account/create', payload);
  setFeedback('ig-create-feedback', data.message || 'Submitted', data.success ? 'ok' : 'err');
  refreshOverview(false);
  setTimeout(reloadAccounts, 1500);
});

document.getElementById('btn-ig-resume')?.addEventListener('click', async () => {
  const data = await postJson('/api/instagram/account/resume');
  setFeedback('ig-create-feedback', data.message || 'Resume signal sent', data.success ? 'ok' : 'err');
});

const evtSource = new EventSource('/api/events');
evtSource.onmessage = (e) => {
  try {
    appendEvent(JSON.parse(e.data));
  } catch (_) {}
};

refreshOverview(false);
reloadAccounts();
loadTaxonomy();
setInterval(() => refreshOverview(false), 6000);
