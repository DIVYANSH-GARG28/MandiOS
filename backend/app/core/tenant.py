from typing import Any, Type, TypeVar
from fastapi import HTTPException
from sqlalchemy.orm import Query, Session

T = TypeVar("T")


def scoped_query(db: Session, model: Type[T], distributor_id: int) -> Query:
    """Return a SQLAlchemy query strictly filtered by distributor_id."""
    return db.query(model).filter(getattr(model, "distributor_id") == distributor_id)


def get_scoped_or_404(db: Session, model: Type[T], record_id: int, distributor_id: int, label: str = "Record") -> Any:
    obj = scoped_query(db, model, distributor_id).filter(getattr(model, "id") == record_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return obj
