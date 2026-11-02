// Shared helpers for every page.
//
// The JSON files under data/ are the only source of truth. Pages read them over
// HTTP and never keep a transformed copy: nothing is cached in localStorage, and
// nothing derived is stored. A hand-edit to a data file shows up on the next reload.

const DATA = '../data/';

/** Fetch a file from data/. Cache-busted so a hand-edit is never served stale. */
async function loadData(name) {
  const res = await fetch(`${DATA}${name}?t=${Date.now()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`${name}: HTTP ${res.status}`);
  return res.json();
}

/** Repo-relative path (site/img/x.jpg) → usable from a page inside site/. */
function assetPath(p) {
  return p ? '../' + p : null;
}

/**
 * Call a write endpoint. Resolves once the server has the change on disk —
 * there is no client-side optimism here, so a rejected edit never shows as saved.
 */
async function api(path, body) {
  const res = await fetch(`../api/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  let payload = null;
  try { payload = await res.json(); } catch { /* fall through to status */ }
  if (!res.ok) throw new Error(payload?.error || `HTTP ${res.status}`);
  return payload;
}

const fmt = {
  /** 12.7 → "12,73 zł" — Polish decimal comma. */
  pln: (v) => v == null ? '—' : v.toFixed(2).replace('.', ',') + ' zł',
  kcal: (v) => v == null ? '—' : Math.round(v) + ' kcal',
  gram: (v) => v == null ? '—' : trimZero(v) + ' g',
  /** Drop a trailing ",0" so 45.0 reads 45 but 45.7 keeps its digit. */
  num: (v) => v == null ? '—' : trimZero(v),
  /** {prep_min, cook_min, passive_min} → "25 min" (+ passive noted separately). */
  time: (t) => {
    if (!t) return '—';
    const active = (t.prep_min || 0) + (t.cook_min || 0);
    let s = `${active} min`;
    if (t.passive_min) s += ` + ${t.passive_min} min czekania`;
    return s;
  },
  rating: (r) => r == null ? 'brak oceny' : '★'.repeat(r) + '☆'.repeat(5 - r),
  shop: (s) => SHOP_NAMES[s] || '—',
  /** Polish counts inflect: 1 porcja, 2-4 porcje, 5+ porcji. */
  portions: (n) => `${n} ${plural(n, 'porcja', 'porcje', 'porcji')}`,
  dishes: (n) => `${n} ${plural(n, 'danie', 'dania', 'dań')}`,
};

/** Polish plural: singular / few (2-4) / many (5+, and the teens). */
function plural(n, one, few, many) {
  if (n === 1) return one;
  const last2 = n % 100, last = n % 10;
  if (last >= 2 && last <= 4 && !(last2 >= 12 && last2 <= 14)) return few;
  return many;
}

const SHOP_NAMES = {
  frisco: 'Frisco',
  kuchnie_swiata: 'Kuchnie Świata',
};

function trimZero(v) {
  return String(Math.round(v * 10) / 10).replace('.', ',');
}

/** A line that carries no price or nutrition, and why. Null when it counts normally. */
function exclusion(ing) {
  if (ing.flagged)  return { label: 'brak w sklepach', kind: 'flagged' };
  if (ing.to_taste) return { label: 'do smaku',        kind: 'to_taste' };
  if (ing.optional) return { label: 'opcjonalnie',     kind: 'optional' };
  return null;
}

/** Escape for interpolation into HTML. Polish recipe text is user data, not markup. */
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

/** Render a fetch failure with the likely cause, since file:// is the usual one. */
function showLoadError(target, err) {
  const isFileUrl = location.protocol === 'file:';
  target.innerHTML = `
    <div class="error">
      <p><strong>Nie udało się wczytać danych.</strong> ${esc(err.message)}</p>
      ${isFileUrl ? `<p>Strona jest otwarta przez <code>file://</code>, a przeglądarka
        nie pozwala wtedy czytać plików z <code>data/</code>. Uruchom serwer w katalogu
        repozytorium:</p>
        <p><code>python3 -m http.server 8000</code></p>
        <p>i otwórz <code>http://localhost:8000/site/menu.html</code>.</p>` : ''}
    </div>`;
}

// Hosted API requests require the owner's session. The local server remains usable.
const originalFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const response = await originalFetch(...args);
  const url = new URL(typeof args[0] === 'string' ? args[0] : args[0].url, location.href);
  if (url.origin === location.origin && response.status === 401 && !url.pathname.startsWith('/api/auth/')) {
    location.replace('/site/login.html');
  }
  return response;
};
if (!['localhost','127.0.0.1'].includes(location.hostname)) {
  originalFetch('/api/auth/session', {cache:'no-store',credentials:'include'}).then(async res=>{
    if (!res.ok) return;
    const session = await res.json();
    if (session.authenticated === false) { location.replace('/site/login.html'); return; }
    const nav = document.querySelector('.site-header nav');
    if (!nav) return;
    const logout = document.createElement('button');
    logout.className = 'quiet logout-button'; logout.title = 'Wyloguj'; logout.setAttribute('aria-label', 'Wyloguj');
    logout.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M10 4H4v16h6M9 12h11m-4-4 4 4-4 4"/></svg><span>Wyloguj</span>';
    logout.onclick = async () => {
      const res = await originalFetch('/api/auth/logout', {method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
      if (res.ok) location.replace('/site/login.html');
    };
    nav.append(logout);
  }).catch(()=>{});
}

// The owner uses the same versioned operations as external agents, with Google cookies.
async function agentMutation(path, fields) {
  const response = await fetch('/api/agent/context', {cache:'no-store'});
  const context = await response.json();
  if (!response.ok) throw Error(context.error || 'Nie udało się odczytać danych.');
  return api('agent/'+path, {...fields, instruction_version:context.instruction_version, state_version:context.state_version, request_id:crypto.randomUUID()});
}
