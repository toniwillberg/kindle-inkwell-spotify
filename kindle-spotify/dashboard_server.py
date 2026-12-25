#!/usr/bin/env python3
"""Puts the music and a small remote on Inkwell's Dashboard. Runs on the
Kindle itself and answers only the Kindle, and only with the right token.

By Toni Willberg.
"""
import hmac
import json
import os
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import quick  # noqa: E402
import spotify_remote as spotify  # noqa: E402

spotify.send = quick.send
PORT = 8765
TOKEN = ""


def page():
    lines, playing = [], False
    try:
        p = spotify.call("GET", "/me/player") or {}
        item, playing = p.get("item") or {}, bool(p.get("is_playing"))
        device = p.get("device") or {}
        if item:
            who = (", ".join(a["name"] for a in item.get("artists", []))
                   or (item.get("show") or {}).get("name", ""))
            lines = [("Playing" if playing else "Paused", item.get("name")),
                     ("Artist", who)]
            where = device.get("name") or ""
            if device.get("volume_percent") is not None:
                where += f", volume {device['volume_percent']}%"
            lines.append(("Speaker", where))
        else:
            lines = [("Music", "Nothing playing")]
    except Exception as e:
        lines = [("Spotify", str(e) or type(e).__name__)]
    buttons = [("prev", "Previous"),
               ("pause", "Pause") if playing else ("play", "Play"),
               ("next", "Next"), ("down", "Volume -"), ("up", "Volume +")]
    return {"title": "Music",
            "lines": [{"label": a, "value": b} for a, b in lines if b],
            "buttons": [{"id": a, "label": b} for a, b in buttons]}


def press(name):
    if name not in ("prev", "pause", "play", "next", "down", "up"):
        return {"ok": False, "message": "No such button"}
    try:
        message = spotify.run([name])
    except Exception as e:
        if not isinstance(e, spotify.RemoteError):
            traceback.print_exc()
        return {"ok": False, "message": str(e) or type(e).__name__}
    # The Dashboard asks for the page next. Give Spotify time to catch up.
    time.sleep(1)
    return {"ok": True, "message": message}


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def answer(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self, prefix, reply):
        given = self.headers.get("X-Inkwell-Token", "")
        if not hmac.compare_digest(given.encode(), TOKEN.encode()):
            self.answer(403, {"ok": False, "message": "Wrong token"})
        elif self.path.startswith(prefix):
            self.answer(200, reply(self.path[len(prefix):]))
        else:
            self.answer(404, {"ok": False, "message": "Not found"})

    def do_GET(self):
        self.handle_request("/kindle", lambda rest: page())

    def do_POST(self):
        self.handle_request("/action/", press)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    with open(os.path.join(HERE, "token")) as f:
        TOKEN = f.read().strip()
    if not TOKEN:
        sys.exit("The token file is empty. Run install.sh again.")
    try:
        # One request at a time, so the connection to Spotify stays open.
        server = HTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(0)  # already running
    server.serve_forever()
