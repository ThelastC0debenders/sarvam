"""Run the real SDK against an in-memory HTTP transport. No API key, network or phone needed."""

import asyncio
import base64
import io
import json
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import httpx
from fastapi.testclient import TestClient

from config import settings
import db
from main import app
from services.commands import parse_command
from services.translate import (
    WrongInstruction,
    check_not_negative,
    check_tamil_cue,
    translate_cues,
)
from services.sarvam import SarvamError
from services.route_draft import parse_draft
from models import Language
from utils.mock_data import SCENARIOS


def wav_bytes():
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(3200))
    return data.getvalue()


TRANSCRIPT = "Bus stop se green medical cross karo. First nahi, second left. Right pe blue gate."
STEPS = [
    dict(
        name="green medical",
        action="PASS",
        turn_number=None,
        destination_side=None,
        evidence="Bus stop se green medical cross karo",
        cue="From bus stop pass green medical",
    ),
    dict(
        name="second lane",
        action="LEFT",
        turn_number=2,
        destination_side=None,
        evidence="First nahi, second left",
        cue="Take the second left",
    ),
    dict(
        name="blue gate",
        action="STOP",
        turn_number=None,
        destination_side="RIGHT",
        evidence="Right pe blue gate",
        cue="Stop at blue gate on right",
    ),
]


class DirectionChecks(unittest.TestCase):
    def test_tamil_polarity_and_relation(self):
        check_tamil_cue("From the bus stop turn left", "பேருந்து நிலையத்திலிருந்து இடதுபுறம் திரும்பவும்.")
        check_tamil_cue("Stop opposite the medical shop", "மருத்துவ கடையின் எதிரில் நிறுத்துங்கள்.")
        check_tamil_cue("Go straight past the temple", "கோயிலைக் கடந்து நேராக தொடரவும்.")
        with self.assertRaises(SarvamError):
            check_tamil_cue("Stop opposite the medical shop", "மெடிகல் ஷாப்-க்கு எதிரா நிற்காதீங்க")
        with self.assertRaises(SarvamError):
            check_tamil_cue("Go straight past the temple", "கோயிலின் வழியாக நேராகச் செல்லுங்கள்.")

    def test_tamil_ordinal_and_gate_side(self):
        text = "பஸ் ஸ்டாப். இரண்டாவது லெஃப்ட் எடுங்க. வலது பக்கம் நீல கேட்."
        content = json.dumps(
            dict(
                start=dict(name="bus stop", action="PASS", evidence="பஸ் ஸ்டாப்"),
                next=dict(
                    name="lane",
                    action="LEFT",
                    evidence="இரண்டாவது லெஃப்ட் எடுங்க",
                ),
                arrival=dict(
                    name="gate",
                    action="STOP",
                    evidence="வலது பக்கம் நீல கேட்",
                ),
                cues=["Pass the bus stop", "Take the second left", "Stop at blue gate on right"],
                confidence=1,
                is_ambiguous=False,
                follow_up_question="",
                readback=text,
            )
        )
        draft = parse_draft(content, text, Language.TAMIL)
        self.assertEqual(draft.landmarks[1].turn_number, 2)
        self.assertEqual(draft.landmarks[2].destination_side, "RIGHT")

    def test_negative_translation_is_blocked(self):
        for language, wrong, right in (
            (Language.HINDI, "मेडिकल शॉप के ऑपोज़िट मत रुकना", "मेडिकल शॉप के सामने रुकिए"),
            (Language.HINDI, "मेडिकल शॉप के ऑपोज़िट रुकना बंद करो", "गेट पर रुक जाइए"),
            (Language.KANNADA, "ಆಪೊಸಿಟ್ ನಿಂತುಕೊಂಡು ಹೋಗ್ಬೇಡಿ", "ಮೆಡಿಕಲ್ ಶಾಪ್ ಎದುರು ನಿಲ್ಲಿ"),
            (Language.TELUGU, "ఇక్కడ ఆపకండి", "ఇక్కడ ఆపండి"),
            (Language.MALAYALAM, "ഇവിടെ നിർത്തരുത്", "ഇവിടെ നിർത്തുക"),
        ):
            with self.subTest(language=language):
                check_not_negative(right, language)
                with self.assertRaises(WrongInstruction):
                    check_not_negative(wrong, language)

    def test_right_behind_is_not_a_side(self):
        text = "Turn right at the cabin. Go past the clubhouse. We are right behind the fountain."
        content = dict(
            start=dict(name="cabin", action="RIGHT", evidence="Turn right at the cabin"),
            next=dict(name="clubhouse", action="PASS", evidence="Go past the clubhouse"),
            arrival=dict(name="fountain", action="STOP", evidence="right behind the fountain"),
            cues=["Turn right at the cabin", "Go past the clubhouse", "Stop behind the fountain"],
            is_ambiguous=False,
            follow_up_question="",
            readback=text,
            confidence=1,
        )
        draft = parse_draft(json.dumps(content), text, Language.ENGLISH)
        self.assertIsNone(draft.landmarks[2].destination_side)


