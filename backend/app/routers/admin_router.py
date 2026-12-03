from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.db_models import SMSAlertLog, User, Ward
from backend.app.time_utils import utc_now
from backend.app.schemas.api_schemas import (
    AdminSMSSendRequest,
    AlertSimulationRequest,
    SMSLogsOut,
    SMSRecipientsOut,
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
    rows = (
        db.query(SMSAlertLog, User)
        .outerjoin(User, SMSAlertLog.user_id == User.id)
        .order_by(SMSAlertLog.sent_at.desc(), SMSAlertLog.id.desc())
        .limit(50)
        .all()
    )
    formatted_logs = [
        {
            "id": log.id,
            "user_id": log.user_id,
            "recipient_name": user.full_name if user else None,
            "phone_number": user.phone_number if user else None,
            "area": log.area,
            "risk_level": log.risk_level,
            "sent_at": log.sent_at,
            "status": log.status,
            "detail": log.detail,
        }
        for log, user in rows
    ]
    return {
        "sms_mode": get_sms_mode(),
        "sms_enabled": settings.SMS_ENABLED,
        "min_risk_level": settings.SMS_MIN_RISK_LEVEL,
        "logs": formatted_logs,
    }


@router.get("/sms/recipients", response_model=SMSRecipientsOut)
def get_sms_recipients(
    district: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_official_role),
):
    query = db.query(User).filter(
        User.phone_number.isnot(None),
        User.phone_number != "",
    )
    if district and district.strip().lower() != "all":
        query = query.filter(func.lower(func.trim(User.district)) == district.strip().casefold())
    users = query.order_by(User.district.asc(), User.full_name.asc()).all()
    return {
        "sms_mode": get_sms_mode(),
        "total_registered": len(users),
        "total_opted_in": sum(1 for u in users if u.sms_opt_in),
        "recipients": users,
    }


@router.post("/sms/send")
def send_direct_sms_to_registered(
    payload: AdminSMSSendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_official_role),
):
    query = db.query(User).filter(
        User.sms_opt_in.is_(True),
        User.phone_number.isnot(None),
        User.phone_number != "",
    )
    if payload.user_ids:
        query = query.filter(User.id.in_(payload.user_ids))
    elif payload.district and payload.district.strip().lower() != "all":
        query = query.filter(
            func.lower(func.trim(User.district)) == payload.district.strip().casefold()
        )

    recipients = query.order_by(User.id.asc()).all()
    provider = get_sms_provider()
    sms_mode = get_sms_mode(provider)
    if not recipients:
        return {
            "status": "no_recipients",
            "sms_mode": sms_mode,
            "attempted": 0,
            "sent": 0,
            "failed": 0,
            "recipients": [],
        }

    current_time = utc_now()
    sent_count = 0
    failed_count = 0
    result_statuses = []

    for start in range(0, len(recipients), settings.SMS_BATCH_SIZE):
        batch = recipients[start : start + settings.SMS_BATCH_SIZE]
        result = provider.send([u.phone_number for u in batch], payload.message)
        result_statuses.append(result.status)
        for user in batch:
            db.add(
                SMSAlertLog(
                    user_id=user.id,
                    area=(user.district or "direct").strip().casefold(),
                    risk_level="Direct",
                    sent_at=current_time,
                    status=result.status,
                    detail=result.detail,
                )
            )
        if result.success:
            sent_count += len(batch)
        else:
            failed_count += len(batch)

    db.commit()
    status = "sent" if sent_count and not failed_count else "partial" if sent_count else "failed"
    if not sent_count and result_statuses and all(item == "console" for item in result_statuses):
        status = "console"

    return {
        "status": status,
        "sms_mode": sms_mode,
        "attempted": len(recipients),
        "sent": sent_count,
        "failed": failed_count,
        "recipients": [
            {
                "id": u.id,
                "full_name": u.full_name,
                "phone_number": u.phone_number,
                "district": u.district,
            }
            for u in recipients
        ],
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
