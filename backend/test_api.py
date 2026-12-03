import atexit
import os
import shutil
import sys
import tempfile
import unittest

file_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.dirname(file_dir)
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

# Configure an isolated temporary SQLite database and test secret BEFORE importing the app
if not os.environ.get("_PYTEST_TEMP_DB_ACTIVE"):
    _STANDALONE_TMP_DIR = tempfile.mkdtemp(prefix="flood_flash_test_api_")
    os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-standalone-runner-32b")
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_STANDALONE_TMP_DIR, 'test_api.db')}"

    def _cleanup_standalone_db():
        try:
            from backend.app.database import engine
            engine.dispose()
        except Exception:
            pass
        shutil.rmtree(_STANDALONE_TMP_DIR, ignore_errors=True)

    atexit.register(_cleanup_standalone_db)

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database import SessionLocal
from backend.app.models.db_models import Ward
from backend.seed_data import seed_database


class APIIntegrationTests(unittest.TestCase):
    client = None
    official_token = None
    viewer_token = None
    first_ward = None

    @classmethod
    def setUpClass(cls):
        print("--- 1. Resetting & Seeding Temporary Test Database ---")
        seed_database(reset=True)
        cls.client = TestClient(app)

        login_official = cls.client.post(
            "/auth/login", json={"username": "admin_official", "password": "official123"}
        )
        assert login_official.status_code == 200, f"Official login failed: {login_official.text}"
        cls.official_data = login_official.json()
        cls.official_token = cls.official_data["access_token"]

        login_viewer = cls.client.post(
            "/auth/login", json={"username": "observer", "password": "viewer123"}
        )
        assert login_viewer.status_code == 200, f"Viewer login failed: {login_viewer.text}"
        cls.viewer_data = login_viewer.json()
        cls.viewer_token = cls.viewer_data["access_token"]

        wards_res = cls.client.get("/wards")
        assert wards_res.status_code == 200
        cls.first_ward = wards_res.json()[0]

    def test_01_health_and_thresholds(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200, f"Health check failed: {res.text}")

        res_sys = self.client.get("/system-health")
        self.assertEqual(res_sys.status_code, 200, f"System health check failed: {res_sys.text}")
        sys_data = res_sys.json()
        self.assertEqual(sys_data["status"], "healthy")
        self.assertTrue(sys_data["database_connected"])
        self.assertTrue(sys_data["model_loaded"])
        self.assertIn("last_rainfall_fetch", sys_data)

        res_thresh = self.client.get("/risk-thresholds")
        self.assertEqual(res_thresh.status_code, 200, f"Risk thresholds check failed: {res_thresh.text}")
        thresh_data = res_thresh.json()
        self.assertEqual(thresh_data["critical"]["min_score"], 82.0)
        self.assertEqual(thresh_data["warning"]["min_score"], 60.0)

    def test_02_authentication_rbac_and_rate_limiting(self):
        self.assertEqual(self.official_data["role"], "district_official")
        self.assertEqual(self.viewer_data["role"], "viewer")

        lockout_username = "test_rate_limit_user"
        for i in range(5):
            fail_res = self.client.post(
                "/auth/login", json={"username": lockout_username, "password": f"wrong_{i}"}
            )
            if fail_res.status_code == 429:
                break
        lockout_res = self.client.post(
            "/auth/login", json={"username": lockout_username, "password": "wrong_final"}
        )
        self.assertEqual(lockout_res.status_code, 429)

    def test_03_safe_zones_endpoint(self):
        res = self.client.get("/safe-zones")
        self.assertEqual(res.status_code, 200, f"Get safe zones failed: {res.text}")
        safe_zones = res.json()
        self.assertGreaterEqual(len(safe_zones), 9)

    def test_04_wards_list_and_pii_protection(self):
        res = self.client.get("/wards")
        self.assertEqual(res.status_code, 200, f"List wards failed: {res.text}")
        wards = res.json()
        self.assertGreaterEqual(len(wards), 18)
        self.assertIn("nearest_safe_zone", wards[0])

        pub_ward_res = self.client.get(f"/wards/{self.first_ward['id']}")
        self.assertEqual(pub_ward_res.status_code, 200)
        self.assertEqual(pub_ward_res.json()["subscribers"], [])

        off_ward_res = self.client.get(
            f"/wards/{self.first_ward['id']}",
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(off_ward_res.status_code, 200)
        self.assertGreater(len(off_ward_res.json()["subscribers"]), 0)

    def test_05_ward_pdf_report_export(self):
        res = self.client.get(f"/wards/{self.first_ward['id']}/report")
        self.assertEqual(res.status_code, 200, f"PDF report export failed: {res.text}")
        self.assertEqual(res.headers["content-type"], "application/pdf")
        self.assertGreater(len(res.content), 1000)

    def test_06_simulate_reading_escalation_and_rbac(self):
        sim_input = {
            "rainfall_1h_mm": 55.0,
            "rainfall_24h_mm": 180.0,
            "rainfall_72h_mm": 240.0,
            "soil_moisture_pct": 89.0,
            "slope_angle_deg": 40.0,
        }
        res_unauth = self.client.post(f"/wards/{self.first_ward['id']}/simulate-reading", json=sim_input)
        self.assertEqual(res_unauth.status_code, 401)

        res = self.client.post(
            f"/wards/{self.first_ward['id']}/simulate-reading",
            json=sim_input,
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res.status_code, 200, f"Simulate reading failed: {res.text}")
        sim_res = res.json()
        self.assertIn("new_risk_level", sim_res)

    def test_07_alert_trigger_rbac_and_dispatch(self):
        trigger_input = {
            "ward_id": self.first_ward["id"],
            "risk_level": "Critical",
            "custom_message": "TEST OFFICIAL BROADCAST: Immediate evacuation order.",
        }

        res_unauth = self.client.post("/alerts/trigger", json=trigger_input)
        self.assertEqual(res_unauth.status_code, 401)

        res_viewer = self.client.post(
            "/alerts/trigger",
            json=trigger_input,
            headers={"Authorization": f"Bearer {self.viewer_token}"},
        )
        self.assertEqual(res_viewer.status_code, 403)

        res_official = self.client.post(
            "/alerts/trigger",
            json=trigger_input,
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_official.status_code, 200, f"Official alert trigger failed: {res_official.text}")
        trig_res = res_official.json()
        self.assertEqual(trig_res["status"], "success")
        self.assertEqual(trig_res["triggered_by"], "Officer Sharma (District Disaster Authority)")
        self.assertEqual(trig_res["channel"], "whatsapp")
        self.assertEqual(trig_res["sms_mode"], "console")
        self.assertNotIn("sirens", trig_res["message_text"].lower())

        dispatch_summary = trig_res["dispatch_summary"]
        self.assertGreater(dispatch_summary["whatsapp_sent"], 0)
        for r in dispatch_summary["recipient_results"]:
            self.assertNotEqual(r.get("channel"), "sms")

    def test_08_alert_trigger_zero_subscribers(self):
        db = SessionLocal()
        try:
            empty_ward = Ward(
                name="Zero Subscribers Test Ward",
                district="Rudraprayag",
                state="Uttarakhand",
                population=50,
                latitude=30.6,
                longitude=79.2,
                safe_zone_name="Mandakini Helipad Ground",
            )
            db.add(empty_ward)
            db.commit()
            empty_ward_id = empty_ward.id
        finally:
            db.close()

        res_zero = self.client.post(
            "/alerts/trigger",
            json={"ward_id": empty_ward_id, "risk_level": "Warning"},
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_zero.status_code, 200)
        self.assertEqual(res_zero.json()["status"], "no_recipients")
        self.assertEqual(res_zero.json()["recipient_count"], 0)

    def test_09_post_disaster_relief_and_support_endpoints(self):
        res_donations = self.client.get("/relief/donations")
        self.assertEqual(res_donations.status_code, 200)
        self.assertGreaterEqual(len(res_donations.json()), 3)

        res_relief = self.client.get("/relief/status/1")
        self.assertEqual(res_relief.status_code, 200)
        relief_data = res_relief.json()
        self.assertTrue(relief_data["incident_status"]["incident_active"])
        self.assertGreaterEqual(len(relief_data["relief_requests"]), 3)
        self.assertIn("*", relief_data["relief_requests"][0]["requester_phone"])
        for prov in relief_data["relief_providers"]:
            self.assertTrue(prov["verified"])
            self.assertIn("*", prov["phone"])

        res_relief_off = self.client.get(
            "/relief/status/1",
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_relief_off.status_code, 200)
        off_relief_data = res_relief_off.json()
        self.assertNotIn("*", off_relief_data["relief_requests"][0]["requester_phone"])
        if off_relief_data["relief_providers"]:
            self.assertNotIn("*", off_relief_data["relief_providers"][0]["phone"])

        new_req_input = {
            "ward_id": 1,
            "requester_name": "Villager Harish Chandra",
            "requester_phone": "+919876599999",
            "need_type": "shelter",
            "description": "Family of 4 needs emergency dry shelter kits after roof damage.",
            "people_affected_count": 4,
            "urgency": "high",
        }
        res_post_req = self.client.post("/relief/requests", json=new_req_input)
        self.assertEqual(res_post_req.status_code, 200)
        created_req = res_post_req.json()
        self.assertEqual(created_req["status"], "open")

        self.assertEqual(
            self.client.patch(f"/relief/requests/{created_req['id']}", json={"status": "in_progress"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.patch(
                f"/relief/requests/{created_req['id']}",
                json={"unknown_field": "disallowed"},
                headers={"Authorization": f"Bearer {self.official_token}"},
            ).status_code,
            422,
        )
        res_off_patch = self.client.patch(
            f"/relief/requests/{created_req['id']}",
            json={"status": "in_progress"},
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_off_patch.status_code, 200)
        self.assertEqual(res_off_patch.json()["status"], "in_progress")

        new_prov_input = {
            "name": "Chamoli Local Disaster Relief Group",
            "type": "ngo",
            "phone": "+919811122233",
            "what_they_can_offer": "30 tents and emergency cooking stoves",
            "ward_ids_covered": "1,2,3",
        }
        res_post_prov = self.client.post("/relief/providers", json=new_prov_input)
        self.assertEqual(res_post_prov.status_code, 200)
        created_prov = res_post_prov.json()
        self.assertFalse(created_prov["verified"])

        res_verify = self.client.patch(
            f"/relief/providers/{created_prov['id']}/verify",
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_verify.status_code, 200)
        self.assertTrue(res_verify.json()["verified"])

        res_prov_w1 = self.client.get("/relief/providers?ward_id=1")
        self.assertEqual(res_prov_w1.status_code, 200)
        for p in res_prov_w1.json():
            tokens = [t.strip() for t in p["ward_ids_covered"].split(",")]
            self.assertTrue("*" in tokens or "1" in tokens)

        res_act = self.client.post(
            "/wards/2/activate-incident",
            json={"description": "Test Cloudburst incident declared for Guptkashi Hill Ward"},
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_act.status_code, 200)
        self.assertTrue(res_act.json()["incident_active"])

        res_deact = self.client.post(
            "/wards/2/deactivate-incident",
            headers={"Authorization": f"Bearer {self.official_token}"},
        )
        self.assertEqual(res_deact.status_code, 200)
        self.assertFalse(res_deact.json()["incident_active"])

    def test_10_location_risk_endpoint(self):
        res_near = self.client.post("/location-risk", json={"latitude": 30.7346, "longitude": 79.0669})
        self.assertEqual(res_near.status_code, 200, f"Location risk near ward failed: {res_near.text}")
        near_data = res_near.json()
        self.assertFalse(near_data["is_estimated"])
        self.assertEqual(near_data["nearest_ward_name"], "Kedarnath Town Ward")
        self.assertLessEqual(near_data["distance_to_nearest_ward_km"], 5.0)
        self.assertIn("danger_factor", near_data)
        self.assertIn("safety_factor", near_data)
        self.assertIn("nearest_safe_zone", near_data)

        res_far = self.client.post("/location-risk", json={"latitude": 30.1030, "longitude": 78.2940})
        self.assertEqual(res_far.status_code, 200, f"Location risk far from ward failed: {res_far.text}")
        far_data = res_far.json()
        self.assertTrue(far_data["is_estimated"])
        self.assertGreater(far_data["distance_to_nearest_ward_km"], 5.0)
        self.assertTrue(any("Estimated" in f for f in far_data["contributing_factors"]))

        res_addr = self.client.post("/location-risk", json={"address": "Kedarnath, Uttarakhand"})
        self.assertEqual(res_addr.status_code, 200, f"Address location risk failed: {res_addr.text}")
        addr_data = res_addr.json()
        self.assertIn("danger_factor", addr_data)
        self.assertIn("risk_level", addr_data)

        res_invalid = self.client.post("/location-risk", json={})
        self.assertEqual(res_invalid.status_code, 400)

    def test_11_calibrated_location_risk_variation(self):
        locations = [
            {"name": "Dehradun Foothills", "lat": 30.3165, "lon": 78.0322},
            {"name": "Kedarnath Dham", "lat": 30.7346, "lon": 79.0669},
            {"name": "Pithoragarh Border District", "lat": 29.5829, "lon": 80.2182},
            {"name": "Chamoli / Joshimath", "lat": 30.5526, "lon": 79.5642},
        ]

        danger_factors = []
        for loc in locations:
            res_loc = self.client.post("/location-risk", json={"latitude": loc["lat"], "longitude": loc["lon"]})
            self.assertEqual(res_loc.status_code, 200)
            loc_data = res_loc.json()
            danger_factors.append(loc_data["danger_factor"])

            factors = loc_data["contributing_factors"]
            self.assertTrue(any("Rainfall Data:" in f for f in factors))
            self.assertTrue(any("Soil Moisture" in f for f in factors))

        self.assertGreater(len(set(danger_factors)), 1)
        self.assertFalse(all(df >= 97.0 for df in danger_factors))
        self.assertFalse(all(df <= 3.0 for df in danger_factors))


def run_tests():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(APIIntegrationTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        sys.exit(1)
    print("\n==========================================")
    print("ALL API & RBAC TESTS PASSED SUCCESSFULLY!")
    print("==========================================")


if __name__ == "__main__":
    run_tests()
