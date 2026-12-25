#!/usr/bin/env python3
"""What each Google/Nest speaker on the home network is playing, whoever
started it. Asks the speakers themselves (Google Cast). Run on its own it
shows the list. The player uses it to open Spotify on a speaker, as casting
does.

By Toni Willberg.
"""
import concurrent.futures as futures
import json
import socket
import ssl
import struct
import threading
import time
import urllib.request

NS = "urn:x-cast:com.google.cast."
MDNS = ("224.0.0.251", 5353)
SERVICE = b"\x0b_googlecast\x04_tcp\x05local\x00"


# --- finding the speakers ---------------------------------------------------

def my_address():
    """The Kindle's own Wi-Fi address (connect() on UDP sends nothing)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 53))
        return s.getsockname()[0]


def read_name(packet, at):
    labels, end, jumps = [], None, 0
    while True:
        n = packet[at]
        if n >= 0xC0:
            jumps += 1
            if jumps > 20:
                raise ValueError("name loops")
            end = end or at + 2
            at = struct.unpack_from(">H", packet, at)[0] & 0x3FFF
        elif n == 0:
            return b".".join(labels).lower(), end or at + 1
        else:
            labels.append(packet[at + 1:at + 1 + n])
            at += 1 + n


def read_answer(packet):
    """{port: name} of the speakers and groups in one mDNS answer."""
    _, _, questions, *counts = struct.unpack_from(">6H", packet)
    at, ports, names = 12, {}, {}
    for _ in range(questions):
        at = read_name(packet, at)[1] + 4
    for _ in range(sum(counts)):
        owner, at = read_name(packet, at)
        kind, _, _, size = struct.unpack_from(">HHIH", packet, at)
        at += 10
        if b"_googlecast" in owner:
            if kind == 33:
                ports[owner] = struct.unpack_from(">H", packet, at + 4)[0]
            elif kind == 16:
                i = at
                while i < at + size:
                    text = packet[i + 1:i + 1 + packet[i]]
                    if text.startswith(b"fn="):
                        names[owner] = text[3:].decode("utf-8", "replace")
                    i += 1 + packet[i]
        at += size
    return {ports[o]: names[o] for o in ports if o in names}


def ask_mdns(me, seconds=3):
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                     socket.inet_aton(me))
        s.bind((me, 0))
        query = struct.pack(">6H", 0, 0, 1, 0, 0, 0) + SERVICE + b"\0\x0c\x80\x01"
        end = time.time() + seconds
        for _ in range(2):
            s.sendto(query, MDNS)
        while (left := end - time.time()) > 0:
            s.settimeout(left)
            try:
                packet, sender = s.recvfrom(9000)
            except OSError:
                break
            try:
                for port, name in read_answer(packet).items():
                    found[(sender[0], port)] = name
            except (ValueError, IndexError, struct.error):
                pass
    return found


def probe(ip):
    """The speaker's name if there is one at this address."""
    try:
        socket.create_connection((ip, 8009), 1.5).close()
    except OSError:
        return None
    try:
        with urllib.request.urlopen(
                f"http://{ip}:8008/setup/eureka_info?params=name",
                timeout=3) as r:
            name = json.loads(r.read(65536)).get("name")
            if name:
                return name
    except (OSError, ValueError, AttributeError):
        pass
    try:  # it won't tell its name, but does it talk like a speaker?
        now_playing(ip, 8009)
        return "Speaker " + ip.rsplit(".", 1)[1]
    except Exception:
        return None


def scan(me):
    """Tries every address next to ours, for when a firewall eats mDNS."""
    ips = [me.rsplit(".", 1)[0] + f".{i}" for i in range(1, 255)]
    with futures.ThreadPoolExecutor(64) as pool:
        return {(ip, 8009): name
                for ip, name in zip(ips, pool.map(probe, ips)) if name}


def discover(say=lambda text: None):
    me = my_address()
    say(f"The Kindle's address is {me}")
    try:
        found = ask_mdns(me)
    except OSError as e:
        say(f"Quick search failed: {e}")
        found = {}
    say(f"Quick search found {len(found)}")
    if not found:
        found = scan(me)
        say(f"Full search of {me.rsplit('.', 1)[0]}.1-254 found {len(found)}")
    return found


# --- asking one speaker -----------------------------------------------------

def varint(n):
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def pack(to, namespace, payload):
    message = b"\x08\x00"
    for field, value in ((2, "sender-kindle"), (3, to), (4, NS + namespace)):
        message += bytes([field << 3 | 2]) + varint(len(value)) + value.encode()
    body = json.dumps(payload).encode()
    message += b"\x28\x00\x32" + varint(len(body)) + body
    return struct.pack(">I", len(message)) + message


def unpack(message):
    """The JSON inside a message."""
    at = 0

    def number():
        nonlocal at
        value = shift = 0
        while True:
            byte = message[at]
            at += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value

    while at < len(message):
        tag = number()
        if tag & 7 == 0:
            number()
        elif tag & 7 == 2:
            size = number()
            if tag >> 3 == 6:
                return json.loads(message[at:at + size])
            at += size
        else:
            break
    return {}


