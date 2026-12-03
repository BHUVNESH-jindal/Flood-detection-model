from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from typing import Optional, List, Union, Literal
from pydantic import field_validator
from backend.app.services.phone_utils import normalize_phone_number

# --- User & Auth Schemas ---
class LoginRequest(BaseModel):
    username: str
    password: str

class GoogleAuthRequest(BaseModel):
    # Real Google OAuth: ID token (credential) or OAuth2 access_token verified server-side
    credential: Optional[str] = None
    access_token: Optional[str] = None
    phone_number: str = Field(min_length=8, max_length=20)
    district: str = Field(min_length=1, max_length=100)
    sms_opt_in: bool = True

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, value):
        return normalize_phone_number(value)

    @field_validator("district")
    @classmethod
    def clean_district(cls, value):
        district = value.strip()
        if not district:
            raise ValueError("District is required")
        return district


class SMSTestRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20)

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, value):
        return normalize_phone_number(value)


class AlertSimulationRequest(BaseModel):
    area: str = Field(min_length=1, max_length=100)
    risk_level: Literal["Safe", "Watch", "Warning", "Critical"] = "Critical"

    @field_validator("area")
    @classmethod
    def clean_area(cls, value):
        area = value.strip()
        if not area:
            raise ValueError("Area is required")
        return area

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    full_name: str
    email: Optional[str] = None
    district: Optional[str] = None
    phone_number: Optional[str] = None
    sms_opt_in: Optional[bool] = None

class UserOut(BaseModel):
    id: int
    username: str
    email: Optional[str] = None
    role: str
    full_name: str
    district: Optional[str] = None
    phone_number: Optional[str] = None
    sms_opt_in: bool = True

    model_config = ConfigDict(from_attributes=True)


class UpdateUserSMSPreferencesRequest(BaseModel):
    phone_number: Optional[str] = None
    sms_opt_in: Optional[bool] = None

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, value):
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) < 8 or len(cleaned) > 20:
            raise ValueError("Phone number must be between 8 and 20 characters")
        return normalize_phone_number(cleaned)


class SMSAlertLogOut(BaseModel):
    id: int
    user_id: Optional[int] = None
    recipient_name: Optional[str] = None
    phone_number: Optional[str] = None
    area: str
    risk_level: str
    sent_at: datetime
    status: str
    detail: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class SMSLogsOut(BaseModel):
    sms_mode: str
    sms_enabled: bool
    min_risk_level: str
    logs: List[SMSAlertLogOut]


class SMSRecipientOut(BaseModel):
    id: int
    full_name: str
    email: Optional[str] = None
    district: Optional[str] = None
    phone_number: str
    sms_opt_in: bool

    model_config = ConfigDict(from_attributes=True)


class SMSRecipientsOut(BaseModel):
    sms_mode: str
    total_registered: int
    total_opted_in: int
    recipients: List[SMSRecipientOut]


class AdminSMSSendRequest(BaseModel):
    district: Optional[str] = None
    user_ids: Optional[List[int]] = None
    message: str = Field(min_length=1, max_length=480)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("SMS message cannot be empty")
        return cleaned

# --- Donation Ledger Schemas ---
class DonationTransactionBase(BaseModel):
    payment_id: str
    order_id: str
    donor_name: str
    donor_email: str
    donor_phone: str
    donor_pan: Optional[str] = None
    amount: float
    currency: str = "INR"
    status: str = "Paid"
    payment_method: str = "UPI Autopay"
    receipt_number: Optional[str] = None

class DonationTransactionCreate(DonationTransactionBase):
    notes: Optional[str] = None

class DonationTransactionOut(DonationTransactionBase):
    id: int
    created_at: datetime
    cancellation_reason: Optional[str] = None
    notes: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class RefundRequest(BaseModel):
    reason: str = "Duplicate contribution by donor"

