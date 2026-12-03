import unittest
from datetime import datetime, timedelta
from importlib import import_module
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import settings
from backend.app.database import Base
from backend.app.models.db_models import SMSAlertLog, User
from backend.app.database import get_db
from backend.app.models.db_models import Ward
from backend.app.services.auth_service import create_access_token
from backend.app.services.phone_utils import normalize_phone_number
from backend.app.services.sms_alert_service import dispatch_area_sms_alert
from backend.app.services.sms_provider import SMSResult, TextBeeProvider
from backend.seed_data import ensure_migrations_and_admin


class FakeProvider:
    def __init__(self, result=None):
        self.result = result or SMSResult("sent", True, "accepted")
        self.calls = []

    def send(self, recipients, message):
        self.calls.append((recipients, message))
        return self.result


class SMSAlertTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.original_cooldown = settings.SMS_COOLDOWN_MINUTES
        self.original_batch_size = settings.SMS_BATCH_SIZE
        settings.SMS_COOLDOWN_MINUTES = 60
        settings.SMS_BATCH_SIZE = 50

    def tearDown(self):
        settings.SMS_COOLDOWN_MINUTES = self.original_cooldown
        settings.SMS_BATCH_SIZE = self.original_batch_size
        self.session.close()
        self.engine.dispose()

    def add_user(self, username, district, phone, sms_opt_in=True):
        user = User(
            username=username,
            email=f"{username}@example.com",
            hashed_password="unused",
            role="viewer",
            full_name=username,
            district=district,
            phone_number=phone,
            sms_opt_in=sms_opt_in,
        )
        self.session.add(user)
        self.session.commit()
        return user

    def test_sends_only_to_opted_in_users_in_matching_district(self):
        self.add_user("chamoli", "Chamoli", "+919876543210")
        self.add_user("nainital", "Nainital", "+919876543211")
        self.add_user("opted_out", "Chamoli", "+919876543212", sms_opt_in=False)
        provider = FakeProvider()

        result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Critical",
            provider,
            datetime(2026, 11, 26, 12, 0),
        )

        self.assertEqual(result["sent"], 1)
        self.assertEqual(provider.calls[0][0], ["+919876543210"])
        self.assertEqual(len(self.session.query(SMSAlertLog).all()), 1)
        self.assertLess(len(provider.calls[0][1]), 160)

    def test_cooldown_suppresses_repeat_alert_for_same_user_and_area(self):
        self.add_user("resident", "Chamoli", "+919876543210")
        provider = FakeProvider()
        first_time = datetime(2026, 11, 26, 12, 0)
        dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Warning",
            provider,
            first_time,
        )

        result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Critical",
            provider,
            first_time + timedelta(minutes=5),
        )

        self.assertEqual(result["status"], "cooldown")
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(self.session.query(SMSAlertLog).count(), 1)

    def test_provider_failure_is_logged_without_raising(self):
        user = self.add_user("resident", "Chamoli", "+919876543210")
        provider = FakeProvider(SMSResult("failed", False, "gateway failed"))

        result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Warning",
            provider,
            datetime(2026, 11, 26, 12, 0),
        )

        self.assertEqual(result["status"], "failed")
        log = self.session.query(SMSAlertLog).one()
        self.assertEqual(log.user_id, user.id)
        self.assertEqual(log.status, "failed")

    def test_textbee_provider_uses_expected_request(self):
        class CaptureClient:
            def post(self, url, headers, json, timeout):
                self.request = (url, headers, json, timeout)
                return httpx.Response(200, request=httpx.Request("POST", url))

        client = CaptureClient()
        provider = TextBeeProvider("test-key", "device/one", "https://api.textbee.dev/", client)

        result = provider.send(["+919876543210"], "Flood warning")

        self.assertTrue(result.success)
        self.assertEqual(
            client.request,
            (
                "https://api.textbee.dev/api/v1/gateway/devices/device%2Fone/send-sms",
                {"x-api-key": "test-key"},
                {"recipients": ["+919876543210"], "message": "Flood warning"},
                10,
            ),
        )

    def test_textbee_http_failure_is_returned_as_failed_result(self):
        class ErrorClient:
            def post(self, url, headers, json, timeout):
                request = httpx.Request("POST", url)
                return httpx.Response(503, request=request)

        result = TextBeeProvider("test-key", "device", "https://api.textbee.dev", ErrorClient()).send(
            ["+919876543210"],
            "Flood warning",
        )

        self.assertFalse(result.success)
        self.assertEqual(result.status, "failed")

    def test_indian_mobile_number_is_normalized_and_validated(self):
        self.assertEqual(normalize_phone_number("98765 43210"), "+919876543210")
        with self.assertRaises(ValueError):
            normalize_phone_number("12345")


