"""
External Speakers app.

Flask server exposing:
  POST /text_to_user/  - receive {"drone_role": drone_role, "text": text_to_user},
                         display it, send it to the TTS service and play the
                         returned audio samples on the local speakers.
  GET  /data            - JSON snapshot (history + latest message), polled by the UI.
  POST /clear            - clear the accumulated history.
  GET  /                - the web UI (big "last text" + history table).

Run standalone with (from project_code/):
    python3 external_speakers/main.py
"""

import base64
import json
import logging
import os
import threading
import time
import uuid

import numpy as np
from flask import Flask, jsonify, render_template, request
from pydub import AudioSegment
import requests

from project_code.external_speakers import state
from project_code.utils.sound_player import SoundPlayerManager
from project_code.utils.utils import get_running_ip

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logging.getLogger("werkzeug").setLevel(logging.ERROR)
logger = logging.getLogger("external_speakers")

app = Flask(__name__)

PORT = 8031

# Save generated wav samples locally, under this app's own folder, instead of
# the shared app_settings.logging_and_records.output_path.
WAVS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wavs")
os.makedirs(WAVS_DIR, exist_ok=True)


def _decode_audio_samples(data):
    """
    Returns (int16 PCM bytes, sample_rate) from either TTS response format:
      - newer:  {"audio_b64": "<base64>", "dtype": "float32", "sample_rate": int}
      - legacy: {"audio": [[...floats...]], "sample_rate": int}
    """
    sr = data["sample_rate"]

    if "audio_b64" in data:
        dtype = data.get("dtype", "float32")
        raw   = base64.b64decode(data["audio_b64"])
        audio = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    else:
        audio = np.asarray(data["audio"][0], dtype=np.float32)

    arr_int16 = (audio * 32767).astype(np.int16)
    return arr_int16.tobytes(), sr


def _parse_tts_response(response_text):
    """
    The TTS service returns either:
      - a single JSON object: {"audio_b64": ..., "sample_rate": ...}
      - NDJSON (one JSON object per line) for longer texts that get split
        into multiple sentence chunks, each with its own audio_b64/sample_rate.
    Returns a list of parsed JSON objects (chunks), in order.
    """
    response_text = response_text.strip()
    try:
        # Try the simple single-JSON-object case first.
        return [json.loads(response_text)]
    except json.JSONDecodeError:
        pass

    chunks = []
    for line in response_text.splitlines():
        line = line.strip()
        if line:
            chunks.append(json.loads(line))
    return chunks


def save_and_queue_wav(chunks):
    """
    Decode the TTS audio samples from one or more response chunks, concatenate
    them (in order) into a single audio stream, save it as a wav file under
    project_code/external_speakers/wavs/, and queue the file for playback.
    """
    raw_parts = []
    sr = None
    for chunk in chunks:
        chunk_raw, chunk_sr = _decode_audio_samples(chunk)
        raw_parts.append(chunk_raw)
        sr = sr or chunk_sr

    raw_audio = b"".join(raw_parts)

    audio_segment = AudioSegment(
        data=raw_audio,
        sample_width=2,  # 2 bytes for int16
        frame_rate=sr,
        channels=1,
    )
    audio_segment = audio_segment.speedup(playback_speed=1.15)

    # Unique filename per request (no shared counter -> no race condition
    # between concurrent requests). Must contain "generated_audio_" so
    # SoundPlayerManager deletes it after playback.
    file_name = f"generated_audio_{uuid.uuid4().hex}.wav"
    outpath   = os.path.join(WAVS_DIR, file_name)
    audio_segment.export(outpath, format="wav")

    logger.info(f"Push to Q: {file_name} (current Q size: {SoundPlayerManager().get_file_queue().qsize()})")
    SoundPlayerManager().get_file_queue().put(outpath)


def send_to_tts_and_play(text_to_user):
    """
    Send text_to_user to the TTS service, save the returned samples as a wav
    file under WAVS_DIR, and play it on the local speakers (via
    SoundPlayerManager's playback queue).
    """
    try:
        response = requests.post(f"http://{get_running_ip()}:8002/synthesize/", json={"text": text_to_user})
        if response.status_code != 200:
            logger.error(f"TTS service returned status_code: {response.status_code}")
            return False

        chunks = _parse_tts_response(response.text)
        save_and_queue_wav(chunks)
        return True
    except Exception as e:
        logger.error(f"Error while sending text to TTS service: {e}")
        return False


@app.route("/text_to_user", methods=["POST"])
@app.route("/text_to_user/", methods=["POST"])
def text_to_user():
    msg = request.get_json(silent=True) or {}
    drone_role = msg.get("drone_role")
    text_to_user_value = msg.get("text")

    if text_to_user_value is None:
        return jsonify({"status": "error", "message": "text required"}), 400

    logger.info(f"Got text_to_user: drone_role={drone_role} text={text_to_user_value}")
    state.add_text_to_user(text_to_user_value, drone_role=drone_role)

    # Send to TTS + play the audio in a background thread so the HTTP
    # response isn't blocked waiting for synthesis/playback.
    threading.Thread(target=send_to_tts_and_play, args=(text_to_user_value,), daemon=True).start()

    return jsonify({"status": "ok"})


@app.route("/data", methods=["GET"])
def data():
    return jsonify(state.snapshot())


@app.route("/clear", methods=["POST"])
@app.route("/clear/", methods=["POST"])
def clear():
    state.clear_all()
    logger.info("clear: history cleared")
    return jsonify({"status": "ok"})


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


def run_external_speakers():
    SoundPlayerManager().start()
    time.sleep(0.1)

    logger.info(f"Starting external_speakers app on 0.0.0.0:{PORT}")
    logger.info(f"Wav files will be saved under: {WAVS_DIR}")
    app.run(host="0.0.0.0", port=PORT, threaded=True, use_reloader=False)


if __name__ == "__main__":
    run_external_speakers()

