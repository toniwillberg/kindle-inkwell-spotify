#!/usr/bin/env python3
"""Small Spotify remote for the command line. Needs only Python 3.9+.

By Toni Willberg.

First time:
    python3 spotify_remote.py login YOUR_CLIENT_ID

Then:
    python3 spotify_remote.py status
    python3 spotify_remote.py toggle | play | pause | next | prev
    python3 spotify_remote.py up | down          (volume, 10 points a step)
    python3 spotify_remote.py volume 40
    python3 spotify_remote.py devices
    python3 spotify_remote.py use "Living Room"  (move the music there and
                                                  remember it as the default)
    python3 spotify_remote.py playlists
    python3 spotify_remote.py playlist "Dinner"

The login is saved in ~/.config/spotify-remote/login.json, readable only by
you. Anyone with that file can control your Spotify, so don't share it.
"""
import base64
import contextlib
import fcntl
import hashlib
import http.server
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

API = "https://api.spotify.com/v1"
ACCOUNTS = "https://accounts.spotify.com"
PORT = 8888
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SCOPES = ("user-read-playback-state user-modify-playback-state "
          "playlist-read-private playlist-read-collaborative")
CONFIG_DIR = os.path.expanduser("~/.config/spotify-remote")
STEP = 10


class RemoteError(Exception):
    """A problem to show to the person in one line."""


# --- saved login ----------------------------------------------------------

def login_path():
    return os.path.join(CONFIG_DIR, "login.json")


def load():
    try:
        with open(login_path()) as f:
            return json.load(f)
    except FileNotFoundError:
        raise RemoteError("Not logged in yet. Run: login YOUR_CLIENT_ID")


def save(data):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    tmp = login_path() + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, login_path())


@contextlib.contextmanager
def locked():
    """Two commands at once must not both renew the login."""
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    with open(os.path.join(CONFIG_DIR, "lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


# --- talking to Spotify ---------------------------------------------------

def send(request):
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            body = r.read()
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise RemoteError(f"Can't reach Spotify: {getattr(e, 'reason', e)}")
    try:
        return json.loads(body) if body else None
    except ValueError:
        return None  # some player commands answer with plain text


def token_request(fields):
    request = urllib.request.Request(
        ACCOUNTS + "/api/token", data=urllib.parse.urlencode(fields).encode())
    try:
        return send(request)
    except urllib.error.HTTPError as e:
        if e.code in (400, 401):
            raise RemoteError("Spotify refused the login. Run login again.")
        raise RemoteError(f"Spotify login error {e.code}. Try again later.")


def store_tokens(data, answer):
    data["access_token"] = answer["access_token"]
    data["expires_at"] = time.time() + answer.get("expires_in", 3600)
    # Spotify may replace the refresh token; the old one then stops working.
    data["refresh_token"] = answer.get("refresh_token") or data["refresh_token"]
    save(data)


def access_token():
    with locked():
        data = load()
        if data["expires_at"] < time.time() + 60:
            store_tokens(data, token_request({
                "grant_type": "refresh_token",
                "refresh_token": data["refresh_token"],
                "client_id": data["client_id"]}))
        return data["access_token"]


def call(method, path, query=None, body=None):
    url = API + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(
        url, method=method,
        data=json.dumps(body).encode() if body is not None
        else (b"" if method != "GET" else None),
        headers={"Authorization": "Bearer " + access_token(),
                 "Content-Type": "application/json"})
    try:
        return send(request)
    except urllib.error.HTTPError as e:
        try:
            error = json.loads(e.read())["error"]
            message, reason = error.get("message", ""), error.get("reason", "")
        except (ValueError, KeyError, TypeError, AttributeError):
            message, reason = "", ""
        if e.code == 404 and path.startswith("/me/player"):
            raise RemoteError("No active speaker. Start Spotify on one, "
                              "or pick one with: use NAME")
        if e.code == 429:
            wait = e.headers.get("Retry-After", "a few")
            raise RemoteError(f"Too many requests. Wait {wait} seconds.")
        if e.code == 401:
            raise RemoteError("Login no longer valid. Run login again.")
        raise RemoteError(f"Spotify said no ({e.code}): "
                          f"{message or reason or 'no reason given'}")


# --- login ----------------------------------------------------------------

def login(client_id):
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(parts.query))
            ok = (parts.path == "/callback" and query.get("state") == state)
            if ok:
                result.update(query)
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab." if ok
                             else b"Not found")

        def log_message(self, *args):
            pass

    try:
        server = http.server.HTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        raise RemoteError(f"Port {PORT} is in use. Close the program using it.")
    url = ACCOUNTS + "/authorize?" + urllib.parse.urlencode({
        "client_id": client_id, "response_type": "code",
        "redirect_uri": REDIRECT, "scope": SCOPES, "state": state,
        "code_challenge_method": "S256", "code_challenge": challenge})
    print("Open this address in your browser (it may open by itself):\n" + url,
          flush=True)
    webbrowser.open(url)
    with server:
        while "code" not in result and "error" not in result:
            server.handle_request()
    if "error" in result:
        raise RemoteError("Login was cancelled.")
    answer = token_request({
        "grant_type": "authorization_code", "code": result["code"],
        "redirect_uri": REDIRECT, "client_id": client_id,
        "code_verifier": verifier})
    with locked():
        store_tokens({"client_id": client_id, "refresh_token": ""}, answer)
    return "Logged in."


