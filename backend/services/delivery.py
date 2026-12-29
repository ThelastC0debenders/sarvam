"""Local delivery simulator. The browser interpolates between server clock anchors."""

import asyncio
import json
import math
import time
from typing import Annotated, Literal

import httpx
from fastapi import HTTPException, WebSocket
from pydantic import BaseModel, Field

import db
from config import BASE_DIR, settings
from models import Language, SessionCreate, ShortText

PIN = [13.0321, 80.2701]
ROADS = json.loads((BASE_DIR / "data/chennai.json").read_text())
FEE = 32
METRES_PER_SECOND = 8  # Simulated riding speed at 1x.
GPS_STALE_SECONDS = 20
DONE = ("delivered", "failed", "cancelled")
VOICE_BUSY = ("CALLING_CUSTOMER", "EXTRACTING_LANDMARKS", "TRANSLATING_CUES")
SHOPS = {
    "dosa": dict(
        name="Mylai Tiffin Club",
        area="Alwarpet",
        style="South Indian",
        stars=4.8,
        menu={"Masala dosa": 180, "Ghee roast dosa": 115, "Podi idli": 85, "Filter coffee": 45},
    ),
    "curry": dict(
        name="Marina Masala",
        area="Royapettah",
        style="North Indian",
        stars=4.7,
        menu={"Paneer butter masala": 225, "Dal tadka": 145, "Garlic naan": 65},
    ),
    "pizza": dict(
        name="Oven Street",
        area="Thousand Lights",
        style="Pizza",
        stars=4.6,
        menu={"Classic margherita": 249, "Garden pizza": 279, "Garlic bread": 110},
    ),
    "burger": dict(
        name="Bun & Co.",
        area="Nandanam",
        style="Burgers",
        stars=4.5,
        menu={"Smoky paneer burger": 179, "Chicken burger": 199, "Masala fries": 90},
    ),
}
for key, shop in SHOPS.items():
    shop["point"] = ROADS[key][0]

listeners: set[WebSocket] = set()


async def notify():
    # Only send invalidations. Reconnecting clients fetch the same snapshot.
    async def send(ws):
        try:
            await asyncio.wait_for(ws.send_text("changed"), 1)
        except (TimeoutError, RuntimeError, OSError):
            listeners.discard(ws)

    await asyncio.gather(*(send(ws) for ws in list(listeners)))


class Checkout(BaseModel):
    restaurant: str
    items: dict[str, Annotated[int, Field(strict=True, ge=1, le=10)]] = Field(
        min_length=1, max_length=10
    )
    customer: ShortText
    phone: str = Field(default="", max_length=32)
    call_consent: bool = False
    address: ShortText
    language: Language
    pin: tuple[
        Annotated[float, Field(ge=12.9, le=13.2)], Annotated[float, Field(ge=80.1, le=80.32)]
    ]
    reuse: bool = False
    # Made by the browser for each checkout, so a retry cannot place the order twice.
    key: str | None = Field(default=None, max_length=64)


class Action(BaseModel):
    action: Literal[
        "assign", "accept", "release", "pickup", "play", "pause", "reset", "jump", "gps",
        "activate", "deliver", "fail", "cancel", "rate",
    ]
    rider: str | None = None
    speed: Literal[1, 5, 10] = 1
    remaining: Literal[500, 200, 0] = 500
    rating: int | None = Field(default=None, ge=1, le=5, strict=True)
    point: (
        tuple[Annotated[float, Field(ge=-90, le=90)], Annotated[float, Field(ge=-180, le=180)]]
        | None
    ) = None
    # Metres, as reported by the phone.
    accuracy: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    reason: Literal["unreachable", "address", "refused", "vehicle", "other"] | None = None


def distance(a, b):
    lat, lon = map(math.radians, a)
    y, x = map(math.radians, b)
    return 6371000 * math.hypot(y - lat, (x - lon) * math.cos((y + lat) / 2))


async def route(key, pin):
    if list(pin) == PIN:
        return ROADS[key], "OSRM"
    lat, lon = SHOPS[key]["point"]
    url = f"https://router.project-osrm.org/route/v1/driving/{lon},{lat};{pin[1]},{pin[0]}"
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.get(url, params={"overview": "full", "geometries": "geojson"})
            coords = response.raise_for_status().json()["routes"][0]["geometry"]["coordinates"]
            if len(coords) >= 2:
                return [p[::-1] for p in coords], "OSRM"
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        pass
    return [[lat, lon], list(pin)], "Direct estimate"