# Speakers use certificates that no authority signs, so there is nothing to
# check them against. Nothing private is sent.
TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
TLS.check_hostname = False
TLS.verify_mode = ssl.CERT_NONE


class Speaker:
    def __init__(self, ip, port, seconds=4):
        self.end = time.time() + seconds
        raw = socket.create_connection((ip, port), 2)
        try:
            self.s = TLS.wrap_socket(raw)
        except BaseException:
            raw.close()
            raise

    def read(self, size):
        data = b""
        while len(data) < size:
            left = self.end - time.time()
            if left <= 0:
                raise TimeoutError("no answer")
            self.s.settimeout(left)
            part = self.s.recv(size - len(data))
            if not part:
                raise ConnectionError("closed")
            data += part
        return data

    def launch(self, app_id):
        """Opens an app and returns its session, once it is there."""
        self.s.sendall(pack("receiver-0", "tp.connection", {"type": "CONNECT"}))
        self.s.sendall(pack("receiver-0", "receiver", {
            "type": "LAUNCH", "appId": app_id, "requestId": 2}))
        while True:
            reply = self.next()
            if reply.get("type") == "LAUNCH_ERROR":
                raise ValueError(reply.get("reason") or "refused")
            if reply.get("type") == "RECEIVER_STATUS":
                for app in (reply.get("status") or {}).get("applications") or []:
                    if app.get("appId") == app_id:
                        return app["sessionId"]

    def stop(self, session):
        self.s.sendall(pack("receiver-0", "receiver", {
            "type": "STOP", "sessionId": session, "requestId": 3}))

    def next(self):
        size = struct.unpack(">I", self.read(4))[0]
        if size > 1 << 20:
            raise ValueError("answer too long")
        return unpack(self.read(size))

    def ask(self, to, namespace, answer):
        self.s.sendall(pack(to, "tp.connection", {"type": "CONNECT"}))
        self.s.sendall(pack(to, namespace,
                            {"type": "GET_STATUS", "requestId": 1}))
        while True:
            reply = self.next()
            if reply.get("type") == answer:
                return reply.get("status")


def describe(media, app):
    if not media or media.get("playerState") == "IDLE":
        return "Nothing playing"
    about = (media.get("media") or {}).get("metadata") or {}
    title = about.get("title") or about.get("songName")
    artist = (about.get("artist") or about.get("albumArtist")
              or about.get("subtitle"))
    text = " - ".join(x for x in (title, artist) if x) or app
    return text + (" (paused)" if media.get("playerState") == "PAUSED" else "")


def now_playing(ip, port):
    speaker = Speaker(ip, port)
    with speaker.s:
        status = speaker.ask("receiver-0", "receiver", "RECEIVER_STATUS") or {}
        app = next((a for a in status.get("applications") or []
                    if not a.get("isIdleScreen")), None)
        if not app:
            return "Nothing playing"
        name = app.get("displayName") or "Playing"
        if not any(n.get("name") == NS + "media"
                   for n in app.get("namespaces") or []):
            return name
        try:
            media = speaker.ask(app["transportId"], "media", "MEDIA_STATUS")
        except (OSError, ValueError):
            return name
        return describe(media[0] if media else None, name)


# --- for the app --------------------------------------------------

class Watcher:
    """Looks for speakers in the background, so the Dashboard never waits
    long for it."""

    def __init__(self, every=600):
        self.found, self.every = {}, every
        self.looked, self.again = threading.Event(), threading.Event()
        threading.Thread(target=self.look, daemon=True).start()

    def look(self):
        while True:
            try:
                found = discover()
                if found:
                    self.found = found
            except Exception:
                pass  # no Wi-Fi yet
            self.looked.set()
            self.again.wait(self.every if self.found else 30)
            self.again.clear()
            time.sleep(1)

    def place(self, name):
        return next((p for p, n in list(self.found.items())
                     if n.casefold() == name.casefold()), None)

    def playing(self):
        """[(speaker, what it plays)] by name."""
        self.looked.wait(8)
        found = dict(self.found)
        if not found:
            return []

        def one(place):
            try:
                return found[place], now_playing(*place)
            except (OSError, ValueError, KeyError, IndexError, TypeError,
                    AttributeError):
                self.again.set()  # it may have a new address
                return found[place], "Not answering"

        with futures.ThreadPoolExecutor(8) as pool:
            return sorted(pool.map(one, found), key=lambda x: x[0].casefold())


if __name__ == "__main__":
    try:
        places = discover(lambda text: print(text, flush=True))
    except OSError as problem:
        raise SystemExit(f"No Wi-Fi connection: {problem}")
    for place, speaker in sorted(places.items(), key=lambda x: x[1]):
        try:
            song = now_playing(*place)
        except Exception as problem:
            song = f"Not answering ({problem})"
        print(f"{speaker} ({place[0]}): {song}")
    if not places:
        print("No Google speakers found")
