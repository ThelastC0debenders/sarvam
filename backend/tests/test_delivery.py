import time
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from config import settings
from main import app
from services.delivery import PIN, SHOPS

DIRECTIONS = "Turn left at the red gate. Go straight past the temple. Stop opposite the medical shop under the street light."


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
        self.last_mile(3)
        ready = self.until(third, "READY_FOR_RIDER")
        self.assertTrue(ready["cache_hit"])
        self.assertNotIn("DIRECTIONS_REQUESTED", self.event_types(ready))
        self.act("deliver", order=3)
        fourth = session(4, False)
        self.last_mile(4)
        self.assertFalse(self.requested(fourth)["cache_hit"])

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

    # --- Last mile ---

    def last_mile(self, order=1, rider="r1"):
        self.assertEqual(self.act("pickup", rider, order).status_code, 200)
        self.assertEqual(self.act("jump", rider, order, remaining=200).status_code, 200)

    def poll(self, check):
        for _ in range(100):
            if result := check():
                return result
            time.sleep(0.03)
        self.fail("Timed out")

    def until(self, url, status):
        def check():
            session = self.client.get(url).json()
            return session if session["status"] == status else None

        return self.poll(check)

    @staticmethod
    def event_types(session):
        return [event["event_type"] for event in session["events"]]

    def requested(self, url):
        def check():
            session = self.client.get(url).json()
            return session if "DIRECTIONS_REQUESTED" in self.event_types(session) else None

        return self.poll(check)

    def accept(self, order=1, rider="r1", **kwargs):
        self.place(**kwargs)
        sid = self.act("accept", rider, order).json()["session"]
        return "/api/sessions/" + sid

    def test_rides_to_the_restaurant_first(self):
        self.place()
        drop = self.orders()[0]
        self.act("accept")
        order = self.orders()[0]
        shop = SHOPS["dosa"]["point"]
        self.assertAlmostEqual(order["path"][-1][0], shop[0], 3)
        self.assertAlmostEqual(order["path"][-1][1], shop[1], 3)
        # Being near the restaurant is not the last mile, and GPS measures to the restaurant.
        self.act("jump", remaining=0)
        self.act("gps", point=shop)
        self.assertEqual(self.orders()[0]["gps"]["remaining"], 0)
        self.assertNotIn("last_mile", self.orders()[0])
        self.act("pickup")
        order = self.orders()[0]
        self.assertEqual(order["path"], drop["path"])
        self.assertEqual(order["offset"], 0)
        self.assertGreater(order["gps"]["remaining"], 1000)

    def test_last_mile_starts_once_and_asks_customer(self):
        url = self.accept()
        self.act("pickup")
        self.assertNotIn("LAST_MILE_STARTED", self.event_types(self.client.get(url).json()))
        self.act("jump", remaining=500)
        self.assertNotIn("last_mile", self.orders()[0])
        self.act("jump", remaining=200)
        session = self.requested(url)
        self.assertEqual(session["status"], "CREATED")
        self.act("jump", remaining=0)
        self.act("reset")
        self.act("jump", remaining=200)
        events = self.event_types(self.client.get(url).json())
        self.assertEqual(events.count("LAST_MILE_STARTED"), 1)
        self.assertEqual(events.count("DIRECTIONS_REQUESTED"), 1)
        self.assertEqual([e[0] for e in self.orders()[0]["events"]].count("lastmile"), 1)

    def test_consented_delivery_calls_once_on_accept(self):
        url = self.accept(phone="+91 90000 00077", call_consent=True)
        self.assertNotIn("phone", self.orders()[0])
        session = self.until(url, "READY_FOR_RIDER")
        self.assertNotIn("customer_phone", session)
        self.assertIsNone(session["driver_call_phone"])
        self.assertEqual(self.event_types(session).count("CALL_ATTEMPTED"), 1)
        self.act("pickup")
        self.act("jump", remaining=200)
        self.assertEqual(self.event_types(self.client.get(url).json()).count("CALL_ATTEMPTED"), 1)

    def test_moving_simulation_triggers_without_a_request_and_waits(self):
        url = self.accept()
        self.act("pickup")
        with patch("services.delivery.METRES_PER_SECOND", 100000):
            self.act("play")
            self.poll(lambda: self.orders()[0].get("last_mile"))
        order = self.orders()[0]
        self.assertTrue(order["held"])
        self.assertIsNone(order["started"])
        self.requested(url)
        self.client.post(url + "/simulate-call", data={"transcript": DIRECTIONS})
        self.client.post(url + "/start")
        order = self.orders()[0]
        self.assertFalse(order["held"])
        self.assertIsNotNone(order["started"])

    def test_gps_needs_a_fresh_accurate_fix(self):
        self.accept()
        self.act("pickup")
        self.act("gps", point=PIN, accuracy=900)
        self.assertNotIn("last_mile", self.orders()[0])
        self.act("gps", point=[PIN[0] + 0.0025, PIN[1]], accuracy=10)  # About 278 m away.
        self.assertNotIn("last_mile", self.orders()[0])
        self.act("gps", point=[PIN[0] + 0.0015, PIN[1]], accuracy=10)  # About 167 m away.
        self.assertIn("last_mile", self.orders()[0])

    def test_manual_start_and_early_directions(self):
        url = self.accept()
        self.assertEqual(self.act("activate").status_code, 409)
        self.client.post(url + "/simulate-call", data={"transcript": DIRECTIONS})
        self.act("pickup")
        self.assertEqual(self.act("activate", "r2").status_code, 409)
        self.assertEqual(self.act("activate").status_code, 200)
        self.assertIn("last_mile", self.orders()[0])
        session = self.until(url, "READY_FOR_RIDER")
        self.assertNotIn("DIRECTIONS_REQUESTED", self.event_types(session))

    def test_drop_beside_restaurant_starts_at_pickup(self):
        shop = SHOPS["dosa"]["point"]
        with patch("services.delivery.httpx.AsyncClient.get", side_effect=ValueError):
            self.accept(pin=[shop[0] + 0.001, shop[1]])
        self.act("pickup")
        self.assertIn("last_mile", self.orders()[0])

    def test_same_address_text_elsewhere_is_not_reused(self):
        url = self.accept(reuse=True)
        self.client.post(url + "/simulate-call", data={"transcript": DIRECTIONS})
        self.act("pickup")
        self.act("deliver")
        with patch("services.delivery.httpx.AsyncClient.get", side_effect=ValueError):
            url = self.accept(order=2, reuse=True, pin=[13.05, 80.22])
        self.last_mile(2)
        self.assertFalse(self.requested(url)["cache_hit"])

    def test_wrong_address_forgets_saved_directions(self):
        url = self.accept(reuse=True)
        self.client.post(url + "/simulate-call", data={"transcript": DIRECTIONS})
        self.act("pickup")
        self.assertEqual(self.act("fail", reason="address").status_code, 200)
        url = self.accept(order=2, reuse=True)
        self.last_mile(2)
        self.assertFalse(self.requested(url)["cache_hit"])

    # --- Orders that do not end in a delivery ---

    def test_release_returns_order_to_the_queue(self):
        url = self.accept()
        before = self.orders()[0]
        self.assertEqual(self.act("release", "r2").status_code, 409)
        self.assertEqual(self.act("release").status_code, 200)
        order = self.orders()[0]
        self.assertEqual((order["state"], order["rider"], order["session"]), ("placed", None, None))
        self.assertEqual([e[0] for e in order["events"]], ["placed"])
        self.assertEqual(order["path"], before["drop"]["path"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.act("accept", "r2").status_code, 200)
        self.act("pickup", "r2")
        self.assertEqual(self.act("release", "r2").status_code, 409)

    def test_cancel_only_before_pickup(self):
        self.place()
        self.assertEqual(self.act("cancel", None).status_code, 200)
        self.assertEqual(self.orders()[0]["state"], "cancelled")
        self.assertEqual(self.act("accept").status_code, 409)
        url = self.accept(2)
        self.assertEqual(self.act("cancel", order=2).status_code, 200)
        self.assertEqual(self.client.get(url).json()["status"], "CLOSED")
        self.accept(3)  # The rider is free again.
        self.act("pickup", order=3)
        self.assertEqual(self.act("cancel", order=3).status_code, 409)

    def test_failed_delivery(self):
        url = self.accept()
        self.act("pickup")
        self.assertEqual(self.act("fail").status_code, 409)
        self.assertEqual(self.act("fail", "r2", reason="other").status_code, 409)
        self.assertEqual(self.act("fail", reason="unreachable").status_code, 200)
        order = self.orders()[0]
        self.assertEqual((order["state"], order["reason"]), ("failed", "unreachable"))
        self.assertEqual(self.act("rate", rating=1).status_code, 409)
        self.assertEqual(self.act("deliver").status_code, 409)
        response = self.client.post(url + "/simulate-call", data={"transcript": DIRECTIONS})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get("/api/metrics").json()["deliveries_navigated"], 0)
        self.accept(2)

    def test_checkout_retry_places_one_order(self):
        first = self.place(key="abc").json()
        self.assertEqual(self.place(key="abc").json(), first)
        self.assertNotEqual(self.place(key="def").json(), first)
        self.assertEqual(len(self.orders()), 2)
