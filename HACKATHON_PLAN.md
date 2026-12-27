# GaliGuide | Sarvam Year-End Hackathon

**Recommended track — Open Initiative.** A customer explains the last stretch once in their language. GaliGuide checks the tricky turn, then guides the rider to the right entrance in the rider's language, one cue at a time.

**Aim to submit by 8 pm IST on 29 December 2026.** The [official FAQ](https://www.sarvam.ai/year-end-hackathon/faq) gives the cutoff as midnight at the start of the 30th. The [event page](https://www.sarvam.ai/year-end-hackathon) assigns 90% to judges and 10% to the leaderboard. Its published project score covers functionality, depth of Sarvam use, usefulness, originality and polish. The page does not specify the weights within the judges' 90%.

## Current roadmap · 27 December

The [updated plan PDF](output/pdf/GaliGuide-Plan.pdf) includes screenshots and a three-tab rehearsal. The [README](README.md) has the launch commands and a step-by-step test.

| Phase | Status | Scope |
| --- | --- | --- |
| 1. Delivery backend | Built | Four fictional Chennai restaurants, server-priced checkout, rider availability, assignment, pickup, delivery, rating and a linked voice session. |
| 2. Operations | Built | Shared order queue, rider assignment, map, simulator with 500 m and 200 m jumps, cue inspection and help alerts. |
| 3. Customer and rider | Built | Mobile layouts, address pin, cart, tracking, recording, Tamil and English samples, optional GPS sharing and earbud controls. |
| 4. Voice and proximity | Next, 28 Dec | Verify real Sarvam audio in both directions. Prepare at 500 m and offer guidance at 200 m after opt-in. Test interruptions. Keep manual start and individual rider-controlled cues. |
| 5. Submission | 29 Dec | Run the walking trial, report measured outcomes, record the demo and submit with time to spare. |

The local test used mock speech and emulated coordinates. Both language directions completed in Chrome. All 51 backend tests passed, and the production frontend built. Keep this shared demo local. It does not process payments or dispatch real couriers.

## Original voice design and test cases

The following Bengaluru scenario and initial schedule are retained for reference. Use the Chennai roadmap above for current scope and status.

### Original demo

Start with one Bengaluru delivery, a Hinglish customer and a Kannada-speaking rider. Use a fictional order. Let the judge change the gate colour or turn by voice and hear the change on the rider's device.

| Moment | What the audience hears or sees |
| --- | --- |
| Handoff | The map pin lands inside an apartment complex. The rider is approaching from the bus stop. The correct entrance is on a side street. |
| Customer | “Bus stop se aao. Green medical shop ke baad left lena. Blue gate hai.” |
| Agent | “Medical shop ke baad kaunsi left?” |
| Customer | “Pehli nahi, doosri. Corner pe chai ki dukaan hai. Blue gate right pe hai.” |
| Agent | “Bus stop se, green medical ke baad chai ki dukaan par doosri left, phir right pe blue gate. Sahi hai?” |
| Customer | “Haan.” Only now release the route. |
| Rider | Play the three clips below. The rider says “ಮುಂದೆ” to advance and “ಮತ್ತೊಮ್ಮೆ” to repeat. Show the route updating on a separate observer screen. |

Draft Kannada audio script for native-speaker review, with the intended meaning alongside it.

1. **ಬಸ್ ಸ್ಟಾಪ್‌ನಿಂದ ಹಸಿರು ಮೆಡಿಕಲ್ ಶಾಪ್ ದಾಟಿ.** From the bus stop, pass the green medical shop.
2. **ಚಹಾ ಅಂಗಡಿ ಬಳಿ ಎರಡನೇ ಎಡ ತಿರುವು ತಗೊಳ್ಳಿ.** Take the second left by the tea shop.
3. **ಬಲಗಡೆ ನೀಲಿ ಗೇಟ್ ಬಳಿ ನಿಲ್ಲಿ.** Stop at the blue gate on the right.

The second cue should play when the rider confirms passing the pharmacy, while there is still time to count the lanes. The third plays after the rider confirms the turn. Demonstrate on foot or with a stationary simulation. A voice command advances the sequence. The system does not know anyone's location from speech alone.

## Build order

### Dec 26 — Prove the route survives translation

- [ ] In `backend/services/orchestrator.py`, split collecting directions from processing them. Currently every input, including typed text, hits a mocked outbound call first. Give browser, phone and fixture input separate paths into the same route processor. Mark each mode visibly.
- [ ] In `backend/models.py`, represent a draft with nullable fields for approach, landmark, relation, action, turn number, destination side, source phrase and unresolved questions. Allow incomplete drafts. Require three verified steps only for publication. Add `PASS`, `TURN` and `STOP` semantics. Store the gate's position separately from the direction of a turn.
- [ ] In `backend/services/llm.py`, use [Sarvam 105B structured outputs](https://docs.sarvam.ai/api/token-factory/chat-completions) and validate the result in Pydantic. Preserve negation, corrections, ordinals, named shops and gate IDs. Reject missing evidence. Never pad with generic directions.
- [ ] Translate short English cues with [Mayura](https://docs.sarvam.ai/api/api-guides-tutorials/models/mayura) in `translate.py`. Test that the final text retains numbers, sides and names. Use reviewed templates for critical directional phrases if translation changes them.
- [ ] Generate three [Bulbul v4 Flash](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices) clips concurrently in `tts.py`. Use a Kannada voice. In `frontend/src/utils/speech.js`, play the actual clips and preload them after the rider starts. Target one action per clip and under four seconds where practical.
- [ ] Check access to Sarvam Voice Agents, a committed agent version and a phone line today. Time-box setup to 30 minutes. Keep the browser path deliverable independently.

**Exit test** — Change “second left” to “third right” on a confirmed text fixture. Hear the correct changed direction in Kannada, with no change to the gate side.

### Dec 27 — Get a genuine two-way conversation

- [ ] Configure one [Sarvam Voice Agent](https://docs.sarvam.ai/voice-agents/quickstart). Identify it as the delivery assistant, ask permission, establish the rider's approach, then ask for the landmark, turn and entrance. Let the customer answer naturally. Skip questions already answered.
- [ ] Use the [Web SDK](https://docs.sarvam.ai/voice-agents/deploy/sdks/web) in `CustomerCallSimulator.jsx` over HTTPS with a server-side key proxy. Connect an [in-call API tool](https://docs.sarvam.ai/voice-agents/build/tools/https-tool) to the route processor. Return a precise question for missing information or a read-back for confirmation. Bind confirmation to the current draft version. Edits invalidate earlier confirmations.
- [ ] If Voice Agents access is unavailable, implement short browser microphone turns through [Saaras v4](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/how-to/select-output-mode) in codemix mode, 105B and Bulbul. This also works for a recorded voice-note fallback. Skip separate STT when the agent already supplies a transcript.
- [ ] If a [phone line](https://docs.sarvam.ai/voice-agents/deploy/telephony) is available, test a single [outbound call](https://docs.sarvam.ai/api-reference/instant-outbound/create) to an opted-in team number. Correlate the [outcome webhook](https://docs.sarvam.ai/api-reference/instant-outbound/webhook-payload) by attempt ID, ignore duplicates and handle no answer. Keep outbound dialing out of the public demo.

**Exit test** — The agent asks one useful follow-up and reads back the corrected route during the same conversation. A dropped call before confirmation cannot produce a ready route.

### Dec 28 — Make the rider experience work without taps after start

- [ ] In `RiderEarbudMode.jsx`, add an initial audio check and enable microphone input. Use Saaras for short commands in the rider's language. Pause command recognition during playback so the app cannot trigger itself. Silence or an unclear command keeps the current step.
- [ ] Support **next**, **repeat** and **lost**. Lost pauses navigation and replays the last confirmed landmark on request. Never invent a detour or auto-dial. Keep delivery completion separate from hearing the last cue.
- [ ] Use the existing session WebSocket to sync two devices. Give the observer a simple three-step diagram, transcript evidence and active cue. Label it as a schematic. Keep raw API traces in a collapsed developer view.
- [ ] Skip GPS-based turn triggers for the sprint. A later pilot can use a known entrance coordinate to prompt the start. Triggering individual turns needs independently verified positions and approach direction.

**Exit test** — With the phone face down and the page active, a tester hears all three clips, repeats the second, and pauses on “lost” without touching the screen. Test on the actual demo device.

### Dec 29 — Test, record and submit

- [ ] Test at least ten varied voice inputs including the cases below. Have a Kannada speaker check the audio. Report the count that preserve all route facts, the number blocked for clarification and the number of wrong instructions released.
- [ ] Run a small walking trial with consenting teammates. Compare a raw voice note and guided audio on comparable unfamiliar routes. Swap route order across testers. Log correct gate, elapsed time, wrong turns, repeat requests, rider taps and rider-initiated calls. Report sample size. Label the current 480-second baseline as an assumption and remove the simulated savings from the demo.
- [ ] Use fictional details, session-scoped access, short-lived audio, server-side keys and usage limits for any public demo. Disable public session history and raw traces. If that is unfinished, share a recorded local demo with the public repo.
- [ ] Record 90 seconds. Spend 10 seconds showing the ambiguous pin, 30 on the customer correction, 35 on hands-free Kannada playback and 15 on results and limitations. Add English subtitles. Label web calls and any simulation.
- [ ] Update the README with setup, actual integrations, supported/tested language pairs, demo link and limitations. Keep the repo public and commit each build day. Submit progress on the event site and follow Discord for the separate final submission.

## Route acceptance tests

| Input or event | Required result |
| --- | --- |
| “Opposite the green medical shop, take the second left, blue gate” | Keep “second left”. Clarify the approach and which road to count from. Do not stop at the pharmacy. |
| “Pehli nahi, doosri left” | Preserve the second left and ignore the rejected first turn. |
| “Blue gate on the right” | Stop at the gate. No right turn. |
| “Gate B, not D” | Keep B through extraction, translation and speech. |
| “There are two medical shops” | Ask which one, using a name or visible distinction. |
| “Actually the gate is black” | Update only the gate colour and confirm the revised route. |
| Customer cannot identify the turn | Leave the session unresolved. Offer a mutually agreed meeting point. |
| Rider approached from the opposite end | Pause and re-establish the starting point. Do not reverse the instructions automatically. |
| “Repeat” or background speech | Replay the current clip on repeat. Ignore unrelated speech. |
| Provider timeout or duplicate event | Retry safely without another call, duplicate route or accidental step advance. |

## Scope after the hackathon

Consider customer-approved reuse of a verified route with a “has anything changed?” prompt, route expiry, entrance coordinates and rider feedback. Defer a new map engine, native apps, full dispatch integrations and expansion to every language until the first language pair works reliably.
