import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Callable, Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.models.models import RevokedToken, User

_password_hasher = PasswordHasher()
_bearer_scheme = HTTPBearer(auto_error=False)

# Sliding-window login rate limiter: max 5 failures per 60 seconds per (username, ip)
_FAILED_LOGINS: dict[str, deque[float]] = defaultdict(deque)
_MAX_LOGIN_FAILURES = 5
_LOCKOUT_WINDOW_SEC = 60.0

_REDACT_PATTERN = re.compile(r"(?i)(pin|token|secret|authorization|password)\s*[:=]\s*[^\s,;]+")


def redact_sensitive(text: str) -> str:
    return _REDACT_PATTERN.sub(lambda m: f"{m.group(1)}=[REDACTED]", text)


def hash_pin(pin: str) -> str:
    return _password_hasher.hash(pin)


def verify_pin(pin: str, pin_hash: str) -> bool:
    if not pin or not pin_hash:
        return False
    try:
        return _password_hasher.verify(pin_hash, pin)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def check_login_throttle(username: str, client_ip: str) -> None:
    key = f"{username.lower()}:{client_ip}"
    now = time.time()
    q = _FAILED_LOGINS[key]
    while q and now - q[0] > _LOCKOUT_WINDOW_SEC:
        q.popleft()
    if len(q) >= _MAX_LOGIN_FAILURES:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Please wait 60 seconds before retrying.",
        )


def record_login_failure(username: str, client_ip: str) -> None:
    key = f"{username.lower()}:{client_ip}"
    _FAILED_LOGINS[key].append(time.time())


def clear_login_failures(username: str, client_ip: str) -> None:
    _FAILED_LOGINS.pop(f"{username.lower()}:{client_ip}", None)


def reset_login_throttle_for_tests() -> None:
    _FAILED_LOGINS.clear()


def create_session_token(user: User, expires_in_seconds: Optional[int] = None) -> tuple[str, dict]:
    """Create an HMAC-SHA256 signed token bound to jti, user id, distributor_id, role, and token_version."""
    ttl = expires_in_seconds if expires_in_seconds is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    now = int(time.time())
    payload = {
        "jti": uuid.uuid4().hex,
        "sub": user.id,
        "did": user.distributor_id,
        "username": user.username,
        "role": user.role,
        "ver": user.token_version,
        "iat": now,
        "exp": now + ttl,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
    sig = hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}", payload


def decode_session_token(token: str) -> dict:
    try:
        raw, sig = token.split(".", 1)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid session token format.")

    expected_sig = hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid session signature.")

    try:
        payload = json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
    except Exception:
        raise HTTPException(status_code=401, detail="Malformed session token.")

    if int(time.time()) > int(payload.get("exp", 0)):
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return payload


def revoke_session_token(db: Session, token: str) -> None:
    payload = decode_session_token(token)
    jti = payload.get("jti")
    if jti and not db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
        db.add(
            RevokedToken(
                jti=jti,
                expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
            )
        )
        db.commit()


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db, scope="function"),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required.")

    payload = decode_session_token(credentials.credentials)
    jti = payload.get("jti")
    if jti and db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
        raise HTTPException(status_code=401, detail="Session has been revoked.")

    user = db.query(User).filter(User.id == payload.get("sub"), User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=401, detail="Authenticated user not found or inactive.")
    if payload.get("ver") != user.token_version:
        raise HTTPException(status_code=401, detail="Session invalidated. Please sign in again.")
    # The authenticated identity is a snapshot. Return the connection before the
    # route (or its role check) waits on a worker, upload, lock or remote call.
    db.expunge(user)
    db.rollback()
    return user


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{current_user.role}' is not authorized for this operation.",
            )
        return current_user

    return _role_guard


def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
