from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
from app.core.security import get_current_user, require_roles
from app.models.models import AuditLog, LearnedAlias, User
from app.services.learning_service import record_verified_alias, revoke_learned_alias

router = APIRouter(prefix="/learning", tags=["learning"])


class LearnedAliasCreate(BaseModel):
    entity_type: str = "PRODUCT"  # PRODUCT or CUSTOMER
    entity_id: int
    phrase: str = Field(..., min_length=2, max_length=180)
    context_customer_id: Optional[int] = None
    source: str = "OWNER_CURATION"


@router.get("/aliases")
def list_learned_aliases(
    response: Response,
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    q = (
        db.query(LearnedAlias)
        .filter(LearnedAlias.distributor_id == current_user.distributor_id)

    )
    if status:
        q = q.filter(LearnedAlias.status == status.upper())
    rows = page_by_id(q, response, LearnedAlias.id, limit, cursor, descending=True)
    return [
        {
            "id": r.id,
            "distributor_id": r.distributor_id,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "phrase_normalized": r.phrase_normalized,
            "context_customer_id": r.context_customer_id,
            "source": r.source,
            "confidence_count": r.confidence_count,
            "status": r.status,
            "conflict_note": r.conflict_note,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "revoked_at": r.revoked_at.isoformat() if r.revoked_at else None,
        }
        for r in rows
    ]


@router.post("/aliases")
def create_learned_alias(
    req: LearnedAliasCreate,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    try:
        alias = record_verified_alias(
            db,
            distributor_id=current_user.distributor_id,
            entity_type=req.entity_type,
            entity_id=req.entity_id,
            raw_phrase=req.phrase,
            user_id=current_user.id,
            source=req.source,
            context_customer_id=req.context_customer_id,
        )
        return {
            "id": alias.id,
            "entity_type": alias.entity_type,
            "entity_id": alias.entity_id,
            "phrase_normalized": alias.phrase_normalized,
            "status": alias.status,
            "conflict_note": alias.conflict_note,
            "confidence_count": alias.confidence_count,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/aliases/{alias_id}/revoke")
def revoke_alias(
    alias_id: int,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
):
    try:
        alias = revoke_learned_alias(db, owner.distributor_id, alias_id, owner.id)
        return {"success": True, "id": alias.id, "status": alias.status}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