class SMSAdminEndpointTests(unittest.TestCase):
    def setUp(self):
        from backend.app.main import app

        self.app = app
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.official = User(
            username="sms_official",
            email="official@example.com",
            hashed_password="unused",
            role="district_official",
            full_name="SMS Official",
            district="Chamoli",
            phone_number="+919876543210",
        )
        self.session.add(self.official)
        self.session.add(
            Ward(
                name="SMS Test Ward",
                district="Chamoli",
                state="Uttarakhand",
                population=100,
                latitude=30.5,
                longitude=79.5,
                safe_zone_name="District Shelter",
            )
        )
        self.session.commit()
        self.token = create_access_token({"sub": self.official.username, "role": self.official.role})

        def override_get_db():
            yield self.session

        self.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.pop(get_db, None)
        self.session.close()
        self.engine.dispose()

    def test_sms_test_requires_official_jwt_and_logs_attempt(self):
        admin_router = import_module("backend.app.routers.admin_router")

        provider = FakeProvider()
        with patch.object(admin_router, "get_sms_provider", return_value=provider):
            unauthorized = self.client.post(
                "/admin/sms/test",
                json={"phone_number": "9876543210"},
            )
            response = self.client.post(
                "/admin/sms/test",
                headers={"Authorization": f"Bearer {self.token}"},
                json={"phone_number": "9876543210"},
            )

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phone_number"], "+919876543210")
        self.assertEqual(self.session.query(SMSAlertLog).one().status, "sent")

    def test_alert_simulation_schedules_selected_district(self):
        admin_router = import_module("backend.app.routers.admin_router")

        with patch.object(admin_router, "send_area_sms_alert_background") as send_alert:
            response = self.client.post(
                "/admin/alerts/simulate",
                headers={"Authorization": f"Bearer {self.token}"},
                json={"area": "chamoli", "risk_level": "Critical"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["area"], "Chamoli")
        send_alert.assert_called_once_with("Chamoli", "Critical")

    def test_google_registration_stores_normalized_phone_and_opt_in_choice(self):
        auth_router = import_module("backend.app.routers.auth_router")
        registration = {
            "credential": "mock-google-id-token",
            "phone_number": "98765 43210",
            "district": " Chamoli ",
            "sms_opt_in": False,
        }
        with patch.object(
            auth_router,
            "verify_google_identity",
            return_value=("new.citizen@example.com", "New Citizen"),
        ):
            response = self.client.post("/auth/google", json=registration)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], "viewer")
        user = self.session.query(User).filter_by(email="new.citizen@example.com").one()
        self.assertEqual(user.phone_number, "+919876543210")
        self.assertEqual(user.district, "Chamoli")
        self.assertFalse(user.sms_opt_in)

    def test_sms_test_rejects_viewer_jwt(self):
        viewer = User(
            username="sms_viewer",
            email="viewer@example.com",
            hashed_password="unused",
            role="viewer",
            full_name="SMS Viewer",
        )
        self.session.add(viewer)
        self.session.commit()
        viewer_token = create_access_token({"sub": viewer.username, "role": viewer.role})

        response = self.client.post(
            "/admin/sms/test",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"phone_number": "9876543210"},
        )

        self.assertEqual(response.status_code, 403)


class SMSUserMigrationTests(unittest.TestCase):
    def test_existing_sqlite_users_get_nullable_phone_and_opt_in_default(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, username VARCHAR NOT NULL UNIQUE, "
                "hashed_password VARCHAR NOT NULL, role VARCHAR NOT NULL, "
                "full_name VARCHAR NOT NULL, district VARCHAR)"
            )
            connection.exec_driver_sql(
                "INSERT INTO users (username, hashed_password, role, full_name, district) "
                "VALUES ('legacy_user', 'unused', 'viewer', 'Legacy User', 'Chamoli')"
            )
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine)()
        try:
            ensure_migrations_and_admin(session)
            user = session.query(User).filter_by(username="legacy_user").one()
            self.assertIsNone(user.phone_number)
            self.assertTrue(user.sms_opt_in)
        finally:
            session.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
