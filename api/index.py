"""Vercel entrypoint: private API with durable transactional state."""
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import json
import os
import secrets
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import cloud_auth as auth
import cloud_store as store
import serve
import agent_api
import agent_access


class handler(BaseHTTPRequestHandler):
    def route(self):
        parsed = urlsplit(self.path)
        return parse_qs(parsed.query).get('route', [parsed.path])[0]

    def cookie_header(self):
        # HTTP/2 and proxies may preserve cookies as repeated header fields.
        return '; '.join(self.headers.get_all('Cookie', []))

    def send(self, payload, status=200, cookies=(), headers=None):
        blob = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(blob)))
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for value in cookies:
            self.send_header('Set-Cookie', value)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(blob)

    def do_GET(self):
        route = self.route()
        try:
            if route.startswith('/api/agent/'):
                with store.transaction() as documents:
                    actor = self.agent_actor(documents)
                    payload = agent_api.read(documents, route[len('/api/agent/'):], parse_qs(urlsplit(self.path).query))
                self.send(payload)
                return
            if route == '/api/auth/config':
                configured = bool(os.environ.get('GOOGLE_CLIENT_ID') and os.environ.get('OWNER_EMAIL') and len(os.environ.get('SESSION_SECRET', '')) >= 32)
                if not configured:
                    self.send({'configured': False})
                    return
                nonce = secrets.token_urlsafe(32)
                self.send({'configured': True, 'client_id': os.environ['GOOGLE_CLIENT_ID'], 'nonce': nonce},
                          cookies=[auth.cookie(auth.NONCE_COOKIE, auth.serializer('nonce').dumps(nonce), age=600)])
                return
            user = auth.session(self.cookie_header())
            if route == '/api/auth/session':
                self.send({'authenticated': bool(user), 'email': user['email'] if user else None},
                          cookies=[auth.cookie(auth.SESSION_COOKIE, auth.serializer('session').dumps(user))] if user else [])
                return
            if not user:
                self.send({'error': 'Zaloguj się, aby otworzyć swój planer.'}, 401)
                return
            with store.transaction() as documents:
                if route == '/api/agent-keys':
                    payload = {'keys': agent_access.listing(documents)}
                elif route == '/api/pantry':
                    payload = serve.pantry_read()
                elif route == '/api/week':
                    payload = serve.week_read()
                elif route == '/api/export':
                    payload = documents
                elif route.startswith('/data/') and route[len('/data/'):] in documents:
                    payload = documents[route[len('/data/'):]]
                else:
                    self.send({'error': 'Nie znaleziono.'}, 404)
                    return
            self.send(payload, headers={'Content-Disposition': 'attachment; filename="meal-planner-backup.json"'} if route == '/api/export' else None)
        except agent_api.Error as error:
            self.send(error.payload, error.status)
        except Exception as error:
            self.log_error('Cloud read failed: %s', type(error).__name__)
            self.send({'error': 'Nie udało się odczytać danych. Spróbuj ponownie.'}, 503)

    def do_POST(self):
        try:
            agent_bearer = self.route().startswith('/api/agent/') and self.headers.get('Authorization', '').startswith('Bearer ') and not self.headers.get('Origin')
            if not agent_bearer and not auth.same_origin(self.headers.get('Origin'), self.headers.get('Host', '')):
                self.send({'error': 'Niedozwolone źródło żądania.'}, 403)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                length = 0
            if not 0 < length <= serve.MAX_BODY:
                self.send({'error': 'Nieprawidłowy rozmiar żądania.'}, 413)
                return
            try:
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError()
            except (ValueError, UnicodeDecodeError):
                self.send({'error': 'Nieprawidłowe dane.'}, 400)
                return
            route = self.route()
            if route.startswith('/api/agent/'):
                operation = route[len('/api/agent/'):]
                with store.transaction(write_access=operation in agent_api.MUTATIONS) as documents:
                    actor = self.agent_actor(documents)
                    payload = agent_api.post(documents, operation, body, actor)
                self.send(payload)
                return
            if route == '/api/auth/google':
                try:
                    nonce = auth.serializer('nonce').loads(auth.cookies(self.cookie_header()).get(auth.NONCE_COOKIE, ''), max_age=600)
                    credential = body.get('credential')
                    if not isinstance(credential, str) or not isinstance(nonce, str):
                        raise ValueError()
                    user = auth.verify_identity(credential, nonce)
                except Exception:
                    self.send({'error': 'Nie udało się zalogować. Użyj swojego konta Google i spróbuj ponownie.'}, 403)
                    return
                # One Set-Cookie field avoids embedded-browser header folding.
                # The nonce has its own ten-minute expiry.
                self.send({'authenticated': True}, cookies=[auth.cookie(auth.SESSION_COOKIE, auth.serializer('session').dumps(user))])
                return
            if route == '/api/auth/logout':
                self.send({'authenticated': False}, cookies=[auth.cookie(auth.SESSION_COOKIE, age=0)])
                return
            if not auth.session(self.cookie_header()):
                self.send({'error': 'Zaloguj się ponownie.'}, 401)
                return
            if route in ('/api/agent-keys/create', '/api/agent-keys/revoke'):
                with store.transaction(write_access=True) as documents:
                    payload = agent_access.create(documents, body.get('name')) if route.endswith('/create') else agent_access.revoke(documents, body.get('id'))
                self.send(payload)
                return
            operation = serve.ROUTES.get(route)
            if operation is None:
                self.send({'error': 'Nie znaleziono.'}, 404)
                return
            # Response is emitted only after the database transaction commits.
            with store.transaction(write_access=True), serve.WEEK_LOCK:
                payload = operation(body)
            self.send(payload)
        except agent_api.Error as error:
            self.send(error.payload, error.status)
        except serve.ApiError as error:
            self.send({'error': str(error)}, error.status)
        except Exception as error:
            self.log_error('Cloud write failed: %s', type(error).__name__)
            self.send({'error': 'Nie zapisano zmian. Spróbuj ponownie.'}, 503)

    def agent_actor(self, documents):
        authorization = self.headers.get('Authorization')
        if authorization:
            actor = agent_access.authenticate(documents, authorization)
            if actor: return actor
        elif auth.session(self.cookie_header()):
            return 'owner'
        raise agent_api.Error('unauthorized', 'Wymagany aktywny klucz integracji lub logowanie właściciela.', 401)

    def log_message(self, format, *args):
        pass
