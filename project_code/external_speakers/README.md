# External Speakers App

A small Flask app that:

1. Receives `POST /text_to_user/` with JSON `{"drone_role": drone_role, "text": text_to_user}` on port `8031`.
2. Displays the received message (log + web UI, big font in the middle).
3. Sends the text to the TTS service
   (`POST http://{get_running_ip()}:8002/synthesize/` with `{"text": text_to_user}`),
   saves the returned audio samples as a `.wav` file under
   `project_code/external_speakers/wavs/`, and plays it on the local speakers
   (via `SoundPlayerManager`). The file is removed automatically after playback.
   Supports all known TTS response shapes:
   - a single JSON object `{"audio_b64"/"audio", "sample_rate", ...}`
   - NDJSON (one JSON object per line) returned for longer texts that get
     split into multiple sentence chunks - the chunks are concatenated, in
     order, into one continuous audio file before playback.
4. Shows a history table (right side of the UI) of all received messages,
   with the most recently received message also shown large, in the middle
   of the page.

## Endpoints

- `POST /text_to_user/` - JSON body: `{"drone_role": str, "text": str}`.
- `GET /data` - JSON snapshot `{"latest": {...}, "text_history": [...]}` (polled by the UI).
- `POST /clear/` - clears the accumulated history.
- `GET /` - the web UI.

## Run locally

Run from the `project_code` directory (so `app_config/conf.yaml` and the
audio output folder resolve correctly), with the repo root on `PYTHONPATH`:

```bash
cd project_code
PYTHONPATH=.. python3 external_speakers/main.py
```

The app listens on port `8031`.

## Example request

```bash
curl -X POST http://localhost:8031/text_to_user/ \
  -H "Content-Type: application/json" \
  -d '{"drone_role": "master", "text": "I have reached the destination."}'
```

