from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.db_models import SMSAlertLog, User, Ward
from backend.app.time_utils import utc_now
from backend.app.schemas.api_schemas import (
    AlertSimulationRequest,
    SMSLogsOut,
    SMSTestRequest,
)
from backend.app.services.auth_service import require_official_role
from backend.app.services.sms_alert_service import (
    risk_meets_threshold,
    send_area_sms_alert_background,
)
from backend.app.services.sms_provider import get_sms_mode, get_sms_provider

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.post("/sms/test")
def send_test_sms(
    payload: SMSTestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_official_role),
):
    message = f"Flood-Flash SMS test {utc_now():%d %b %H:%MZ}. No alert is active."
    provider = get_sms_provider()
    sms_mode = get_sms_mode(provider)
    result = provider.send([payload.phone_number], message)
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
        "sms_mode": sms_mode,
        "phone_number": payload.phone_number,
        "detail": result.detail,
    }


@router.get("/sms/logs", response_model=SMSLogsOut)
def get_sms_logs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_official_role),
):
    logs = (
        db.query(SMSAlertLog)
        .order_by(SMSAlertLog.sent_at.desc(), SMSAlertLog.id.desc())
        .limit(50)
        .all()
    )
    return {
        "sms_mode": get_sms_mode(),
        "sms_enabled": settings.SMS_ENABLED,
        "min_risk_level": settings.SMS_MIN_RISK_LEVEL,
        "logs": logs,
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
