"""
In-memory shared state for the External Speakers web app.

Keeps:
  - the full history of received "text_to_user" messages (for the table)
  - the most recent message (shown big, in the middle of the UI)

`clear_all()` resets everything so the UI can start from scratch.
"""

import threading
import time

_lock = threading.Lock()

# Each row: {"time": "HH:MM:SS", "drone_role": str, "text": str}
text_history = []

# The most recently received message, shown big in the UI.
latest = {}


def _now_hms():
    return time.strftime("%H:%M:%S")


def add_text_to_user(text, drone_role=None):
    with _lock:
        row = {"time": _now_hms(), "drone_role": drone_role, "text": text}
        text_history.append(row)
        global latest
        latest = row
    return row


def clear_all():
    global latest
    with _lock:
        text_history.clear()
        latest = {}


def snapshot():
    with _lock:
        return {
            "text_history": list(text_history),
            "latest": dict(latest),
        }

