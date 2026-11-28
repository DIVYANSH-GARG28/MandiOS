from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import Warehouse, User
from app.schemas.schemas import WarehouseRead, UserRead

router = APIRouter(prefix="/settings", tags=["settings"])

@router.get("/warehouses", response_model=List[WarehouseRead])
def get_warehouses(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(Warehouse)
        .filter(Warehouse.distributor_id == current_user.distributor_id, Warehouse.is_active == True)
        .all()
    )

@router.get("/users", response_model=List[UserRead])
def get_demo_users(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(User)
        .filter(User.distributor_id == current_user.distributor_id, User.is_active == True)
        .all()
    )

@router.get("/system-info")
def get_system_info(_user: User = Depends(get_current_user)):
    return {
        "platform": "MandiFlow OS — Voice-First Wholesale Sales Execution",
        "market": "Delhi NCR Electrical & Decorative Lighting Wholesale",
        "warehouses": ["Bawana Industrial Godown", "Bhagirath Palace Main Hub", "Noida Sector 63 Depot"],
        "speech_engine": "Browser Web Speech API + SpeechSynthesis + RapidFuzz Engine",
        "erp_integration": "Simulated Tally Prime XML Broker (Port 9000)",
        "theme": "White/Light B2B SaaS",
        "version": "1.0.0-MVP"
    }
