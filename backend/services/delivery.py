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
from config import BASE_DIR
from models import Language, SessionCreate, ShortText

PIN = [13.0321, 80.2701]
ROADS = json.loads((BASE_DIR / "data/chennai.json").read_text())
FEE = 32
SHOPS = {
    "dosa": dict(
        name="Mylai Tiffin Club",
        area="Alwarpet",
        style="South Indian",
        stars=4.8,
        menu={"Ghee roast dosa": 115, "Podi idli": 85, "Filter coffee": 45},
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
        min_length=1, max_length=3
    )
    customer: ShortText
    address: ShortText
    language: Language
    pin: tuple[
        Annotated[float, Field(ge=12.9, le=13.2)], Annotated[float, Field(ge=80.1, le=80.32)]
    ]
    reuse: bool = False


class Action(BaseModel):
    action: Literal[
        "assign", "accept", "pickup", "play", "pause", "reset", "jump", "gps", "deliver", "rate"
    ]
    rider: str | None = None
    speed: Literal[1, 5, 10] = 1
    remaining: Literal[500, 200, 0] = 500
    rating: int | None = Field(default=None, ge=1, le=5, strict=True)
    point: (
        tuple[Annotated[float, Field(ge=-90, le=90)], Annotated[float, Field(ge=-180, le=180)]]
        | None
    ) = None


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


# Static example for the idle dashboard. It never enters the order or session tables.
PREVIEW = dict(restaurant="burger", pin=PIN, **track(ROADS["burger"]))


async def checkout(data):
    shop = SHOPS.get(data.restaurant)
    if not shop or data.items.keys() - shop["menu"].keys():
        raise HTTPException(422, "Pick dishes from one restaurant.")
    if distance(shop["point"], data.pin) < 50:
        raise HTTPException(422, "Choose a drop at least 50 m from the restaurant.")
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
        events=[["placed", db.now()]],
    )
    with db.connect() as con:
        return con.execute(
            "INSERT INTO deliveries(payload) VALUES (?)", (json.dumps(payload),)
        ).lastrowid


def unpack(row):
    return json.loads(row["payload"]) | {k: row[k] for k in row.keys() if k != "payload"}


def snapshot():
    with db.connect() as con:
        con.execute("BEGIN")
        riders = [dict(r) for r in con.execute("SELECT * FROM drivers")]
        orders = [
            unpack(row)
            for row in con.execute(
                """
            SELECT d.*, s.status AS voice, s.help_requested AS help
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
    )


def require(condition, message="This order has changed. Check its current status."):
    if not condition:
        raise HTTPException(409, message)


def available(con, rider):
    return not con.execute(
        "SELECT 1 FROM deliveries WHERE rider=? AND state!='delivered'", (rider,)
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


def simulate(order, command):
    now = time.time()
    if order["started"]:
        elapsed = max(0, now - order["started"])
        order["offset"] = min(order["length"], order["offset"] + elapsed * order["speed"] * 8)
    order.update(started=None, gps=None)
    if command.action == "play":
        order.update(started=now, speed=command.speed)
    elif command.action == "reset":
        order.update(offset=0, speed=1)
    elif command.action == "jump":
        order["offset"] = max(0, order["length"] - command.remaining)
    elif command.action == "gps":
        require(command.point, "Location required.")
        order["gps"] = dict(
            point=command.point, remaining=distance(command.point, order["pin"]), at=now
        )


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
                session = db.insert_session(
                    con,
                    SessionCreate(
                        order_id=f"GG-{order_id:04}",
                        customer_name=data["customer"],
                        customer_phone="+91 90000 00001",
                        customer_language=data["language"],
                        rider_name=driver["name"],
                        rider_language=driver["language"],
                        raw_address=data["address"],
                    ),
                )
        elif cmd.action == "pickup":
            require(state == "accepted" and cmd.rider == rider)
            state = "enroute"
        elif cmd.action == "rate":
            require(state == "delivered" and cmd.rating and "rating" not in data)
            data["rating"] = cmd.rating
        else:
            require(state == "enroute")
            if cmd.action == "deliver":
                require(cmd.rider == rider)
                voice = con.execute(
                    "SELECT status FROM sessions WHERE id=?", (session,)
                ).fetchone()[0]
                require(
                    voice not in ("CALLING_CUSTOMER", "EXTRACTING_LANDMARKS", "TRANSLATING_CUES"),
                    "Wait for voice processing to finish.",
                )
                finish(con, row)
                return session
            if cmd.action == "gps":
                require(cmd.rider == rider)
            simulate(data, cmd)
        if state != row["state"]:
            data["events"].append([state, db.now()])
        con.execute(
            "UPDATE deliveries SET state=?,rider=?,session=?,payload=? WHERE id=?",
            (state, rider, session, json.dumps(data), order_id),
        )
        return session


def finish(con, row):
    data = json.loads(row["payload"])
    data.update(offset=data["length"], started=None, gps=None)
    data["events"].append(["delivered", db.now()])
    con.execute(
        "UPDATE deliveries SET state='delivered',payload=? WHERE id=?",
        (json.dumps(data), row["id"]),
    )
    stamp = db.now()
    con.execute(
        """UPDATE sessions SET status='COMPLETED',completed_at=?,updated_at=?,
                help_requested=0,revision=revision+1 WHERE id=?""",
        (stamp, stamp, row["session"]),
    )
    con.execute(
        "INSERT INTO events(session_id,event_type,detail,created_at) VALUES (?, 'DELIVERED','{}',?)",
        (row["session"], stamp),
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
