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
from backend.app.models.db_models import Alert, SMSAlertLog, Subscriber, User, Ward
from backend.app.database import get_db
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

    def test_failed_send_does_not_block_immediate_retry(self):
        self.add_user("resident", "Chamoli", "+919876543210")
        first_time = datetime(2026, 11, 26, 12, 0)
        failed_provider = FakeProvider(SMSResult("failed", False, "gateway error"))
        first_result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Critical",
            failed_provider,
            first_time,
        )
        self.assertEqual(first_result["status"], "failed")

        retry_provider = FakeProvider(SMSResult("sent", True, "accepted"))
        retry_result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Critical",
            retry_provider,
            first_time + timedelta(seconds=10),
        )
        self.assertEqual(retry_result["status"], "sent")
        self.assertEqual(retry_result["sent"], 1)
        self.assertEqual(len(retry_provider.calls), 1)
        self.assertEqual(self.session.query(SMSAlertLog).count(), 2)

    def test_console_send_does_not_block_immediate_retry(self):
        self.add_user("resident", "Chamoli", "+919876543210")
        first_time = datetime(2026, 11, 26, 12, 0)
        console_provider = FakeProvider(SMSResult("console", False, "logged to console"))
        first_result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Critical",
            console_provider,
            first_time,
        )
        self.assertEqual(first_result["status"], "console")

        retry_provider = FakeProvider(SMSResult("sent", True, "accepted"))
        retry_result = dispatch_area_sms_alert(
            self.session,
            "Chamoli",
            "Critical",
            retry_provider,
            first_time + timedelta(seconds=10),
        )
        self.assertEqual(retry_result["status"], "sent")
        self.assertEqual(retry_result["sent"], 1)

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

    def test_google_signup_rejects_unknown_district_with_422(self):
        auth_router = import_module("backend.app.routers.auth_router")
        with patch.object(
            auth_router,
            "verify_google_identity",
            return_value=("citizen.bad.dist@example.com", "Citizen Bad District"),
        ):
            response = self.client.post(
                "/auth/google",
                json={
                    "credential": "mock-token",
                    "phone_number": "9876543210",
                    "district": "NonExistentDistrict",
                    "sms_opt_in": True,
                },
            )
        self.assertEqual(response.status_code, 422)

    def test_authenticated_user_can_update_phone_and_sms_opt_in(self):
        citizen = User(
            username="citizen_prefs",
            email="citizen.prefs@example.com",
            hashed_password="unused",
            role="viewer",
            full_name="Citizen Prefs",
            district="Chamoli",
            phone_number="+919876543210",
            sms_opt_in=True,
        )
        self.session.add(citizen)
        self.session.commit()
        citizen_token = create_access_token({"sub": citizen.username, "role": citizen.role})

        unauth = self.client.patch("/auth/me", json={"sms_opt_in": False})
        self.assertEqual(unauth.status_code, 401)

        bad_phone = self.client.patch(
            "/auth/me",
            headers={"Authorization": f"Bearer {citizen_token}"},
            json={"phone_number": "123"},
        )
        self.assertEqual(bad_phone.status_code, 422)

        updated = self.client.patch(
            "/auth/me",
            headers={"Authorization": f"Bearer {citizen_token}"},
            json={"phone_number": "98123 45678", "sms_opt_in": False},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["phone_number"], "+919812345678")
        self.assertFalse(updated.json()["sms_opt_in"])

        self.session.refresh(citizen)
        self.assertEqual(citizen.phone_number, "+919812345678")
        self.assertFalse(citizen.sms_opt_in)

        clear_while_opted_in = self.client.patch(
            "/auth/me",
            headers={"Authorization": f"Bearer {citizen_token}"},
            json={"phone_number": "", "sms_opt_in": True},
        )
        self.assertEqual(clear_while_opted_in.status_code, 422)

    def test_admin_sms_logs_requires_official_and_returns_recent_50(self):
        viewer = User(
            username="logs_viewer",
            email="logs.viewer@example.com",
            hashed_password="unused",
            role="viewer",
            full_name="Logs Viewer",
        )
        self.session.add(viewer)
        base_time = datetime(2026, 11, 26, 10, 0)
        for idx in range(55):
            self.session.add(
                SMSAlertLog(
                    user_id=self.official.id,
                    area="chamoli",
                    risk_level="Warning",
                    sent_at=base_time + timedelta(minutes=idx),
                    status="console",
                    detail=f"log-{idx}",
                )
            )
        self.session.commit()
        viewer_token = create_access_token({"sub": viewer.username, "role": viewer.role})

        self.assertEqual(self.client.get("/admin/sms/logs").status_code, 401)
        self.assertEqual(
            self.client.get("/admin/sms/logs", headers={"Authorization": f"Bearer {viewer_token}"}).status_code,
            403,
        )

        res = self.client.get(
            "/admin/sms/logs",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["sms_mode"], "console")
        self.assertEqual(len(data["logs"]), 50)
        self.assertEqual(data["logs"][0]["detail"], "log-54")

    def test_trigger_alert_combines_whatsapp_and_sms_channel_and_counts(self):
        ward = self.session.query(Ward).first()
        self.session.add(
            Subscriber(
                ward_id=ward.id,
                name="WA Sub",
                phone_number="+919876543211",
                role="resident",
                whatsapp_opted_in=True,
                preferred_language="en",
            )
        )
        self.session.add(
            User(
                username="sms_citizen",
                email="sms.citizen@example.com",
                hashed_password="unused",
                role="viewer",
                full_name="SMS Citizen",
                district="Chamoli",
                phone_number="+919876543212",
                sms_opt_in=True,
            )
        )
        self.session.commit()

        alerts_router = import_module("backend.app.routers.alerts_router")
        with patch.object(alerts_router, "send_area_sms_alert_background") as bg_sms:
            res = self.client.post(
                "/alerts/trigger",
                headers={"Authorization": f"Bearer {self.token}"},
                json={"ward_id": ward.id, "risk_level": "Critical"},
            )

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["channel"], "whatsapp+sms")
        self.assertEqual(body["recipient_count"], 3)  # 1 WA subscriber + 2 opted-in Chamoli users (official + citizen)
        self.assertEqual(body["sms_mode"], "console")
        self.assertTrue(body["dispatch_summary"]["sms_scheduled"])
        self.assertEqual(body["dispatch_summary"]["sms_recipient_count"], 2)
        bg_sms.assert_called_once_with("Chamoli", "Critical")

        stored_alert = self.session.query(Alert).filter_by(id=body["id"]).one()
        self.assertEqual(stored_alert.channel, "whatsapp+sms")
        self.assertEqual(stored_alert.recipient_count, 3)

    def test_trigger_alert_reports_textbee_mode_when_configured(self):
        ward = self.session.query(Ward).first()
        alerts_router = import_module("backend.app.routers.alerts_router")
        with (
            patch.object(settings, "SMS_ENABLED", True),
            patch.object(settings, "SMS_PROVIDER", "textbee"),
            patch.object(settings, "TEXTBEE_API_KEY", "fake-key"),
            patch.object(settings, "TEXTBEE_DEVICE_ID", "fake-device"),
            patch.object(alerts_router, "send_area_sms_alert_background"),
        ):
            res = self.client.post(
                "/alerts/trigger",
                headers={"Authorization": f"Bearer {self.token}"},
                json={"ward_id": ward.id, "risk_level": "Critical"},
            )

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["sms_mode"], "textbee")
        self.assertEqual(body["dispatch_summary"]["sms_mode"], "textbee")

    def test_admin_sms_recipients_and_direct_send_and_logs_include_recipient_info(self):
        admin_router = import_module("backend.app.routers.admin_router")
        citizen_in = User(
            username="reg_in",
            email="reg.in@example.com",
            hashed_password="unused",
            role="viewer",
            full_name="Registered Opted In",
            district="Chamoli",
            phone_number="+919876500001",
            sms_opt_in=True,
        )
        citizen_out = User(
            username="reg_out",
            email="reg.out@example.com",
            hashed_password="unused",
            role="viewer",
            full_name="Registered Opted Out",
            district="Chamoli",
            phone_number="+919876500002",
            sms_opt_in=False,
        )
        self.session.add_all([citizen_in, citizen_out])
        self.session.commit()

        # RBAC check
        self.assertEqual(self.client.get("/admin/sms/recipients").status_code, 401)
        self.assertEqual(self.client.post("/admin/sms/send", json={"message": "hi"}).status_code, 401)

        rec_res = self.client.get(
            "/admin/sms/recipients?district=Chamoli",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        self.assertEqual(rec_res.status_code, 200)
        rec_data = rec_res.json()
        self.assertEqual(rec_data["total_registered"], 3)  # official + citizen_in + citizen_out
        self.assertEqual(rec_data["total_opted_in"], 2)    # official + citizen_in

        provider = FakeProvider()
        with patch.object(admin_router, "get_sms_provider", return_value=provider):
            send_res = self.client.post(
                "/admin/sms/send",
                headers={"Authorization": f"Bearer {self.token}"},
                json={
                    "user_ids": [citizen_in.id, citizen_out.id],
                    "message": "Direct emergency advisory for registered citizens.",
                },
            )
        self.assertEqual(send_res.status_code, 200)
        send_body = send_res.json()
        self.assertEqual(send_body["status"], "sent")
        self.assertEqual(send_body["sent"], 1)
        self.assertEqual(len(send_body["recipients"]), 1)
        self.assertEqual(send_body["recipients"][0]["phone_number"], "+919876500001")
        self.assertEqual(provider.calls[0][0], ["+919876500001"])

        logs_res = self.client.get(
            "/admin/sms/logs",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        self.assertEqual(logs_res.status_code, 200)
        latest_log = logs_res.json()["logs"][0]
        self.assertEqual(latest_log["recipient_name"], "Registered Opted In")
        self.assertEqual(latest_log["phone_number"], "+919876500001")
        self.assertEqual(latest_log["risk_level"], "Direct")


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
