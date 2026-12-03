import unittest
from importlib import import_module
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import Settings, settings
from backend.app.database import Base, get_db
from backend.app.models.db_models import User, Ward
from backend.seed_data import ensure_migrations_and_admin


class GoogleAuthSecurityTests(unittest.TestCase):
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
        self.session.add(
            Ward(
                name="Joshimath Upper Bazar",
                district="Chamoli",
                state="Uttarakhand",
                population=16500,
                latitude=30.5564,
                longitude=79.5658,
                safe_zone_name="Army Helipad & ITBP Camp Ground",
            )
        )
        self.session.add(
            User(
                username="officer.rawat@uk-relief.gov.in",
                email="officer.rawat@uk-relief.gov.in",
                hashed_password="hashed_password",
                role="district_official",
                full_name="Col. Sanjeev Rawat (Retd.)",
                district="Chamoli",
            )
        )
        self.session.commit()

        def override_get_db():
            yield self.session

        self.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.pop(get_db, None)
        self.session.close()
        self.engine.dispose()

    def test_spoofed_email_only_payload_rejected_with_4xx(self):
        response = self.client.post(
            "/auth/google",
            json={
                "email": "officer.rawat@uk-relief.gov.in",
                "phone_number": "9876543210",
                "district": "Chamoli",
            },
        )
        self.assertGreaterEqual(response.status_code, 400)
        self.assertLess(response.status_code, 500)

    def test_official_email_via_verified_google_token_returns_403(self):
        auth_router = import_module("backend.app.routers.auth_router")
        with patch.object(
            auth_router,
            "verify_google_identity",
            return_value=("officer.rawat@uk-relief.gov.in", "Col. Sanjeev Rawat"),
        ):
            response = self.client.post(
                "/auth/google",
                json={
                    "credential": "verified-id-token-for-official",
                    "phone_number": "9876543210",
                    "district": "Chamoli",
                },
            )
        self.assertEqual(response.status_code, 403)

    def test_valid_verified_access_token_returns_viewer_token(self):
        auth_router = import_module("backend.app.routers.auth_router")

        def fake_google_get(url, **kwargs):
            if "tokeninfo" in url:
                return httpx.Response(
                    200,
                    json={
                        "aud": "test-client-id.apps.googleusercontent.com",
                        "email": "citizen.verified@example.com",
                        "email_verified": "true",
                    },
                    request=httpx.Request("GET", url),
                )
            return httpx.Response(
                200,
                json={
                    "email": "citizen.verified@example.com",
                    "email_verified": True,
                    "name": "Verified Citizen",
                },
                request=httpx.Request("GET", url),
            )

        with patch.object(settings, "GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com"):
            with patch.object(auth_router.httpx, "get", side_effect=fake_google_get):
                response = self.client.post(
                    "/auth/google",
                    json={
                        "access_token": "valid-google-access-token",
                        "phone_number": "98765 43210",
                        "district": "Chamoli",
                        "sms_opt_in": True,
                    },
                )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["role"], "viewer")
        self.assertEqual(data["email"], "citizen.verified@example.com")
        self.assertEqual(data["full_name"], "Verified Citizen")

        me_response = self.client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {data['access_token']}"},
        )
        self.assertEqual(me_response.status_code, 200)
        self.assertEqual(me_response.json()["role"], "viewer")


class EnvironmentHardeningTests(unittest.TestCase):
    def test_non_dev_refuses_placeholder_jwt_secret(self):
        with self.assertRaises(ValidationError):
            Settings(
                ENVIRONMENT="production",
                JWT_SECRET_KEY="replace-with-a-long-random-value",
            )

    def test_demo_accounts_not_seeded_outside_development(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine)()
        try:
            with patch.object(settings, "ENVIRONMENT", "production"):
                ensure_migrations_and_admin(session)
            self.assertEqual(session.query(User).count(), 0)
        finally:
            session.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
