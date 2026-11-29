from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.config import settings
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
from app.models.models import AuditLog, Distributor, User
from app.schemas.schemas import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    username: str
    pin: str = Field(..., min_length=4, max_length=32)
    distributor_code: Optional[str] = None


class BootstrapOwnerRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = Field(..., min_length=2, max_length=100)
    pin: str = Field(..., min_length=4, max_length=32)
    distributor_name: str = "Primary Wholesale Distributor"
    distributor_code: str = "DELHI-NCR-01"


@router.get("/users", response_model=List[UserRead])
def get_public_user_directory(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db, scope="function"),
):
    """Tenant-scoped active staff directory (requires auth in production; demo kiosk defaults cleanly)."""
    if credentials:
        current_user = get_current_user(credentials=credentials, db=db)
        return (
            db.query(User)
            .filter(User.is_active == True, User.distributor_id == current_user.distributor_id)
            .all()
        )

    if settings.APP_ENV == "production" or (not settings.ALLOW_DEMO_SEED and settings.APP_ENV != "test"):
        raise HTTPException(status_code=401, detail="Authentication required to list staff accounts.")

    first_dist = db.query(Distributor).order_by(Distributor.id.asc()).first()
    if not first_dist:
        return []
    return (
        db.query(User)
        .filter(User.is_active == True, User.distributor_id == first_dist.id)
        .all()
    )


@router.post("/bootstrap-owner")
def bootstrap_first_owner(req: BootstrapOwnerRequest, db: Session = Depends(get_db, scope="function")):
    """First-run setup endpoint when no users exist in a fresh production database."""
    if db.query(User).count() > 0:
        raise HTTPException(status_code=403, detail="Bootstrap disabled: users already configured.")

    dist = db.query(Distributor).filter(Distributor.code == req.distributor_code.strip().upper()).first()
    if not dist:
        dist = Distributor(code=req.distributor_code.strip().upper(), name=req.distributor_name.strip())
        db.add(dist)
        db.flush()

    owner = User(
        distributor_id=dist.id,
        username=req.username.strip().lower(),
        full_name=req.full_name.strip(),
        role="owner",
        pin_hash=hash_pin(req.pin),
    )
    db.add(owner)
    db.flush()
    db.add(
        AuditLog(
            distributor_id=dist.id,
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
            "distributor_id": owner.distributor_id,
            "username": owner.username,
            "full_name": owner.full_name,
            "role": owner.role,
        },
    }


@router.post("/login")
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db, scope="function")):
    client_ip = get_client_ip(request)
    username = req.username.strip().lower()
    throttle_key = f"{req.distributor_code or 'default'}:{username}"
    check_login_throttle(throttle_key, client_ip)

    q = db.query(User).filter(User.username == username, User.is_active == True)
    if req.distributor_code:
        dist = db.query(Distributor).filter(Distributor.code == req.distributor_code.strip().upper(), Distributor.is_active == True).first()
        if not dist:
            record_login_failure(throttle_key, client_ip)
            raise HTTPException(status_code=401, detail="Invalid distributor or credentials.")
        q = q.filter(User.distributor_id == dist.id)

    user = q.order_by(User.id.asc()).first()
    if user:
        db.expunge(user)
    db.rollback()
    if not user or not verify_pin(req.pin, user.pin_hash):
        record_login_failure(throttle_key, client_ip)
        raise HTTPException(status_code=401, detail="Invalid username or PIN.")

    clear_login_failures(throttle_key, client_ip)
    token, payload = create_session_token(user)
    db.add(
        AuditLog(
            distributor_id=user.distributor_id,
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
            "distributor_id": user.distributor_id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        },
    }


@router.post("/logout")
def logout(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    if credentials:
        revoke_session_token(db, credentials.credentials)
    db.add(
        AuditLog(
            distributor_id=current_user.distributor_id,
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
            "distributor_id": current_user.distributor_id,
            "username": current_user.username,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
    }