def track(path):
    metres = [0]
    for a, b in zip(path, path[1:]):
        metres.append(round(metres[-1] + distance(a, b), 2))
    return dict(path=path, metres=metres, length=metres[-1])


# Riders start from one fictional waiting point, with the road routes saved in the data file.
APPROACH = {
    key: dict(**track(path), source="OSRM") for key, path in ROADS["approach"].items()
}

# Static example for the idle dashboard. It never enters the order or session tables.
PREVIEW = dict(restaurant="burger", pin=PIN, **track(ROADS["burger"]))


def find_checkout(key, con=None):
    if not key:
        return None
    if con is None:
        with db.connect() as con:
            return find_checkout(key, con)
    row = con.execute(
        "SELECT id FROM deliveries WHERE json_extract(payload,'$.key')=?", (key,)
    ).fetchone()
    return row and row["id"]


async def checkout(data):
    from services.contact import reachable_number

    data.phone = data.phone.strip() if data.call_consent else ""
    if data.call_consent and not reachable_number(data.phone):
        raise HTTPException(422, "Enter a reachable phone number with country code to consent to calls.")
    shop = SHOPS.get(data.restaurant)
    if not shop or data.items.keys() - shop["menu"].keys():
        raise HTTPException(422, "Pick dishes from one restaurant.")
    if distance(shop["point"], data.pin) < 50:
        raise HTTPException(422, "Choose a drop at least 50 m from the restaurant.")
    if existing := find_checkout(data.key):
        return existing
    total = FEE + sum(shop["menu"][k] * v for k, v in data.items.items())
    path, source = await route(data.restaurant, data.pin)
    payload = data.model_dump(mode="json") | dict(
        total=total,
        **track(path),
        source=source,
        offset=0,
        started=None,
        speed=1,
        gps=None,
        due=time.time() + settings.delivery_promise_minutes * 60,
        events=[["placed", db.now()]],
    )
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        # The first attempt may have finished while this one was fetching its route.
        return find_checkout(data.key, con) or con.execute(
            "INSERT INTO deliveries(payload) VALUES (?)", (json.dumps(payload),)
        ).lastrowid


def unpack(row):
    payload = json.loads(row["payload"])
    payload.pop("phone", None)
    return payload | {k: row[k] for k in row.keys() if k != "payload"}


def snapshot():
    with db.connect() as con:
        con.execute("BEGIN")
        riders = [dict(r) for r in con.execute("SELECT * FROM drivers")]
        orders = [
            unpack(row)
            for row in con.execute(
                """
            SELECT d.*, s.status AS voice, s.help_requested AS help, s.cache_hit,
                s.clarify_count, s.directions_started_at, s.cues_ready_at,
                (SELECT MIN(created_at) FROM events e
                    WHERE e.session_id=s.id AND e.event_type='NAVIGATION_STARTED') AS guided_at
            FROM deliveries d LEFT JOIN sessions s ON d.session=s.id ORDER BY d.id DESC
        """
            )
        ]
    return dict(
        orders=orders,
        riders=riders,
        shops=SHOPS,
        pin=PIN,
        fee=FEE,
        clock=time.time(),
        preview=PREVIEW,
        limits=dict(
            radius=settings.activation_radius_m,
            assign=settings.assign_alert_seconds,
            request=settings.request_alert_seconds,
            stale=GPS_STALE_SECONDS,
        ),
    )


def require(condition, message="This order has changed. Check its current status."):
    if not condition:
        raise HTTPException(409, message)


def available(con, rider):
    return not con.execute(
        f"SELECT 1 FROM deliveries WHERE rider=? AND state NOT IN {DONE}", (rider,)
    ).fetchone()


def set_driver(rider, online, language):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        require(
            available(con, rider),
            "Finish the current job before changing availability or language.",
        )
        if not con.execute(
            "UPDATE drivers SET online=?, language=? WHERE id=?", (online, language, rider)
        ).rowcount:
            raise HTTPException(404, "Unknown rider.")


