// Tiny auth wrapper for API calls. On the hosted site it asks once for the shared
// password and sends it as a header; locally (localhost) no password is needed.
(function () {
  const LOCAL = ['localhost', '127.0.0.1', '0.0.0.0', ''].includes(location.hostname);
  window.MP_LOCAL = LOCAL;
  function getKey(force) {
    if (LOCAL) return null;
    let k = localStorage.getItem('mp_key');
    if (!k || force) {
      k = prompt('Hasło do aplikacji (Meal Planner):') || '';
      if (k) localStorage.setItem('mp_key', k);
    }
    return k;
  }
  window.mpFetch = async function (url, opts) {
    opts = opts || {};
    opts.headers = Object.assign({}, opts.headers || {});
    const k = getKey(false);
    if (k) opts.headers['x-mp-key'] = k;
    let r = await fetch(url, opts);
    if (r.status === 401) {
      const k2 = getKey(true);
      if (k2) { opts.headers['x-mp-key'] = k2; r = await fetch(url, opts); }
    }
    return r;
  };
})();
