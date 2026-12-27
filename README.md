# GaliGuide

GaliGuide turns local delivery directions into three short cues in the rider's language. This prototype accepts text and recordings in the browser. It dials customers only if you set up calls yourself. Use it locally with fictional orders.

<img src="docs/screenshots/operations.png" width="74%" alt="Chennai route simulator with the three Tamil cues and English translations"> <img src="docs/screenshots/rider.png" width="19%" alt="Rider earbud controls with a Tamil arrival cue">

*The screenshots show a simulated Chennai delivery with mock voice enabled.*

## Run the Chennai delivery demo

Start both servers using the setup below. The **Sample route** on the idle dashboard is interactive. Press play to move the rider, swap English and Tamil, or listen to individual cues with device speech. This preview creates no orders or sessions and uses no Sarvam credits. Open **Demo guide** for the connected flow.

Open these views in separate tabs. The dashboard is also available at the root URL.

1. [Customer](http://localhost:5173/customer) — choose Mylai Tiffin Club, add a dosa, check out with the fictional default address and English directions, then place the demo order.
2. [Operations](http://localhost:5173/operations) — select the order and assign Arun Kumar, who speaks Tamil. Alternatively, an available rider can accept an unassigned order directly.
3. [Rider](http://localhost:5173/rider?id=r1) — accept the order and confirm pickup. Switch profiles or set the preferred language before taking a job.
4. Return to Customer. Select **Use sample directions** and **Send directions**. In live mode, review the readback and confirm. For the reverse test, choose Tamil at checkout and assign Meera S.
5. In Operations, play the simulated journey or jump to **500 m** and **200 m**. The rider starts earbud guidance manually. Try repeat and help. Mark delivered and rate from Customer.
6. [Voice studio](http://localhost:5173/studio) retains the standalone scenarios, traces, upload controls, and metrics. The **Trace** link on an accepted order opens its session.

The menus, ratings, orders and partners are fictional. Delivery sessions use a blocked sample phone number. There is no payment, real dispatch or automatic call. This is a local, single-server sandbox with shared state and no account isolation. Use fictional addresses. Opt-in GPS shares the latest position with all connected views. Stop sharing or reset to remove the stored fix. Route reuse is off by default at checkout. Selecting it allows confirmed directions to be saved and reused for matching addresses.

The four preset routes use [OSRM](https://project-osrm.org/) road geometry with [OpenStreetMap data](https://www.openstreetmap.org/copyright). New drop pins send coordinates to the public OSRM service and fall back to a labelled straight line on failure. Map tiles require internet access. Distances along the route are simulated at 8 m/s before speed adjustment. GPS distances are straight-line estimates. The 500 m and 200 m controls move the simulation and do not verify turns. Menu photographs come from Unsplash [dosa](https://images.unsplash.com/photo-1668236543090-82eba5ee5976), [curry](https://images.unsplash.com/photo-1585937421612-70a008356fbe), [pizza](https://images.unsplash.com/photo-1513104890138-7c749659a591) and [burger](https://images.unsplash.com/photo-1568901346375-23c9450c58cd).

## Try a standalone delivery in Voice studio

1. In Sarvam API mode select **Tamil to English** or **English to Tamil** in Dispatch to process a sample immediately. To record your own directions, create a delivery or open **Try Hindi to Kannada** and select your languages.
2. In **Mock demo**, click **Process directions** to try the sample with browser speech. Mock recordings return preset text. To use your own speech, enable Sarvam below.
3. In **Sarvam API** mode, select **Record directions**, speak for up to 29 seconds, stop, review your recording and select **Process directions**. Microphone access requires localhost, loopback or HTTPS. You can also type or upload WAV, MP3, WebM, MP4, M4A or OGG (under 30 seconds, 10 MB maximum).
4. Answer the follow-up if the directions were vague. GaliGuide asks one question at most, then hands over to dispatch. Submit any corrections. Check the customer-language summary and the English steps, including the exact turn and entrance. Select **Confirm route and prepare audio**. The mock demo skips confirmation.
5. Open Rider earbud, press **Start** and use **Next cue** and **Repeat**. Verify the output with a native speaker in a stationary test. Automatic location triggers are future work.

Example for the live pipeline

> Bus stop se aao. Green medical shop cross karo. Pehli nahi, doosri left lena, chai ki dukaan ke paas. Right pe blue gate hai.

The last cue should identify the blue gate on the right as a stop. If a turn number disappears, correct the route before confirming.

## Rider commands

| Action | Key | Say (Sarvam mode) |
| --- | --- | --- |
| Next cue | Space | "next", "passed it" |
| Repeat | R | "repeat" |
| Help | H | "help", "not here" |

Select **Turn on voice commands** first. Short sounds are then sent to Saaras, which uses credits. The microphone ignores sound while a cue plays. Equivalent words in the six languages are in `backend/services/commands.py`. Help pauses the rider and alerts Dispatch. Mock mode also replaces the cue after a simulated call.

## When things go wrong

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

## Cached landmarks

A confirmed route is saved in `landmark_cache`. A later delivery to the same full address skips the customer and goes straight to translation and audio. To share a route between flats, enter the same building and block plus PIN code on each delivery. A rider asking for help removes the saved route. **Update directions** replaces it once confirmed. Mock and Sarvam routes are kept apart, and so are day and night routes.

## Run locally

You need Python 3.11 or later and Node.js 20.19.0+ or 22.12.0+.

After the initial setup below, run `make backend` and `make frontend` from the project root in separate terminals. Open http://localhost:5174. The backend uses its own virtual environment and reloads when `backend/.env` changes. Press Ctrl+C in each terminal to stop.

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

Open http://localhost:5173. If the port is busy, run `npm run dev -- --port 5174` and open the URL printed by Vite. The dev server proxies HTTP and WebSocket requests to port 8000. API docs are at http://localhost:8000/docs.

## Enable Sarvam

Create an API key on [Indus](https://indus.sarvam.ai/). Set both variables in the ignored `backend/.env` file, restart the backend if needed, and refresh the page. Keep the key on the server.

```dotenv
USE_MOCK_SARVAM=false
SARVAM_API_KEY=replace_with_your_key
```

Live mode sends submitted recordings and directions to Sarvam and can consume credits. The browser shows the selected mode. A configured key is only verified on a provider request.

| Stage | Service | Role |
| --- | --- | --- |
| Recording | Saaras v4 | Code-mixed transcription. Typed input skips this stage. |
| Draft | Sarvam 105B | Extract ordered steps with evidence, turn numbers, arrival side and a readback or clarification. |
| Translation | Mayura | English cues to the selected language. English output skips translation. |
| Playback | Bulbul v4 Flash | Generate three WAV clips after confirmation. Store audio separately from the WebSocket trace. |

The UI offers Hindi, Tamil, English, Telugu, Kannada and Malayalam. Language quality and actual API operation require testing with a live key.

## Test locally

From `backend/`, run `.venv/bin/python -m unittest discover -s tests -v`. The tests exercise FastAPI, SQLite and the installed Sarvam SDK with simulated HTTP responses. From `frontend/`, run `npm run build`.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/dispatch` | Restaurants, drivers, current orders and clock |
| POST | `/api/v1/orders` | Validate the cart and place a fictional order |
| POST | `/api/v1/orders/{id}` | Assign, accept, pick up, track, simulate, deliver or rate |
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

```
backend/
  main.py        App entrypoint, CORS, WebSocket
  config.py      Settings from .env
  models.py      Schemas and adapter contracts
  db.py          SQLite storage and metrics
  routes/        REST endpoints
  services/      Orchestrator and Sarvam adapters
  utils/         Demo scenarios and mock vocabulary
frontend/src/
  App.jsx        Navigation and shared state
  api/           REST client
  hooks/         WebSocket with polling fallback
  utils/         Speech and language helpers
  components/    The four views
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