class DonationsLedgerStatsOut(BaseModel):
    total_raised_inr: float
    raised_today_inr: float
    total_transactions_count: int
    verified_transactions_count: int
    payment_success_rate_pct: float
    failed_transactions_count: int
    failed_amount_inr: float
    refunds_settled_count: int
    refunds_settled_inr: float
    receipts_dispatched_count: int
    escrow_available_inr: float
    ward_allocations: List[dict]

# --- Safe Zone Schemas ---
class SafeZoneBase(BaseModel):
    name: str
    latitude: float
    longitude: float
    capacity: int
    district: str
    safe_zone_type: str
    associated_ward_ids: Optional[str] = None

class SafeZoneOut(SafeZoneBase):
    id: int
    distance_km: Optional[float] = None
    direction: Optional[str] = None
    formatted_string: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# --- Sensor Reading ---
class SensorReadingBase(BaseModel):
    rainfall_1h_mm: float = Field(..., ge=0.0, description="1-hour rainfall in mm")
    rainfall_24h_mm: float = Field(..., ge=0.0, description="24-hour rainfall in mm")
    rainfall_72h_mm: float = Field(..., ge=0.0, description="72-hour rainfall in mm")
    soil_moisture_pct: float = Field(..., ge=0.0, le=100.0, description="Soil moisture saturation percentage")
    slope_angle_deg: float = Field(..., ge=0.0, le=90.0, description="Slope angle in degrees")

class SensorReadingCreate(SensorReadingBase):
    pass

class SensorReadingOut(SensorReadingBase):
    id: int
    ward_id: int
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)

# --- Risk Assessment ---
class RiskAssessmentBase(BaseModel):
    risk_level: str
    risk_score: float
    contributing_factors: Union[List[str], str]

class RiskAssessmentOut(BaseModel):
    id: int
    ward_id: int
    timestamp: datetime
    risk_level: str
    risk_score: float
    contributing_factors: List[str]

    model_config = ConfigDict(from_attributes=True)

# --- Historical Incident ---
class HistoricalIncidentBase(BaseModel):
    date: str
    incident_type: str
    severity: str
    casualties: int
    description: str

class HistoricalIncidentOut(HistoricalIncidentBase):
    id: int
    ward_id: int

    model_config = ConfigDict(from_attributes=True)

# --- Subscriber ---
class SubscriberBase(BaseModel):
    name: str
    phone_number: str
    role: str
    whatsapp_opted_in: bool = True
    preferred_language: str = "en"

class SubscriberOut(SubscriberBase):
    id: int
    ward_id: int

    model_config = ConfigDict(from_attributes=True)

# --- Ward ---
class WardBase(BaseModel):
    name: str
    district: str
    state: str = "Uttarakhand"
    population: int
    latitude: float
    longitude: float
    safe_zone_name: str
    soil_cohesion_kpa: float = Field(default=12.0, description="Estimated soil cohesion in kPa")
    soil_friction_angle_deg: float = Field(default=30.0, description="Estimated soil internal friction angle in degrees")
    soil_unit_weight_kn_m3: float = Field(default=19.0, description="Estimated soil unit weight in kN/m3")

class WardOut(WardBase):
    id: int
    current_risk_level: Optional[str] = "Safe"
    current_risk_score: Optional[float] = 0.0
    nearest_safe_zone: Optional[dict] = None

    model_config = ConfigDict(from_attributes=True)

class WardDetailOut(WardOut):
    latest_reading: Optional[SensorReadingOut] = None
    latest_risk: Optional[RiskAssessmentOut] = None
    incidents: List[HistoricalIncidentOut] = []
    subscribers: List[SubscriberOut] = []
    nearest_safe_zone: Optional[dict] = None

    model_config = ConfigDict(from_attributes=True)

# --- Alert ---
class AlertTriggerRequest(BaseModel):
    ward_id: int
    risk_level: Optional[str] = None
    custom_message: Optional[str] = None
    triggered_by: str = Field(default="manual (Disaster Management Official)")
    direct_phone: Optional[str] = None

class AlertOut(BaseModel):
    id: int
    ward_id: int
    timestamp: datetime
    risk_level: str
    channel: str
    message_text: str
    recipient_count: int
    delivery_status: Union[str, dict]
    triggered_by: str

    model_config = ConfigDict(from_attributes=True)

