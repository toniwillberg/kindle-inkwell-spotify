#!/usr/bin/env python3
"""Full-screen Spotify remote for Inkwell on a Kindle Paperwhite 4.

By Toni Willberg.

  player.py                 run on the Kindle
  player.py --picture FILE  draw one example screen to a picture and stop
"""
import array
import fcntl
import glob
import hashlib
import json
import mmap
import os
import queue
import select
import struct
import subprocess
import sys
import threading
import time
import traceback

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cast  # noqa: E402
import quick  # noqa: E402
import spotify_remote as spotify  # noqa: E402

spotify.send = quick.send

W, H = 1072, 1448
M = 48                  # side margin
ROWS, LISTS = 5, 10     # speakers and playlists on one page
QUIT_AFTER = 15 * 60    # back to the home screen, unless charging
SCREEN = "/tmp/spotify-screen.pgm"
FONTS = "/usr/share/fonts/inkwell"
SPOTIFY_APP = "CC32E753"  # Spotify's own app on Google speakers
WEATHER = "/mnt/us/linux/dashboard.cache"
POWER = "/sys/class/power_supply"


def slurp(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


# --- text -------------------------------------------------------------------

def find_font(*patterns):
    for pattern in patterns:
        found = sorted(glob.glob(pattern, recursive=True))
        if found:
            return found[0]
    return None


THAI = find_font("/usr/share/fonts/**/NotoSansThai-Regular.*",
                 "/usr/share/fonts/**/NotoSansThai*.ttf")
CJK = find_font("/usr/share/fonts/**/NotoSansCJK-Regular.*",
                "/usr/share/fonts/**/NotoSansCJK*")
cache = {}


FACES = {False: "Inter-Regular", True: "Inter-SemiBold",
         "title": "Cormorant-Bold", "italic": "Cormorant-Italic"}


def font(size, face=False, script=None):
    key = (size, face, script)
    if key not in cache:
        other = {"thai": THAI, "cjk": CJK}.get(script)
        if other and face in ("title", "italic"):
            size = round(size * 0.78)  # these look larger than Cormorant
        cache[key] = ImageFont.truetype(other or f"{FONTS}/{FACES[face]}.ttf",
                                        size)
    return cache[key]


def script_of(ch):
    n = ord(ch)
    if 0x0E00 <= n <= 0x0E7F and THAI:
        return "thai"
    if CJK and (0x2E80 <= n <= 0x9FFF or 0xAC00 <= n <= 0xD7AF
                or 0xF900 <= n <= 0xFAFF or 0xFF00 <= n <= 0xFFEF):
        return "cjk"
    return None


def runs(text):
    """The text in pieces that each need one font."""
    out = []
    for ch in text:
        script = out[-1][0] if ch == " " and out else script_of(ch)
        if out and out[-1][0] == script:
            out[-1][1] += ch
        else:
            out.append([script, ch])
    return out


def width(text, size, bold=False):
    return sum(font(size, bold, s).getlength(t) for s, t in runs(text))


def fit(text, size, room, bold=False):
    if width(text, size, bold) <= room:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if width(text[:mid].rstrip() + "…", size, bold) <= room:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + "…"


def write(d, x, y, text, size, bold=False, fill=0, anchor="l"):
    """y is the baseline. anchor: l, m or r."""
    if anchor != "l":
        w = width(text, size, bold)
        x -= w if anchor == "r" else w / 2
    for script, piece in runs(text):
        f = font(size, bold, script)
        d.text((x, y), piece, font=f, fill=fill, anchor="ls")
        x += f.getlength(piece)


def wrap(text, size, room, lines, face):
    out, words = [], text.split()
    while words and len(out) < lines - 1:
        n = 1
        while (n < len(words)
               and width(" ".join(words[:n + 1]), size, face) <= room):
            n += 1
        out.append(fit(" ".join(words[:n]), size, room, face))
        words = words[n:]
    if words:
        out.append(fit(" ".join(words), size, room, face))
    return out


# --- the page ---------------------------------------------------------------
# Made for e-ink: it should look printed. Type and white space do the work, and
# solid black is kept for what matters: play, the volume and what is in use.
# The page is made of parts. Each names the values it shows, and is drawn
# again only when one of them changes, so nothing else on the screen moves.

VOL_X, VOL_STEP, VOL_BARS = 164, 38, 20
ROW_TOP, ROW = 772, 56
LIST_TOP, LIST_ROW = 1126, 62
COLUMN = (W - 2 * M - 56) // 2


def draw_header(img, d, s):
    d.line([(M + 18, 32), (M + 2, 50), (M + 18, 68)], fill=0, width=5,
           joint="curve")
    x = W - M
    for text, room in ((s["clock"], 112), (s["battery"], 96),
                       (s["weather"], 0)):
        write(d, x, 60, text, 28, text == s["clock"], anchor="r")
        x -= room
    if s["message"]:
        text = fit(s["message"], 26, 580, True)
        w = width(text, 26, True)
        d.rounded_rectangle((M + 56, 24, M + 104 + w, 76), 26, fill=0)
        write(d, M + 80, 59, text, 26, True, 255)
    return [(0, 0, 200, 96, ("quit",)), (W - 330, 0, W, 96, ("clean",))]


def draw_title(img, d, s):
    room = W - 2 * M
    if width(s["title"], 124, "title") <= room:
        lines, size, y = [s["title"]], 124, 262
    else:
        size = 92
        lines = wrap(s["title"], size, room, 2, "title")
        y = 278 - 94 * (len(lines) - 1)
    for line in lines:
        write(d, M - 4, y, line, size, "title")
        y += 94
    return []


def draw_artist(img, d, s):
    room = W - 2 * M
    artist = fit(s["artist"], 50, room, "italic")
    write(d, M, 346, artist, 50, "italic")
    room -= width(artist, 50, "italic") + 28
    if s["album"] and room > 160:
        write(d, W - M, 344, fit(s["album"], 28, room), 28, anchor="r")
    return []


def triangle(d, cx, cy, r, way, ink):
    d.polygon([(cx - way * r * .8, cy - r), (cx - way * r * .8, cy + r),
               (cx + way * r * .95, cy)], fill=ink)


def draw_controls(img, d, s):
    cx, cy, r = W // 2, 470, 84
    # Drawn large and made smaller, for a smooth edge.
    disc = Image.new("L", (r * 8, r * 8), 255)
    big = ImageDraw.Draw(disc)
    big.ellipse((0, 0, r * 8 - 1, r * 8 - 1), fill=0)
    c = r * 4
    if s["playing"]:
        for x in (c - 88, c + 88):
            big.rounded_rectangle((x - 40, c - 140, x + 40, c + 140), 14,
                                  fill=255)
    else:
        triangle(big, c + 14, c, 150, 1, 255)
    img.paste(disc.resize((r * 2, r * 2), Image.LANCZOS), (cx - r, cy - r))
    taps = [(cx - r, cy - r, cx + r - 1, cy + r - 1, ("toggle",))]
    for way, action in ((-1, "prev"), (1, "next")):
        x = cx + way * 250
        triangle(d, x - way * 6, cy, 34, way, 0)
        d.rectangle((x + way * 32 - 5, cy - 34, x + way * 32 + 5, cy + 34),
                    fill=0)
        taps.append((x - 110, cy - 76, x + 110, cy + 76, (action,)))
    return taps


def draw_volume(img, d, s):
    base, volume = 652, s["volume"]
    for x, action in ((M + 20, "down"), (W - M - 20, "up")):
        d.rectangle((x - 20, base - 23, x + 20, base - 18), fill=0)
    d.rectangle((W - M - 23, base - 40, W - M - 18, base), fill=0)
    taps = [(0, 572, VOL_X - 22, 684, ("down",)),
            (W - VOL_X + 22, 572, W, 684, ("up",))]
    on = -(-(volume or 0) * VOL_BARS // 100)
    for i in range(VOL_BARS):
        x = VOL_X + i * VOL_STEP
        tall = 14 + round(i * 2.6)
        if i < on:
            d.rounded_rectangle((x, base - tall, x + 21, base), 5, fill=0)
        else:
            d.rounded_rectangle((x, base - tall, x + 21, base), 5, outline=0,
                                width=2)
        taps.append((x - 8, 572, x + VOL_STEP - 9, 684,
                     ("volume", (i + 1) * 100 // VOL_BARS)))
    return taps


def heading(d, y, text, key, count, page, size):
    write(d, M - 25, y + 2, text, 62, "title")  # hangs left of its list
    pages = max(1, -(-count // size))
    if pages == 1:
        return []
    write(d, W - 176, y - 4, f"{page % pages + 1} / {pages}", 26, True,
          anchor="m")
    taps = []
    for x, way in ((W - 290, -1), (W - M - 12, 1)):
        d.line([(x - way * 8, y - 30), (x + way * 8, y - 14),
                (x - way * 8, y + 2)], fill=0, width=5, joint="curve")
        taps.append((x - 58, y - 48, x + 57, y + 17, ("page", key, way)))
    return taps


def on_page(items, page, size):
    first = page % max(1, -(-len(items) // size)) * size
    return items[first:first + size]


def draw_speakers(img, d, s):
    return heading(d, 750, "Play on", "speakers", s["speaker_count"],
                   s["speaker_page"], ROWS)


def draw_row(i):
    y = ROW_TOP + i * ROW

    def draw(img, d, s):
        r = s[f"row{i}"]
        if not r:
            if i == 0 and not s["speaker_count"]:
                write(d, M, y + 38, "Looking for speakers…", 28)
            return []
        on = r["active"]
        if on:
            d.rounded_rectangle((M - 24, y + 1, W - M + 24, y + ROW - 3), 27,
                                fill=0)
        ink = 255 if on else 0
        write(d, M, y + 38, fit(r["name"], 30, 420, on), 30, on, ink)
        if r["song"] != "Nothing playing":
            write(d, W - M, y + 37, fit(r["song"], 24, 500), 24, False, ink,
                  "r")
        return [(M - 24, y + 1, W - M + 24, y + ROW - 3, ("use", r["name"]))]
    return draw


def draw_playlists(img, d, s):
    taps = heading(d, LIST_TOP - 18, "Playlists", "playlists",
                   len(s["playlists"]), s["playlist_page"], LISTS)
    names = on_page(s["playlists"], s["playlist_page"], LISTS)
    for i, name in enumerate(names):
        x, y = M + i % 2 * (COLUMN + 56), LIST_TOP + i // 2 * LIST_ROW
        on = name == s["playlist"]
        if on:
            d.rounded_rectangle((x - 24, y + 3, x + COLUMN + 16,
                                 y + LIST_ROW - 4), 27, fill=0)
        write(d, x, y + 41, fit(name, 30, COLUMN - 12, on), 30, on,
              255 if on else 0)
        taps.append((x - 24, y + 3, x + COLUMN + 16, y + LIST_ROW - 4,
                     ("playlist", name)))
    return taps


# (top, bottom, values shown, how to draw it)
PARTS = [
    (0, 100, ("clock", "battery", "weather", "message"), draw_header),
    (100, 300, ("title",), draw_title),
    (300, 376, ("artist", "album"), draw_artist),
    (376, 580, ("playing",), draw_controls),
    (580, 698, ("volume",), draw_volume),
    (698, ROW_TOP, ("speaker_count", "speaker_page"), draw_speakers),
    *[(ROW_TOP + i * ROW, ROW_TOP + (i + 1) * ROW,
       (f"row{i}",) + (("speaker_count",) if i == 0 else ()), draw_row(i))
      for i in range(ROWS)],
    (ROW_TOP + ROWS * ROW, H, ("playlists", "playlist_page", "playlist"),
     draw_playlists)]


class Page:
    def __init__(self):
        self.img = Image.new("L", (W, H), 255)
        self.d = ImageDraw.Draw(self.img)
        self.keys, self.taps = [None] * len(PARTS), [[] for _ in PARTS]

    def update(self, state):
        """Draws what changed and returns those parts' (top, bottom)."""
        rows = on_page(state["speakers"], state["speaker_page"], ROWS)
        state = dict(state, speaker_count=len(state["speakers"]), **{
            f"row{i}": rows[i] if i < len(rows) else None for i in range(ROWS)})
        changed = []
        for i, (top, bottom, names, draw) in enumerate(PARTS):
            key = [state[n] for n in names]
            if key != self.keys[i]:
                self.d.rectangle((0, top, W, bottom - 1), fill=255)
                self.taps[i] = draw(self.img, self.d, state)
                self.keys[i] = key
                changed.append((top, bottom))
        return changed

    def at(self, x, y):
        """The (box, action) under a finger."""
        for part in self.taps:
            for x0, y0, x1, y1, action in part:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    return (x0, y0, x1 + 1, y1 + 1), action
        return None, None


# --- the e-ink panel ----------------------------------------------------------

# Fast black and white, greys without a blink, and greys with a full flash.
A2, GL16, GC16 = 6, 3, 2
SEND_UPDATE = 0x4050462E  # the Paperwhite 4's 80-byte update


class Panel:
    """Changes only the pixels that differ. If the screen isn't set up as
    expected, every change goes through show-picture, slowly but surely."""

    def __init__(self):
        self.shown = None  # what the panel shows now
        self.mem = self.fd = None
        self.marker = int(time.time()) & 0xFFFFFF

    def whole(self, img):
        img.save(SCREEN, "PPM")
        subprocess.run(["show-picture", SCREEN], timeout=20,
                       stdout=subprocess.DEVNULL)
        self.shown = img.copy()
        if self.fd is None:
            self.connect()

    def connect(self):
        try:
            self.fd = os.open("/dev/fb0", os.O_RDWR)
            var, fix = array.array("I", [0] * 40), bytearray(128)
            fcntl.ioctl(self.fd, 0x4600, var)
            fcntl.ioctl(self.fd, 0x4602, fix)
            xres, yres, _, _, xoff, yoff, bits, grey = var[:8]
            # fb_fix_screeninfo on 32-bit Arm: id[16], smem_start, smem_len...
            size = struct.unpack_from("I", fix, 20)[0]
            self.stride = struct.unpack_from("I", fix, 44)[0]
            if (xres, yres, bits, grey) != (W, H, 8, 1) or self.stride < W:
                raise ValueError(f"screen is {xres}x{yres}, {bits} bits, "
                                 f"grey {grey}, line {self.stride}")
            self.start = yoff * self.stride + xoff
            mem = mmap.mmap(self.fd, size)
            # Is this really where show-picture just drew?
            off = 0
            for y in range(20, H, 97):
                at = self.start + y * self.stride
                line = Image.frombytes("L", (W, 1), mem[at:at + W])
                wanted = self.shown.crop((0, y, W, y + 1))
                off = max(off, ImageStat.Stat(
                    ImageChops.difference(line, wanted)).mean[0])
            if off > 12:
                raise ValueError(f"the picture isn't there (off by {off:.0f})")
            self.mem = mem
            print("Partial updates on", flush=True)
        except (OSError, ValueError, struct.error) as e:
            print("Partial updates off:", e, flush=True)

    def put(self, img, box, waveform, mode=0):
        """Copies a box of the picture to the screen."""
        x0, y0, x1, y1 = box
        piece = img.crop(box)
        data, w = piece.tobytes(), x1 - x0
        at = self.start + y0 * self.stride + x0
        for i in range(0, len(data), w):
            self.mem[at:at + w] = data[i:i + w]
            at += self.stride
        self.shown.paste(piece, box[:2])
        self.marker += 1
        update = struct.pack("20I", y0, x0, w, y1 - y0, waveform, mode,
                             self.marker, 0x1000, *[0] * 12)
        for wait in (0.03, 0.1, 0.3, None):
            try:
                fcntl.ioctl(self.fd, SEND_UPDATE, update)
                break
            except OSError:
                if wait is None:
                    raise
                time.sleep(wait)

    def show(self, img, parts):
        """Brings (top, bottom) parts of the picture to the screen."""
        if self.shown is None:
            return self.whole(img)
        boxes, joined = [], []
        for top, bottom in sorted(parts):  # overlapping parts count as one
            if joined and top < joined[-1][1]:
                joined[-1][1] = max(bottom, joined[-1][1])
            else:
                joined.append([top, bottom])
        for top, bottom in joined:
            part = (0, top, W, bottom)
            box = ImageChops.difference(img.crop(part),
                                        self.shown.crop(part)).getbbox()
            if box:
                boxes.append((box[0], box[1] + top, box[2], box[3] + top))
        if not boxes:
            return None
        if self.mem is None:
            return self.whole(img)
        try:
            for box in boxes:
                self.put(img, box, GL16)
        except OSError as e:
            print("Partial updates stopped:", e, flush=True)
            self.mem = None
            self.whole(img)
        return None

    def press(self, box):
        """Turns a button black at once, to show it was felt."""
        if self.mem is None:
            return
        img = self.shown.copy()
        flipped = self.shown.crop(box).point(lambda v: 0 if v > 127 else 255)
        img.paste(flipped, box[:2])
        try:
            self.put(img, box, A2)
        except OSError as e:
            print("Couldn't show the press:", e, flush=True)

    def clean(self, img):
        """One flash of the whole screen, against ghosting."""
        if self.mem is None:
            return self.whole(img)
        try:
            self.put(img, (0, 0, W, H), GC16, 1)
        except OSError:
            self.whole(img)
        return None


# --- touch panel and power button -----------------------------------------------

EVENT = struct.Struct("llHHi")


def input_devices():
    """(touch panels, power buttons) as /dev/input paths."""
    panels, power = [], []

    def bits(line):  # hex words, most significant first
        words = [int(w, 16) for w in line.split("=", 1)[1].split()]
        size = struct.calcsize("l") * 8
        return sum(w << (size * i) for i, w in enumerate(reversed(words)))

    for block in slurp("/proc/bus/input/devices").split("\n\n"):
        node, absolute, keys = None, 0, 0
        for line in block.splitlines():
            if line.startswith("H: Handlers="):
                node = next((w for w in line.replace("=", " ").split()
                             if w.startswith("event")), None)
            elif line.startswith("B: ABS="):
                absolute = bits(line)
            elif line.startswith("B: KEY="):
                keys = bits(line)
        if node and absolute >> 0x35 & 1:
            panels.append("/dev/input/" + node)
        elif node and keys >> 116 & 1:
            power.append("/dev/input/" + node)
    return panels, power


class Touch:
    """Turns the panel's events into taps."""
    SLOTS = 10

    def __init__(self, fd=None):
        self.fd, self.slot, self.start = fd, 0, None
        self.x, self.y = self.now(0x35), self.now(0x36)
        self.down = self.began = False

    def now(self, code):
        """The panel's present value for the first finger: it only reports
        changes, so a tap on the same spot would otherwise have no place."""
        values = array.array("i", [code] + [0] * self.SLOTS)
        size = len(values) * 4
        try:
            fcntl.ioctl(self.fd, 2 << 30 | size << 16 | ord("E") << 8 | 0x0A,
                        values)
            return values[1]
        except (OSError, TypeError):
            return 0

    def feed(self, kind, code, value):
        """A tap's (x, y) when a finger lifts, otherwise None."""
        if kind == 3 and code == 0x2F:
            self.slot = value
        elif kind == 3 and self.slot == 0:
            if code == 0x35:
                self.x = value
            elif code == 0x36:
                self.y = value
            elif code == 0x39:
                if value >= 0:
                    self.began = True
                else:
                    self.down = False
        elif kind == 0:
            if self.began:
                self.start, self.down, self.began = (self.x, self.y), True, False
            elif not self.down and self.start:
                start, self.start = self.start, None
                if (abs(start[0] - self.x) < 60 and abs(start[1] - self.y) < 60):
                    return start
        return None


# --- the app ----------------------------------------------------------------------

class App:
    def __init__(self):
        self.lock = threading.Lock()
        self.wake_r, self.wake_w = os.pipe()
        os.set_blocking(self.wake_r, False)
        os.set_blocking(self.wake_w, False)
        self.player, self.devices, self.cast = None, [], []
        self.playlists, self.lists_known = {}, False  # name: address
        self.pages = {"speakers": 0, "playlists": 0}
        self.message, self.message_until, self.problem = "", 0, ""
        self.loaded, self.tapped = False, 0
        self.volume, self.volume_until = None, 0
        self.page, self.panel = Page(), Panel()
        self.jobs = queue.Queue(8)
        self.poll_now = threading.Event()
        self.watcher = cast.Watcher()
        self.known_file = os.path.join(spotify.CONFIG_DIR, "devices.json")
        try:
            self.known = json.loads(slurp(self.known_file) or "{}")
        except ValueError:
            self.known = {}

    def changed(self):
        try:
            os.write(self.wake_w, b"x")
        except BlockingIOError:
            pass

    def say(self, text, seconds=5):
        with self.lock:
            self.message, self.message_until = text, time.time() + seconds
        self.changed()

    # background threads

    def poll(self):
        checked = 0
        while True:
            self.poll_now.clear()
            began = time.time()
            try:
                player = spotify.call("GET", "/me/player")
                if time.time() - checked > 15:
                    devices = spotify.devices()
                    checked = time.time()
                    self.remember(devices)
                else:
                    devices = self.devices
                if not self.lists_known:
                    lists = {}
                    for item in spotify.playlists():
                        if item.get("name"):
                            lists.setdefault(item["name"], item["uri"])
                    with self.lock:
                        self.playlists = lists
                        self.lists_known = True
                with self.lock:
                    # An answer from before a tap would undo it on the screen.
                    if self.tapped < began and not self.jobs.unfinished_tasks:
                        # Speakers report a new volume seconds later.
                        if (time.time() < self.volume_until
                                and (player or {}).get("device")):
                            player["device"]["volume_percent"] = self.volume
                        self.player, self.devices = player, devices
                    self.problem = ""
            except Exception as e:
                with self.lock:
                    self.problem = str(e) or type(e).__name__
                if not isinstance(e, spotify.RemoteError):
                    traceback.print_exc()
            self.loaded = True
            self.changed()
            if self.poll_now.wait(5):
                time.sleep(0.8)  # Spotify needs a moment after a command
                checked = 0

    def watch_speakers(self):
        while True:
            rows = self.watcher.playing()
            with self.lock:
                self.cast = rows
            self.changed()
            time.sleep(20)

    def work(self):
        while True:
            action = self.jobs.get()
            try:
                # Of several volume taps in a row only the last one counts.
                if not (action[0] == "volume" and self.jobs.queue
                        and self.jobs.queue[0][0] == "volume"):
                    self.act(action)
            except Exception as e:
                self.say(str(e) or type(e).__name__)
                if not isinstance(e, spotify.RemoteError):
                    traceback.print_exc()
            self.jobs.task_done()
            self.poll_now.set()

    def act(self, action):
        name = action[0]
        if name == "use":
            if not self.sees(action[1]):
                self.wake(action[1])
            spotify.use(action[1])
        elif name == "playlist":
            spotify.play({"context_uri": self.playlists[action[1]]})
        elif name == "volume":
            spotify.set_volume(action[1])
        else:
            spotify.run([name])

    def remember(self, devices):
        """Keeps each device's id, to call one that has left the list."""
        ids = {d["name"]: d["id"] for d in devices if d.get("id")}
        if not ids.items() <= self.known.items():
            self.known.update(ids)
            with open(self.known_file + ".new", "w") as f:
                json.dump(self.known, f)
            os.replace(self.known_file + ".new", self.known_file)

    @staticmethod
    def sees(name):
        return any(d["name"].casefold() == name.casefold() and d.get("id")
                   for d in spotify.devices())

    def wake(self, name):
        """Gets a speaker without Spotify running back on Spotify's list."""
        self.say(f"Waking {name}…", 25)
        # 1. Call it by its id. Google speakers make theirs from their name.
        for ident in dict.fromkeys(filter(None, (
                self.known.get(name), hashlib.md5(name.encode()).hexdigest()))):
            try:
                spotify.call("PUT", "/me/player", body={"device_ids": [ident]})
            except spotify.RemoteError as e:
                print("wake by id:", e, flush=True)
                continue
            time.sleep(1.5)
            if self.sees(name):
                print("woken by id", flush=True)
                return self.say("", 0)
        # 2. Open Spotify on it, as casting from a phone does.
        place, session = self.watcher.place(name), None
        if place:
            try:
                speaker = cast.Speaker(*place, seconds=10)
                with speaker.s:
                    session = speaker.launch(SPOTIFY_APP)
                for _ in range(6):
                    time.sleep(1.5)
                    if self.sees(name):
                        print("woken by opening Spotify", flush=True)
                        return self.say("", 0)
                print("opened Spotify, but it isn't on the list", flush=True)
                speaker = cast.Speaker(*place)  # leave it as it was
                with speaker.s:
                    speaker.stop(session)
            except (OSError, ValueError, KeyError) as e:
                print("open Spotify:", e, flush=True)
        raise spotify.RemoteError(
            f'Couldn\'t wake it. Say "Hey Google, play Spotify" to {name}')

    def expect(self, action):
        """Shows what a tap will do right away, before Spotify answers, and
        returns what to ask Spotify for (None for nothing)."""
        name = action[0]
        with self.lock:
            p = dict(self.player or {})
            device = dict(p.get("device") or {})
            if name == "toggle":
                p["is_playing"] = not p.get("is_playing")
                action = ("play",) if p["is_playing"] else ("pause",)
            elif name in ("up", "down", "volume"):
                now = device.get("volume_percent")
                if now is None or device.get("supports_volume") is False:
                    self.message = "This speaker's volume can't be changed here"
                    self.message_until = time.time() + 5
                    return None
                now = (action[1] if name == "volume" else
                       max(0, min(100, now + (5 if name == "up" else -5))))
                device["volume_percent"] = now
                action = ("volume", now)
                self.volume, self.volume_until = now, time.time() + 6
            elif (name == "use" and device.get("name")
                  and any(d["name"] == action[1] for d in self.devices)):
                device["name"] = action[1]
                device["volume_percent"] = None
                self.volume_until = 0
            elif name == "playlist":
                p["context"] = {"uri": self.playlists.get(action[1])}
                p["is_playing"] = True
            if device:
                p["device"] = device
            if self.player:
                self.player = p
            self.tapped = time.time()
        return action

    # what to show

    def speakers(self):
        """The speakers on the network and every device Spotify sees, once
        each, with the one in use first in its own right."""
        rows = {n.casefold(): {"name": n, "song": song, "active": False}
                for n, song in self.cast}
        for d in self.devices:
            if not d.get("id"):
                continue
            row = rows.setdefault(d["name"].casefold(), {
                "name": d["name"], "song": "Spotify open", "active": False})
            row["name"] = d["name"]  # as Spotify spells it, to switch to it
            row["active"] = bool(d.get("is_active"))
        return list(rows.values())

    def state(self):
        with self.lock:
            p = self.player or {}
            item, device = p.get("item") or {}, p.get("device") or {}
            show = item.get("show") or {}
            speakers = self.speakers()
            for s in speakers:  # the player knows better than an older list
                if device.get("name"):
                    s["active"] = s["name"] == device["name"]
            context = (p.get("context") or {}).get("uri")
            message = self.message if time.time() < self.message_until else ""
            if item:
                title = item.get("name") or "Unknown"
            elif self.problem:
                title = self.problem
            else:
                title = "Nothing playing" if self.loaded else "Connecting…"
            now = next((line.split("\t") for line in slurp(WEATHER).splitlines()
                        if line.startswith("now\t")), ["", ""])
            battery = slurp(f"{POWER}/bd71827_bat/capacity")
            return {
                "title": title,
                "artist": ", ".join(a["name"] for a in item.get("artists", []))
                or show.get("name", ""),
                "album": (item.get("album") or {}).get("name", ""),
                "playing": bool(p.get("is_playing")),
                "volume": device.get("volume_percent"),
                "speakers": speakers, "playlists": list(self.playlists),
                "playlist": next((n for n, uri in self.playlists.items()
                                  if context and uri == context), None),
                "speaker_page": self.pages["speakers"],
                "playlist_page": self.pages["playlists"],
                "message": message or (self.problem if item else ""),
                "weather": now[1], "clock": time.strftime("%H:%M"),
                "battery": battery and battery + "%"}

    def tap(self, x, y):
        """False to leave the app."""
        box, action = self.page.at(x, y)
        if not action:
            return True
        if action[0] == "quit":
            return False
        if action[0] == "clean":
            self.panel.clean(self.page.img)
            return True
        # Most taps change what is shown at once. These two have to wait for
        # Spotify, so the button itself answers.
        if action[0] in ("prev", "next"):
            box = (box[0] + 50, box[1] + 24, box[2] - 50, box[3] - 24)
            self.panel.press(box)
            self.undo.append((box[1], box[3]))
        if action[0] == "page":
            self.pages[action[1]] += action[2]
            return True
        action = self.expect(action)
        if action:
            try:
                self.jobs.put_nowait(action)
            except queue.Full:
                pass
        return True

    def run(self):
        panels, buttons = input_devices()
        fds, touch = {}, None
        for path in panels[:1] + buttons:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            fds[fd] = Touch(fd) if path in panels else None
            touch = fds[fd] or touch
        if touch is None:
            raise RuntimeError("no touch panel found")
        for job in (self.poll, self.watch_speakers, self.work):
            threading.Thread(target=job, daemon=True).start()
        self.undo, touched = [], time.time()  # undo: pressed buttons
        going = True
        while going:
            parts = self.page.update(self.state()) + self.undo
            self.undo = []
            self.panel.show(self.page.img, parts)
            ready, _, _ = select.select([self.wake_r, *fds], [], [], 5)
            for fd in ready:
                try:
                    data = os.read(fd, EVENT.size * 64)
                except BlockingIOError:
                    continue
                if fd == self.wake_r:
                    continue
                for *_, kind, code, value in EVENT.iter_unpack(data):
                    if fds[fd] is None:
                        if (kind, code, value) == (1, 116, 1):
                            going = False
                        continue
                    spot = fds[fd].feed(kind, code, value)
                    if spot:
                        touched = time.time()
                        going = going and self.tap(*spot)
            if (time.time() - touched > QUIT_AFTER
                    and slurp(f"{POWER}/bd71827_ac/online") != "1"):
                going = False
        try:  # Inkwell's apps pass the finger's last place on like this
            with open("/run/own/touch", "w") as f:
                f.write(f"{touch.x} {touch.y}\n")
        except OSError:
            pass


EXAMPLE = {
    "title": "Song Title",
    "artist": "Artist Name", "album": "Album name",
    "playing": True, "volume": 40, "speakers": [
        {"name": "Bedroom speaker", "song": "Nothing playing", "active": False},
        {"name": "Living Room display", "song": "Song Title - Artist Name", "active": True},
        {"name": "TV Samsung", "song": "Nothing playing", "active": False},
        {"name": "My phone", "song": "Spotify open", "active": False},
        {"name": "My laptop", "song": "Spotify open", "active": False},
        {"name": "Kitchen", "song": "Nothing playing", "active": False}],
    "playlists": ["Dinner", "Focus", "Morning", "Road trip", "Party", "Jazz",
                  "Workout", "Sleep", "Rock", "Thai hits", "More"],
    "speaker_page": 0, "playlist_page": 0, "message": "",
    "playlist": "Morning",
    "weather": "31°", "battery": "82%", "clock": "09:50"}

if __name__ == "__main__":
    if sys.argv[1:2] == ["--picture"]:
        page = Page()
        page.update(EXAMPLE)
        page.img.save(sys.argv[2])
        sys.exit()
    code = 0
    try:
        App().run()
    except Exception:
        traceback.print_exc()
        code = 1
    sys.stderr.flush()
    os._exit(code)  # don't wait for a request that is still under way
