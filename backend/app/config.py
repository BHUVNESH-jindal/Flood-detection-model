import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator, model_validator
from typing import Optional

class Settings(BaseSettings):
    APP_NAME: str = "PREDICT FLOW Emergency & GIS Early Warning Backend"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    
    # JWT Authentication (Required from environment, no default fallback)
    JWT_SECRET_KEY: str

    # Google OAuth (Required for real Google Sign-In)
    GOOGLE_CLIENT_ID: Optional[str] = None
    
    # Risk Engine Mode: 'ml' or 'rule_based'
    RISK_ENGINE_MODE: str = "ml"
    
    # Database
    DATABASE_URL: str = "sqlite:///./flood_flash.db"
    
    # SMS Dispatch
    SMS_ENABLED: bool = False
    SMS_PROVIDER: str = "textbee"
    TEXTBEE_API_KEY: Optional[str] = None
    TEXTBEE_DEVICE_ID: Optional[str] = None
    TEXTBEE_BASE_URL: str = "https://api.textbee.dev"
    SMS_MIN_RISK_LEVEL: str = "Warning"
    SMS_COOLDOWN_MINUTES: int = Field(default=60, ge=0)
    SMS_BATCH_SIZE: int = Field(default=50, ge=1)
    
    # Simulation / Risk Background Job Interval (seconds)
    SIMULATION_INTERVAL_SECONDS: int = 60
    
    # Real Rainfall Credentials
    EARTHDATA_USERNAME: Optional[str] = None
    EARTHDATA_PASSWORD: Optional[str] = None
    JAXA_USERNAME: Optional[str] = None
    JAXA_PASSWORD: Optional[str] = None
    
    # CORS Origins
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://localhost:8000"
    ]

    @field_validator("DEBUG", mode="before")
    @classmethod
    def assemble_debug(cls, v):
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes", "on", "debug")
        return bool(v)

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v):
        if isinstance(v, str):
            if v.startswith("[") and v.endswith("]"):
                import json
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [i.strip() for i in v.split(",") if i.strip()]
        return v

    @field_validator("SMS_PROVIDER", mode="before")
    @classmethod
    def validate_sms_provider(cls, value):
        provider = str(value).strip().lower()
        if provider not in {"textbee", "console"}:
            raise ValueError("SMS_PROVIDER must be 'textbee' or 'console'")
        return provider

    @field_validator("SMS_MIN_RISK_LEVEL")
    @classmethod
    def validate_sms_min_risk_level(cls, value):
        levels = {"safe", "watch", "warning", "critical"}
        if value.strip().lower() not in levels:
            raise ValueError("SMS_MIN_RISK_LEVEL must be Safe, Watch, Warning, or Critical")
        return value.strip().title()

    @model_validator(mode="after")
    def validate_production_secret(self):
        if self.ENVIRONMENT.strip().lower() != "development":
            secret = (self.JWT_SECRET_KEY or "").strip()
            if not secret or secret == "replace-with-a-long-random-value":
                raise ValueError(
                    "JWT_SECRET_KEY must not be the placeholder value outside development"
                )
        return self

    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
