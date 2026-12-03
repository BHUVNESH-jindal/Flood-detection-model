import logging
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote

import httpx

from backend.app.config import settings

logger = logging.getLogger("sms_provider")


@dataclass(frozen=True)
class SMSResult:
    status: str
    success: bool
    detail: str


class SMSProvider(Protocol):
    def send(self, recipients: list[str], message: str) -> SMSResult:
        ...


class ConsoleProvider:
    mode = "console"

    def send(self, recipients: list[str], message: str) -> SMSResult:
        logger.info("SMS console provider; recipients=%d; message=%s", len(recipients), message)
        return SMSResult(
            status="console",
            success=False,
            detail="Message logged to console; no SMS was sent.",
        )


class TextBeeProvider:
    mode = "textbee"

    def __init__(
        self,
        api_key: str,
        device_id: str,
        base_url: str,
        client: httpx.Client | None = None,
    ):
        self.api_key = api_key
        self.device_id = device_id
        self.base_url = base_url.rstrip("/")
        self.client = client

    def send(self, recipients: list[str], message: str) -> SMSResult:
        url = (
            f"{self.base_url}/api/v1/gateway/devices/"
            f"{quote(self.device_id, safe='')}/send-sms"
        )
        request = {
            "url": url,
            "headers": {"x-api-key": self.api_key},
            "json": {"recipients": recipients, "message": message},
            "timeout": 10,
        }

        try:
            if self.client:
                response = self.client.post(**request)
                response.raise_for_status()
            else:
                with httpx.Client(timeout=10) as client:
                    response = client.post(**request)
                    response.raise_for_status()
        except httpx.TimeoutException:
            logger.warning("TextBee SMS request timed out")
            return SMSResult("failed", False, "TextBee request timed out.")
        except httpx.HTTPStatusError as exc:
            logger.warning("TextBee SMS request failed with HTTP %s", exc.response.status_code)
            return SMSResult(
                "failed",
                False,
                f"TextBee returned HTTP {exc.response.status_code}.",
            )
        except httpx.RequestError as exc:
            logger.warning("TextBee SMS request could not be completed: %s", exc)
            return SMSResult("failed", False, "TextBee request could not be completed.")

        return SMSResult("sent", True, "TextBee accepted the SMS request.")


def get_sms_provider() -> SMSProvider:
    if not settings.SMS_ENABLED or settings.SMS_PROVIDER == "console":
        return ConsoleProvider()
    if not settings.TEXTBEE_API_KEY or not settings.TEXTBEE_DEVICE_ID:
        logger.warning("TextBee credentials are missing; using the console SMS provider")
        return ConsoleProvider()
    return TextBeeProvider(
        api_key=settings.TEXTBEE_API_KEY,
        device_id=settings.TEXTBEE_DEVICE_ID,
        base_url=settings.TEXTBEE_BASE_URL,
    )


def get_sms_mode(provider: SMSProvider | None = None) -> str:
    selected = provider or get_sms_provider()
    return getattr(selected, "mode", "textbee" if isinstance(selected, TextBeeProvider) else "console")
