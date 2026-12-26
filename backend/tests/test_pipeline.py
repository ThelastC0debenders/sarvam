"""Run the real SDK against an in-memory HTTP transport. No API key, network or phone needed."""

import asyncio
import base64
import io
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import httpx
from fastapi.testclient import TestClient

from config import settings
from main import app
from services.translate import check_tamil_cue, translate_cues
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
                start=dict(
                    name="bus stop", action="PASS", evidence="பஸ் ஸ்டாப்", cue="Pass the bus stop"
                ),
                next=dict(
                    name="lane",
                    action="LEFT",
                    evidence="இரண்டாவது லெஃப்ட் எடுங்க",
                    cue="Take the second left",
                ),
                arrival=dict(
                    name="gate",
                    action="STOP",
                    evidence="வலது பக்கம் நீல கேட்",
                    cue="Stop at blue gate on right",
                ),
                confidence=1,
                question="",
                readback=text,
            )
        )
        draft = parse_draft(content, text, Language.TAMIL)
        self.assertEqual(draft.landmarks[1].turn_number, 2)
        self.assertEqual(draft.landmarks[2].destination_side, "RIGHT")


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
        self.enterContext(
            patch(
                "services.sarvam.httpx.AsyncClient",
                side_effect=self.http_factory(httpx.AsyncClient),
            )
        )
        self.api = self.enterContext(TestClient(app))
        data = SCENARIOS[0].session.model_dump(mode="json")
        data["rider_language"] = "kn-IN"
        self.path = "/api/sessions/" + self.api.post("/api/sessions", json=data).json()["id"]

    def http_factory(self, cls):
        return lambda **kw: cls(transport=httpx.MockTransport(self.respond), **kw)

    def respond(self, request):
        path = request.url.path
        self.paths.append(path)
        self.assertEqual(request.headers["api-subscription-key"], "test-only")
        if path == "/speech-to-text":
            self.assertIn(b"codemix", request.content)
            self.assertIn(b"saaras:v4", request.content)
            return httpx.Response(200, json={"transcript": TRANSCRIPT, "language_code": "hi-IN"})
        data = json.loads(request.content)
        if path == "/v2/chat/completions":
            self.assertTrue(data["response_format"]["json_schema"]["strict"])
            result = dict(
                start=self.steps[0] if self.steps else STEPS[0],
                next=self.steps[1] if self.steps else STEPS[1],
                arrival=self.steps[2] if self.steps else STEPS[2],
                confidence=0.95,
                question=self.question,
                readback="Green medical ke baad doosri left. Right pe blue gate.",
            )
            for key in ("start", "next", "arrival"):
                result[key] = {
                    k: v
                    for k, v in result[key].items()
                    if k not in ("turn_number", "destination_side")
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
