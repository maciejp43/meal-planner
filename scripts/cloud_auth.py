"""Google ID-token verification and signed, owner-only browser sessions."""
import hmac
import os
import time
from email.utils import formatdate
from http.cookies import SimpleCookie

SESSION_COOKIE = '__Host-meal_session'
NONCE_COOKIE = '__Host-meal_nonce'
MAX_AGE = 90 * 24 * 60 * 60


def serializer(salt):
    from itsdangerous import URLSafeTimedSerializer
    secret = os.environ.get('SESSION_SECRET', '')
    if len(secret) < 32:
        raise RuntimeError('Sign-in is not configured')
    return URLSafeTimedSerializer(secret, salt=salt)


def cookies(header):
    result = SimpleCookie()
    try:
        result.load(header or '')
    except Exception:
        return {}
    return {name: value.value for name, value in result.items()}


def owner(email):
    expected = os.environ.get('OWNER_EMAIL', '').strip().lower()
    return bool(expected) and hmac.compare_digest(email.strip().lower(), expected)


def session(header):
    from itsdangerous import BadSignature
    token = cookies(header).get(SESSION_COOKIE)
    if not token:
        return None
    try:
        claims = serializer('session').loads(token, max_age=MAX_AGE)
        if isinstance(claims, dict) and isinstance(claims.get('email'), str) and owner(claims['email']) and claims.get('sub'):
            return claims
    except (BadSignature, ValueError, TypeError):
        pass
    return None


def verify_identity(credential, nonce, verify=None):
    if verify is None:
        from google.oauth2.id_token import verify_oauth2_token
        from google.auth.transport.requests import Request
        verify = lambda token, audience: verify_oauth2_token(token, Request(), audience)
    audience = os.environ.get('GOOGLE_CLIENT_ID', '')
    if not audience:
        raise RuntimeError('Google sign-in is not configured')
    claims = verify(credential, audience)
    if (claims.get('iss') not in ('accounts.google.com', 'https://accounts.google.com')
            or claims.get('aud') != audience or claims.get('email_verified') is not True
            or not isinstance(claims.get('email'), str) or not owner(claims['email'])
            or not isinstance(claims.get('nonce'), str) or not hmac.compare_digest(claims['nonce'], nonce)
            or not claims.get('sub')):
        raise ValueError('This account cannot access this planner')
    return {'email': claims['email'], 'sub': claims['sub']}


def cookie(name, value='', age=MAX_AGE):
    expires = formatdate(time.time() + age if age else 0, usegmt=True)
    return f'{name}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={age}; Expires={expires}'


def same_origin(origin, host):
    from urllib.parse import urlsplit
    parsed = urlsplit(origin or '')
    expected = os.environ.get('APP_ORIGIN') or 'https://' + host
    return bool(origin) and origin == expected and parsed.scheme == 'https' and parsed.netloc == host