def travelled(order, now):
    """Metres covered on the current leg by the simulated rider."""
    if not order["started"]:
        return order["offset"]
    elapsed = max(0, now - order["started"])
    return min(order["length"], order["offset"] + elapsed * order["speed"] * METRES_PER_SECOND)


def point_at(order, offset):
    path, metres = order["path"], order["metres"]
    for a, b, start, end in zip(path, path[1:], metres, metres[1:]):
        if offset <= end:
            part = (offset - start) / ((end - start) or 1)
            return [x + (y - x) * part for x, y in zip(a, b)]
    return path[-1]


def simulate(order, command, target):
    now = time.time()
    order.update(offset=travelled(order, now), started=None, gps=None, held=False)
    if command.action == "play":
        order.update(started=now, speed=command.speed)
    elif command.action == "reset":
        order.update(offset=0, speed=1)
    elif command.action == "jump":
        order["offset"] = max(0, order["length"] - command.remaining)
    elif command.action == "gps":
        require(command.point, "Location required.")
        order["gps"] = dict(
            point=command.point,
            remaining=distance(command.point, target),
            accuracy=command.accuracy,
            at=now,
        )


def require_voice_idle(con, session):
    row = con.execute("SELECT status FROM sessions WHERE id=?", (session,)).fetchone()
    require(not row or row["status"] not in VOICE_BUSY, "Wait for voice processing to finish.")


def change(order_id, cmd):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM deliveries WHERE id=?", (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Order not found.")
        data = json.loads(row["payload"])
        state, rider, session = row["state"], row["rider"], row["session"]
        if cmd.action in ("assign", "accept"):
            require(
                state == "placed"
                or (state == "assigned" and cmd.action == "accept" and rider == cmd.rider)
            )
            driver = con.execute(
                "SELECT * FROM drivers WHERE id=? AND online=1", (cmd.rider,)
            ).fetchone()
            require(
                driver and (rider or available(con, cmd.rider)), "Choose an available online rider."
            )
            rider = cmd.rider
            state = "assigned"
            if cmd.action == "accept":
                state = "accepted"
                # First ride to the restaurant. Pickup restores the route to the customer.
                data["drop"] = {k: data[k] for k in ("path", "metres", "length", "source")}
                data.update(APPROACH[data["restaurant"]], offset=0, started=None, gps=None)
                session = db.insert_session(
                    con,
                    SessionCreate(
                        order_id=f"GG-{order_id:04}",
                        customer_name=data["customer"],
                        customer_phone=data.get("phone") or "+91 90000 00001",
                call_consent=data.get("call_consent", False),
                        customer_language=data["language"],
                        rider_name=driver["name"],
                        rider_language=driver["language"],
                        raw_address=data["address"],
                    ),
                )
        elif cmd.action == "release":
            require(state in ("assigned", "accepted") and cmd.rider == rider)
            require_voice_idle(con, session)
            state, rider, session = "placed", None, None
            data.update(data.pop("drop", {}), offset=0, started=None, gps=None, held=False)
            data.update(
                events=data["events"][:1], queued=db.now(), releases=data.get("releases", 0) + 1
            )
        elif cmd.action == "pickup":
            require(state == "accepted" and cmd.rider == rider)
            state = "enroute"
            data.update(data.pop("drop", {}), offset=0, started=None, held=False)
            if data["gps"]:
                data["gps"]["remaining"] = distance(data["gps"]["point"], data["pin"])
        elif cmd.action == "rate":
            require(state == "delivered" and cmd.rating and "rating" not in data)
            data["rating"] = cmd.rating
        elif cmd.action == "cancel":
            require(
                state in ("placed", "assigned", "accepted"),
                "This order can no longer be cancelled. The rider has already collected it.",
            )
            require_voice_idle(con, session)
            finish(con, row, "cancelled")
            return session
        elif cmd.action == "fail":
            require(state in ("accepted", "enroute") and cmd.rider == rider)
            require(cmd.reason, "Choose what went wrong.")
            require_voice_idle(con, session)
            finish(con, row, "failed", cmd.reason)
            return session
        elif cmd.action == "deliver":
            require(state == "enroute" and cmd.rider == rider)
            require_voice_idle(con, session)
            finish(con, row)
            return session
        elif cmd.action == "activate":
            require(state == "enroute" and cmd.rider == rider)
            data["activate"] = True  # claim_due starts it.
        else:
            require(state in ("accepted", "enroute"))
            if cmd.action == "gps":
                require(cmd.rider == rider)
            to_shop = state == "accepted"
            simulate(data, cmd, SHOPS[data["restaurant"]]["point"] if to_shop else data["pin"])
        if state != row["state"] and state != "placed":
            data["events"].append([state, db.now()])
        con.execute(
            "UPDATE deliveries SET state=?,rider=?,session=?,payload=? WHERE id=?",
            (state, rider, session, json.dumps(data), order_id),
        )
        if row["session"] and not session:
            # The released rider's session. The next rider gets one in their own language.
            con.execute("DELETE FROM sessions WHERE id=?", (row["session"],))
        return session


