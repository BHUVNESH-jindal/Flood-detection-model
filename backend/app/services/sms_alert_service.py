import logging
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.models.db_models import SMSAlertLog, User
from backend.app.services.sms_provider import SMSProvider, get_sms_mode, get_sms_provider
from backend.app.time_utils import utc_now

logger = logging.getLogger("sms_alert_service")

RISK_LEVELS = {"safe": 0, "watch": 1, "warning": 2, "critical": 3}


def risk_meets_threshold(risk_level: str, threshold: str | None = None) -> bool:
    configured_threshold = (threshold or settings.SMS_MIN_RISK_LEVEL).strip().lower()
    level = risk_level.strip().lower()
    if configured_threshold not in RISK_LEVELS or level not in RISK_LEVELS:
        raise ValueError("Risk levels must be Safe, Watch, Warning, or Critical")
    return RISK_LEVELS[level] >= RISK_LEVELS[configured_threshold]


def build_sms_alert_message(area: str, risk_level: str, now: datetime | None = None) -> str:
    issued_at = (now or utc_now()).strftime("%d %b %H:%MZ")
    return (
        f"{area[:40]} {risk_level.upper()} flood/landslide risk {issued_at}. "
        "Move to higher ground; avoid floodwater. Call 112."
    )


def dispatch_area_sms_alert(
    db: Session,
    area: str,
    risk_level: str,
    provider: SMSProvider | None = None,
    now: datetime | None = None,
) -> dict:
    if not risk_meets_threshold(risk_level):
        return {"status": "below_threshold", "attempted": 0, "sent": 0, "failed": 0}

    area_name = area.strip()
    if not area_name:
        raise ValueError("Area is required")
    area_key = area_name.casefold()
    candidates = (
        db.query(User)
        .filter(
            func.lower(func.trim(User.district)) == area_key,
            User.sms_opt_in.is_(True),
            User.phone_number.isnot(None),
            User.phone_number != "",
        )
        .all()
    )
    if not candidates:
        return {"status": "no_recipients", "attempted": 0, "sent": 0, "failed": 0}

    current_time = now or utc_now()
    candidate_ids = [user.id for user in candidates]
    recently_alerted = set()
    if settings.SMS_COOLDOWN_MINUTES:
        cutoff = current_time - timedelta(minutes=settings.SMS_COOLDOWN_MINUTES)
        recently_alerted = {
            user_id
            for (user_id,) in (
                db.query(SMSAlertLog.user_id)
                .filter(
                    SMSAlertLog.user_id.in_(candidate_ids),
                    SMSAlertLog.area == area_key,
                    SMSAlertLog.sent_at >= cutoff,
                    SMSAlertLog.status == "sent",
                )
                .all()
            )
        }
    recipients = [user for user in candidates if user.id not in recently_alerted]
    if not recipients:
        return {"status": "cooldown", "attempted": 0, "sent": 0, "failed": 0}

    selected_provider = provider or get_sms_provider()
    message = build_sms_alert_message(area_name, risk_level, current_time)
    sent_count = 0
    failed_count = 0
    result_statuses = []
    for start in range(0, len(recipients), settings.SMS_BATCH_SIZE):
        batch = recipients[start : start + settings.SMS_BATCH_SIZE]
        result = selected_provider.send([user.phone_number for user in batch], message)
        result_statuses.append(result.status)
        for user in batch:
            db.add(
                SMSAlertLog(
                    user_id=user.id,
                    area=area_key,
                    risk_level=risk_level,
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
    logger.info(
        "SMS alert area=%s risk=%s attempted=%d sent=%d failed=%d",
        area_name,
        risk_level,
        len(recipients),
        sent_count,
        failed_count,
    )
    return {
        "status": status,
        "mode": get_sms_mode(selected_provider),
        "attempted": len(recipients),
        "sent": sent_count,
        "failed": failed_count,
    }


def send_area_sms_alert_background(area: str, risk_level: str) -> None:
    db = SessionLocal()
    try:
        dispatch_area_sms_alert(db, area, risk_level)
    finally:
        db.close()
