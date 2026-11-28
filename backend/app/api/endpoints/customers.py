from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import Customer, User
from app.schemas.schemas import CustomerRead

router = APIRouter(prefix="/customers", tags=["customers"])

@router.get("", response_model=List[CustomerRead])
def get_customers(search: Optional[str] = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = db.query(Customer).filter(
        Customer.distributor_id == current_user.distributor_id,
        Customer.is_active == True,
    )
    if search:
        query = query.filter(Customer.name.ilike(f"%{search}%"))
    return query.order_by(Customer.name.asc()).all()

@router.get("/{id}", response_model=CustomerRead)
def get_customer(id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cust = db.query(Customer).filter(
        Customer.id == id,
        Customer.distributor_id == current_user.distributor_id,
    ).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    return cust