def in_last_mile(order, now):
    """Whether the rider is within the activation radius of the drop-off."""
    radius = settings.activation_radius_m
    if order.get("activate"):
        return True
    if gps := order["gps"]:
        # An old or vague fix could start guidance on the wrong street.
        return (
            now - gps["at"] <= GPS_STALE_SECONDS
            and (gps.get("accuracy") or 0) <= radius
            and gps["remaining"] <= radius
        )
    offset = travelled(order, now)
    # A route can end on a road further than the radius from the pin, so arrival counts too.
    return (
        order["length"] - offset <= radius + 0.5
        or distance(point_at(order, offset), order["pin"]) <= radius
    )


def claim_due():
    """Mark every rider who has reached the last mile, once each. Returns their sessions."""
    now = time.time()
    query = """SELECT * FROM deliveries WHERE state='enroute'
        AND json_extract(payload,'$.last_mile') IS NULL"""
    with db.connect() as con:
        # Usually nobody is due, so look before taking the write lock.
        if not any(in_last_mile(json.loads(row["payload"]), now) for row in con.execute(query)):
            return []
    claimed = []
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        for row in con.execute(query).fetchall():
            data = json.loads(row["payload"])
            if not in_last_mile(data, now):
                continue
            stamp = db.now()
            # A real rider would wait here, so the simulated one does until guidance starts.
            held = bool(data["started"])
            data.update(offset=travelled(data, now), started=None, held=held, last_mile=stamp)
            data["events"].append(["lastmile", stamp])
            con.execute(
                "UPDATE deliveries SET payload=? WHERE id=?", (json.dumps(data), row["id"])
            )
            claimed.append(row["session"])
    return claimed


def resume_held(session_id):
    """Move the simulated rider again once voice guidance starts."""
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT * FROM deliveries WHERE session=? AND state='enroute'", (session_id,)
        ).fetchone()
        data = json.loads(row["payload"]) if row else {}
        if data.get("held"):
            data.update(held=False, started=time.time(), speed=1)
            con.execute(
                "UPDATE deliveries SET payload=? WHERE id=?", (json.dumps(data), row["id"])
            )


def finish(con, row, state="delivered", reason=None):
    data = json.loads(row["payload"])
    delivered = state == "delivered"
    offset = data["length"] if delivered else travelled(data, time.time())
    data.update(offset=offset, started=None, gps=None, held=False, reason=reason)
    stamp = db.now()
    data["events"].append([state, stamp])
    con.execute(
        "UPDATE deliveries SET state=?,payload=? WHERE id=?",
        (state, json.dumps(data), row["id"]),
    )
    if not row["session"]:
        return
    con.execute(
        """UPDATE sessions SET status=?,completed_at=?,updated_at=?,
                help_requested=0,revision=revision+1 WHERE id=?""",
        ("COMPLETED" if delivered else "CLOSED", stamp, stamp, row["session"]),
    )
    con.execute(
        "INSERT INTO events(session_id,event_type,detail,created_at) VALUES (?,?,?,?)",
        (
            row["session"],
            state.upper(),
            json.dumps({"reason": reason} if reason else {}),
            stamp,
        ),
    )


def finish_linked(session_id):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM deliveries WHERE session=?", (session_id,)).fetchone()
        if not row:
            return False
        require(row["state"] == "enroute", "Pick up this delivery first.")
        finish(con, row)
        return True
