import base64, hashlib, http.server, json, os, stat, tempfile, threading, time, urllib.parse, urllib.request
import spotify_remote as s

S = dict(playing=True, vol=95, active="d1", log=[], refresh="r1", refreshes=0, sup=True, chal=None, fail=None)
DEV = [dict(id="d1", name="Kitchen"), dict(id="d2", name="Living Room")]

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, code, body=b"", hdr=()):
        if not isinstance(body, bytes): body = json.dumps(body).encode()
        self.send_response(code)
        for k, v in hdr: self.send_header(k, v)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def go(self):
        u = urllib.parse.urlsplit(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)); p = u.path; m = self.command
        if p == "/api/token":
            f = dict(urllib.parse.parse_qsl(raw.decode()))
            if f["grant_type"] == "authorization_code":
                c = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                if c != S["chal"]: return self.out(400, {})
            else:
                if f["refresh_token"] != S["refresh"]: return self.out(400, {"error": "invalid_grant"})
                S["refreshes"] += 1; S["refresh"] = "r%d" % (S["refreshes"] + 1); time.sleep(.1)
            return self.out(200, dict(access_token="A", expires_in=3600, refresh_token=S["refresh"]))
        assert self.headers["Authorization"] == "Bearer A"
        S["log"].append((m, p, q, json.loads(raw) if raw else None))
        if S["fail"]: return self.out(S["fail"], {"error": {"message": "m"}}, [("Retry-After", "7")])
        if p == "/me/player/devices": return self.out(200, {"devices": [dict(d, is_active=d["id"] == S["active"]) for d in DEV]})
        if p == "/me/playlists":
            o = int(q["offset"]); return self.out(200, {"items": [{"name": "Dinner Jazz", "uri": "u1"}, None] if not o else [{"name": "Dinner", "uri": "u2"}], "next": None if o else "x"})
        if p == "/me/player" and m == "GET":
            if not S["active"]: return self.out(204)
            return self.out(200, dict(is_playing=S["playing"], device=dict(name="Kitchen", volume_percent=S["vol"], supports_volume=S["sup"]), item=dict(name="Song", artists=[{"name": "X"}, {"name": "Y"}])))
        if p.endswith("/volume"): S["vol"] = int(q["volume_percent"])
        self.out(200, b"not json")
    do_GET = do_PUT = do_POST = go

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
s.API = s.ACCOUNTS = "http://127.0.0.1:%d" % srv.server_port
s.CONFIG_DIR = tempfile.mkdtemp() + "/c"
def err(*a):
    try: s.run(list(a))
    except s.RemoteError as e: return str(e)
    raise AssertionError("no error")
assert "Not logged in" in err("status")
def browser(url):
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)); S["chal"] = q["code_challenge"]
    def hit():
        for st in ("bad", q["state"]):
            try: urllib.request.urlopen(q["redirect_uri"] + "?code=c&state=" + st)
            except urllib.error.HTTPError as e: assert st == "bad" and e.code == 404
    threading.Thread(target=hit).start()
s.webbrowser.open = browser
assert s.run(["login", "cid"]) == "Logged in."
assert stat.S_IMODE(os.stat(s.login_path()).st_mode) == 0o600
print(s.run(["status"]))
assert s.run(["toggle"]) == "Paused"
S["playing"] = False; assert s.run(["toggle"]) == "Playing"
assert s.run(["up"]) == "Volume 100%"; assert s.run(["down"]) == "Volume 90%"; assert s.run(["volume", "40"]) == "Volume 40%"
S["sup"] = False; assert "can't be changed" in err("up")
assert s.run(["next"]) == "Next" and s.run(["prev"]) == "Previous"
assert s.run(["use", "living"]) == "Now using Living Room"
assert s.run(["playlist", "Dinner"]) == "Playing Dinner" and S["log"][-1][3] == {"context_uri": "u2"}
S["active"] = None; assert s.run(["status"]) == "Nothing playing"; s.run(["toggle"]); assert S["log"][-1][2] == {"device_id": "d2"}
print(s.run(["devices"]), s.run(["playlists"]))
assert "No playlist" in err("playlist", "zzz")
d = s.load(); d["expires_at"] = 0; s.save(d)
import subprocess, sys
code = "import sys,spotify_remote as s; s.API=s.ACCOUNTS=%r; s.CONFIG_DIR=%r; print(s.run(['status']))" % (s.API, s.CONFIG_DIR)
ps = [subprocess.Popen([sys.executable, "-c", code]) for _ in range(4)]
assert all(p.wait() == 0 for p in ps); assert S["refreshes"] == 1, S["refreshes"]
assert s.load()["default_device"] == "Living Room"
for c, t in ((429, "Wait 7"), (404, "No active"), (401, "login again"), (403, "m")): S["fail"] = c; assert t in err("pause")
srv.shutdown(); srv.server_close(); assert "Can't reach" in err("status")
assert s.run([]).startswith("Small Spotify")
print("ALL OK")