class Pipeline(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(
            patch.multiple(
                settings,
                database_path=folder + "/test.db",
                use_mock_sarvam=False,
                mock_latency_seconds=0,
                sarvam_api_key="test-only",
            )
        )
        self.steps = [step.copy() for step in STEPS]
        self.question = ""
        self.fail_audio = False
        self.bad_json = False
        self.paths = []
        self.prompts = []
        self.spoken = TRANSCRIPT
        self.enterContext(
            patch(
                "services.sarvam.httpx.AsyncClient",
                side_effect=self.http_factory(httpx.AsyncClient),
            )
        )
        self.api = self.enterContext(TestClient(app))
        data = SCENARIOS[0].session.model_dump(mode="json")
        data["rider_language"] = "kn-IN"
        self.data = data
        self.path = self.create()["path"]

    def create(self, **changes):
        response = self.api.post("/api/sessions", json=self.data | changes)
        self.assertEqual(response.status_code, 201, response.text)
        session = response.json()
        return session | {"path": "/api/sessions/" + session["id"]}

    def navigate(self):
        self.confirm(self.submit().json())
        return self.api.post(self.path + "/start").json()

    def http_factory(self, cls):
        return lambda **kw: cls(transport=httpx.MockTransport(self.respond), **kw)

    def respond(self, request):
        path = request.url.path
        self.paths.append(path)
        self.assertEqual(request.headers["api-subscription-key"], "test-only")
        if path == "/speech-to-text":
            self.assertIn(b"codemix", request.content)
            self.assertIn(b"saaras:v4", request.content)
            return httpx.Response(200, json={"transcript": self.spoken, "language_code": "hi-IN"})
        data = json.loads(request.content)
        if path == "/v2/chat/completions":
            self.assertTrue(data["response_format"]["json_schema"]["strict"])
            result = dict(
                start=self.steps[0] if self.steps else STEPS[0],
                next=self.steps[1] if self.steps else STEPS[1],
                arrival=self.steps[2] if self.steps else STEPS[2],
                confidence=0.95,
                is_ambiguous=bool(self.question),
                follow_up_question=self.question,
                readback="Green medical ke baad doosri left. Right pe blue gate.",
            )
            result["cues"] = [result[key]["cue"] for key in ("start", "next", "arrival")]
            if self.question and not self.steps:
                result["cues"] = []
            self.prompts.append(data["messages"][0]["content"])
            for key in ("start", "next", "arrival"):
                result[key] = {
                    k: v
                    for k, v in result[key].items()
                    if k not in ("turn_number", "destination_side", "cue")
                }
            message = dict(role="assistant", content="{" if self.bad_json else json.dumps(result))
            return httpx.Response(
                200,
                json=dict(
                    id="test",
                    created=123,
                    model=data["model"],
                    choices=[dict(index=0, finish_reason="stop", message=message)],
                ),
            )
        if path == "/translate":
            if data["target_language_code"] == "ta-IN":
                self.tamil_inputs.append(data["input"])
                return httpx.Response(200, json={
                    "source_language_code": "en-IN", "translated_text": next(self.tamil_results)
                })
            self.assertEqual(data["target_language_code"], "kn-IN")
            return httpx.Response(
                200,
                json={"source_language_code": "en-IN", "translated_text": "ಕನ್ನಡ " + data["input"]},
            )
        self.assertEqual(path, "/text-to-speech")
        self.assertEqual(data["speaker"], "chaitra_kn_conversation")
        clip = "bad-data" if self.fail_audio else base64.b64encode(wav_bytes()).decode()
        return httpx.Response(200, json={"audios": [clip]})

    def submit(self, text=TRANSCRIPT, **extra):
        return self.api.post(self.path + "/simulate-call", data={"transcript": text, **extra})

    def confirm(self, draft):
        return self.api.post(self.path + "/confirm", json={"revision": draft["revision"]})

    def test_missing_tamil_stop_retries_once_and_checks_new_translation(self):
        cue = "stop opposite the medical shop"
        complete = "மருத்துவ கடையின் எதிரில் நிறுத்துங்கள்."
        for retry in (complete, "மருத்துவ கடையின் எதிரில்", "மருத்துவ கடையின் எதிரில் நிற்காதீங்க"):
            with self.subTest(retry=retry):
                self.tamil_inputs = []
                self.tamil_results = iter(["மருத்துவ கடையின் எதிரில்", retry])
                translation = translate_cues([cue], Language.TAMIL)
                if retry == complete:
                    self.assertEqual(asyncio.run(translation).translated_cues, [complete])
                else:
                    with self.assertRaises(SarvamError):
                        asyncio.run(translation)
                self.assertEqual(self.tamil_inputs, [
                    "Stop opposite the medical shop.", "Please stop opposite the medical shop."
                ])

    def test_audio_review_confirm_play(self):
        response = self.api.post(
            self.path + "/simulate-call",
            files={"audio": ("directions.webm", b"fixture", "audio/webm")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        draft = response.json()
        self.assertEqual(draft["status"], "AWAITING_CONFIRMATION")
        self.assertEqual(self.paths, ["/speech-to-text", "/v2/chat/completions"])
        self.assertEqual(self.api.post(self.path + "/start").status_code, 409)
        confirmed = self.confirm(draft)
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        route = confirmed.json()
        self.assertEqual(route["status"], "READY_FOR_RIDER")
        self.assertEqual(route["cues"][1]["english_text"], "Take the second left")
        self.assertEqual(route["landmarks"][2]["action"], "STOP")
        self.assertEqual(self.paths.count("/translate"), 3)
        self.assertEqual(self.paths.count("/text-to-speech"), 3)
        for cue in route["cues"]:
            self.assertNotIn("content", cue["audio"])
            self.assertEqual(self.api.get(cue["audio"]["audio_url"]).content, wav_bytes())
        self.assertEqual(self.confirm(draft).status_code, 409)
        self.assertEqual(self.api.post(self.path + "/start").json()["status"], "NAVIGATING")
        self.assertEqual(self.api.post(self.path + "/next").json()["current_cue_index"], 1)

    def test_clarification_and_stale_confirmation(self):
        self.question = "Kaunsi left?"
        self.steps = []
        incomplete = self.submit("Green medical").json()
        self.assertEqual(incomplete["status"], "NEEDS_CLARIFICATION")
        self.assertEqual(incomplete["cues"], [])
        self.assertEqual(self.confirm(incomplete).status_code, 409)
        self.question, self.steps = "", STEPS
        draft = self.submit(reply_to=incomplete["revision"]).json()
        self.assertIn("Green medical\n", draft["transcript"])
        updated = self.submit(reply_to=draft["revision"]).json()
        self.assertEqual(self.confirm(draft).status_code, 409)
        self.assertEqual(updated["status"], "AWAITING_CONFIRMATION")

    def test_turn_number_omitted_from_both_fields(self):
        self.steps[1].update(cue="Take the left", turn_number=None)
        draft = self.submit().json()
        self.assertEqual(draft["status"], "NEEDS_CLARIFICATION")
        self.assertEqual(draft["cues"], [])

    def test_gate_side_is_not_a_turn(self):
        self.steps[1].update(action="RIGHT", evidence="Right pe blue gate", cue="Turn right")
        self.assertEqual(self.submit().json()["status"], "NEEDS_CLARIFICATION")

    def test_untranslated_cue_is_not_published(self):
        self.steps[1]["cue"] = "Doosri left lena"
        self.assertEqual(self.submit().json()["status"], "NEEDS_CLARIFICATION")

    def test_overlong_cue_requests_clarification(self):
        self.steps[0]["cue"] = "From the bus stop go straight on past the green medical shop"
        self.assertEqual(self.submit().json()["status"], "NEEDS_CLARIFICATION")
        self.assertEqual(self.paths.count("/v2/chat/completions"), 2)

    def test_audio_failure_can_retry(self):
        draft = self.submit().json()
        self.fail_audio = True
        self.assertEqual(self.confirm(draft).status_code, 502)
        restored = self.api.get(self.path).json()
        self.assertEqual(restored["status"], "AWAITING_CONFIRMATION")
        self.assertFalse(restored["cues"])
        self.fail_audio = False
        self.assertEqual(self.confirm(restored).status_code, 200)

    def test_bad_json_returns_specific_error(self):
        self.bad_json = True
        response = self.submit()
        self.assertEqual(response.status_code, 502)
        self.assertIn("incomplete route", response.json()["detail"])
        self.assertEqual(self.paths.count("/v2/chat/completions"), 2)

    def test_missing_key(self):
        settings.sarvam_api_key = ""
        self.assertEqual(self.submit().status_code, 502)
        self.assertEqual(self.paths, [])

    def test_mock_mode(self):
        settings.use_mock_sarvam = True
        self.assertEqual(self.submit(TRANSCRIPT).json()["status"], "NEEDS_CLARIFICATION")
        self.assertEqual(
            self.submit(SCENARIOS[-1].transcript).json()["status"], "NEEDS_CLARIFICATION"
        )
        self.assertEqual(self.submit(SCENARIOS[0].transcript).json()["status"], "READY_FOR_RIDER")
        self.assertFalse(self.paths)

    def test_pushback_asks_only_once(self):
        self.question, self.steps = "Gate ka rang kya hai?", []
        first = self.submit("Mandir ke paas").json()
        self.assertEqual(first["follow_up_question"], self.question)
        self.assertEqual(first["pushback_count"], 1)
        second = self.submit("Bade ped ke baad", reply_to=first["revision"]).json()
        self.assertEqual(second["status"], "NEEDS_CLARIFICATION")
        self.assertIsNone(second["follow_up_question"])
        self.assertEqual(second["pushback_count"], 1)
        self.assertNotIn("Do not ask another", self.prompts[0])
        self.assertIn("Do not ask another", self.prompts[1])
        asked = [e for e in second["events"] if e["event_type"] == "FOLLOW_UP_ASKED"]
        self.assertEqual(len(asked), 1)

    def test_uncertain_complete_route_after_follow_up_needs_confirmation(self):
        self.question = "Kaunsi left?"
        first = self.submit().json()
        self.assertEqual(first["status"], "NEEDS_CLARIFICATION")
        second = self.submit("Second left", reply_to=first["revision"]).json()
        self.assertEqual(second["status"], "AWAITING_CONFIRMATION")
        self.assertTrue(second["trace"]["LANDMARK_EXTRACTION"]["output"]["is_ambiguous"])
        self.assertEqual(self.confirm(second).status_code, 200)
        self.assertFalse(self.create()["cache_hit"])  # Never cache an uncertain route.

    def test_cache_hit_skips_the_customer(self):
        draft = self.submit().json()
        self.assertFalse(self.create()["cache_hit"])  # Unconfirmed directions are not cached.
        self.confirm(draft)
        self.paths.clear()
        address = self.data["raw_address"]
        created = self.create(raw_address="  " + address.upper().replace(",", " ,"))
        self.assertTrue(created["cache_hit"])
        with self.api.websocket_connect("/ws/sessions/" + created["id"]) as socket:
            session = socket.receive_json()["session"]
        self.assertTrue(session["cache_hit"])
        self.assertEqual(session["status"], "READY_FOR_RIDER")
        self.assertEqual(session["call_duration_seconds"], 0)
        self.assertEqual(len(session["cues"]), 3)
        self.assertEqual(set(self.paths), {"/translate", "/text-to-speech"})
        with db.connect() as connection:
            row = dict(connection.execute("SELECT * FROM landmark_cache").fetchone())
        self.assertEqual((row["hit_count"], row["original_language"]), (1, "hi-IN"))
        self.assertNotIn("evidence", row["cues"])
        self.assertFalse(self.create(raw_address="Flat 303, " + address)["cache_hit"])
        settings.use_mock_sarvam = True
        self.assertFalse(self.create()["cache_hit"])  # Demo and live routes stay apart.

    def test_building_needs_a_pin_code_to_match_other_flats(self):
        place = {"building_name": "Shanti Apartments, Block A", "pin_code": "201309"}
        self.path = self.create(raw_address="Flat 1", **place)["path"]
        self.confirm(self.submit().json())
        self.assertTrue(self.create(raw_address="Flat 2", **place)["cache_hit"])
        self.assertFalse(self.create(raw_address="Flat 2", **place | {"pin_code": ""})["cache_hit"])
        self.assertFalse(
            self.create(raw_address="Flat 2", **place | {"pin_code": "560001"})["cache_hit"]
        )

    def test_failed_cached_route_falls_back_to_the_customer(self):
        self.confirm(self.submit().json())
        self.fail_audio = True
        path = self.create()["path"]
        session = self.api.get(path).json()
        self.assertEqual((session["status"], session["cache_hit"]), ("CREATED", False))
        self.fail_audio = False
        self.path = path
        self.assertEqual(self.submit().json()["status"], "AWAITING_CONFIRMATION")

    def test_help_pauses_alerts_and_forgets_the_route(self):
        self.navigate()
        with self.api.websocket_connect("/ws" + self.path.removeprefix("/api")) as socket:
            socket.receive_json()
            self.assertTrue(self.api.post(self.path + "/clarify").json()["help_requested"])
            self.assertTrue(socket.receive_json()["session"]["help_requested"])
        self.assertEqual(self.api.post(self.path + "/clarify").json()["clarify_count"], 1)
        self.assertEqual(self.api.post(self.path + "/next").status_code, 409)
        self.assertFalse(self.create()["cache_hit"])
        resumed = self.api.post(self.path + "/resume").json()
        self.assertEqual((resumed["help_requested"], resumed["current_cue_index"]), (False, 0))
        self.assertEqual(self.api.post(self.path + "/next").json()["current_cue_index"], 1)
        self.assertEqual(self.submit().status_code, 409)
        self.api.post(self.path + "/clarify")
        self.assertEqual(self.submit().json()["status"], "AWAITING_CONFIRMATION")

    def test_voice_command(self):
        clip = {"audio": ("command.wav", wav_bytes(), "audio/wav")}
        url = self.path + "/voice-command"
        self.assertEqual(self.api.post(url, files=clip).status_code, 409)
        self.navigate()
        for spoken, command in (("ಮುಂದೆ", "next"), ("Repeat.", "repeat"), ("", None)):
            self.spoken = spoken
            response = self.api.post(url, files=clip)
            self.assertEqual(response.json(), {"command": command}, response.text)
        # Recognition never moves the rider by itself.
        self.assertEqual(self.api.get(self.path).json()["current_cue_index"], 0)

    def test_mock_follow_up_and_help(self):
        settings.use_mock_sarvam = True
        vague = self.submit(SCENARIOS[-1].transcript).json()
        self.assertTrue(vague["follow_up_question"])
        again = self.submit("Bas paas mein hai", reply_to=vague["revision"]).json()
        self.assertIsNone(again["follow_up_question"])
        ready = self.submit(SCENARIOS[0].transcript, reply_to=again["revision"]).json()
        self.assertEqual(ready["status"], "READY_FOR_RIDER")
        self.assertTrue(self.create()["cache_hit"])
        helped = self.api.post(self.path + "/clarify").json()
        self.assertFalse(helped["help_requested"])
        self.assertTrue(helped["cues"][0]["clarified"])
        self.assertFalse(self.paths)

    def test_existing_database_gains_new_columns(self):
        with db.connect() as connection:
            for column in db.SESSION_COLUMNS:
                connection.execute(f"ALTER TABLE sessions DROP COLUMN {column}")
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("SELECT cache_hit FROM sessions")
        db.init_db()
        db.init_db()
        session = self.api.get(self.path).json()
        self.assertEqual((session["cache_hit"], session["pushback_count"]), (False, 0))


class Commands(unittest.TestCase):
    def test_commands(self):
        for text, command in {
            "Next": "next",
            "Passed it!": "next",
            "आगे": "next",
            "मुझे मदद चाहिए": "help",
            "Not here.": "help",
            "நெக்ஸ்ட்": "next",
            "ಮತ್ತೊಮ್ಮೆ": "repeat",
            "Haven't passed it": None,
            "aage nahi": None,
            "next or repeat": None,
            "the next shop on this road sells very good tea": None,
            "": None,
        }.items():
            with self.subTest(text=text):
                self.assertEqual(parse_command(text), command)
