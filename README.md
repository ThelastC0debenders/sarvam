# GaliGuide

GaliGuide is a last-mile delivery voice navigation agent. It replaces the 8-minute call between a lost rider and a customer with one automated call that asks for landmarks, then speaks three short cues to the rider in their own language.

**Status:** demo MVP. Speech-to-text, landmark extraction, translation, text-to-speech and phone calls are all mocked. No external API is called and no API key is needed.

## How it works

1. Dispatch creates a delivery session.
2. The voice agent calls the customer, who describes the way in everyday, code-mixed speech.
3. The pipeline extracts 3 landmarks, turns each into a cue of 10 words or fewer, translates the cues and prepares audio.
4. The rider hears one cue at a time and can move on, repeat it, ask for help or mark the order delivered.

If the customer gives fewer than 3 usable landmarks, generic cues fill the gaps and the session is flagged for another call.

Supported languages: Hindi, Tamil, English, Telugu, Kannada and Malayalam.

## Run locally

You need Python 3.11 or later and Node.js 20.19.0+ or 22.12.0+.

Backend, in one terminal:

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/uvicorn main:app --reload --port 8000
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and click **Hinglish apartment** to run a full demo delivery. API docs are at http://localhost:8000/docs.

Cues are spoken with the browser's built-in voices. If the device has no voice for the rider's language, the English cue is spoken instead and the screen says so.

## Views

| View | Purpose |
| --- | --- |
| Dispatch | Create a delivery or run a demo, watch each pipeline stage live, inspect its JSON |
| Customer call | Simulate the call with typed directions, a preset or a `.wav`/`.mp3` file |
| Rider earbud | One large cue at a time, spoken automatically |
| Sessions & metrics | Past sessions, minutes saved, repeat rate and languages |

In mock mode an uploaded recording is not transcribed: it returns a sample transcript in the customer's language.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/sessions` | Create a session |
| GET | `/api/sessions` | List sessions |
| GET | `/api/sessions/{id}` | Get a session with its cues, trace and events |
| POST | `/api/sessions/{id}/simulate-call` | Run the pipeline. Multipart form with `transcript` or `audio` |
| POST | `/api/sessions/{id}/start` | Start navigation |
| GET | `/api/sessions/{id}/current-cue` | Get the current cue |
| POST | `/api/sessions/{id}/next` | Move to the next cue |
| POST | `/api/sessions/{id}/repeat` | Repeat the current cue |
| POST | `/api/sessions/{id}/clarify` | Call the customer again and replace the current cue |
| POST | `/api/sessions/{id}/complete` | Mark as delivered |
| GET | `/api/metrics` | Dashboard metrics |
| GET | `/api/scenarios` | Demo scenarios |
| GET | `/health` | Health check |
| WS | `/ws/sessions/{id}` | Live session updates |

Session states: `CREATED` → `CALLING_CUSTOMER` → `EXTRACTING_LANDMARKS` → `TRANSLATING_CUES` → `READY_FOR_RIDER` → `NAVIGATING` → `COMPLETED`

## Configuration

Set these in `backend/.env`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `USE_MOCK_SARVAM` | `true` | Use the mock adapters |
| `SARVAM_API_KEY` | empty | Not used until the real adapters are written |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Origin allowed by CORS |
| `DATABASE_PATH` | `galiguide.db` | SQLite file, relative to `backend/` |
| `MOCK_LATENCY_SECONDS` | `0.4` | Delay in each mock adapter |
| `CONFIDENCE_THRESHOLD` | `0.8` | Sessions below this are flagged for another call |
| `BASELINE_CALL_SECONDS` | `480` | Call length used to work out minutes saved |

## Connecting Sarvam AI

Each adapter in `backend/services/` has a typed input and output, and a `TODO` with the endpoint and payload that replace the mock. The orchestrator does not need to change for the first four.

| Adapter | Sarvam service | Called through |
| --- | --- | --- |
| `stt.py` | Saaras v4 | `sarvamai` SDK |
| `llm.py` | Sarvam 105B Conversations | `sarvamai` SDK |
| `translate.py` | Mayura | `sarvamai` SDK |
| `tts.py` | Bulbul v4 Flash | `sarvamai` SDK |
| `voice_agent.py` | Voice Agents | HTTP, with the result sent to a webhook |

Setting `USE_MOCK_SARVAM=false` before an adapter is written returns a 501 error. Playing Bulbul audio also needs the change marked in `frontend/src/utils/speech.js`.

## Project structure

```
backend/
  main.py        App entrypoint, CORS, WebSocket
  config.py      Settings from .env
  models.py      Schemas and adapter contracts
  db.py          SQLite storage and metrics
  routes/        REST endpoints
  services/      Orchestrator and the five adapters
  utils/         Demo scenarios and mock vocabulary
frontend/src/
  App.jsx        Navigation and shared state
  api/           REST client
  hooks/         WebSocket with polling fallback
  utils/         Speech and language helpers
  components/    The four views
```

## Known limits

- The mock extractor matches keywords; it does not understand language.
- The regional-language text needs review by native speakers before real use.
- There is no authentication, and customer names and phone numbers are stored unencrypted. Run it locally only.
