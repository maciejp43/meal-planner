'use strict';
const status = document.getElementById('login-status');
const retry = document.getElementById('retry-login');
retry.onclick = () => location.reload();

async function confirmedSession() {
  for (const delay of [0, 150, 300, 600, 1200]) {
    if (delay) await new Promise(resolve => setTimeout(resolve, delay));
    const response = await fetch('/api/auth/session', {cache:'no-store',credentials:'include'});
    if (!response.ok) throw Error('Nie udało się potwierdzić logowania. Spróbuj ponownie.');
    if ((await response.json()).authenticated === true) return;
  }
  throw Error('Nie udało się zapamiętać logowania. Zezwól na pliki cookie dla tej strony i spróbuj ponownie.');
}
(async () => {
  try {
    const session = await (await fetch('/api/auth/session', {cache:'no-store',credentials:'include'})).json();
    if (session.authenticated) { location.replace('/site/plan.html'); return; }
    const config = await (await fetch('/api/auth/config', {cache:'no-store',credentials:'include'})).json();
    if (!config.configured) { status.textContent = 'Konfiguracja logowania w toku. Twoje dane są zabezpieczone.'; return; }
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.onerror = () => { status.textContent = 'Nie udało się wczytać logowania Google.'; retry.hidden = false; };
    script.onload = () => {
      google.accounts.id.initialize({client_id:config.client_id, nonce:config.nonce, callback:async response => {
        status.textContent = 'Logowanie…';
        try {
          const res = await fetch('/api/auth/google', {method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body:JSON.stringify({credential:response.credential})});
          const data = await res.json();
          if (!res.ok) throw Error(data.error);
          await confirmedSession();
          location.replace('/site/plan.html');
        } catch (error) { status.textContent = error.message; retry.hidden = false; }
      }});
      google.accounts.id.renderButton(document.getElementById('google-signin'), {theme:'outline',size:'large',text:'signin_with',locale:'pl'});
      status.textContent = 'Dostęp tylko dla właściciela planera.';
    };
    document.head.append(script);
  } catch (error) { status.textContent = 'Nie udało się połączyć. Spróbuj ponownie.'; retry.hidden = false; }
})();
