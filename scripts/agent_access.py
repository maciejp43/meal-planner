"""Revocable agent-only bearer credentials, stored as hashes; owner manages keys."""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from agent_api import Error, text

DOC = 'agent_access.json'


def listing(docs):
    return [{k: v for k, v in row.items() if k != 'hash'} for row in docs.get(DOC, {}).get('keys', [])]


def authenticate(docs, authorization):
    if not isinstance(authorization, str) or not authorization.startswith('Bearer '): return None
    token = authorization[7:]
    if len(token) > 300: return None
    hashed = hashlib.sha256(token.encode()).hexdigest()
    for row in docs.get(DOC, {}).get('keys', []):
        if not row.get('revoked') and hmac.compare_digest(row['hash'], hashed): return 'key:' + row['id']
    return None


def create(docs, name):
    name = text(name, 'nazwa klucza', 100)
    rows = docs.setdefault(DOC, {'keys': []})['keys']
    if sum(not r.get('revoked') for r in rows) >= 10: raise Error('key_limit', 'Usuń nieużywany klucz przed utworzeniem następnego.')
    kid = secrets.token_hex(8)
    token = 'mpa_' + kid + '_' + secrets.token_urlsafe(32)
    rows.append(dict(id=kid, name=name, hash=hashlib.sha256(token.encode()).hexdigest(), created_at=datetime.now(timezone.utc).isoformat(), revoked=False))
    return {'id': kid, 'token': token, 'message': 'Zapisz klucz bezpiecznie. Nie będzie ponownie wyświetlany.'}


def revoke(docs, kid):
    row = next((x for x in docs.get(DOC, {}).get('keys', []) if x['id'] == kid), None)
    if not row: raise Error('not_found', 'Nie znaleziono klucza.', 404)
    row['revoked'] = True
    return {'revoked': kid}