# --- commands -------------------------------------------------------------

def status():
    p = call("GET", "/me/player")
    if not p or not p.get("item"):
        return "Nothing playing"
    item = p["item"]
    artists = ", ".join(a["name"] for a in item.get("artists", []))
    who = artists or item.get("show", {}).get("name", "")
    line = item["name"] + (f" - {who}" if who else "")
    device = p.get("device") or {}
    state = "Playing" if p.get("is_playing") else "Paused"
    if device.get("name"):
        state += " on " + device["name"]
    if device.get("volume_percent") is not None:
        state += f", volume {device['volume_percent']}%"
    return line + "\n" + state


def devices():
    return (call("GET", "/me/player/devices") or {}).get("devices", [])


def pick(items, name, kind):
    """Exact name first, then a part of the name."""
    want = name.casefold()
    found = ([i for i in items if i["name"].casefold() == want]
             or [i for i in items if want in i["name"].casefold()])
    if not found:
        raise RemoteError(f"No {kind} called {name}")
    return found[0]


def target():
    """Where to start the music: None means the speaker already active."""
    current = devices()
    if any(d.get("is_active") for d in current):
        return None
    default = load().get("default_device")
    for d in current:
        if d["name"] == default and d.get("id"):
            return d["id"]
    if len(current) == 1 and current[0].get("id"):
        return current[0]["id"]
    raise RemoteError("No active speaker. Start Spotify on one, "
                      "or pick one with: use NAME")


def play(body=None):
    device = target()
    call("PUT", "/me/player/play", {"device_id": device} if device else None,
         body)
    return "Playing"


def pause():
    call("PUT", "/me/player/pause")
    return "Paused"


def toggle():
    p = call("GET", "/me/player")
    return pause() if p and p.get("is_playing") else play()


def set_volume(percent):
    percent = max(0, min(100, percent))
    call("PUT", "/me/player/volume", {"volume_percent": percent})
    return f"Volume {percent}%"


def change_volume(delta):
    device = (call("GET", "/me/player") or {}).get("device") or {}
    if (device.get("volume_percent") is None
            or device.get("supports_volume") is False):
        raise RemoteError("This speaker's volume can't be changed remotely")
    return set_volume(device["volume_percent"] + delta)


def use(name):
    device = pick(devices(), name, "speaker")
    if not device.get("id"):
        raise RemoteError(f"{device['name']} can't be controlled remotely")
    call("PUT", "/me/player", body={"device_ids": [device["id"]]})
    with locked():
        data = load()
        data["default_device"] = device["name"]
        save(data)
    return "Now using " + device["name"]


def playlists():
    found, offset = [], 0
    while True:
        page = call("GET", "/me/playlists", {"limit": 50, "offset": offset})
        found += [p for p in page["items"] if p]
        offset += 50
        if not page.get("next"):
            return found


def run(args):
    command, rest = (args[0] if args else "help"), " ".join(args[1:])
    simple = {
        "status": status, "toggle": toggle, "play": play, "pause": pause,
        "up": lambda: change_volume(STEP), "down": lambda: change_volume(-STEP),
        "next": lambda: call("POST", "/me/player/next") and None or "Next",
        "prev": lambda: call("POST", "/me/player/previous") and None
        or "Previous",
        "devices": lambda: "\n".join(
            d["name"] + (" (active)" if d.get("is_active") else "")
            for d in devices()) or "No speakers found",
        "playlists": lambda: "\n".join(p["name"] for p in playlists())
        or "No playlists found",
    }
    if command in simple and not rest:
        return simple[command]()
    if command == "login" and rest:
        return login(rest)
    if command == "volume" and rest.isdigit():
        return set_volume(int(rest))
    if command == "use" and rest:
        return use(rest)
    if command == "playlist" and rest:
        chosen = pick(playlists(), rest, "playlist")
        play({"context_uri": chosen["uri"]})
        return "Playing " + chosen["name"]
    return __doc__.strip()


if __name__ == "__main__":
    try:
        print(run(sys.argv[1:]))
    except RemoteError as problem:
        sys.exit(str(problem))
    except KeyboardInterrupt:
        sys.exit("Stopped")
