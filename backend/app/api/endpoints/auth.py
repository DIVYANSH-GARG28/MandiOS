import base64
import hashlib
import hmac
import json
import time
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.models.models import User
from app.schemas.schemas import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    pin: str


def create_session_token(user: User, expires_in_seconds: Optional[int] = None) -> str:
    """Create a signed HMAC session token with expiration timestamp."""
    ttl = expires_in_seconds if expires_in_seconds is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    payload = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "exp": int(time.time()) + ttl,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
    sig = hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_session_token(token: str) -> dict:
    """Verify HMAC signature and expiry of a session token."""
    try:
        raw, sig = token.split(".", 1)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid session token format.")

    expected_sig = hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid session signature.")

    payload = json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
    if int(time.time()) > payload.get("exp", 0):
        raise HTTPException(status_code=401, detail="Session expired. Please re-authenticate with your PIN.")
    return payload


@router.get("/users", response_model=List[UserRead])
def get_all_users(db: Session = Depends(get_db)):
    return db.query(User).filter(User.is_active == True).all()


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == req.username, User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.pin != req.pin:
        raise HTTPException(status_code=401, detail="Invalid PIN")
    token = create_session_token(user)
    return {
        "success": True,
        "token": token,
        "expires_in_seconds": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        },
    }


@router.get("/verify")
def verify_current_session(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing session token. Please log in again.")
    token = authorization.removeprefix("Bearer ").strip()
    payload = verify_session_token(token)
    user = db.query(User).filter(User.id == payload["sub"], User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=401, detail="User account inactive or missing.")
    return {
        "valid": True,
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        },
        "exp": payload["exp"],
    }
