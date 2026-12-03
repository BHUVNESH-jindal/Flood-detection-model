from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy import func
from sqlalchemy.orm import Session
import time
import httpx
from typing import Optional
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.db_models import User, Ward
from backend.app.schemas.api_schemas import (
    LoginRequest,
    GoogleAuthRequest,
    TokenResponse,
    UserOut,
    UpdateUserSMSPreferencesRequest,
)
from backend.app.services.auth_service import (
    verify_password, hash_password, create_access_token, get_current_user,
    check_login_lockout, record_failed_login, record_successful_login
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def verify_google_identity(
    credential: Optional[str] = None,
    access_token: Optional[str] = None,
) -> tuple[str, str]:
    """
    Verify a Google ID token (`credential`) or OAuth2 `access_token` server-side.
    Returns (email, full_name) derived exclusively from Google's verified response.
    """
    if not credential and not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A verified Google credential or access_token is required",
        )

    client_id = (settings.GOOGLE_CLIENT_ID or "").strip()
    if not client_id or client_id in {
        "YOUR_GOOGLE_CLIENT_ID_HERE.apps.googleusercontent.com",
        "your_google_client_id.apps.googleusercontent.com",
    }:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Google OAuth is not configured on this server. "
                "Set GOOGLE_CLIENT_ID in .env to your Google Cloud OAuth Client ID."
            ),
        )

    email = ""
    full_name = ""

    if credential:
        try:
            from google.oauth2 import id_token as google_id_token
            from google.auth.transport import requests as google_requests

            id_info = google_id_token.verify_oauth2_token(
                credential,
                google_requests.Request(),
                client_id,
                clock_skew_in_seconds=10,
            )
            if id_info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid Google ID token issuer",
                )
            if str(id_info.get("email_verified", "")).lower() != "true":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google account email is not verified",
                )
            email = (id_info.get("email") or "").strip().lower()
            full_name = (id_info.get("name") or "").strip()
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Google token verification failed: {exc}",
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Google authentication error: {exc}",
            ) from exc
    else:
        try:
            token_resp = httpx.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"access_token": access_token},
                timeout=10.0,
            )
            if token_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired Google access token",
                )
            token_info = token_resp.json()
            if client_id not in {token_info.get("aud"), token_info.get("azp")}:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google access token was not issued for this application",
                )
            if str(token_info.get("email_verified", "")).lower() != "true":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google account email is not verified",
                )

            user_resp = httpx.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=10.0,
            )
            if user_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Failed to verify Google user profile",
                )
            user_info = user_resp.json()
            if str(user_info.get("email_verified", "")).lower() != "true":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google account email is not verified",
                )
            email = (user_info.get("email") or "").strip().lower()
            full_name = (user_info.get("name") or "").strip()
        except HTTPException:
            raise
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to verify Google access token: {exc}",
            ) from exc

    if not email or "@" not in email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A verified Google email address is required",
        )
    if not full_name:
        full_name = email.split("@")[0].replace(".", " ").title()

    return email, full_name


def resolve_ward_district(db: Session, district: str) -> str:
    """Validate district against monitored Ward districts and return its canonical form."""
    cleaned = (district or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="District is required",
        )
    ward = (
        db.query(Ward)
        .filter(func.lower(func.trim(Ward.district)) == cleaned.casefold())
        .first()
    )
    if not ward:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"District '{cleaned}' does not match any monitored ward district.",
        )
    return ward.district.strip()

@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    identifier = payload.username.strip()
    lock_key = f"{ip}:{identifier.lower()}"
    check_login_lockout(lock_key)

    user = db.query(User).filter(
        (User.username == identifier) | (User.email == identifier.lower())
    ).first()

    if not user or not verify_password(payload.password, user.hashed_password):
        record_failed_login(lock_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials: username/email or passphrase incorrect"
        )

    record_successful_login(lock_key)
    token = create_access_token({"sub": user.username, "role": user.role})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=user.role,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        district=user.district,
        phone_number=user.phone_number,
        sms_opt_in=user.sms_opt_in,
    )


@router.post("/google", response_model=TokenResponse)
def google_auth(payload: GoogleAuthRequest, request: Request, db: Session = Depends(get_db)):
    """
    Authenticate or register a citizen viewer using a Google-verified token.
    Email and display name are derived exclusively from Google's verified response.
    Non-viewer accounts (officials) are rejected with 403.
    """
    email, full_name = verify_google_identity(
        credential=payload.credential,
        access_token=payload.access_token,
    )
    canonical_district = resolve_ward_district(db, payload.district)

    # ── Upsert the citizen viewer profile ─────────────────────────────────────
    user = db.query(User).filter(
        (User.email == email) | (User.username == email)
    ).first()

    if user and user.role != "viewer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Official accounts cannot sign in via Google. Use the SDMA Official login.",
        )

    if not user:
        base_username = email.split("@")[0].replace(".", "_")
        username = base_username
        counter = 1
        while db.query(User).filter(User.username == username).first():
            username = f"{base_username}_{counter}"
            counter += 1

        user = User(
            username=username,
            email=email,
            full_name=full_name,
            hashed_password=hash_password(f"google_oauth_{email}_{time.time()}"),
            role="viewer",
            district=canonical_district,
            phone_number=payload.phone_number,
            sms_opt_in=payload.sms_opt_in
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        # Keep display name in sync with Google profile
        changed = False
        if full_name and full_name != user.full_name:
            user.full_name = full_name
            changed = True
        if user.phone_number != payload.phone_number:
            user.phone_number = payload.phone_number
            changed = True
        if user.district != canonical_district:
            user.district = canonical_district
            changed = True
        if user.sms_opt_in != payload.sms_opt_in:
            user.sms_opt_in = payload.sms_opt_in
            changed = True
        if changed:
            db.commit()
            db.refresh(user)

    token = create_access_token({"sub": user.username, "role": user.role})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=user.role,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        district=user.district,
        phone_number=user.phone_number,
        sms_opt_in=user.sms_opt_in,
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserOut)
def update_my_sms_preferences(
    payload: UpdateUserSMSPreferencesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update the authenticated user's own phone number and SMS opt-in preference."""
    next_phone = (
        payload.phone_number
        if "phone_number" in payload.model_fields_set
        else current_user.phone_number
    )
    next_opt_in = (
        payload.sms_opt_in
        if payload.sms_opt_in is not None
        else current_user.sms_opt_in
    )

    if next_opt_in and not next_phone:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid phone number is required when SMS alerts are enabled.",
        )

    current_user.phone_number = next_phone
    current_user.sms_opt_in = next_opt_in
    db.commit()
    db.refresh(current_user)
    return current_user
