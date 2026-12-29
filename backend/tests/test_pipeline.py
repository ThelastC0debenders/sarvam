"""Run the real SDK against an in-memory HTTP transport. No API key, network or phone needed."""

import asyncio
import base64
from datetime import datetime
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
from services.contact import international
from services.light import IST, period_at
from services.names import lock_names, restore_names
from services.translate import (
    WrongInstruction,
    check_directions,
    check_not_negative,
    check_tamil_cue,
    colour_warnings,
    translate_cues,
)
from services.voice_agent import receive_outcome
from services.sarvam import SarvamError
from services.route_draft import missing_entry_details, parse_draft
from models import CallOutcome, Language
from utils.mock_data import CUE_TEMPLATES, SCENARIOS
from utils.prompts import NIGHT_HINTS, NOISY_QUESTIONS


def wav_bytes():
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(3200))
    return data.getvalue()


def kannada(text):
    """A stand-in translation that keeps the words the direction checks look for."""
    for english, native in {"second": "ಎರಡನೇ", "left": "ಎಡ", "right": "ಬಲ"}.items():
        text = text.replace(english, native)
    return "ಕನ್ನಡ " + text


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

    def test_entry_details_must_reach_the_arrival_cue(self):
        said = "Take the second left. Tell house number 42 to the security."
        self.assertFalse(missing_entry_details(
            said, "Stop at the gate. Say house number 42 to the security guard."
        ))
        self.assertTrue(missing_entry_details(said, "Stop at house number 42"))
        self.assertTrue(missing_entry_details(said, "Stop at the security guard"))
        self.assertFalse(missing_entry_details("Go past the security office.", "Stop at the gate"))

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


