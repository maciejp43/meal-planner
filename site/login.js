'use strict';
const status = document.getElementById('login-status');
const retry = document.getElementById('retry-login');
retry.onclick = () => location.reload();
(async () => {
  try {
    const session = await (await fetch('/api/auth/session', {cache:'no-store'})).json();
    if (session.authenticated) { location.replace('/site/plan.html'); return; }
    const config = await (await fetch('/api/auth/config', {cache:'no-store'})).json();
    if (!config.configured) { status.textContent = 'Konfiguracja logowania w toku. Twoje dane są zabezpieczone.'; return; }
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.onerror = () => { status.textContent = 'Nie udało się wczytać logowania Google.'; retry.hidden = false; };
    script.onload = () => {
      google.accounts.id.initialize({client_id:config.client_id, nonce:config.nonce, callback:async response => {
        status.textContent = 'Logowanie…';
        try {
          const res = await fetch('/api/auth/google', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({credential:response.credential})});
          const data = await res.json();
          if (!res.ok) throw Error(data.error);
          location.replace('/site/plan.html');
        } catch (error) { status.textContent = error.message; retry.hidden = false; }
      }});
      google.accounts.id.renderButton(document.getElementById('google-signin'), {theme:'outline',size:'large',text:'signin_with',locale:'pl'});
      status.textContent = 'Dostęp tylko dla właściciela planera.';
    };
    document.head.append(script);
  } catch (error) { status.textContent = 'Nie udało się połączyć. Spróbuj ponownie.'; retry.hidden = false; }
})();
