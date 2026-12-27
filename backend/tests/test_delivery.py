import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from config import settings
from main import app
from services.delivery import PIN


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(
            patch.multiple(
                settings,
                database_path=temp.name + "/orders.db",
                use_mock_sarvam=True,
                mock_latency_seconds=0,
                light_mode="day",
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.data = dict(
            customer="Priya",
            language="en-IN",
            restaurant="dosa",
            items={"Podi idli": 2},
            address="Demo House",
            pin=PIN,
        )

    def orders(self):
        return self.client.get("/api/v1/dispatch").json()["orders"]

    def place(self, **kwargs):
        return self.client.post("/api/v1/orders", json=self.data | kwargs)

    def act(self, action, rider="r1", order=1, **kwargs):
        return self.client.post(
            f"/api/v1/orders/{order}", json=dict(action=action, rider=rider, **kwargs)
        )

    def test_preview_is_separate_from_orders(self):
        snapshot = self.client.get("/api/v1/dispatch").json()
        preview = snapshot["preview"]
        shop = snapshot["shops"][preview["restaurant"]]
        self.assertEqual(shop["point"], preview["path"][0])
        self.assertEqual(len(preview["path"]), len(preview["metres"]))
        self.assertEqual(preview["length"], preview["metres"][-1])
        self.assertGreater(preview["length"], 500)
        self.assertEqual(snapshot["orders"], [])
        self.assertEqual(self.client.get("/api/sessions").json(), [])

    def test_cart(self):
        for items in [{}, {"Podi idli": -1}, {"Chicken burger": 2}, {"Podi idli": 1.2}]:
            self.assertEqual(self.place(items=items).status_code, 422)
        self.assertEqual(self.place(total=1).status_code, 201)
        self.assertEqual(self.orders()[0]["total"], 202)

    def test_assignment_and_conflicts(self):
        self.place()
        self.place()
        self.assertEqual(self.act("accept", "r3").status_code, 409)
        self.assertEqual(self.act("assign").status_code, 200)
        self.assertEqual(self.act("accept", "r2").status_code, 409)
        self.assertEqual(self.act("accept", order=2).status_code, 409)
        self.assertEqual(self.act("accept").status_code, 200)
        self.assertEqual(self.act("accept").status_code, 409)
        self.assertEqual(self.act("deliver").status_code, 409)
        self.assertEqual(self.act("pickup", "r2").status_code, 409)
        self.assertEqual(len(self.client.get("/api/sessions").json()), 1)

    def test_tracking_and_rating(self):
        with self.client.websocket_connect("/ws/deliveries") as socket:
            self.assertEqual(socket.receive_text(), "connected")
            self.place()
            self.assertEqual(socket.receive_text(), "changed")
        sid = self.act("accept").json()["session"]
        session = self.client.get("/api/sessions/" + sid).json()
        self.assertEqual(session["rider_language"], "ta-IN")
        self.assertEqual(session["customer_language"], "en-IN")
        self.act("pickup")
        self.act("jump", remaining=200)
        order = self.orders()[0]
        self.assertAlmostEqual(order["length"] - order["offset"], 200)
        self.act("gps", point=PIN)
        self.assertEqual(self.orders()[0]["gps"]["remaining"], 0)
        self.act("reset")
        self.assertEqual(self.orders()[0]["offset"], 0)
        self.act("deliver")
        self.assertEqual(self.orders()[0]["voice"], "COMPLETED")
        self.assertEqual(self.act("play").status_code, 409)
        self.assertEqual(self.act("rate", rating=5).status_code, 200)
        self.assertEqual(self.act("rate", rating=4).status_code, 409)
        self.assertEqual(self.orders()[0]["rating"], 5)
        self.place()
        self.assertEqual(self.act("accept", order=2).status_code, 200)

    def test_guidance_completion_and_consent(self):
        def session(order, reuse):
            self.place(reuse=reuse)
            sid = self.act("accept", order=order).json()["session"]
            return "/api/sessions/" + sid

        def guide(url):
            result = self.client.post(
                url + "/simulate-call",
                data={
                    "transcript": "Turn left at the red gate. Go straight past the temple. Stop opposite the medical shop under the street light."
                },
            ).json()
            self.assertEqual(result["status"], "READY_FOR_RIDER")
            self.assertEqual(len(result["cues"]), 3)

        first = session(1, False)
        guide(first)
        self.assertEqual(self.client.post(first + "/complete").status_code, 409)
        self.act("pickup")
        self.client.post(first + "/start")
        self.client.post(first + "/complete")
        self.assertEqual(self.orders()[0]["state"], "delivered")
        second = session(2, True)
        self.assertFalse(self.client.get(second).json()["cache_hit"])
        guide(second)
        self.act("pickup", order=2)
        self.act("deliver", order=2)
        self.assertEqual(self.client.get("/api/metrics").json()["deliveries_navigated"], 1)
        third = session(3, True)
        self.assertTrue(self.client.get(third).json()["cache_hit"])
        self.act("pickup", order=3)
        self.act("deliver", order=3)
        fourth = session(4, False)
        self.assertFalse(self.client.get(fourth).json()["cache_hit"])

    def test_profile_and_offline_routing(self):
        url = "/api/v1/riders/r3"
        change = {"online": True, "language": "en-IN"}
        self.assertEqual(self.client.post(url, json=change).status_code, 200)
        with patch("services.delivery.httpx.AsyncClient.get", side_effect=ValueError):
            self.place(pin=[13.034, 80.22])
        self.assertEqual(self.orders()[0]["source"], "Direct estimate")
        self.act("accept", "r3")
        self.assertEqual(self.client.post(url, json=change).status_code, 409)
        self.assertEqual(self.client.get("/api/sessions").json()[0]["rider_language"], "en-IN")
