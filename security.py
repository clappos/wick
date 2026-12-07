"""Password hashing with PBKDF2 (no third-party password service)."""
import base64
import hashlib
import hmac
import secrets

ITERATIONS = 320_000

def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError('Use at least 10 characters for your password.')
    salt = secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),salt,ITERATIONS)
    return f'pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(hashed).decode()}'

def check_password(password: str, stored: str) -> bool:
    try:
        name, iterations, salt, target = stored.split('$')
        if name != 'pbkdf2_sha256': return False
        hashed = hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),base64.b64decode(salt),int(iterations))
        return hmac.compare_digest(hashed,base64.b64decode(target))
    except (ValueError,TypeError):
        return False

def csrf_token(session: dict):
    if not session.get('csrf'):
        session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']

def csrf_is_valid(session: dict, received: str | None) -> bool:
    return bool(received and session.get('csrf') and hmac.compare_digest(received,session['csrf']))
