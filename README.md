# GaliGuide

**Last-mile delivery voice guidance in the rider's language — built for the Sarvam Year-End Hackathon.**

[![Sarvam AI](https://img.shields.io/badge/Powered%20by-Sarvam%20AI-111111?style=flat-square)](https://www.sarvam.ai/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-009688?style=flat-square)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/Frontend-React%2019%20%2B%20Vite-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![Tests](https://img.shields.io/badge/Tests-69%20passing-2ea44f?style=flat-square)](#-test-locally)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

GaliGuide turns a customer's spoken or typed last-mile directions into **three short, verified audio cues** (`PASS`, `TURN`, `STOP`) in the delivery rider's preferred language. It accepts text and voice recordings in the browser, verifies turn numbers and gate sides before publishing, caches confirmed landmarks for repeat orders, and dials customers only when you configure Sarvam Voice Agents yourself. Use it locally with fictional orders.

---

## Demo

### 1. Delivery Operations & 200 m Last-Mile Trigger
![Operations Dashboard and Last-Mile Simulator](docs/screenshots/operations-demo.gif)
*Live dispatch queue, OSRM route simulation, automatic 200 m proximity trigger, and Tamil/English rider cues.*

### 2. Voice Studio & Hands-Free Rider Earbud
![Voice Studio Direction Extraction and Earbud Playback](docs/screenshots/voice-studio-demo.gif)
*Direction extraction, structured review, translation, and step-by-step earbud playback (`Next cue`, `Repeat`, `Help`).*

### Mobile & Dispatch Views
<img src="docs/screenshots/operations.png" width="74%" alt="Chennai route simulator with the three Tamil cues and English translations"> <img src="docs/screenshots/rider.png" width="19%" alt="Rider earbud controls with a Tamil arrival cue">

*Simulated Chennai delivery with mock voice enabled.*

---

## Why GaliGuide?

Map pins in dense neighbourhoods often land inside an apartment block or on the wrong side street. Riders end up calling customers repeatedly while balancing traffic and language barriers.

- **One explanation, zero repeat calls:** The customer explains the last 200 metres once in their own language (voice or text).
- **Guardrails before audio:** GaliGuide extracts structured steps, asks **at most one** clarifying question if a turn or gate is vague, locks local shop names during translation, and blocks flipped turn numbers or missing arrival details.
- **Hands-free for riders:** Plays three short WAV clips one at a time, with voice commands (`"next"`, `"repeat"`, `"help"`) across **6 languages**: Hindi, Tamil, English, Telugu, Kannada, and Malayalam.
- **Smart caching & fallbacks:** Confirmed routes are cached by address, pin (~110 m), and time of day (day vs. night lit-landmark mode). Noisy recordings or missed calls fall back cleanly to a voice-note request.

---

## Architecture & Sarvam AI Pipeline

```mermaid
flowchart LR
    A["Customer Voice / Text"] --> B["Saaras v4 (Code-Mix STT)"]
    B --> C["Sarvam 105B (Structured Extraction)"]
    C -->|"Vague or noisy"| D["1 Follow-Up Question / Confirm"]
    D --> C
    C -->|"3 verified steps"| E["Mayura (Translation + Name Lock)"]
    E -->|"Turn & side check"| F["Bulbul v4 Flash (3 WAV Clips)"]
    F --> G["Rider Earbud + Ops WebSocket"]
```

| Stage | Sarvam Service | Role |
| --- | --- | --- |
| Recording | **Saaras v4** | Code-mixed speech-to-text. Typed input skips this stage. |
| Draft | **Sarvam 105B** | Extracts ordered steps (`PASS`, `TURN`, `STOP`) with evidence, turn numbers, arrival side, and a readback or clarification. |
| Translation | **Mayura** | Translates English cues to the rider's selected language while locking local shop names. English output skips translation. |
| Playback | **Bulbul v4 Flash** | Generates three WAV clips after confirmation, stored separately from the WebSocket trace. |

---

## Run the Delivery Demo

GaliGuide has three separate apps on one backend: a dispatch dashboard for the laptop, and a customer app and a rider app for two phones. Start both servers using the setup below. For the Tamil example here, turn on Sarvam first, because mock mode cannot check a numbered turn such as "second left".

| App | Address | Who uses it |
| --- | --- | --- |
| Operations | [/operations](http://localhost:5174/operations) | Dispatch, on the laptop |
| Customer | [/customer](http://localhost:5174/customer) | Phone 1 |
| Rider | [/rider?id=r2](http://localhost:5174/rider?id=r2) | Phone 2 (`r2` is Meera S, who hears English) |
| Voice Studio | [/studio](http://localhost:5174/studio) | Standalone pipeline & metrics sandbox |

1. **Customer** — choose Mylai Tiffin Club, add a ₹180 masala dosa and check out. Keep the default pin and Tamil. Tick **Save my directions**.
2. **Rider** — accept, choose **Ride to the restaurant**, then **Confirm pickup** and **Ride to the customer**. Turn on **Voice commands** now if you want to say "next".
3. At 200 m GaliGuide starts by itself. The simulated rider waits, and the customer's phone asks for directions in Tamil.
4. **Customer** — record, type or choose **Use a sample**, then send and confirm.
   > Anna, bus stop la irundhu straight ah vaanga. Green medical shop thaandi second left edunga. Right side la blue gate irukkum.
5. **Rider** — the steps play in English. Say or tap **Next**, then mark delivered. The dashboard updates at once.
6. Order again to the same address. The saved directions are used and the customer is not asked.

### How the last mile starts

The server checks every rider once a second and after every update, so guidance starts once even if no dashboard is open. It starts when the rider is within `ACTIVATION_RADIUS_M` (200 by default) of the pin in a straight line, or has that much road left.

1. If directions were given early, they are used.
2. If not, saved directions for the same address, pin (within about 110 m) and time of day are used.
3. If there are none, the customer app asks for them. No phone is dialled.

| Rider mode | Behaviour |
| --- | --- |
| Simulation | Moves a virtual rider along the road route, labelled as simulated |
| Live GPS | Uses the phone's position. A fix older than 20 seconds, or vaguer than the radius, never starts guidance |

GPS starts the experience, but the rider still moves between steps by voice or button, because landmarks have no verified coordinates. A rider without GPS can choose **Start voice guidance now**.

### Delivery edge cases

| Situation | What happens |
| --- | --- |
| Rider declines, or cannot take an accepted order | The order returns to the queue for another rider |
| Customer cancels | Allowed until pickup |
| Delivery fails | Rider or dispatch records a reason. "Could not find the address" also deletes the saved directions |
| Customer does not answer in 60 seconds | Dispatch sees it under **Need assistance** |
| Nobody accepts in 2 minutes, GPS is lost, or the order passes `DELIVERY_PROMISE_MINUTES` | Dispatch sees it under **Need assistance** |
| Rider is lost | Guidance pauses, the saved directions are deleted and the customer is asked again |
| Rider marks delivered outside the radius | The app asks for confirmation first |
| Checkout is sent twice | One order is placed |
| Backend restarts | Apps reconnect, and an unanswered request stays on the customer’s screen |

### Use two real phones

Phones allow the microphone and GPS only over HTTPS. Run `make backend` and `make phones`, connect the phones to the same Wi-Fi or hotspot, and open the network address Vite prints with `/customer` or `/rider?id=r2`. Accept the browser's certificate warning, which appears because the certificate is made on your laptop. **There are no logins, so use a private network only.**

The menus, ratings, orders and riders are fictional. There is no payment, real dispatch or automatic call. This is a local sandbox with shared state and no account isolation, so use fictional addresses. Live GPS shares the latest position with all connected views until the rider switches it off or the order closes. With Sarvam on, the customer's name and directions are sent to Sarvam.

The preset routes use [OSRM](https://project-osrm.org/) road geometry with [OpenStreetMap data](https://www.openstreetmap.org/copyright), saved in the repo. New drop pins send coordinates to the public OSRM service and fall back to a labelled straight line on failure. Map tiles need internet access. The simulated rider moves at 8 m/s before speed adjustment. Menu photographs come from Unsplash: [dosa](https://images.unsplash.com/photo-1668236543090-82eba5ee5976), [curry](https://images.unsplash.com/photo-1585937421612-70a008356fbe), [pizza](https://images.unsplash.com/photo-1513104890138-7c749659a591) and [burger](https://images.unsplash.com/photo-1568901346375-23c9450c58cd).

---

## Try a standalone delivery in Voice Studio

1. In Sarvam API mode select **Tamil to English** or **English to Tamil** in Dispatch to process a sample immediately. To record your own directions, create a delivery or open **Try Hindi to Kannada** and select your languages.
2. In **Mock demo**, click **Process directions** to try the sample with browser speech. Mock recordings return preset text. To use your own speech, enable Sarvam below.
3. In **Sarvam API** mode, select **Record directions**, speak for up to 29 seconds, stop, review your recording and select **Process directions**. Microphone access requires localhost, loopback or HTTPS. You can also type or upload WAV, MP3, WebM, MP4, M4A or OGG (under 30 seconds, 10 MB maximum).
4. Answer the follow-up if the directions were vague. GaliGuide asks one question at most, then hands over to dispatch. Submit any corrections. Check the customer-language summary and the English steps, including the exact turn and entrance. Select **Confirm route and prepare audio**. The mock demo skips confirmation.
5. Open **Rider earbud**, press **Start** and use **Next cue** and **Repeat**. Verify the output with a native speaker in a stationary test. In Voice Studio the rider starts guidance by hand.

Example for the live pipeline:

> Bus stop se aao. Green medical shop cross karo. Pehli nahi, doosri left lena, chai ki dukaan ke paas. Right pe blue gate hai.

The last cue should identify the blue gate on the right as a stop. If a turn number disappears, correct the route before confirming.

---

## Rider commands

| Action | Key | Say (Sarvam mode) |
| --- | --- | --- |
| Next cue | `Space` | `"next"`, `"passed it"` |
| Repeat | `R` | `"repeat"` |
| Help | `H` | `"help"`, `"not here"` |

Select **Turn on voice commands** first. Short sounds are then sent to Saaras, which uses credits. The microphone ignores sound while a cue plays. Equivalent words in the six languages are in [backend/services/commands.py](backend/services/commands.py). Help pauses the rider and alerts Dispatch. Mock mode also replaces the cue after a simulated call.

---

## Guardrails & Fallbacks

| Problem | What GaliGuide does |
| --- | --- |
| Customer misses or rejects the call | Calls once more after 45 seconds, then shows a voice-note request in their language. Dispatch opens it in WhatsApp or SMS, presses send, and uploads the reply. |
| Vague directions | Asks one follow-up question. **Call customer with this question** opens the call with it. |
| Local shop names | Names are swapped for a number during translation and restored word for word. Dispatch sees a warning if a name or colour may have changed. |
| Wrong turn in translation | Checks left, right and turn numbers up to fifth (in Tamil, only "second"). Rewords a failed cue once, then blocks the route for dispatch to review. |
| Background noise | The browser measures each recording. A noisy one leads to a question about the missing part only. After two in a row, dispatch can ask for a voice note or pick quick landmarks. |
| After dark (18:30 to 06:00 in India) | Asks for something lit, such as an ATM board. Day and night routes are saved separately. |

To see these in mock mode, run **Customer does not answer**, or set `LIGHT_MODE=night`. The mock shortens the 45 seconds.

### Real calls

Calls are off by default. To turn them on, create an agent and phone line in [Sarvam Voice Agents](https://docs.sarvam.ai/voice-agents/quickstart) and fill in the `VOICE_AGENT_` values and `PUBLIC_BASE_URL` in `backend/.env`. Only call people who have agreed to it. The sample numbers are never dialled.

- Sarvam reports each outcome to `PUBLIC_BASE_URL/api/webhooks/calls/{token}`. The rest of the API has no login, so expose only `/api/webhooks/`.
- For noisy lines, set **Sound sensitivity** to Low and **Eagerness to respond** to Patient in the agent's [conversation settings](https://docs.sarvam.ai/voice-agents/build/conversation-settings). They cannot be set from this code.
- Sarvam returns call transcripts in English only. Voicemail has no status of its own, so a call in which the customer says nothing counts as missed.

### Cached landmarks

A confirmed route is saved in `landmark_cache`. A later delivery to the same full address skips the customer and goes straight to translation and audio. To share a route between flats, enter the same building and block plus PIN code on each delivery. A rider asking for help removes the saved route. **Update directions** replaces it once confirmed. Mock and Sarvam routes are kept apart, and so are day and night routes.

---

## Run locally

You need Python 3.11 or later and Node.js 20.19.0+ or 22.12.0+.

After the initial setup below, run `make backend` and `make frontend` from the project root in separate terminals. Open http://localhost:5174. The backend uses its own virtual environment and reloads when `backend/.env` changes. Press `Ctrl+C` in each terminal to stop.

Backend, in one terminal:

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
test -f .env || cp .env.example .env
.venv/bin/uvicorn main:app --reload --reload-include '.env' --port 8000
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 (or http://localhost:5174 if using `make frontend`). The dev server proxies HTTP and WebSocket requests to port 8000. API docs are at http://localhost:8000/docs.

## Enable Sarvam

Create an API key on [Indus](https://indus.sarvam.ai/). Set both variables in the ignored `backend/.env` file, restart the backend if needed, and refresh the page. Keep the key on the server.

```dotenv
USE_MOCK_SARVAM=false
SARVAM_API_KEY=replace_with_your_key
```

Live mode sends submitted recordings and directions to Sarvam and can consume credits. The browser shows the selected mode. A configured key is only verified on a provider request.

## Test locally

From `backend/`:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

All 69 tests exercise FastAPI, SQLite, and the installed Sarvam SDK with simulated HTTP responses. From `frontend/`:

```bash
npm run build
```

---

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/dispatch` | Restaurants, drivers, current orders and clock |
| POST | `/api/v1/orders` | Validate the cart and place a fictional order |
| POST | `/api/v1/orders/{id}` | Assign, accept, release, pick up, track, simulate, activate, deliver, fail, cancel or rate |
| POST | `/api/v1/riders/{id}` | Update availability and language |
| WS | `/ws/deliveries` | Notify all views to refresh their snapshot |
| POST | `/api/sessions` | Create a session |
| GET | `/api/sessions` | List sessions |
| GET | `/api/sessions/{id}` | Get a session with its cues, trace and events |
| POST | `/api/sessions/{id}/simulate-call` | Process `transcript` or `audio`, with optional `snr_db` and `reply_to` draft revision |
| POST | `/api/sessions/{id}/call` | Call the customer, retry once, then ask for a voice note |
| POST | `/api/webhooks/calls/{token}` | Receive a call outcome from Sarvam |
| POST | `/api/sessions/{id}/confirm` | Submit the reviewed `revision` as JSON and generate clips |
| GET | `/api/audio/{audio_id}` | Fetch a WAV clip |
| GET | `/api/mode` | Mock flag and key presence |
| POST | `/api/sessions/{id}/start` | Start navigation |
| GET | `/api/sessions/{id}/current-cue` | Get the current cue |
| POST | `/api/sessions/{id}/next` | Move to the next cue |
| POST | `/api/sessions/{id}/repeat` | Repeat the current cue |
| POST | `/api/sessions/{id}/clarify` | Pause and alert dispatch. Mock mode also simulates a replacement cue |
| POST | `/api/sessions/{id}/resume` | Continue after help |
| POST | `/api/sessions/{id}/voice-command` | Recognise a spoken command from `audio` |
| POST | `/api/sessions/{id}/complete` | Mark as delivered |
| GET | `/api/metrics` | Dashboard metrics |
| GET | `/api/scenarios` | Demo scenarios |
| GET | `/health` | Health check |
| WS | `/ws/sessions/{id}` | Live session updates |

Two missed calls lead to `AWAITING_VOICE_NOTE`. Live drafts pause at `NEEDS_CLARIFICATION` or `AWAITING_CONFIRMATION`. A stale confirmation is rejected. Successful generation transitions to `READY_FOR_RIDER`, then `NAVIGATING` and `COMPLETED`.

## Project structure

```text
backend/
  main.py        App entrypoint, CORS, WebSocket
  config.py      Settings from .env
  models.py      Schemas and adapter contracts
  db.py          SQLite storage and metrics
  routes/        REST endpoints
  services/      Orchestrator and Sarvam adapters
  utils/         Demo scenarios and mock vocabulary
frontend/src/
  App.jsx        Voice Studio navigation and shared state
  api/           REST client
  hooks/         WebSocket with polling fallback
  utils/         Speech and language helpers
  components/    Voice Studio views
  delivery/      Operations, Customer, and Rider delivery apps
```

## Known limits

- The mock extractor matches keywords. It cannot reliably interpret arbitrary directions.
- A model-generated summary or score cannot verify a real route. Check the turn, gate and language manually.
- Time saved runs from submitting directions to audio being ready, plus any simulated call time. It excludes the time spent speaking, and the 8-minute call is an assumption.
- WhatsApp and SMS messages are not sent automatically, and replies are not collected automatically.
- The noise level is an estimate from pauses in the recording. Non-stop talking can look like noise.
- Saved routes do not expire and assume the rider starts from the same side.
- The API's legacy savings estimate uses an assumed 480-second baseline for simulated calls only.
- The regional-language text needs review by native speakers before real use.
- There is no authentication, and customer names, phone numbers, transcripts and synthesized clips are stored unencrypted in SQLite. Run it locally only.
