from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import (
    check_login_throttle,
    clear_login_failures,
    create_session_token,
    get_client_ip,
    get_current_user,
    hash_pin,
    record_login_failure,
    revoke_session_token,
    verify_pin,
)
from app.models.models import AuditLog, User
from app.schemas.schemas import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    username: str
    pin: str = Field(..., min_length=4, max_length=32)


class BootstrapOwnerRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = Field(..., min_length=2, max_length=100)
    pin: str = Field(..., min_length=4, max_length=32)


@router.get("/users", response_model=List[UserRead])
def get_public_user_directory(db: Session = Depends(get_db)):
    """Non-sensitive active user directory for login selector (never exposes credentials)."""
    return db.query(User).filter(User.is_active == True).all()


@router.post("/bootstrap-owner")
def bootstrap_first_owner(req: BootstrapOwnerRequest, db: Session = Depends(get_db)):
    """First-run setup endpoint when no users exist in a fresh production database."""
    if db.query(User).count() > 0:
        raise HTTPException(status_code=403, detail="Bootstrap disabled: users already configured.")

    owner = User(
        username=req.username.strip().lower(),
        full_name=req.full_name.strip(),
        role="owner",
        pin_hash=hash_pin(req.pin),
    )
    db.add(owner)
    db.flush()
    db.add(
        AuditLog(
            entity_type="AUTH",
            entity_id=owner.id,
            action="OWNER_BOOTSTRAPPED",
            user_id=owner.id,
            details=f"Initial owner account {owner.username} configured.",
        )
    )
    db.commit()
    db.refresh(owner)
    token, payload = create_session_token(owner)
    return {
        "success": True,
        "token": token,
        "expires_at": payload["exp"],
        "user": {
            "id": owner.id,
            "username": owner.username,
            "full_name": owner.full_name,
            "role": owner.role,
        },
    }


@router.post("/login")
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = get_client_ip(request)
    username = req.username.strip().lower()
    check_login_throttle(username, client_ip)

    user = db.query(User).filter(User.username == username, User.is_active == True).first()
    if not user or not verify_pin(req.pin, user.pin_hash):
        record_login_failure(username, client_ip)
        raise HTTPException(status_code=401, detail="Invalid username or PIN.")

    clear_login_failures(username, client_ip)
    token, payload = create_session_token(user)
    db.add(
        AuditLog(
            entity_type="AUTH",
            entity_id=user.id,
            action="USER_LOGIN",
            user_id=user.id,
            details=f"Authenticated session issued for {user.username} ({user.role}).",
        )
    )
    db.commit()
    return {
        "success": True,
        "token": token,
        "expires_at": payload["exp"],
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        },
    }


@router.post("/logout")
def logout(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if credentials:
        revoke_session_token(db, credentials.credentials)
    db.add(
        AuditLog(
            entity_type="AUTH",
            entity_id=current_user.id,
            action="USER_LOGOUT",
            user_id=current_user.id,
            details=f"Session revoked for {current_user.username}.",
        )
    )
    db.commit()
    return {"success": True}


@router.get("/verify")
def verify_current_session(current_user: User = Depends(get_current_user)):
    return {
        "valid": True,
        "user": {
            "id": current_user.id,
            "username": current_user.username,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
    }