class Helpers(unittest.TestCase):
    def test_sides_and_turn_numbers_must_survive_translation(self):
        cue = "Take the second left"
        for language, right, flipped, wrong_turn in (
            (Language.KANNADA, "ಎರಡನೇ ಎಡ ತಿರುವು ತೆಗೆದುಕೊಳ್ಳಿ", "ಎರಡನೇ ಬಲ ತಿರುವು ತೆಗೆದುಕೊಳ್ಳಿ", "ಮೂರನೇ ಎಡ ತಿರುವು ತೆಗೆದುಕೊಳ್ಳಿ"),
            (Language.HINDI, "दूसरा बायाँ मोड़ लें", "दूसरा दायाँ मोड़ लें", "तीसरा बायाँ मोड़ लें"),
            (Language.TELUGU, "రెండవ ఎడమ మలుపు తీసుకోండి", "రెండవ కుడి మలుపు తీసుకోండి", "మూడవ ఎడమ మలుపు తీసుకోండి"),
            (Language.MALAYALAM, "രണ്ടാമത്തെ ഇടത്തോട്ട് തിരിയുക", "രണ്ടാമത്തെ വലത്തോട്ട് തിരിയുക", "മൂന്നാമത്തെ ഇടത്തോട്ട് തിരിയുക"),
        ):
            with self.subTest(language=language):
                check_directions(cue, right, language)
                for wrong in (flipped, wrong_turn, "Take the second left"):
                    with self.assertRaises(WrongInstruction):
                        check_directions(cue, wrong, language)

    def test_direction_words_in_everyday_forms(self):
        for language, cue, text in (
            (Language.HINDI, "Turn left at the temple", "मंदिर से बाईं ओर मुड़ें"),
            (Language.HINDI, "Turn left at the temple", "मंदिर से बाएं मुड़िए"),
            (Language.HINDI, "Turn right at the temple", "मंदिर से दाहिने मुड़ें"),
            (Language.HINDI, "Turn right at the temple", "मंदिर से राइट लीजिए"),
            (Language.HINDI, "Go past the bypass", "बाईपास के आगे जाएँ"),
            (Language.KANNADA, "Stop at blue gate on right", "ಬಲಗಡೆ ಇರುವ ನೀಲಿ ಗೇಟ್ ಬಳಿ ನಿಲ್ಲಿ"),
            (Language.KANNADA, "Turn left at the shop", "ಅಂಗಡಿ ಬಳಿ ಲೆಫ್ಟ್ ತಗೊಳ್ಳಿ"),
            (Language.KANNADA, "Stop near the bulb", "ಬಲ್ಬ್ ಹತ್ತಿರ ನಿಲ್ಲಿ"),
            (Language.TELUGU, "Turn right at the bank", "బ్యాంకు దగ్గర కుడివైపు తిరగండి"),
            (Language.MALAYALAM, "Turn right at the bank", "ബാങ്കിന്റെ അടുത്ത് വലതുവശത്തേക്ക് തിരിയുക"),
            (Language.KANNADA, "Stop right behind the fountain", "ಕಾರಂಜಿ ಹಿಂದೆ ನಿಲ್ಲಿ"),
        ):
            with self.subTest(text=text):
                check_directions(cue, text, language)
        with self.assertRaises(WrongInstruction):  # A side nobody mentioned.
            check_directions("Stop at the blue gate", "ಬಲಗಡೆ ನೀಲಿ ಗೇಟ್ ಬಳಿ ನಿಲ್ಲಿ", Language.KANNADA)

    def test_demo_cues_pass_the_direction_checks(self):
        for template in CUE_TEMPLATES.values():
            for language in Language:
                with self.subTest(language=language, cue=template[Language.ENGLISH]):
                    check_directions(template[Language.ENGLISH], template[language], language)

    def test_names_are_locked_and_restored(self):
        for cue, locked in {
            "Turn left at Apollo Pharmacy": "Turn left at 7001",
            "Pass Ganesh Mandir and Apollo Pharmacy": "Pass 7001 and 7002",
            "Stop at Gate A on right": "Stop at 7001 on right",
            "Turn left at the red gate": "Turn left at the red gate",
            "TAKE THE SECOND LEFT": "TAKE THE SECOND LEFT",
            "Stop at Block 7001": "Stop at 7002",
        }.items():
            with self.subTest(cue=cue):
                text, names = lock_names(cue)
                self.assertEqual(text, locked)
                self.assertEqual(restore_names(text, names), cue)

    def test_missing_colour_is_flagged(self):
        self.assertFalse(colour_warnings("Stop at blue gate", "ನೀಲಿ ಗೇಟ್ ಬಳಿ ನಿಲ್ಲಿ", Language.KANNADA))
        self.assertFalse(colour_warnings("Stop at white gate", "सफ़ेद गेट पर रुकें", Language.HINDI))
        self.assertTrue(colour_warnings("Stop at blue gate", "ಕೆಂಪು ಗೇಟ್ ಬಳಿ ನಿಲ್ಲಿ", Language.KANNADA))

    def test_night_runs_from_half_past_six_to_six(self):
        for clock, light in (("05:59", "night"), ("06:00", "day"), ("18:29", "day"), ("18:30", "night")):
            hour, minute = map(int, clock.split(":"))
            moment = datetime(2026, 12, 27, hour, minute, tzinfo=IST)
            self.assertEqual(period_at(moment), light, clock)

    def test_phone_numbers(self):
        for phone in ("+91 90000-00077", "090000 00077", "9000000077", "919000000077"):
            self.assertEqual(international(phone), "+919000000077")
        self.assertIsNone(international("12345678"))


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
                light_mode="day",
                min_snr_db=8,
                voice_agent_api_key="calls-only",
                voice_agent_org_id="org",
                voice_agent_workspace_id="space",
                voice_agent_app_id="agent",
                voice_agent_app_version=1,
                voice_agent_connection_id="line",
                voice_agent_phone_number="+918000000000",
                public_base_url="https://example.test",
                call_retry_seconds=0,
                call_timeout_seconds=5,
            )
        )
        self.calls = []
        self.outcomes = iter(())
        self.kannada = kannada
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
        if path.endswith("/outbounds"):
            self.assertEqual(request.headers["x-api-key"], "calls-only")
            call = json.loads(request.content)
            self.calls.append(call)
            outcome = next(self.outcomes)
            if outcome:
                token = call["webhook_config"]["url"].rsplit("/", 1)[1]
                self.assertTrue(receive_outcome(token, CallOutcome(**outcome)))
            return httpx.Response(200, json={"attempt_id": "attempt"})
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
            if data["source_language_code"] == "kn-IN" and data["target_language_code"] == "hi-IN":
                return httpx.Response(200, json={
                    "source_language_code": "kn-IN", "translated_text": "मंदिर के बाद कौन सी गली?"
                })
            self.assertEqual(data["target_language_code"], "kn-IN")
            return httpx.Response(
                200,
                json={"source_language_code": "en-IN", "translated_text": self.kannada(data["input"])},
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
        self.steps[0]["cue"] = (
            "From the bus stop go straight on past the green medical shop and the big yellow temple"
        )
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

    def record(self, name="directions.webm", **extra):
        files = {"audio": (name, b"fixture", "application/octet-stream")}
        return self.api.post(self.path + "/simulate-call", files=files, data=extra)

    def dial(self, *outcomes, **changes):
        """Call a customer. Each outcome is a webhook payload, or None if none arrives."""
        self.path = self.create(**{"customer_phone": "+91 90000 00077", "call_consent": True} | changes)["path"]
        self.outcomes = iter(outcomes)
        response = self.api.post(self.path + "/call")
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["status"], "CALLING_CUSTOMER")
        return self.api.get(self.path).json()

    def test_missed_calls_retry_once_then_ask_for_a_voice_note(self):
        silent = {"status": "connected", "duration": 4, "interaction_transcript": [
            {"role": "agent", "en_text": "Hello"}
        ]}
        missed = self.dial({"status": "busy"}, silent)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[0]["user_config"], {"user_phone_number": "+919000000077"})
        self.assertEqual(missed["status"], "AWAITING_VOICE_NOTE")
        statuses = [a["status"] for a in missed["trace"]["CALLING"]["output"]["attempts"]]
        self.assertEqual(statuses, ["busy", "no_answer"])
        self.assertTrue(
            missed["voice_note"]["whatsapp_url"].startswith("https://wa.me/919000000077?text=")
        )
        self.assertEqual(self.api.post(self.path + "/start").status_code, 409)
        reply = self.record("PTT-20261227.ogg").json()
        self.assertEqual(reply["status"], "AWAITING_CONFIRMATION")
        self.assertIsNone(reply["voice_note"])
        self.assertEqual(reply["trace"]["CALLING"]["output"], {"source": "voice_note"})

    def test_answered_retry_publishes_cues(self):
        turns = [
            {"role": "agent", "en_text": "Where should the rider start?"},
            {"role": "user", "en_text": TRANSCRIPT},
        ]
        ready = self.dial(
            {"status": "no_answer"},
            {"status": "connected", "duration": 31.6, "interaction_transcript": turns},
        )
        self.assertEqual(ready["status"], "READY_FOR_RIDER")
        self.assertEqual((ready["transcript"], ready["call_duration_seconds"]), (TRANSCRIPT, 32))
        self.assertEqual(len(ready["cues"]), 3)

    def test_call_keeps_the_english_cue_when_translation_fails(self):
        turns = [{"role": "user", "en_text": TRANSCRIPT}]
        with patch("services.translate.check_directions", side_effect=WrongInstruction("bad")):
            ready = self.dial(
                {"status": "connected", "duration": 20, "interaction_transcript": turns}
            )
        self.assertEqual(ready["status"], "READY_FOR_RIDER")
        self.assertEqual([c["text"] for c in ready["cues"]], [c["english_text"] for c in ready["cues"]])

    def test_doubt_call_runs_once_then_exposes_driver_phone(self):
        initial_turns = [
            {"role": "agent", "en_text": "Where should the rider start?"},
            {"role": "user", "en_text": TRANSCRIPT},
        ]
        ready = self.dial(
            {"status": "connected", "duration": 20, "interaction_transcript": initial_turns},
        )
        self.assertEqual(ready["status"], "READY_FOR_RIDER")
        self.assertIsNone(ready["driver_call_phone"])

        doubt_turns = [
            {"role": "agent", "en_text": "Which lane after the temple?"},
            {"role": "user", "en_text": "Take the second left after the temple to the blue gate"},
        ]
        self.outcomes = iter([{"status": "connected", "duration": 15, "interaction_transcript": doubt_turns}])
        res = self.api.post(
            self.path + "/doubt-call",
            files={"audio": ("doubt.webm", b"fixture", "application/octet-stream")},
        )
        self.assertEqual(res.status_code, 202, res.text)
        updated = self.api.get(self.path).json()
        self.assertEqual(updated["status"], "READY_FOR_RIDER")
        self.assertEqual(updated["clarify_count"], 1)
        self.assertEqual(updated["driver_call_phone"], "+919000000077")
        # The answer joins the cue the rider was on. The other cues stay as they were.
        self.assertIn(doubt_turns[1]["en_text"], updated["cues"][0]["english_text"])
        self.assertEqual(updated["cues"][1:], ready["cues"][1:])

        second = self.api.post(
            self.path + "/doubt-call",
            files={"audio": ("doubt2.webm", b"fixture", "application/octet-stream")},
        )
        self.assertEqual(second.status_code, 409)

    def test_unknown_outcome_is_never_redialled(self):
        settings.call_timeout_seconds = 0.01
        self.assertEqual(self.dial(None)["status"], "AWAITING_VOICE_NOTE")
        self.assertEqual(len(self.calls), 1)

    def test_open_question_survives_missed_calls(self):
        self.path = self.create(customer_phone="+91 90000 00077", call_consent=True)["path"]
        self.question, self.steps = "Kaunsi left?", []
        self.submit("Green medical")
        self.outcomes = iter(({"status": "failed"}, {"status": "failed"}))
        self.api.post(self.path + "/call")
        opening = self.calls[0]["app_config"]["app_overrides"]["initial_bot_message"]
        self.assertEqual(opening, "Kaunsi left?")
        missed = self.api.get(self.path).json()
        self.assertIn("Kaunsi left?", missed["voice_note"]["message"])
        self.question, self.steps = "", STEPS
        reply = self.record("reply.ogg", reply_to=missed["revision"]).json()
        self.assertTrue(reply["transcript"].startswith("Green medical\n"))

    def test_call_requires_consent(self):
        self.path = self.create(customer_phone="+91 90000 00077", call_consent=False)["path"]
        self.assertEqual(self.api.post(self.path + "/call").status_code, 409)
        self.assertFalse(self.calls)

    def test_calls_that_must_not_be_placed(self):
        self.assertEqual(self.api.post(self.path + "/call").status_code, 409)  # Sample number.
        self.path = self.create(customer_phone="+91 90000 00077", call_consent=True)["path"]
        settings.public_base_url = ""
        self.assertEqual(self.api.post(self.path + "/call").status_code, 409)
        self.assertFalse(self.calls)
        stray = self.api.post("/api/webhooks/calls/guess", json={"status": "connected"})
        self.assertEqual(stray.status_code, 404)

    def test_mock_customer_who_does_not_answer(self):
        settings.use_mock_sarvam = True
        scenario = next(s for s in SCENARIOS if s.dial)
        self.path = self.create(**scenario.session.model_dump(mode="json"))["path"]
        self.api.post(self.path + "/call")
        missed = self.api.get(self.path).json()
        self.assertEqual(missed["status"], "AWAITING_VOICE_NOTE")
        self.assertIsNone(missed["voice_note"]["whatsapp_url"])
        self.assertEqual(self.record("reply.ogg").json()["status"], "READY_FOR_RIDER")
        self.assertFalse(self.paths)

    def test_noise_asks_for_the_missing_part_then_offers_a_voice_note(self):
        settings.use_mock_sarvam = True
        first = self.record(snr_db=3).json()
        self.assertEqual(first["follow_up_question"], NOISY_QUESTIONS[Language.HINDI])
        self.assertEqual((first["noisy_recordings"], first["voice_note"]), (1, None))
        second = self.record(snr_db=3, reply_to=first["revision"]).json()
        self.assertEqual(second["status"], "NEEDS_CLARIFICATION")
        self.assertTrue(second["voice_note"]["message"])
        ready = self.submit("Go straight past the ATM. Turn left at the temple. Stop near the blue gate.")
        self.assertEqual(ready.json()["status"], "READY_FOR_RIDER")
        self.assertEqual(ready.json()["noisy_recordings"], 0)

    def test_noise_and_night_reach_the_extractor(self):
        self.record(snr_db=30)
        self.assertNotIn("background noise", self.prompts[-1])
        self.assertNotIn("It is dark", self.prompts[-1])
        settings.light_mode = "night"
        self.record(snr_db=3)
        self.assertIn("background noise", self.prompts[-1])
        self.assertIn("It is dark", self.prompts[-1])
        self.assertEqual(self.record(snr_db="nan").status_code, 422)

    def test_silent_recordings_count_as_noisy(self):
        self.spoken = ""
        for count in (1, 2):
            self.assertEqual(self.record().status_code, 502)
            session = self.api.get(self.path).json()
            self.assertEqual((session["status"], session["noisy_recordings"]), ("CREATED", count))
        self.assertTrue(session["voice_note"])

    def test_day_and_night_routes_are_cached_apart(self):
        self.confirm(self.submit().json())
        settings.light_mode = "night"
        night = self.create()
        self.assertEqual((night["cache_hit"], night["light"]), (False, "night"))
        self.path = night["path"]
        self.confirm(self.submit().json())
        self.assertTrue(self.create()["cache_hit"])
        settings.light_mode = "day"
        self.assertTrue(self.create()["cache_hit"])
        self.api.post(self.path + "/clarify")  # One failure removes both.
        self.assertFalse(self.create()["cache_hit"])

    def test_mock_asks_for_a_lit_landmark_after_dark(self):
        settings.use_mock_sarvam, settings.light_mode = True, "night"
        dark = self.submit(SCENARIOS[0].transcript).json()
        self.assertEqual(dark["follow_up_question"], NIGHT_HINTS[Language.HINDI])
        lit = self.submit("ATM ke paas", reply_to=dark["revision"]).json()
        self.assertEqual(lit["status"], "READY_FOR_RIDER")
        self.assertTrue(self.create()["cache_hit"])

    def test_names_survive_translation_or_are_flagged(self):
        self.steps[0].update(name="Apollo Pharmacy", cue="From bus stop pass Apollo Pharmacy")
        route = self.confirm(self.submit().json()).json()
        self.assertIn("Apollo Pharmacy", route["cues"][0]["text"])
        self.assertNotIn("7001", route["cues"][0]["text"])
        self.kannada = lambda text: kannada(text).replace("7001", "")
        route = self.confirm(self.submit().json()).json()
        self.assertEqual(route["status"], "READY_FOR_RIDER")
        self.assertIn("Apollo Pharmacy", route["trace"]["TRANSLATION"]["output"]["warnings"][0])

    def test_flipped_turn_is_retried_then_blocked(self):
        draft = self.submit().json()
        self.kannada = lambda text: kannada(text).replace("ಎಡ", "ಬಲ")
        blocked = self.confirm(draft)
        self.assertEqual(blocked.status_code, 502)
        self.assertIn("left", blocked.json()["detail"])
        self.assertEqual(self.paths.count("/text-to-speech"), 0)
        restored = self.api.get(self.path).json()
        self.assertEqual((restored["status"], restored["cues"]), ("AWAITING_CONFIRMATION", []))
        # Only the first wording is wrong, so the second is used.
        self.kannada = lambda text: kannada(text).replace(
            "ಎಡ", "ಎಡ" if "Please" in text else "ಬಲ"
        )
        route = self.confirm(restored).json()
        self.assertEqual(route["status"], "READY_FOR_RIDER")
        self.assertIn("ಎಡ", route["cues"][1]["text"])

    def test_old_cache_is_tagged_by_the_time_it_was_saved(self):
        with db.connect() as connection:
            connection.execute("DROP TABLE landmark_cache")
            connection.execute(
                "CREATE TABLE landmark_cache (building_name TEXT NOT NULL, pin_code TEXT NOT NULL, "
                "provider TEXT NOT NULL, cues TEXT NOT NULL, original_language TEXT NOT NULL, "
                "confidence REAL NOT NULL, hit_count INTEGER NOT NULL DEFAULT 0, "
                "cached_at TEXT NOT NULL, PRIMARY KEY (building_name, pin_code, provider))"
            )
            for name, saved in (("noon", "06:30"), ("evening", "15:30")):  # UTC
                connection.execute(
                    "INSERT INTO landmark_cache VALUES (?, '', 'sarvam', '[]', 'hi-IN', 1, 4, ?)",
                    (name, f"2026-12-26T{saved}:00+00:00"),
                )
        db.init_db()
        db.init_db()
        self.assertEqual(db.get_cached_route("noon", "", "sarvam", "day")["hit_count"], 4)
        self.assertIsNone(db.get_cached_route("noon", "", "sarvam", "night"))
        self.assertTrue(db.get_cached_route("evening", "", "sarvam", "night"))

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
