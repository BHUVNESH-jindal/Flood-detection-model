from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.db_models import SMSAlertLog, User, Ward
from backend.app.schemas.api_schemas import AlertSimulationRequest, SMSTestRequest
from backend.app.services.auth_service import require_official_role
from backend.app.services.sms_alert_service import (
    risk_meets_threshold,
    send_area_sms_alert_background,
)
from backend.app.services.sms_provider import get_sms_provider

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.post("/sms/test")
def send_test_sms(
    payload: SMSTestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_official_role),
):
    message = f"Flood-Flash SMS test {datetime.utcnow():%d %b %H:%MZ}. No alert is active."
    result = get_sms_provider().send([payload.phone_number], message)
    db.add(
        SMSAlertLog(
            user_id=current_user.id,
            area="test",
            risk_level="Test",
            status=result.status,
            detail=result.detail,
        )
    )
    db.commit()
    return {
        "status": result.status,
        "sent": result.success,
        "phone_number": payload.phone_number,
        "detail": result.detail,
    }


@router.post("/alerts/simulate")
def simulate_sms_alert(
    payload: AlertSimulationRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_official_role),
):
    ward = (
        db.query(Ward)
        .filter(func.lower(func.trim(Ward.district)) == payload.area.casefold())
        .first()
    )
    if not ward:
        raise HTTPException(status_code=404, detail="No ward is registered in that district")
    if not risk_meets_threshold(payload.risk_level, settings.SMS_MIN_RISK_LEVEL):
        raise HTTPException(
            status_code=422,
            detail=f"Risk level is below SMS_MIN_RISK_LEVEL ({settings.SMS_MIN_RISK_LEVEL})",
        )

    background_tasks.add_task(send_area_sms_alert_background, ward.district, payload.risk_level)
    return {
        "status": "scheduled",
        "area": ward.district,
        "risk_level": payload.risk_level,
        "threshold": settings.SMS_MIN_RISK_LEVEL,
    }