# --- Simulation Input ---
class SimulateReadingInput(BaseModel):
    rainfall_1h_mm: Optional[float] = None
    rainfall_24h_mm: Optional[float] = None
    rainfall_72h_mm: Optional[float] = None
    soil_moisture_pct: Optional[float] = None
    slope_angle_deg: Optional[float] = None

# --- Incident & Relief Schemas ---
class IncidentStatusActivate(BaseModel):
    description: Optional[str] = None

class IncidentStatusOut(BaseModel):
    ward_id: int
    incident_active: bool
    incident_started_at: Optional[datetime] = None
    incident_description: Optional[str] = None
    official_who_activated: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class ReliefRequestCreate(BaseModel):
    ward_id: int
    requester_name: str
    requester_phone: str
    need_type: str
    description: str
    people_affected_count: int = Field(default=1, ge=1)
    urgency: str = Field(default="medium")
    honeypot_check: Optional[str] = None

class ReliefRequestUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Optional[Literal["open", "in_progress", "fulfilled", "cancelled"]] = None
    fulfilled_by_id: Optional[int] = None
    is_hidden: Optional[bool] = None

class ReliefRequestOut(BaseModel):
    id: int
    ward_id: int
    requester_name: str
    requester_phone: str
    need_type: str
    description: str
    people_affected_count: int
    urgency: str
    status: str
    created_at: datetime
    fulfilled_by_id: Optional[int] = None
    fulfilled_at: Optional[datetime] = None
    is_hidden: bool = False

    model_config = ConfigDict(from_attributes=True)

class ReliefProviderCreate(BaseModel):
    name: str
    type: str
    phone: str
    what_they_can_offer: str
    ward_ids_covered: str
    honeypot_check: Optional[str] = None

class ReliefProviderOut(BaseModel):
    id: int
    name: str
    type: str
    phone: str
    what_they_can_offer: str
    ward_ids_covered: str
    verified: bool
    created_at: datetime
    is_hidden: bool = False

    model_config = ConfigDict(from_attributes=True)

class DonationLinkOut(BaseModel):
    id: int
    ward_id: Optional[int] = None
    organization_name: str
    organization_type: str
    donation_url: str
    description: str

    model_config = ConfigDict(from_attributes=True)

class WardReliefStatusOut(BaseModel):
    ward_id: int
    ward_name: str
    incident_active: bool
    open_requests_count: int
    critical_urgency_count: int
    verified_providers_count: int
    requests: List[ReliefRequestOut]
    providers: List[ReliefProviderOut]
    donation_links: List[DonationLinkOut]

# --- Location Risk Check Schemas ---
class LocationRiskInput(BaseModel):
    address: Optional[str] = Field(default=None, description="Free-text address or landmark name")
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0, description="Latitude coordinate")
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0, description="Longitude coordinate")

class LocationRiskOut(BaseModel):
    latitude: float
    longitude: float
    location_name: str
    danger_factor: float
    risk_probability: float = Field(ge=0.0, le=1.0)
    safety_factor: float
    factor_of_safety: Optional[float] = None
    risk_level: str
    nearest_ward_name: str
    distance_to_nearest_ward_km: float
    contributing_factors: List[str]
    is_estimated: bool
    nearest_safe_zone: Optional[dict] = None
    rainfall_data_sources: Optional[List[str]] = Field(default=None, description="Rainfall data sources used (e.g. GPM IMERG, GSMaP, GFS, or Simulated)")
    is_rainfall_real: bool = Field(default=False, description="True if precipitation data is real-data-backed, False if simulated fallback")

class EmailRiskReportRequest(BaseModel):
    location_name: str = Field(min_length=1, max_length=200)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    risk_level: str = Field(min_length=1, max_length=40)
    probability: float = Field(ge=0.0, le=1.0)
    advisory: str = Field(min_length=1, max_length=2000)
    auto_triggered: bool

