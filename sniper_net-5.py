#!/usr/bin/env python3
"""
SNIPER//NET V7  -  tactical 2D sniper arena with keyboard-driven menus,
LAN chat, a neural console, a local Season profile and a four-slot loadout.

Mac install:  pip3 install pygame
Run (Terminal, not IDLE):  cd "Sniper net game folder" && python3 sniper_net-5.py

CONTROLS
  A / D or arrows ........ move              W / Space / Up ... jump
  Mouse .................. aim               Left click ....... fire
  Hold right click or Q .. scope in          Wheel / 2-finger scroll ... zoom
     (Mac trackpad: two-finger click = right click, or just hold Q)
  Hold Shift (scoped) .... steady aim        R ................ reload
  M ...................... map chooser       T ................ chat
  A (menus) .............. Avatar Lab        TAB .............. in-match loadout
  1-9 .................... quick weapon      V ................ swap primary/secondary
  Z ...................... cycle melee       C ................ melee strike
  X ...................... use utility (medkit or frag grenade)
  G ...................... dash (2.2s cooldown; follows held A/D, else aim)
  Melee perks ............ Fists: double jump   Katana: deflect shots
                           Scythe: ride upward   Chainsaw: +35% move speed
  Left/Right/Up/Down ..... menu navigation   Enter ............ confirm / restart
  L ...................... daily contracts
  ` (backtick) ........... neural console (F1 works too, with fn on a Mac)
  F11 / Alt+Enter ........ fullscreen   Esc ... map chooser / quit (from menu)

FAIR-PLAY PRACTICE (console commands, no UI buttons)
  practice on|off   - practice mode; pauses XP for the session
  aimbot  on|off    - local aim assist; only available while practice is on
  help              - list every command

MULTIPLAYER CHAT (same Wi-Fi / LAN, or port-forward 5555 for the internet)
  Host:   open console ->  name Bob   then   host
  Friend: open console ->  name Alice then   join <host ip>
  Press T to chat.  Anything starting with / is run as a console command.
  (macOS may ask to let Python accept incoming connections - click Allow.)
"""
import base64
import io
import json
import os
import math
import queue
import random
import re
import socket
import sqlite3
import sys
import threading
from datetime import datetime, timedelta

import pygame

if sys.platform == "win32":  # crisp rendering on high-DPI Windows screens
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

VERSION = "6.0"
# The countdown is opt-in via the console: nextupdate 2h30m
NEXT_UPDATE = None

W, H = 1280, 720
FPS = 60
DEFAULT_PORT = 5555
MENU_COLS = 4
FONT_NAMES = "menlo,monaco,consolas,couriernew,dejavusansmono,monospace"

# V5 trickshot tuning. All values are measured from real mouse input, never
# inferred from random jitter, and a trick only counts when the shot connects.
FLICK_WINDOW_S = 0.18          # how far back from the shot a flick may start
FLICK_MIN_TRAVEL_PX = 150.0    # total aim travel required for a flick
FLICK_MIN_SPEED_PX_S = 1400.0  # fastest-segment speed required for a flick
QUICKSCOPE_MAX_S = 0.30        # scoped for at most this long before firing
TRICK_COMBO_WINDOW_S = 3.0     # combo chain window between successful tricks
TURN_MIN_DEGREES = 120.0       # aim change that turns a flick into a turn shot

GREEN = (80, 255, 120)
DGREEN = (30, 120, 60)
WHITE = (235, 235, 235)
RED = (255, 70, 70)
YELLOW = (255, 220, 90)
CYAN = (90, 220, 255)
GREY = (120, 130, 140)


# --------------------------------------------------------------------------- #
#  Maps
# --------------------------------------------------------------------------- #
def _tower_platforms():
    plats = [(0, 2120, 1400, 80)]
    cols = [60, 520, 980]
    seq = [0, 1, 2, 1]
    for i in range(17):
        plats.append((cols[seq[i % 4]], 2020 - 100 * i, 360, 20))
    plats.append((520, 320, 400, 20))  # summit
    return plats


MAPS = [
    {
        "name": "Neon Rooftops",
        "desc": "Classic city run.\nSniper perches up high.\nPillars for cover.",
        "w": 3600, "h": 900, "spawn": (200, 770),
        "top": (8, 10, 28), "bottom": (30, 24, 68), "accent": (90, 220, 255),
        "buildings": [(16, 20, 44), (22, 28, 58)],
        "platforms": [
            (0, 820, 3600, 80),
            (300, 720, 260, 20), (650, 640, 220, 20), (950, 560, 260, 20),
            (1300, 640, 300, 20), (1650, 560, 240, 20), (1950, 480, 260, 20),
            (2300, 600, 300, 20), (2650, 520, 220, 20), (2950, 640, 280, 20),
            (3250, 540, 250, 20),
            (1100, 460, 200, 20), (1450, 380, 200, 20), (1800, 300, 180, 20),
            (2150, 380, 200, 20), (2500, 300, 200, 20), (2850, 380, 220, 20),
            (3200, 300, 200, 20),
            (820, 720, 36, 100), (1760, 700, 36, 120), (2860, 710, 36, 110),
        ],
    },
    {
        "name": "Canyon Run",
        "desc": "Long open valley.\nCliffs and bridges.\nGreat for long shots.",
        "w": 4400, "h": 900, "spawn": (100, 560),
        "top": (60, 28, 24), "bottom": (150, 80, 50), "accent": (255, 170, 90),
        "buildings": [(80, 40, 36), (110, 56, 44)],
        "platforms": [
            (0, 820, 4400, 80),
            (0, 620, 260, 200), (260, 720, 180, 100),
            (800, 760, 120, 60), (1150, 730, 150, 90),
            (1300, 640, 300, 20), (1700, 560, 300, 20), (2100, 640, 300, 20),
            (2500, 540, 300, 20), (1900, 740, 120, 80), (2750, 740, 120, 80),
            (2900, 460, 220, 20), (3250, 380, 200, 20),
            (3150, 740, 150, 80), (3400, 720, 200, 100), (3600, 620, 800, 200),
        ],
    },
    {
        "name": "Sky Tower",
        "desc": "Tall zigzag climb.\nFight your way up.\nGravity is watching.",
        "w": 1400, "h": 2200, "spawn": (700, 2070),
        "top": (4, 6, 20), "bottom": (40, 30, 90), "accent": (200, 120, 255),
        "buildings": [(14, 12, 40), (24, 20, 60)],
        "platforms": _tower_platforms(),
    },
    {
        "name": "The Pit",
        "desc": "Small symmetric arena.\nFast, close fights.\nStairs and cover.",
        "w": 1800, "h": 900, "spawn": (150, 674),
        "top": (20, 8, 16), "bottom": (70, 20, 40), "accent": (255, 90, 130),
        "buildings": [(36, 14, 28), (50, 18, 38)],
        "platforms": [
            (0, 820, 1800, 80),
            (100, 720, 200, 20), (380, 620, 200, 20), (700, 520, 400, 20),
            (1220, 620, 200, 20), (1500, 720, 200, 20), (800, 420, 200, 20),
            (600, 740, 40, 80), (1160, 740, 40, 80), (880, 760, 40, 60),
        ],
    },
]

# Season 3 maps
MAPS.extend([
    {
        "name": "Molten Foundry", "desc": "Lava-lit factory.\nTight platforms and cover.\nSeason 3 arena.",
        "w": 2600, "h": 900, "spawn": (120, 770),
        "top": (28, 8, 8), "bottom": (110, 28, 12), "accent": (255, 105, 35),
        "buildings": [(40, 12, 8), (70, 20, 10)],
        "platforms": [(0,820,2600,80),(220,700,260,20),(560,610,240,20),(900,710,280,20),
                       (1240,590,260,20),(1580,690,240,20),(1910,560,280,20),(2250,700,220,20),
                       (700,470,180,20),(1100,390,220,20),(1510,450,180,20),(1860,360,220,20),
                       (500,760,45,60),(1700,760,45,60)]
    },
    {
        "name": "Glacier Base", "desc": "Frozen research base.\nHigh ice ledges.\nWatch your angles.",
        "w": 3000, "h": 900, "spawn": (140, 770),
        "top": (8, 22, 42), "bottom": (25, 70, 110), "accent": (110, 225, 255),
        "buildings": [(10, 35, 55), (18, 55, 80)],
        "platforms": [(0,820,3000,80),(240,710,240,20),(540,620,250,20),(850,700,220,20),
                       (1160,590,260,20),(1480,680,260,20),(1810,560,250,20),(2130,660,260,20),
                       (2470,550,300,20),(700,450,190,20),(1080,390,220,20),(1610,410,210,20),
                       (2020,360,210,20),(2650,390,180,20)]
    }
])

#next update maps
{
        "name": "Delta",
        "desc": "new map.\nSniper perches up high.\nPillars for cover.",
        "w": 3600, "h": 900, "spawn": (200, 770),
        "top": (8, 10, 28), "bottom": (30, 24, 68), "accent": (90, 220, 255),
        "buildings": [(16, 20, 44), (22, 28, 58)],
        "platforms": [
            (0, 820, 3600, 80),
            (300, 720, 260, 20), (650, 640, 220, 20), (950, 560, 260, 20),
            (1300, 640, 300, 20), (1650, 560, 240, 20), (1950, 480, 260, 20),
            (2300, 600, 300, 20), (2650, 520, 220, 20), (2950, 640, 280, 20),
            (3250, 540, 250, 20),
            (1100, 460, 200, 20), (1450, 380, 200, 20), (1800, 300, 180, 20),
            (2150, 380, 200, 20), (2500, 300, 200, 20), (2850, 380, 220, 20),
            (3200, 300, 200, 20),
            (820, 720, 36, 100), (1760, 700, 36, 120), (2860, 710, 36, 110),
            (235, 356,36, 466),  (1760, 700, 36, 120), (2860, 710, 36, 110),
        ],
    },

def clip(rect, a, b):
    """Rect.clipline with integer coordinates (safe across pygame versions)."""
    return rect.clipline(int(a[0]), int(a[1]), int(b[0]), int(b[1]))


class NoKeys:
    """Stand-in for pygame.key.get_pressed() while typing in chat."""
    def __getitem__(self, k):
        return False


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


# --------------------------------------------------------------------------- #
#  Networking (line-delimited JSON over TCP; host relays chat to everyone)
# --------------------------------------------------------------------------- #
class Net:
    def __init__(self):
        self.mode = None  # None | "connecting" | "host" | "client"
        self.inbox = queue.Queue()
        self.clients = {}  # host side: socket -> name
        self.lock = threading.Lock()
        self.sock = None
        self.gen = 0
        self.name = "Sniper%d" % random.randint(100, 999)

    @staticmethod
    def _send(sock, obj):
        try:
            sock.sendall((json.dumps(obj) + "\n").encode())
        except OSError:
            pass

    def _sys(self, text):
        self.inbox.put({"t": "sys", "text": text})

    # ---- host ---------------------------------------------------------- #
    def host(self, port=DEFAULT_PORT):
        self.stop()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", port))
        srv.listen(8)
        self.sock, self.mode = srv, "host"
        gen = self.gen
        threading.Thread(target=self._accept_loop, args=(srv, gen), daemon=True).start()

    def _accept_loop(self, srv, gen):
        while gen == self.gen:
            try:
                c, _ = srv.accept()
            except OSError:
                break
            with self.lock:
                self.clients[c] = "?"
            threading.Thread(target=self._client_reader, args=(c, gen), daemon=True).start()

    def _client_reader(self, c, gen):
        buf = b""
        try:
            while gen == self.gen:
                data = c.recv(4096)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        self._host_handle(c, json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
        finally:
            with self.lock:
                name = self.clients.pop(c, "?")
            try:
                c.close()
            except OSError:
                pass
            if gen == self.gen:
                self._host_emit({"t": "sys", "text": "%s left" % name})

    def _host_handle(self, c, msg):
        t = msg.get("t")
        if t == "hello":
            name = str(msg.get("name", "?"))[:16]
            with self.lock:
                self.clients[c] = name
            self._host_emit({"t": "sys", "text": "%s joined" % name})
        elif t == "chat":
            with self.lock:
                name = self.clients.get(c, "?")
            self._host_emit({"t": "chat", "name": name, "text": str(msg.get("text", ""))[:200]})

    def _host_emit(self, msg):
        self.inbox.put(msg)
        with self.lock:
            socks = list(self.clients)
        for s in socks:
            self._send(s, msg)

    # ---- client -------------------------------------------------------- #
    def join(self, ip, port=DEFAULT_PORT):
        self.stop()
        self.mode = "connecting"
        gen = self.gen
        threading.Thread(target=self._connect, args=(ip, port, gen), daemon=True).start()

    def _connect(self, ip, port, gen):
        try:
            s = socket.create_connection((ip, port), timeout=6)
        except OSError as e:
            if gen == self.gen:
                self.mode = None
                self._sys("could not connect to %s:%d (%s)" % (ip, port, e))
            return
        if gen != self.gen:
            s.close()
            return
        s.settimeout(None)
        self.sock, self.mode = s, "client"
        self._send(s, {"t": "hello", "name": self.name,
                       "elo": getattr(self, "elo", None)})
        self._sys("connected to %s:%d" % (ip, port))
        buf = b""
        try:
            while gen == self.gen:
                data = s.recv(4096)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        self.inbox.put(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
        if gen == self.gen:
            self.mode = None
            self._sys("disconnected from host")

    # ---- shared -------------------------------------------------------- #
    def say(self, text):
        if self.mode == "host":
            self._host_emit({"t": "chat", "name": self.name, "text": text})
        elif self.mode == "client":
            self._send(self.sock, {"t": "chat", "text": text})

    def players(self):
        if self.mode != "host":
            return []
        with self.lock:
            return [self.name] + [n for n in self.clients.values() if n != "?"]

    def stop(self):
        self.gen += 1
        self.mode = None
        socks = []
        with self.lock:
            socks = list(self.clients)
            self.clients.clear()
        if self.sock:
            socks.append(self.sock)
            self.sock = None
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)  # wakes blocked readers + sends FIN
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


# --------------------------------------------------------------------------- #
#  Entities
# --------------------------------------------------------------------------- #
class Player:
    def __init__(self, x, y):
        self.w, self.h = 26, 46
        self.x, self.y = float(x), float(y)
        self.rect = pygame.Rect(int(x), int(y), self.w, self.h)
        self.vx = self.vy = 0.0
        self.on_ground = False
        self.coyote = 0.0
        self.jump_buf = 0.0
        self.hp = self.max_hp = 100
        self.mag_size = 5
        self.mag = 5
        self.reserve = 30
        self.cooldown = 0.0
        self.reload_t = 0.0

    @property
    def cx(self):
        return self.rect.centerx

    def teleport(self, x, y):
        self.x, self.y = float(x), float(y)
        self.rect.topleft = (int(x), int(y))
        self.vx = self.vy = 0.0

    def update(self, dt, game, keys, scoped):
        cfg = game.cfg
        move = int(bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])) - \
               int(bool(keys[pygame.K_a] or keys[pygame.K_LEFT]))
        speed = cfg["speed"] * (0.35 if scoped else 1.0)
        accel = 14 if self.on_ground or cfg["fly"] else 7
        self.vx += (move * speed - self.vx) * min(1.0, accel * dt)

        if cfg["fly"]:
            vert = int(bool(keys[pygame.K_s] or keys[pygame.K_DOWN])) - \
                   int(bool(keys[pygame.K_w] or keys[pygame.K_UP] or keys[pygame.K_SPACE]))
            self.vy += (vert * speed - self.vy) * min(1.0, 10 * dt)
        else:
            self.coyote = 0.1 if self.on_ground else self.coyote - dt
            self.jump_buf -= dt
            if self.jump_buf > 0 and self.coyote > 0:
                self.vy = -cfg["jump"]
                self.jump_buf = 0
                self.coyote = 0
            self.vy = min(self.vy + cfg["gravity"] * dt, 1400)

        solid = [] if cfg["noclip"] else game.platforms

        self.x += self.vx * dt
        self.x = max(0, min(game.world_w - self.w, self.x))
        self.rect.x = round(self.x)
        for p in solid:
            if self.rect.colliderect(p):
                if self.vx > 0:
                    self.rect.right = p.left
                elif self.vx < 0:
                    self.rect.left = p.right
                self.x = self.rect.x
                self.vx = 0

        self.y += self.vy * dt
        self.rect.y = round(self.y)
        self.on_ground = False
        for p in solid:
            if self.rect.colliderect(p):
                if self.vy > 0:
                    self.rect.bottom = p.top
                    self.on_ground = True
                elif self.vy < 0:
                    self.rect.top = p.bottom
                self.y = self.rect.y
                self.vy = 0

        if self.y > game.world_h + 300:  # fell out of the world
            self.teleport(*game.spawn)

        self.cooldown = max(0.0, self.cooldown - dt)
        if self.reload_t > 0:
            self.reload_t -= dt
            if self.reload_t <= 0:
                take = min(self.mag_size - self.mag, self.reserve)
                self.mag += take
                self.reserve -= take


class Enemy:
    def __init__(self, plat, x):
        self.w, self.h = 26, 46
        self.plat = plat
        self.x = float(x)
        self.rect = pygame.Rect(int(x), plat.top - self.h, self.w, self.h)
        self.dir = random.choice((-1, 1))
        self.hp = self.max_hp = 100
        self.speed = random.uniform(40, 70)
        self.aim_t = 0.0
        self.aim_time = 1.1
        self.cool = random.uniform(0.5, 1.5)
        self.stun = 0.0
        self.flash = 0.0
        self.state = "patrol"

    @property
    def head(self):
        return pygame.Rect(self.rect.x + 3, self.rect.y, self.rect.w - 6, 13)

    @property
    def eye(self):
        return (self.rect.centerx, self.rect.y + 14)

    def update(self, dt, g):
        self.flash = max(0.0, self.flash - dt)
        if self.stun > 0:
            self.stun -= dt
            self.state = "stunned"
            self.aim_t = 0
            return
        p = g.player
        target = (p.rect.centerx, p.rect.y + 16)
        eye = self.eye
        dist = math.hypot(target[0] - eye[0], target[1] - eye[1])
        seen = p.hp > 0 and dist < g.cfg["enemy_range"] and g.los(eye, target)
        self.cool = max(0.0, self.cool - dt)

        if seen:
            self.state = "aim"
            self.dir = 1 if target[0] > eye[0] else -1
            if self.cool <= 0:
                self.aim_t += dt
                if self.aim_t >= self.aim_time:
                    self.fire(g, eye, target)
                    self.aim_t = 0
                    self.cool = random.uniform(1.2, 2.4)
        else:
            self.state = "patrol"
            self.aim_t = max(0.0, self.aim_t - dt * 2)
            self.x += self.dir * self.speed * dt
            if self.x < self.plat.left + 8:
                self.x, self.dir = self.plat.left + 8, 1
            elif self.x + self.w > self.plat.right - 8:
                self.x, self.dir = self.plat.right - 8 - self.w, -1
            self.rect.x = int(self.x)

    def fire(self, g, eye, target):
        if random.random() < 0.65:
            g.damage_player(random.randint(8, 14))
            end = target
        else:
            end = (target[0] + random.randint(-70, 70), target[1] + random.randint(-70, 70))
        g.tracers.append([eye, end, 0.12, RED])


# --------------------------------------------------------------------------- #
#  Chat box (T) - shows lobby messages
# --------------------------------------------------------------------------- #
class Chat:
    def __init__(self, game):
        self.game = game
        self.open = False
        self.text = ""
        self.log = []  # [prefix, pcolor, text, tcolor, time]
        self.font = pygame.font.SysFont(FONT_NAMES, 16)

    def add(self, prefix, pcolor, text, tcolor=WHITE):
        self.log.append([prefix, pcolor, text, tcolor, pygame.time.get_ticks() / 1000.0])
        self.log = self.log[-80:]

    def sys(self, text):
        self.add("* ", YELLOW, text, YELLOW)

    def open_box(self):
        self.open = True
        self.text = ""

    def handle_key(self, ev):
        if ev.key == pygame.K_ESCAPE:
            self.open = False
            self.text = ""
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            msg = self.text.strip()
            self.text = ""
            self.open = False
            if msg:
                self.game.send_chat(msg)
        elif ev.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
        elif ev.unicode and ev.unicode.isprintable() and len(self.text) < 120:
            self.text += ev.unicode

    def draw(self, surf):
        now = pygame.time.get_ticks() / 1000.0
        shown = [e for e in self.log if self.open or now - e[4] < 10][-8:]
        lh = self.font.get_height() + 3
        y_end = H - 62
        net = self.game.net
        status = None
        if net.mode == "host":
            status = "HOSTING - %d player(s)" % len(net.players())
        elif net.mode == "client":
            status = "ONLINE"
        elif net.mode == "connecting":
            status = "CONNECTING..."
        if shown:
            bg = pygame.Surface((660, len(shown) * lh + 6), pygame.SRCALPHA)
            bg.fill((0, 0, 0, 110))
            surf.blit(bg, (12, y_end - len(shown) * lh - 3))
        y = y_end - len(shown) * lh
        for prefix, pc, text, tc, _ in shown:
            a = self.font.render(prefix, True, pc)
            surf.blit(a, (18, y))
            if len(text) > 85:
                text = text[:85] + "..."
            surf.blit(self.font.render(text, True, tc), (18 + a.get_width(), y))
            y += lh
        if status:
            surf.blit(self.font.render("[" + status + "]", True, GREEN),
                      (18, y_end - len(shown) * lh - 22))
        if self.open:
            box = pygame.Surface((660, 26), pygame.SRCALPHA)
            box.fill((0, 0, 0, 190))
            surf.blit(box, (12, H - 58))
            cursor = "_" if (pygame.time.get_ticks() // 500) % 2 == 0 else " "
            surf.blit(self.font.render("say> " + self.text + cursor, True, WHITE), (18, H - 54))


# --------------------------------------------------------------------------- #
#  Hacker console
# --------------------------------------------------------------------------- #
class Console:
    def __init__(self, game):
        self.game = game
        self.open = False
        self.text = ""
        self.lines = []
        self.history = []
        self.hidx = 0
        self.queue = []  # [delay, text, color, callback]
        self.font = pygame.font.SysFont(FONT_NAMES, 16)
        self.blink = 0.0
        self.scroll = 0
        self.panel_h = 340
        self.scan = pygame.Surface((W, self.panel_h), pygame.SRCALPHA)
        for y in range(0, self.panel_h, 3):
            pygame.draw.line(self.scan, (0, 0, 0, 45), (0, y), (W, y))
        self.say("== NEURAL//OS v1.337  root access granted ==", GREEN)
        self.say("type 'help' for commands  |  TAB autocompletes  |  UP/DOWN history", DGREEN)

    def say(self, text, color=GREEN):
        for part in str(text).split("\n"):
            self.lines.append((part, color))
        self.lines = self.lines[-300:]

    def schedule(self, delay, text, color=GREEN, callback=None):
        self.queue.append([delay, text, color, callback])

    def toggle(self):
        self.open = not self.open
        self.blink = 0.0
        if self.open:
            self.scroll = 0

    def page_len(self):
        return max(1, (self.panel_h - 40) // (self.font.get_height() + 2))

    def scroll_by(self, n):
        self.scroll = max(0, min(len(self.lines), self.scroll + int(n)))

    def scroll_wheel(self, direction):
        self.scroll_by(int(direction) * 3)

    def update(self, dt):
        self.blink += dt
        if self.queue:
            self.queue[0][0] -= dt
            if self.queue[0][0] <= 0:
                _, text, color, cb = self.queue.pop(0)
                if text:
                    self.say(text, color)
                if cb:
                    cb()

    def handle_key(self, ev):
        if ev.key == pygame.K_ESCAPE:
            self.open = False
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            cmd = self.text.strip()
            self.text = ""
            self.scroll = 0
            if cmd:
                self.history.append(cmd)
                self.hidx = len(self.history)
                self.say("> " + cmd, WHITE)
                self.game.run_command(cmd)
        elif ev.key == pygame.K_PAGEUP:
            self.scroll_by(self.page_len())
        elif ev.key == pygame.K_PAGEDOWN:
            self.scroll_by(-self.page_len())
        elif ev.key == pygame.K_HOME:
            self.scroll = len(self.lines)
        elif ev.key == pygame.K_END:
            self.scroll = 0
        elif ev.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
        elif ev.key == pygame.K_UP:
            if self.history:
                self.hidx = max(0, self.hidx - 1)
                self.text = self.history[self.hidx]
        elif ev.key == pygame.K_DOWN:
            if self.history:
                self.hidx = min(len(self.history), self.hidx + 1)
                self.text = self.history[self.hidx] if self.hidx < len(self.history) else ""
        elif ev.key == pygame.K_TAB:
            matches = [c for c in self.game.command_names() if c.startswith(self.text.lower())]
            if len(matches) == 1:
                self.text = matches[0] + " "
            elif matches:
                self.say("  ".join(matches), DGREEN)
        elif ev.unicode and ev.unicode.isprintable() and ev.unicode != "`":
            self.text += ev.unicode

    def draw(self, surf):
        if not self.open:
            return
        panel = pygame.Surface((W, self.panel_h), pygame.SRCALPHA)
        panel.fill((0, 14, 4, 228))
        panel.blit(self.scan, (0, 0))
        pygame.draw.line(panel, GREEN, (0, self.panel_h - 1), (W, self.panel_h - 1), 2)
        lh = self.font.get_height() + 2
        max_lines = (self.panel_h - 40) // lh
        self.scroll = max(0, min(self.scroll, max(0, len(self.lines) - max_lines)))
        start = max(0, len(self.lines) - max_lines - self.scroll)
        end = len(self.lines) - self.scroll
        y = 8
        for text, color in self.lines[start:end]:
            panel.blit(self.font.render(text, True, color), (12, y))
            y += lh
        if self.scroll:
            hint = self.font.render("SCROLL +%d  PGDN/END to return" % self.scroll, True, YELLOW)
            panel.blit(hint, (W - hint.get_width() - 12, 8))
        cursor = "_" if int(self.blink * 2) % 2 == 0 else " "
        panel.blit(self.font.render("root@neural:~# " + self.text + cursor, True, GREEN),
                   (12, self.panel_h - 28))
        surf.blit(panel, (0, 0))


# --------------------------------------------------------------------------- #
#  Game
# --------------------------------------------------------------------------- #
class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("SNIPER//NET v" + VERSION)
        self.screen = pygame.display.set_mode((W, H), pygame.SCALED | pygame.RESIZABLE)
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont(FONT_NAMES, 18)
        self.med = pygame.font.SysFont(FONT_NAMES, 24, bold=True)
        self.big = pygame.font.SysFont(FONT_NAMES, 44, bold=True)

        self.cfg = {
            "god": False, "infammo": False, "rapid": False,
            "fly": False, "noclip": False, "esp": False,
            "speed": 260.0, "jump": 650.0, "gravity": 1500.0,
            "timescale": 1.0, "zoom": 3.0, "enemy_range": 750.0,
        }
        self.update_at = NEXT_UPDATE
        self.net = Net()
        self.console = Console(self)
        self.chat = Chat(self)

        self.scope_r = 230
        self.scope_mask = pygame.Surface((self.scope_r * 2, self.scope_r * 2), pygame.SRCALPHA)
        pygame.draw.circle(self.scope_mask, (255, 255, 255, 255),
                           (self.scope_r, self.scope_r), self.scope_r)

        self.time = 0.0
        self.shake = 0.0
        self.hurt_flash = 0.0
        self.map_idx = 0
        self.load_map(0)
        self.menu_bg = self.bg.copy()
        self.thumbs = [self.make_thumb(m) for m in MAPS]
        self.menu_sel = 0
        self.started = False
        self.state = "menu"
        pygame.mouse.set_visible(True)

    # ----- maps ----------------------------------------------------------- #
    def load_map(self, idx):
        m = MAPS[idx]
        self.map_idx = idx
        self.world_w, self.world_h = m["w"], m["h"]
        self.platforms = [pygame.Rect(*r) for r in m["platforms"]]
        self.spawn = m["spawn"]
        self.accent = m["accent"]
        self.build_background(m)
        self.reset()

    def build_background(self, m):
        rnd = random.Random(m["name"])
        self.bg = pygame.Surface((W, H))
        t0, b0 = m["top"], m["bottom"]
        for y in range(H):
            t = y / H
            pygame.draw.line(self.bg, tuple(int(t0[i] + (b0[i] - t0[i]) * t) for i in range(3)),
                             (0, y), (W, y))
        for _ in range(140):
            self.bg.set_at((rnd.randrange(W), rnd.randrange(int(H * 0.6))),
                           rnd.choice([(200, 200, 255), (140, 140, 190)]))
        self.skyline = []
        for layer, color in zip((0.25, 0.5), m["buildings"]):
            x = 0
            while x < self.world_w:
                w, h = rnd.randint(60, 150), rnd.randint(120, 380)
                self.skyline.append((layer, color, pygame.Rect(x, 0, w, h)))
                x += w + rnd.randint(10, 50)

    def make_thumb(self, m):
        bw, bh = 260, 150
        surf = pygame.Surface((bw, bh))
        surf.fill(m["bottom"])
        pygame.draw.rect(surf, m["top"], (0, 0, bw, bh // 2))
        sc = min(bw / m["w"], bh / m["h"])
        ox, oy = (bw - m["w"] * sc) / 2, (bh - m["h"] * sc) / 2
        for x, y, w, h in m["platforms"]:
            r = pygame.Rect(ox + x * sc, oy + y * sc, max(2, w * sc), max(2, h * sc))
            pygame.draw.rect(surf, (60, 70, 100), r)
            pygame.draw.rect(surf, m["accent"], (r.x, r.y, r.w, 1))
        sx, sy = m["spawn"]
        pygame.draw.circle(surf, GREEN, (int(ox + sx * sc), int(oy + sy * sc)), 3)
        return surf

    def reset(self):
        self.player = Player(*self.spawn)
        self.enemies = []
        self.tracers = []
        self.particles = []
        self.texts = []
        self.wave = 1
        self.score = 0
        self.kills = 0
        self.spawn_wave()
        self.snap_camera()
        if getattr(self, "v5_state_ready", False):
            self.v5_reset_feedback()

    def v5_reset_feedback(self):
        self.v5_scope_k = 0.0
        self.v5_scoped_since = None
        self.v5_was_scoped = False
        self.v5_mouse_samples = []
        self.v5_muzzle = None
        self.v5_hitmarker = 0.0
        self.v5_recoil = 0.0
        self.v5_aim_override = None
        self.v5_aim_override_until = 0.0
        self.v5_rings = []
        self.v5_banner = ("", 0.0)
        self.v5_combo = 0
        self.v5_last_trick_t = -10.0

    def snap_camera(self):
        p = self.player
        self.cam = [max(0, min(self.world_w - W, p.rect.centerx - W / 2)),
                    max(0, min(self.world_h - H, p.rect.centery - H / 2))]

    def start_map(self, idx):
        self.load_map(idx)
        self.state = "play"
        self.started = True
        pygame.mouse.set_visible(False)
        self.chat.sys("map: " + MAPS[idx]["name"])
        if getattr(self, "v5_state_ready", False):
            self.v5_reset_feedback()

    def open_menu(self):
        self.state = "menu"
        self.menu_sel = self.map_idx
        pygame.mouse.set_visible(True)

    def spawn_enemy(self):
        choices = [p for p in self.platforms if p.w >= 180]
        for _ in range(40):
            p = random.choice(choices)
            x = random.randint(p.left + 20, p.right - 50)
            if abs(x - self.player.cx) > 400:
                e = Enemy(p, x)
                self.enemies.append(e)
                return e
        return None

    def spawn_wave(self, n=None):
        for _ in range(n if n is not None else 4 + self.wave * 2):
            self.spawn_enemy()

    # ----- helpers -------------------------------------------------------- #
    def los(self, a, b):
        return not any(clip(p, a, b) for p in self.platforms)

    def gun_origin(self):
        """Shoulder/hand pivot. The rifle rotates around this point."""
        facing = getattr(self, "v5_facing", 1)
        p = self.player
        return (p.rect.centerx + facing * 2, p.rect.y + 24)

    def mouse_world(self):
        mx, my = pygame.mouse.get_pos()
        # Include the same shake offset used to render the world, so the
        # crosshair, the drawn barrel and the hitscan ray stay aligned.
        ox = getattr(self, "v5_view_ox", 0.0)
        oy = getattr(self, "v5_view_oy", 0.0)
        return mx + self.cam[0] + ox, my + self.cam[1] + oy

    def aim_angle(self):
        override = getattr(self, "v5_aim_override", None)
        if override is not None and \
                pygame.time.get_ticks() / 1000.0 <= getattr(self, "v5_aim_override_until", 0.0):
            return override
        o = self.gun_origin()
        m = self.mouse_world()
        return math.atan2(m[1] - o[1], m[0] - o[0])

    def muzzle_pos(self, ang=None):
        """World position of the barrel tip, on the pivot-to-aim ray."""
        pivot = self.gun_origin()
        if ang is None:
            ang = self.aim_angle()
        gun = None
        try:
            gun = self.v5_current_gun()
        except AttributeError:
            gun = None
        reach = gun.get_width() * 0.70 if gun is not None else 30.0
        return (pivot[0] + math.cos(ang) * reach, pivot[1] + math.sin(ang) * reach)

    def cast(self, origin, ang, maxd=2600):
        d = (math.cos(ang), math.sin(ang))
        end = (origin[0] + d[0] * maxd, origin[1] + d[1] * maxd)

        def dist(pt):
            return math.hypot(pt[0] - origin[0], pt[1] - origin[1])

        best, hit = maxd, None
        for p in self.platforms:
            c = clip(p, origin, end)
            if c and dist(c[0]) < best:
                best, hit = dist(c[0]), None
        for e in self.enemies:
            c = clip(e.head, origin, end)
            is_head = bool(c)
            if not c:
                c = clip(e.rect, origin, end)
            if c and dist(c[0]) < best:
                best, hit = dist(c[0]), (e, is_head)
        return (origin[0] + d[0] * best, origin[1] + d[1] * best), hit

    def float_text(self, text, pos, color=YELLOW):
        self.texts.append([text, pos[0], pos[1], 1.2, color])

    def burst(self, pos, color, n=14, speed=220):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            s = random.uniform(40, speed)
            self.particles.append([pos[0], pos[1], math.cos(a) * s, math.sin(a) * s - 60,
                                   random.uniform(0.3, 0.7), color])

    def damage_player(self, n):
        if self.cfg["god"] or self.player.hp <= 0:
            return
        self.player.hp = max(0, self.player.hp - n)
        self.hurt_flash = 0.25
        self.shake = max(self.shake, 8)

    # ----- chat / net ------------------------------------------------------ #
    def send_chat(self, msg):
        if msg.startswith("/"):
            self.run_command(msg[1:])
            return
        if self.net.mode in ("host", "client"):
            self.net.say(msg)
        else:
            self.chat.sys("not in a lobby - open the console (`) and type: host   or   join <ip>")

    def poll_net(self):
        while True:
            try:
                m = self.net.inbox.get_nowait()
            except queue.Empty:
                break
            if m.get("t") == "chat":
                mine = m.get("name") == self.net.name
                self.chat.add(str(m.get("name", "?")) + ": ", GREEN if mine else CYAN,
                              str(m.get("text", "")))
            elif m.get("t") == "sys":
                self.chat.sys(str(m.get("text", "")))

    # ----- update timer ---------------------------------------------------- #
    def update_timer_text(self):
        if self.update_at is None:
            return None, WHITE
        rem = int((self.update_at - datetime.now()).total_seconds())
        if rem <= 0:
            return "UPDATE READY - restart the game!", YELLOW
        d, rem = divmod(rem, 86400)
        h, rem = divmod(rem, 3600)
        m, s = divmod(rem, 60)
        return "NEXT UPDATE IN %s%02d:%02d:%02d" % ("%dd " % d if d else "", h, m, s), CYAN

    # ----- actions -------------------------------------------------------- #
    def scoped(self):
        if self.state != "play" or self.player.hp <= 0 or self.console.open or self.chat.open:
            return False
        q = pygame.key.get_pressed()[pygame.K_q]
        return bool(pygame.mouse.get_pressed()[2] or q)

    def shoot(self):
        p = self.player
        if p.hp <= 0 or p.cooldown > 0 or p.reload_t > 0:
            return
        if p.mag <= 0:
            self.float_text("RELOAD! (R)", (p.rect.centerx, p.rect.y - 20), RED)
            return
        if not self.cfg["infammo"]:
            p.mag -= 1
        p.cooldown = 0.9 * (0.35 if self.cfg.get("rapid") else 1.0)

        steady = self.scoped() and pygame.key.get_mods() & pygame.KMOD_SHIFT
        spread = 0.0003 if steady else (0.003 if self.scoped() else 0.06)
        ang = self.aim_angle() + random.uniform(-spread, spread)
        origin = self.muzzle_pos(ang)
        end, hit = self.cast(origin, ang)
        self.tracers.append([origin, end, 0.25, YELLOW])
        self.shake = max(self.shake, 6)
        feedback = getattr(self, "v5_fire_feedback", None)
        if feedback:
            feedback(origin, ang, YELLOW, bool(hit))

        if hit:
            e, head = hit
            e.hp -= 150 if head else 70
            e.flash = 0.15
            self.burst(end, RED if head else (255, 150, 60))
            if e.hp <= 0:
                self.enemies.remove(e)
                self.kills += 1
                gain = 150 if head else 100
                self.score += gain
                self.burst(e.rect.center, (255, 200, 80), 30, 320)
                self.float_text("HEADSHOT +%d" % gain if head else "+%d" % gain,
                                (e.rect.centerx, e.rect.y - 10), RED if head else YELLOW)
        else:
            self.burst(end, GREY, 6, 120)

    def reload(self):
        p = self.player
        if p.reload_t <= 0 and p.mag < p.mag_size and p.reserve > 0 and p.hp > 0:
            p.reload_t = 1.8
            p.reload_total = 1.8

    # ----- console commands ---------------------------------------------- #
    def command_names(self):
        return sorted(n[4:] for n in dir(self) if n.startswith("cmd_"))

    def run_command(self, line):
        parts = line.split()
        if not parts:
            return
        name, args = parts[0].lower(), parts[1:]
        fn = getattr(self, "cmd_" + name, None)
        if not fn:
            self.console.say("command not found: %s  (try 'help')" % name, RED)
            return
        try:
            fn(args)
        except Exception as ex:  # bad args etc.
            self.console.say("error: %s" % ex, RED)

    def _flag(self, key, args, label):
        if args:
            self.cfg[key] = args[0].lower() in ("1", "on", "true", "yes")
        else:
            self.cfg[key] = not self.cfg[key]
        self.console.say("%s: %s" % (label, "ON" if self.cfg[key] else "OFF"))

    def _num(self, key, args, label, lo, hi):
        if not args:
            self.console.say("%s = %s" % (label, self.cfg[key]))
            return
        self.cfg[key] = max(lo, min(hi, float(args[0])))
        self.console.say("%s set to %s" % (label, self.cfg[key]))

    def cmd_help(self, args):
        """help             - list commands"""
        self.console.say("available commands:", WHITE)
        for n in self.command_names():
            doc = (getattr(self, "cmd_" + n).__doc__ or n).strip()
            self.console.say("  " + doc, DGREEN)

    def cmd_clear(self, args):
        """clear            - clear the console"""
        self.console.lines = []
        self.console.scroll = 0

    def cmd_god(self, args):
        """god [on|off]     - toggle invincibility"""
        self._flag("god", args, "god mode")

    def cmd_heal(self, args):
        """heal             - restore full health"""
        self.player.hp = self.player.max_hp
        self.console.say("health restored")

    def cmd_ammo(self, args):
        """ammo [n]         - give ammo (default 30)"""
        self.player.reserve += int(args[0]) if args else 30
        self.console.say("reserve ammo: %d" % self.player.reserve)

    def cmd_infammo(self, args):
        """infammo [on|off] - unlimited ammo"""
        self._flag("infammo", args, "infinite ammo")

    def cmd_rapid(self, args):
        """rapid [on|off]   - fire every firearm 65% faster"""
        self._flag("rapid", args, "rapid fire")

    def cmd_shield(self, args):
        """shield [seconds] - activate overshield (default 15s, max 60s)"""
        seconds = float(args[0]) if args else 15.0
        seconds = max(1.0, min(60.0, seconds))
        self.v7_shield_until = _v5_now() + seconds
        self.console.say("overshield active for %.1fs" % seconds, CYAN)

    def cmd_refill(self, args):
        """refill           - refill magazine and restore three magazines of reserve"""
        p = self.player
        p.mag = p.mag_size
        p.reserve = max(p.reserve, p.mag_size * 3)
        p.reload_t = 0.0
        p.reload_total = 0.0
        self.console.say("magazine %d/%d   reserve %d" %
                         (p.mag, p.mag_size, p.reserve), CYAN)

    def cmd_fly(self, args):
        """fly [on|off]     - fly mode (W/S to move vertically)"""
        self._flag("fly", args, "fly")

    def cmd_noclip(self, args):
        """noclip [on|off]  - walk through platforms"""
        self._flag("noclip", args, "noclip")

    def cmd_esp(self, args):
        """esp [on|off]     - enemy boxes + health bars"""
        self._flag("esp", args, "ESP")

    def cmd_speed(self, args):
        """speed [n]        - move speed (default 260)"""
        self._num("speed", args, "speed", 50, 1200)

    def cmd_jump(self, args):
        """jump [n]         - jump power (default 650)"""
        self._num("jump", args, "jump", 100, 1500)

    def cmd_gravity(self, args):
        """gravity [n]      - gravity (default 1500)"""
        self._num("gravity", args, "gravity", 0, 5000)

    def cmd_timescale(self, args):
        """timescale [n]    - slow-mo / fast-forward (0.1 - 3)"""
        self._num("timescale", args, "timescale", 0.1, 3.0)

    def cmd_zoom(self, args):
        """zoom [n]         - scope zoom (2 - 8)"""
        self._num("zoom", args, "scope zoom", 2.0, 8.0)

    def cmd_spawn(self, args):
        """spawn [n]        - spawn n enemies (default 1)"""
        n = int(args[0]) if args else 1
        self.spawn_wave(min(n, 40))
        self.console.say("spawned %d enemies (%d alive)" % (n, len(self.enemies)))

    def cmd_killall(self, args):
        """killall          - delete every enemy"""
        n = len(self.enemies)
        self.enemies.clear()
        self.console.say("terminated %d processes" % n)

    def cmd_tp(self, args):
        """tp x y           - teleport (see 'pos' for where you are)"""
        self.player.teleport(float(args[0]), float(args[1]))
        self.console.say("teleported")

    def cmd_pos(self, args):
        """pos              - show your position and the map size"""
        p = self.player
        self.console.say("x=%d y=%d   map '%s' is %dx%d" % (
            p.rect.x, p.rect.y, MAPS[self.map_idx]["name"], self.world_w, self.world_h))

    def cmd_score(self, args):
        """score [n]        - set your score"""
        if args:
            self.score = int(args[0])
        self.console.say("score = %d" % self.score)

    def cmd_wave(self, args):
        """wave [n]         - jump to wave n (respawns enemies)"""
        self.wave = int(args[0]) if args else self.wave + 1
        self.enemies.clear()
        self.spawn_wave()
        self.console.say("now on wave %d" % self.wave)

    def cmd_hack(self, args):
        """hack             - EMP-hack all enemies (offline for 20s)"""
        def go():
            for e in self.enemies:
                e.stun = 20.0
        c = self.console
        c.schedule(0.0, "[*] scanning local network ...", GREEN)
        c.schedule(0.5, "[*] found %d hostile nodes" % len(self.enemies), GREEN)
        c.schedule(0.5, "[*] bypassing firewall ............ OK", GREEN)
        c.schedule(0.5, "[*] injecting payload ............. OK", GREEN)
        c.schedule(0.6, "[+] ACCESS GRANTED - enemies offline for 20s", YELLOW, go)

    # --- maps ---
    def cmd_maps(self, args):
        """maps             - list maps"""
        for i, m in enumerate(MAPS):
            mark = "*" if i == self.map_idx else " "
            self.console.say(" %s %d. %-15s %dx%d" % (mark, i + 1, m["name"], m["w"], m["h"]))

    def cmd_map(self, args):
        """map <n|name>     - load a map (M opens the chooser)"""
        if not args:
            self.open_menu()
            self.console.open = False
            return
        key = " ".join(args).lower()
        idx = None
        if key.isdigit() and 1 <= int(key) <= len(MAPS):
            idx = int(key) - 1
        else:
            for i, m in enumerate(MAPS):
                if key in m["name"].lower():
                    idx = i
                    break
        if idx is None:
            self.console.say("no such map - try 'maps'", RED)
            return
        self.start_map(idx)
        self.console.say("loaded " + MAPS[idx]["name"])

    # --- multiplayer chat ---
    def cmd_name(self, args):
        """name <nick>      - set your chat name (do it before host/join)"""
        if not args:
            self.console.say("your name is " + self.net.name)
            return
        self.net.name = args[0][:16]
        self.console.say("name set to " + self.net.name)

    def cmd_host(self, args):
        """host [port]      - start a chat lobby others can join"""
        port = int(args[0]) if args else DEFAULT_PORT
        try:
            self.net.host(port)
        except OSError as e:
            self.console.say("could not host: %s" % e, RED)
            return
        ip = local_ip()
        self.console.say("hosting on %s:%d" % (ip, port))
        self.console.say("friends join with:  join %s" % ip, YELLOW)
        self.chat.sys("lobby open - press T to chat")

    def cmd_join(self, args):
        """join <ip> [port] - join someone's chat lobby"""
        if not args:
            self.console.say("usage: join <ip> [port]", RED)
            return
        port = int(args[1]) if len(args) > 1 else DEFAULT_PORT
        self.net.join(args[0], port)
        self.console.say("connecting to %s:%d ..." % (args[0], port))

    def cmd_leave(self, args):
        """leave            - leave / close the lobby"""
        self.net.stop()
        self.chat.sys("left the lobby")
        self.console.say("disconnected")

    def cmd_players(self, args):
        """players          - who is in the lobby (host only)"""
        if self.net.mode == "host":
            self.console.say("players: " + ", ".join(self.net.players()))
        elif self.net.mode == "client":
            self.console.say("connected as %s (only the host sees the list)" % self.net.name)
        else:
            self.console.say("not in a lobby", RED)

    def cmd_say(self, args):
        """say <text>       - send a chat message"""
        self.send_chat(" ".join(args))

    # --- update timer ---
    def cmd_nextupdate(self, args):
        """nextupdate [2h30m | 2026-12-01 18:00 | off] - set/show update countdown"""
        if not args:
            self.console.say(self.update_timer_text()[0] or "no update timer set")
            return
        s = " ".join(args).strip().lower()
        if s in ("off", "none"):
            self.update_at = None
            self.console.say("update timer removed")
            return
        compact = s.replace(" ", "")
        m = re.fullmatch(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", compact)
        if compact.isdigit():  # bare number = minutes
            self.update_at = datetime.now() + timedelta(minutes=int(compact))
        elif m and any(m.groups()):
            d, h, mi, sec = (int(x or 0) for x in m.groups())
            self.update_at = datetime.now() + timedelta(days=d, hours=h, minutes=mi, seconds=sec)
        else:
            for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    self.update_at = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
            else:
                raise ValueError("use e.g. 90m, 2h30m, 1d, or 2026-12-01 18:00")
        self.console.say(self.update_timer_text()[0], CYAN)

    def cmd_quit(self, args):
        """quit             - exit the game"""
        self.quit()

    def quit(self):
        self.net.stop()
        pygame.quit()
        sys.exit()

    # ----- update --------------------------------------------------------- #
    def update(self, dt):
        p = self.player
        keys = NoKeys() if self.chat.open else pygame.key.get_pressed()
        scoped = self.scoped()

        if p.hp > 0:
            p.update(dt, self, keys, scoped)
        for e in self.enemies:
            e.update(dt, self)

        if not self.enemies and p.hp > 0:
            self.wave += 1
            self.spawn_wave()
            p.reserve += 6
            self.float_text("WAVE %d  (+6 ammo)" % self.wave, (p.cx, p.rect.y - 50), CYAN)

        tx = max(0, min(self.world_w - W, p.rect.centerx - W / 2))
        ty = max(0, min(self.world_h - H, p.rect.centery - H / 2))
        self.cam[0] += (tx - self.cam[0]) * min(1.0, 8 * dt)
        self.cam[1] += (ty - self.cam[1]) * min(1.0, 8 * dt)

        self.shake = max(0.0, self.shake - 40 * dt)
        self.hurt_flash = max(0.0, self.hurt_flash - dt)

        for t in self.tracers:
            t[2] -= dt
        self.tracers = [t for t in self.tracers if t[2] > 0]
        for q in self.particles:
            q[0] += q[2] * dt
            q[1] += q[3] * dt
            q[3] += 700 * dt
            q[4] -= dt
        self.particles = [q for q in self.particles if q[4] > 0]
        for t in self.texts:
            t[2] -= 40 * dt
            t[3] -= dt
        self.texts = [t for t in self.texts if t[3] > 0]

    # ----- drawing -------------------------------------------------------- #
    def draw(self):
        s = self.screen
        self.v5_ensure()
        ox = oy = 0
        if self.shake > 0:
            ox, oy = random.uniform(-self.shake, self.shake), random.uniform(-self.shake, self.shake)
        self.v5_view_ox, self.v5_view_oy = ox, oy
        cx, cy = int(self.cam[0] + ox), int(self.cam[1] + oy)

        s.blit(self.bg, (0, 0))
        for layer, color, r in self.skyline:
            rr = pygame.Rect(r.x - cx * layer, H - r.h - cy * layer * 0.4 + 60, r.w, r.h)
            if -200 < rr.x < W:
                pygame.draw.rect(s, color, rr)

        for plat in self.platforms:
            r = plat.move(-cx, -cy)
            if r.right < 0 or r.left > W or r.bottom < 0 or r.top > H:
                continue
            pygame.draw.rect(s, (38, 46, 70), r)
            pygame.draw.rect(s, self.accent, (r.x, r.y, r.w, 3))

        for e in self.enemies:
            self.draw_enemy(e, cx, cy)
        if hasattr(self, "v6_draw_back"):
            self.v6_draw_back(cx, cy)
        self.draw_player(cx, cy)

        if self.tracers or self.v5_rings:
            fx = self.v5_fx
            fx.fill((0, 0, 0, 0))
            for a, b, life, color in self.tracers:
                alpha = max(0, min(255, int(life * 1500)))
                pygame.draw.line(fx, (*color, alpha),
                                 (a[0] - cx, a[1] - cy), (b[0] - cx, b[1] - cy), 2)
            for rx, ry, life, total, color in self.v5_rings:
                frac = max(0.0, min(1.0, life / max(0.001, total)))
                rad = int(10 + 46 * (1.0 - frac))
                pygame.draw.circle(fx, (*color, int(190 * frac)),
                                   (int(rx - cx), int(ry - cy)), max(2, rad), 3)
            s.blit(fx, (0, 0))

        for x, y, _, _, life, color in self.particles:
            pygame.draw.rect(s, color, (int(x - cx), int(y - cy), 3, 3))

        if hasattr(self, "v6_draw_fx"):
            self.v6_draw_fx(cx, cy)

        for text, x, y, life, color in self.texts:
            img = self.font.render(text, True, color)
            s.blit(img, (x - cx - img.get_width() // 2, y - cy))

        self.v5_draw_muzzle(cx, cy)
        if self.v5_scope_k > 0.01:
            self.draw_scope()
        self.v5_draw_crosshair()
        self.v5_draw_hitmarker()
        self.v5_draw_low_health()

        if self.hurt_flash > 0:
            v = pygame.Surface((W, H), pygame.SRCALPHA)
            v.fill((255, 0, 0, int(self.hurt_flash * 300)))
            s.blit(v, (0, 0))

        self.draw_hud()
        self.draw_overlay()
        pygame.display.flip()

    def draw_overlay(self):
        self.draw_timer()
        self.chat.draw(self.screen)
        self.console.draw(self.screen)

    def draw_timer(self):
        text, color = self.update_timer_text()
        if not text:
            return
        img = self.font.render(text, True, color)
        box = pygame.Surface((img.get_width() + 24, 30), pygame.SRCALPHA)
        box.fill((0, 0, 0, 150))
        x = W // 2 - box.get_width() // 2
        self.screen.blit(box, (x, 14))
        pygame.draw.rect(self.screen, color, (x, 14, box.get_width(), 30), 1)
        self.screen.blit(img, (x + 12, 19))

    def draw_player(self, cx, cy):
        p = self.player
        r = p.rect.move(-cx, -cy)
        self.v5_ensure()
        if p.hp <= 0:
            pygame.draw.ellipse(self.screen, (50, 52, 62),
                                (r.x - 8, r.bottom - 10, r.w + 16, 12))
            body = self.v5_body_surface(1)
            if body is not None:
                fallen = pygame.transform.rotate(body, -90)
                fallen.set_alpha(150)
                self.screen.blit(fallen, fallen.get_rect(midbottom=(r.centerx, r.bottom)))
            return

        ang = self.aim_angle()
        if abs(math.cos(ang)) > 0.25:
            self.v5_facing = 1 if math.cos(ang) >= 0 else -1
        facing = self.v5_facing

        pygame.draw.ellipse(self.screen, (10, 12, 18),
                            (r.centerx - 19, r.bottom - 7, 38, 10))
        body = self.v5_body_surface(facing)
        if body is not None:
            self.screen.blit(body, body.get_rect(midbottom=(r.centerx, r.bottom + 4)))
        else:
            pygame.draw.rect(self.screen, (40, 55, 80), r, border_radius=5)
            pygame.draw.rect(self.screen, self.v5_accent(), r.inflate(-5, -5), border_radius=4)
            pygame.draw.circle(self.screen, (230, 240, 255), (r.centerx, r.y + 8), 5)

        gun = self.v5_current_gun()
        pivot = self.gun_origin()
        ps = (pivot[0] - cx, pivot[1] - cy)
        d = (math.cos(ang), math.sin(ang))
        if gun is not None:
            rot = self.v5_rotated_gun(gun, ang)
            off = gun.get_width() * 0.20
            self.screen.blit(rot, rot.get_rect(center=(ps[0] + d[0] * off,
                                                       ps[1] + d[1] * off)))
        else:
            bx, by = ps[0] + d[0] * 14, ps[1] + d[1] * 14
            pygame.draw.rect(self.screen, (255, 120, 40),
                             (int(bx) - 3, int(by) - 6, 6, 12), border_radius=2)
            pygame.draw.circle(self.screen, (255, 230, 90), (int(bx), int(by) - 7), 3)

        if self.scoped():
            end, _ = self.cast(self.gun_origin(), ang)
            pygame.draw.line(self.screen, (255, 40, 40),
                             (r.centerx, r.centery),
                             (end[0] - cx, end[1] - cy), 1)

        name = self.font.render(self.net.name, True, self.v5_accent())
        shadow = self.font.render(self.net.name, True, (0, 0, 0))
        nx = r.centerx - name.get_width() // 2
        self.screen.blit(shadow, (nx + 1, r.y - 25))
        self.screen.blit(name, (nx, r.y - 26))

    def draw_enemy(self, e, cx, cy):
        r = e.rect.move(-cx, -cy)
        if r.right < -60 or r.left > W + 60 or r.bottom < -60 or r.top > H + 60:
            return
        self.v5_ensure()
        mode = "flash" if e.flash > 0 else ("stun" if e.stun > 0 else "normal")
        img = self.v5_enemy_surface(mode, 1 if e.dir >= 0 else -1)
        if img is not None:
            pygame.draw.ellipse(self.screen, (12, 10, 14),
                                (r.centerx - 18, r.bottom - 6, 36, 9))
            self.screen.blit(img, img.get_rect(midbottom=(r.centerx, r.bottom + 3)))
        else:
            body = (255, 255, 255) if e.flash > 0 else ((90, 90, 110) if e.stun > 0 else (210, 70, 70))
            pygame.draw.rect(self.screen, body, r)
            pygame.draw.rect(self.screen, (40, 40, 50), (r.x + 3, r.y, r.w - 6, 13))
            eye_x = r.centerx + e.dir * 4
            pygame.draw.rect(self.screen, (0, 255, 255) if e.stun > 0 else (255, 230, 0),
                             (eye_x - 2, r.y + 5, 4, 3))
            pygame.draw.line(self.screen, (25, 25, 30), (r.centerx, r.y + 22),
                             (r.centerx + e.dir * 26, r.y + 22), 4)

        if e.hp < e.max_hp or e.state == "aim":
            barw = 30
            bx = r.centerx - barw // 2
            by = r.y - 9
            pygame.draw.rect(self.screen, (20, 6, 8), (bx - 1, by - 1, barw + 2, 5))
            pygame.draw.rect(self.screen, (230, 70, 70),
                             (bx, by, int(barw * max(0, e.hp) / e.max_hp), 3))

        if e.state == "aim" and e.aim_t > 0:  # telegraph the shot
            p = self.player
            t = (p.rect.centerx - cx, p.rect.y + 16 - cy)
            a = (e.eye[0] - cx, e.eye[1] - cy)
            pygame.draw.line(self.screen, (190, 40, 40), a, t, 1)

        if self.cfg["esp"]:
            pygame.draw.rect(self.screen, GREEN, r.inflate(12, 12), 1)
            pygame.draw.rect(self.screen, (60, 0, 0), (r.x - 4, r.y - 16, r.w + 8, 4))
            pygame.draw.rect(self.screen, GREEN,
                             (r.x - 4, r.y - 16,
                              (r.w + 8) * max(0, e.hp) // e.max_hp, 4))

    def draw_scope(self):
        s = self.screen
        mx, my = pygame.mouse.get_pos()
        k = max(0.0, min(1.0, self.v5_scope_k))
        if k <= 0.01:
            return
        r = int(self.scope_r * (0.55 + 0.45 * k))
        lens = self.v5_render_scope_lens(mx, my, r, self.cfg["zoom"])

        scrim = self.v5_scrim
        scrim.fill((0, 0, 0, int(185 * k)))
        s.blit(scrim, (0, 0))
        if lens is not None:
            lens.set_alpha(int(255 * k))
            s.blit(lens, (mx - r, my - r))

        pygame.draw.circle(s, (8, 8, 10), (mx, my), r, 7)
        pygame.draw.circle(s, (110, 130, 140), (mx, my), r - 2, 1)

        ret = self.v5_crosshair_image(size=150)
        if ret is not None:
            ret = ret.copy()
            ret.set_alpha(int(255 * k))
            s.blit(ret, ret.get_rect(center=(mx, my)))

        for i in range(1, 7):
            off = int(r * 0.115 * i)
            rad = 2 if i % 2 == 0 else 1
            for dx, dy in ((off, 0), (-off, 0), (0, off), (0, -off)):
                pygame.draw.circle(s, (190, 230, 240), (mx + dx, my + dy), rad)
        pygame.draw.circle(s, (255, 55, 55), (mx, my), 2)

        z = self.font.render("SCOPE  %.1fx" % self.cfg["zoom"], True, (190, 230, 240))
        s.blit(z, (mx + r - z.get_width() - 16, my + r - z.get_height() - 14))

    def draw_hud(self):
        s = self.screen
        p = self.player
        self.v5_ensure()

        pygame.draw.rect(s, (8, 12, 20), (16, 14, 344, 54), border_radius=6)
        pygame.draw.rect(s, (30, 12, 16), (26, 24, 240, 16), border_radius=3)
        frac = max(0.0, min(1.0, p.hp / max(1, p.max_hp)))
        hp_col = (70, 225, 110) if frac > 0.5 else ((255, 200, 70) if frac > 0.25 else (255, 70, 70))
        pygame.draw.rect(s, hp_col, (26, 24, int(240 * frac), 16), border_radius=3)
        pygame.draw.rect(s, (90, 100, 115), (16, 14, 344, 54), 1, border_radius=6)
        s.blit(self.font.render("HP %d/%d" % (p.hp, p.max_hp), True, WHITE), (274, 21))

        weapon = self.v5_weapon_name()
        if p.reload_t > 0:
            ammo = "RELOADING"
            acol = CYAN
        else:
            ammo = "%d / %s" % (p.mag, "INF" if self.cfg["infammo"] else p.reserve)
            acol = YELLOW
        s.blit(self.font.render(weapon.upper(), True, self.v5_weapon_color()), (20, 76))
        aimg = self.font.render(ammo, True, acol)
        s.blit(aimg, (358 - aimg.get_width(), 76))
        if self.scoped():
            s.blit(self.font.render("SCOPED %.1fx" % self.cfg["zoom"], True, (150, 230, 240)), (20, 100))
        elif p.cooldown > 0:
            s.blit(self.font.render("bolt cycling", True, GREY), (20, 100))

        if p.reload_t > 0:
            total = max(0.01, getattr(p, "reload_total", 1.8))
            rfrac = 1.0 - max(0.0, p.reload_t) / total
            pygame.draw.rect(s, (20, 30, 40), (20, 142, 220, 6), border_radius=3)
            pygame.draw.rect(s, CYAN, (20, 142, int(220 * rfrac), 6), border_radius=3)

        info = "%s   WAVE %d   SCORE %d   KILLS %d   HOSTILES %d" % (
            MAPS[self.map_idx]["name"], self.wave, self.score, self.kills, len(self.enemies))
        img = self.font.render(info, True, CYAN)
        s.blit(img, (W - img.get_width() - 20, 22))

        tags = []
        if self.v5_practice:
            tags.append("PRACTICE")
        if self.v5_practice and self.v5_aimbot:
            tags.append("AIM ASSIST")
        tags.extend(k.upper() for k in ("god", "fly", "noclip", "esp", "infammo") if self.cfg[k])
        if self.cfg["timescale"] != 1.0:
            tags.append("TIME x%.1f" % self.cfg["timescale"])
        if self.net.mode in ("host", "client"):
            tags.append("LAN " + self.net.mode.upper())
        if tags:
            timg = self.font.render("[" + " ".join(tags) + "]", True,
                                    YELLOW if self.v5_practice else GREEN)
            s.blit(timg, (W - 20 - timg.get_width(), 48))

        hint = self.font.render(
            "` console | T chat | TAB loadout | V swap | C melee | X utility",
            True, GREY)
        s.blit(hint, (W - hint.get_width() - 20, H - 26))

        if p.hp <= 0:
            t1 = self.big.render("YOU WERE TERMINATED", True, RED)
            t2 = self.font.render("press ENTER to restart", True, WHITE)
            s.blit(t1, (W // 2 - t1.get_width() // 2, H // 2 - 40))
            s.blit(t2, (W // 2 - t2.get_width() // 2, H // 2 + 20))

    # ----- map chooser ----------------------------------------------------- #
    def card_rect(self, i):
        return pygame.Rect(35 + i * 310, 190, 280, 350)

    def draw_menu(self):
        s = self.screen
        s.blit(self.menu_bg, (0, 0))
        title = self.big.render("SNIPER//NET", True, GREEN)
        s.blit(title, (W // 2 - title.get_width() // 2, 70))
        sub = self.font.render("v%s  -  choose your map" % VERSION, True, GREY)
        s.blit(sub, (W // 2 - sub.get_width() // 2, 130))

        for i, m in enumerate(MAPS):
            r = self.card_rect(i)
            sel = i == self.menu_sel
            card = pygame.Surface(r.size, pygame.SRCALPHA)
            card.fill((10, 14, 24, 215 if sel else 160))
            s.blit(card, r.topleft)
            pygame.draw.rect(s, m["accent"] if sel else (60, 70, 90), r, 3 if sel else 1)
            s.blit(self.thumbs[i], (r.x + 10, r.y + 10))
            s.blit(self.med.render(m["name"], True, WHITE), (r.x + 12, r.y + 172))
            for j, line in enumerate(m["desc"].split("\n")):
                s.blit(self.font.render(line, True, GREY), (r.x + 12, r.y + 212 + j * 22))
            s.blit(self.font.render("%d x %d" % (m["w"], m["h"]), True, m["accent"]),
                   (r.x + 12, r.y + 300))

        foot = "LEFT/RIGHT choose  |  ENTER to play  |  ` console  |  T chat"
        if self.started:
            foot += "  |  ESC resume"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, H - 90))
        self.draw_overlay()
        pygame.display.flip()

    def menu_key(self, ev):
        cols = MENU_COLS
        rows = max(1, (len(MAPS) + cols - 1) // cols)
        row, col = divmod(self.menu_sel, cols)
        if ev.key in (pygame.K_LEFT, pygame.K_a):
            col = (col - 1) % cols
        elif ev.key in (pygame.K_RIGHT, pygame.K_d):
            col = (col + 1) % cols
        elif ev.key in (pygame.K_UP, pygame.K_w):
            row = (row - 1) % rows
        elif ev.key in (pygame.K_DOWN, pygame.K_s):
            row = (row + 1) % rows
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.start_map(self.menu_sel)
            return
        elif ev.key == pygame.K_ESCAPE:
            if self.started:
                self.state = "play"
                pygame.mouse.set_visible(False)
            else:
                self.quit()
            return
        elif pygame.K_1 <= ev.key <= pygame.K_9 and ev.key - pygame.K_1 < len(MAPS):
            self.start_map(ev.key - pygame.K_1)
            return
        else:
            return
        idx = row * cols + col
        if idx >= len(MAPS):
            idx = len(MAPS) - 1
        self.menu_sel = idx

    def menu_mouse(self, ev):
        if ev.type != pygame.MOUSEBUTTONDOWN or ev.button != 1:
            return
        for i in range(len(MAPS)):
            if self.card_rect(i).collidepoint(ev.pos):
                self.menu_sel = i
                self.start_map(i)
                return

    # ----- main loop ------------------------------------------------------ #
    def handle_event(self, ev):
        if ev.type == pygame.QUIT:
            self.quit()
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_F11 or (ev.key == pygame.K_RETURN and ev.mod & pygame.KMOD_ALT):
                pygame.display.toggle_fullscreen()  # F11 or Alt+Enter
                return
            if self.chat.open:
                self.chat.handle_key(ev)
                return
            if ev.key in (pygame.K_BACKQUOTE, pygame.K_F1):
                self.console.toggle()
                return
            if self.console.open:
                self.console.handle_key(ev)
                return
            if ev.key == pygame.K_t:
                self.chat.open_box()
                return
            if self.state == "menu":
                self.menu_key(ev)
                return
            if ev.key == pygame.K_ESCAPE:
                self.open_menu()
            elif ev.key == pygame.K_m:
                self.open_menu()
            elif ev.key in (pygame.K_SPACE, pygame.K_w, pygame.K_UP):
                self.player.jump_buf = 0.12
            elif ev.key == pygame.K_r:
                self.reload()
            elif ev.key == pygame.K_RETURN and self.player.hp <= 0:
                self.reset()
            return
        if self.console.open or self.chat.open:
            if self.console.open and ev.type == pygame.MOUSEWHEEL:
                self.console.scroll_wheel(ev.y)
            return
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.state == "menu":
            self.menu_mouse(ev)
            return
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.state == "play":
            self.shoot()
        elif ev.type == pygame.MOUSEWHEEL and self.state == "play" and self.scoped():
            self.cfg["zoom"] = max(2.0, min(8.0, self.cfg["zoom"] + ev.y * 0.5))

    def run(self, max_frames=None):
        frames = 0
        while max_frames is None or frames < max_frames:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            for ev in pygame.event.get():
                self.handle_event(ev)
            self.poll_net()
            self.console.update(dt)
            if self.state == "play":
                if not self.console.open:  # game pauses while the console is open
                    self.time += dt
                    self.update(dt * self.cfg["timescale"])
                self.draw()
            else:
                self.draw_menu()
            frames += 1


# =========================== SEASON 3 UPDATE ==============================
# Local profile and progression are stored beside this script in season3_save.json.
import os as _s3_os
import shutil as _s3_shutil
import tempfile as _s3_tempfile
import time as _s3_time

S3_SAVE_FILE = _s3_os.path.join(_s3_os.path.dirname(_s3_os.path.abspath(__file__)), "season3_save.json")
S3_RECOVERY_NOTICE = ""
S3_BLOCKED_SAVE_PATH = ""
S3_WEAPONS = [
    {"name":"Sniper", "damage":150, "cooldown":0.90, "spread":0.006, "mag":5, "reserve":30, "reload":1.8, "color":YELLOW},
    {"name":"Rifle", "damage":34, "cooldown":0.22, "spread":0.035, "mag":24, "reserve":120, "reload":1.5, "color":CYAN},
    {"name":"Burst Rifle", "damage":28, "cooldown":0.42, "spread":0.025, "mag":18, "reserve":90, "reload":1.6, "color":GREEN},
    {"name":"Shotgun", "damage":24, "cooldown":0.75, "spread":0.13, "mag":6, "reserve":36, "reload":1.9, "color":(255,170,90)},
    {"name":"SMG", "damage":18, "cooldown":0.10, "spread":0.07, "mag":32, "reserve":160, "reload":1.4, "color":(255,110,190)},
    {"name":"Molotov", "damage":95, "cooldown":1.25, "spread":0.015, "mag":3, "reserve":15, "reload":2.0, "color":(255,85,30)},
]
S3_RANKS = [(0,"Bronze"),(500,"Silver"),(1500,"Gold"),(3500,"Platinum"),(7000,"Diamond"),(12000,"Master"),(18000,"Champion"),(26000,"Grandmaster"),(38000,"Legend"),(55000,"Mythic")]
S3_REWARDS = [
    (0,"Skin Ticket"),(100,"Goodie Bag"),(250,"Neon Wrap"),(450,"Key Skin: Glitch"),
    (700,"Fist Skin: Ember"),(1000,"Skin Ticket"),(1400,"Arch Molotov"),
    (1850,"Goodie Bag"),(2400,"2000 Visits Skin"),(3000,"Season 3 Champion Wrap")
]

def _s3_default_profile():
    return {"xp":0,"skin_tickets":0,"goodie_bags":0,"unlocked":["Default"],"equipped":"Default",
            "claimed":[],"kills":0,"matches":0,"fake_online_seed":random.randint(120,680)}

def _s3_read_json_object(path):
    with open(path,"r",encoding="utf-8") as f:
        data=json.load(f)
    if not isinstance(data,dict):
        raise ValueError("save root must be an object")
    return data


def _s3_valid_json_file(path):
    try:
        _s3_read_json_object(path)
        return True
    except (OSError,ValueError,TypeError):
        return False


def _s3_quarantine_json(path):
    directory=_s3_os.path.join(_s3_os.path.dirname(path),"backups","save-recovery")
    _s3_os.makedirs(directory,exist_ok=True)
    stamp=_s3_time.strftime("%Y%m%d-%H%M%S")
    base=_s3_os.path.basename(path)
    target=_s3_os.path.join(directory,base+"."+stamp+".corrupt")
    index=1
    while _s3_os.path.exists(target):
        target=_s3_os.path.join(directory,base+"."+stamp+"-%d.corrupt"%index)
        index+=1
    _s3_os.replace(path,target)
    return target


def _s3_atomic_copy_file(source,target):
    directory=_s3_os.path.dirname(target)
    _s3_os.makedirs(directory,exist_ok=True)
    fd,temp=_s3_tempfile.mkstemp(
        prefix="."+_s3_os.path.basename(target)+".",
        suffix=".tmp",dir=directory)
    try:
        with _s3_os.fdopen(fd,"wb") as out:
            with open(source,"rb") as src:
                _s3_shutil.copyfileobj(src,out)
            out.flush()
            _s3_os.fsync(out.fileno())
        _s3_os.chmod(temp,_s3_os.stat(source).st_mode & 0o777)
        _s3_os.replace(temp,target)
    except Exception:
        try:
            _s3_os.unlink(temp)
        except OSError:
            pass
        raise


def _s3_load_profile():
    global S3_RECOVERY_NOTICE,S3_BLOCKED_SAVE_PATH
    S3_RECOVERY_NOTICE=""
    S3_BLOCKED_SAVE_PATH=""
    data=None
    corrupt=False
    try:
        data=_s3_read_json_object(S3_SAVE_FILE)
    except FileNotFoundError:
        pass
    except (OSError,ValueError,TypeError):
        corrupt=True
        try:
            _s3_quarantine_json(S3_SAVE_FILE)
        except OSError:
            S3_BLOCKED_SAVE_PATH=S3_SAVE_FILE
            S3_RECOVERY_NOTICE="CORRUPT SAVE LEFT UNTOUCHED - WRITES BLOCKED"
            return _s3_default_profile()
    if data is None:
        try:
            data=_s3_read_json_object(S3_SAVE_FILE+".bak")
        except (OSError,ValueError,TypeError):
            if corrupt:
                S3_RECOVERY_NOTICE="CORRUPT SAVE QUARANTINED - STARTED DEFAULT PROFILE"
            return _s3_default_profile()
        try:
            _s3_atomic_write_json(S3_SAVE_FILE,data,indent=2)
        except OSError:
            S3_BLOCKED_SAVE_PATH=S3_SAVE_FILE
            S3_RECOVERY_NOTICE="BACKUP LOADED - RESTORE FAILED - WRITES BLOCKED"
        else:
            S3_RECOVERY_NOTICE=("RECOVERED SAVE FROM LAST VALID BACKUP" if corrupt
                                else "RESTORED MISSING SAVE FROM BACKUP")
    base=_s3_default_profile(); base.update(data)
    return base


def _s3_atomic_write_json(path, data, indent=2, backup=False):
    path = _s3_os.path.abspath(path)
    directory = _s3_os.path.dirname(path)
    _s3_os.makedirs(directory, exist_ok=True)
    if backup and _s3_os.path.isfile(path):
        if _s3_valid_json_file(path):
            _s3_atomic_copy_file(path,path+".bak")
        else:
            _s3_quarantine_json(path)
    fd, temp = _s3_tempfile.mkstemp(
        prefix="." + _s3_os.path.basename(path) + ".",
        suffix=".tmp", dir=directory)
    try:
        with _s3_os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent)
            f.flush()
            _s3_os.fsync(f.fileno())
        if _s3_os.path.isfile(path):
            _s3_os.chmod(temp, _s3_os.stat(path).st_mode & 0o777)
        _s3_os.replace(temp, path)
    except Exception:
        try:
            _s3_os.unlink(temp)
        except OSError:
            pass
        raise


def _s3_save_profile(g):
    if S3_SAVE_FILE == S3_BLOCKED_SAVE_PATH:
        return
    try:
        _s3_atomic_write_json(S3_SAVE_FILE, g.s3_profile, indent=2, backup=True)
    except OSError:
        pass
    name = getattr(g, "v7_session", None)
    if name:
        _v7_profile_db_save(name, g.s3_profile)

def _s3_rank(xp):
    result="Bronze"
    for threshold,name in S3_RANKS:
        if xp >= threshold: result=name
    return result

def _s3_award(g, amount, reason="XP"):
    old_rank=_s3_rank(g.s3_profile.get("xp",0))
    g.s3_profile["xp"] = max(0,int(g.s3_profile.get("xp",0))+int(amount))
    log=getattr(g,"v7_xp_log",None)
    if log is not None:
        log[reason]=log.get(reason,0)+int(amount)
    new_rank=_s3_rank(g.s3_profile["xp"])
    if new_rank != old_rank:
        g.float_text("RANK UP: "+new_rank,(g.player.cx,g.player.rect.y-65),CYAN)
    _s3_claim_rewards(g)
    _s3_save_profile(g)

def _s3_claim_rewards(g):
    p=g.s3_profile
    claimed=set(p.get("claimed",[]))
    for i,(threshold,reward) in enumerate(S3_REWARDS):
        if p.get("xp",0)>=threshold and i not in claimed:
            if reward=="Skin Ticket": p["skin_tickets"]=p.get("skin_tickets",0)+1
            elif reward=="Goodie Bag": p["goodie_bags"]=p.get("goodie_bags",0)+1
            else:
                if reward not in p["unlocked"]: p["unlocked"].append(reward)
            claimed.add(i)
    p["claimed"]=sorted(claimed)

def _s3_init_wrapper(original):
    def wrapped(self,*args,**kwargs):
        original(self,*args,**kwargs)
        self.s3_profile=_s3_load_profile()
        try:
            last_map = int(self.s3_profile.get("last_map", self.menu_sel))
        except (TypeError, ValueError):
            last_map = self.menu_sel
        if 0 <= last_map < len(MAPS):
            self.menu_sel = last_map
            if getattr(self, "v7_state_ready", False):
                self.v7_map_sel = last_map
                self.s3_vote_index = last_map
        self.s3_weapon=0
        self.s3_return_state="play"
        self.s3_message=S3_RECOVERY_NOTICE or "Season 3 is live!  B: Battle Pass  I: Armory  U: Skins"
        self.s3_message_until=_s3_time.time()+(10 if S3_RECOVERY_NOTICE else 7)
        self.s3_online_display=120 + (self.s3_profile.get("fake_online_seed",250)%561)
        _s3_claim_rewards(self)
        _s3_save_profile(self)
    return wrapped
Game.__init__ = _s3_init_wrapper(Game.__init__)

_s3_original_reset=Game.reset
def _s3_reset(self,*a,**kw):
    result=_s3_original_reset(self,*a,**kw)
    if hasattr(self,"s3_weapon"):
        w=S3_WEAPONS[self.s3_weapon]
        self.player.mag_size=w["mag"]; self.player.mag=w["mag"]; self.player.reserve=w["reserve"]
    return result
Game.reset=_s3_reset

_s3_original_load_map=Game.load_map
def _s3_load_map(self,idx,*a,**kw):
    result=_s3_original_load_map(self,idx,*a,**kw)
    if hasattr(self,"s3_weapon"):
        w=S3_WEAPONS[self.s3_weapon]
        self.player.mag_size=w["mag"]; self.player.mag=w["mag"]; self.player.reserve=w["reserve"]
    return result
Game.load_map=_s3_load_map

def _s3_shoot(self):
    p=self.player; w=S3_WEAPONS[self.s3_weapon]
    if p.hp<=0 or p.cooldown>0 or p.reload_t>0: return
    if p.mag<=0:
        self.float_text("RELOAD! (R)",(p.rect.centerx,p.rect.y-20),RED); return
    if not self.cfg["infammo"]: p.mag-=1
    p.cooldown=w["cooldown"] * (0.35 if self.cfg.get("rapid") else 1.0)
    scoped=self.scoped()
    steady=scoped and bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
    spread=(0.0003 if steady else (0.003 if scoped else w["spread"]))
    ang=self.aim_angle(); origin=self.muzzle_pos(ang)
    shots=6 if self.s3_weapon==3 else (3 if self.s3_weapon==2 else 1)
    hit_any=False
    for _ in range(shots):
        end,hit=self.cast(origin,ang+random.uniform(-spread,spread))
        self.tracers.append([origin,end,0.22,w["color"]])
        if hit:
            e,head=hit; hit_any=True
            damage=w["damage"]*(1.5 if head else 1)
            e.hp-=damage; e.flash=0.15
            killed=e.hp<=0 and e in self.enemies
            gun_hit=getattr(self,"v7_gun_hit",None)
            if gun_hit is not None:
                gun_hit(bool(head),killed)
            self.burst(end,RED if head else w["color"],8,160)
            if killed:
                self.enemies.remove(e); self.kills+=1; self.score+=150 if head else 100
                self.s3_profile["kills"]=self.s3_profile.get("kills",0)+1
                _s3_award(self,150 if head else 100,"kill")
                self.burst(e.rect.center,(255,200,80),24,280)
                self.float_text("HEADSHOT!" if head else "+100",(e.rect.centerx,e.rect.y-10),YELLOW)
    if self.s3_weapon==5:
        # Molotov impact: a visible blast plus short-range area damage.
        self.burst(end,(255,85,20),42,360)
        for e in list(self.enemies):
            if math.hypot(e.rect.centerx-end[0],e.rect.centery-end[1])<150:
                e.hp-=w["damage"]
                killed=e.hp<=0 and e in self.enemies
                gun_hit=getattr(self,"v7_gun_hit",None)
                if gun_hit is not None:
                    gun_hit(False,killed)
                if killed:
                    self.enemies.remove(e); self.kills+=1; self.score+=100
                    self.s3_profile["kills"]=self.s3_profile.get("kills",0)+1
                    _s3_award(self,100,"molotov")
    if not hit_any and self.s3_weapon!=5: self.burst(end,GREY,4,100)
    self.shake=max(self.shake,5 if self.s3_weapon in (1,2,4) else 7)
Game.shoot=_s3_shoot

def _s3_reload(self):
    p=self.player; w=S3_WEAPONS[self.s3_weapon]
    if p.reload_t<=0 and p.mag<p.mag_size and p.reserve>0 and p.hp>0:
        p.reload_t=w["reload"]; p.reload_total=max(0.01,w["reload"])
Game.reload=_s3_reload

_s3_original_update=Game.update
def _s3_update(self,dt):
    _s3_original_update(self,dt)
    if self.state=="play" and hasattr(self,"s3_profile"):
        # Small survival XP; kills award additional XP.
        self.s3_xp_tick=getattr(self,"s3_xp_tick",0)+dt
        if self.s3_xp_tick>=10:
            self.s3_xp_tick=0; _s3_award(self,10,"survival")
Game.update=_s3_update; _s3_original_draw_hud = Game.draw_hud

def _s3_draw_hud(self):
    _s3_original_draw_hud(self)
    if hasattr(self,"s3_profile"):
        s=self.screen; w=S3_WEAPONS[self.s3_weapon]
        label=self.font.render("WEAPON: %s | RANK: %s | XP: %d | TICKETS: %d" %
            (w["name"],_s3_rank(self.s3_profile.get("xp",0)),self.s3_profile.get("xp",0),self.s3_profile.get("skin_tickets",0)),True,w["color"])
        s.blit(label,(20,96))
        if _s3_time.time()<getattr(self,"s3_message_until",0):
            msg=self.font.render(self.s3_message,True,YELLOW); s.blit(msg,(20,122))
        online=self.font.render("COMMUNITY ONLINE: %d (DEMO COUNTER)" % self.s3_online_display,True,GREY)
        s.blit(online,(W-310, H-28))
Game.draw_hud=_s3_draw_hud

def _s3_panel(self,title,lines,accent=CYAN):
    s=self.screen
    shade=pygame.Surface((W,H),pygame.SRCALPHA); shade.fill((3,7,18,255)); s.blit(shade,(0,0))
    heading=self.big.render(title,True,accent); s.blit(heading,(W//2-heading.get_width()//2,70))
    y=145
    for line in lines:
        img=self.font.render(line,True,WHITE if not line.startswith("[LOCKED]") else GREY)
        s.blit(img,(100,y)); y+=32
    foot=self.font.render("ESC or BACKSPACE: return to game/menu | Changes save automatically",True,GREY)
    s.blit(foot,(W//2-foot.get_width()//2,H-55))
    pygame.display.flip()
Game._s3_panel = _s3_panel

def _s3_card_rect(self,i):
    return pygame.Rect(30+(i%3)*410,145+(i//3)*270,380,235)
Game.card_rect=_s3_card_rect

def _s3_draw_menu(self):
    s=self.screen
    s.blit(self.menu_bg,(0,0))
    title=self.big.render("SNIPER//NET — SEASON 3",True,GREEN)
    s.blit(title,(W//2-title.get_width()//2,18))
    subtitle=self.font.render("Choose a map | B Battle Pass | I Armory | U Skins",True,GREY)
    s.blit(subtitle,(W//2-subtitle.get_width()//2,70))
    for i,m in enumerate(MAPS):
        r=self.card_rect(i); selected=i==self.menu_sel
        pygame.draw.rect(s,(10,14,24),r)
        pygame.draw.rect(s,m["accent"] if selected else (60,70,90),r,3 if selected else 1)
        thumb=self.thumbs[i]
        s.blit(thumb,(r.x+8,r.y+8))
        s.blit(self.med.render(m["name"],True,WHITE),(r.x+8,r.y+163))
        first=m["desc"].split("\n")[0]
        s.blit(self.font.render(first,True,GREY),(r.x+8,r.y+194))
        dims=self.font.render("%d x %d"%(m["w"],m["h"]),True,m["accent"])
        s.blit(dims,(r.right-dims.get_width()-8,r.y+194))
    txt="XP %d | Rank %s | Tickets %d | Community online: %d (demo counter)" % (self.s3_profile.get("xp",0),_s3_rank(self.s3_profile.get("xp",0)),self.s3_profile.get("skin_tickets",0),self.s3_online_display)
    img=self.font.render(txt,True,YELLOW); s.blit(img,(W//2-img.get_width()//2,H-38))
    self.draw_overlay(); pygame.display.flip()
Game.draw_menu=_s3_draw_menu

_s3_original_handle_event = Game.handle_event
def _s3_handle_event(self,ev):
    if ev.type==pygame.KEYDOWN and (self.chat.open or self.console.open):
        return _s3_original_handle_event(self,ev)
    if ev.type==pygame.KEYDOWN and hasattr(self,"s3_profile"):
        if self.state in ("battlepass","armory","skins"):
            if ev.key in (pygame.K_ESCAPE,pygame.K_BACKSPACE):
                self.state=self.s3_return_state
                pygame.mouse.set_visible(self.state=="menu")
            elif self.state=="armory" and (pygame.K_1<=ev.key<=pygame.K_9
                                             or ev.key==pygame.K_0):
                self.s3_weapon=(ev.key-pygame.K_1) if ev.key!=pygame.K_0 else 9
                w=S3_WEAPONS[self.s3_weapon]
                self.player.mag_size=w["mag"]; self.player.mag=min(self.player.mag,w["mag"]); self.player.reserve=max(self.player.reserve,w["reserve"])
                self.s3_message="Equipped "+w["name"]; self.s3_message_until=_s3_time.time()+3
            elif self.state=="skins" and ev.key==pygame.K_RETURN:
                p=self.s3_profile
                if p.get("skin_tickets",0)>0:
                    p["skin_tickets"]-=1
                    skin=random.choice(["Neon Phantom","Arch Molotov","Ember Fists","Glitch Key","2000 Visits Skin"])
                    if skin not in p["unlocked"]: p["unlocked"].append(skin)
                    p["equipped"]=skin; self.s3_message="Unlocked: "+skin; self.s3_message_until=_s3_time.time()+4
                    _s3_save_profile(self)
                else:
                    self.s3_message="You need a Skin Ticket. Earn one in the Battle Pass."; self.s3_message_until=_s3_time.time()+4
            return
        if ev.key in (pygame.K_b,pygame.K_i,pygame.K_u):
            self.s3_return_state=self.state
            self.state={pygame.K_b:"battlepass",pygame.K_i:"armory",pygame.K_u:"skins"}[ev.key]
            pygame.mouse.set_visible(True)
            return
        if self.state=="play" and pygame.K_1<=ev.key<=pygame.K_6:
            self.s3_weapon=ev.key-pygame.K_1
            w=S3_WEAPONS[self.s3_weapon]
            self.player.mag_size=w["mag"]; self.player.mag=min(self.player.mag,w["mag"]); self.player.reserve=max(self.player.reserve,w["reserve"])
            self.s3_message="Equipped "+w["name"]; self.s3_message_until=_s3_time.time()+2
    _s3_original_handle_event(self,ev)
Game.handle_event=_s3_handle_event

_s3_original_run=Game.run
def _s3_run(self,max_frames=None):
    # The original run loop is retained; custom states draw progression screens instead of gameplay.
    frames=0
    while max_frames is None or frames<max_frames:
        dt=min(self.clock.tick(FPS)/1000.0,0.05)
        for ev in pygame.event.get(): self.handle_event(ev)
        self.poll_net(); self.console.update(dt)
        if self.state=="battlepass":
            p=self.s3_profile; lines=["SEASON 3 BATTLE PASS — XP %d / NEXT REWARD"%p.get("xp",0),"Rank: "+_s3_rank(p.get("xp",0)),"Skin Tickets: %d   Goodie Bags: %d"%(p.get("skin_tickets",0),p.get("goodie_bags",0)),""]
            for i,(threshold,reward) in enumerate(S3_REWARDS):
                status="CLAIMED/UNLOCKED" if i in p.get("claimed",[]) else ("AVAILABLE" if p.get("xp",0)>=threshold else "LOCKED")
                lines.append("[%s] Level %02d — %s — %d XP"%(status,i+1,reward,threshold))
            self._s3_panel("SEASON 3 // BATTLE PASS",lines,YELLOW)
        elif self.state=="armory":
            lines=["Choose a weapon with keys 1–6:",""]
            for i,w in enumerate(S3_WEAPONS): lines.append("%s %d. %-12s Damage %5g | Mag %2d | Reload %.1fs"%("[EQUIPPED]" if i==self.s3_weapon else "         ",i+1,w["name"],w["damage"],w["mag"],w["reload"]))
            lines += ["","Weapons: Sniper, Rifle, Burst Rifle, Shotgun, SMG, Molotov"]
            self._s3_panel("SEASON 3 // ARMORY",lines)
        elif self.state=="skins":
            p=self.s3_profile; lines=["Skin Tickets: %d"%p.get("skin_tickets",0),"Press ENTER to spend one ticket on a random skin.","Equipped skin: "+p.get("equipped","Default"),"","Unlocked cosmetics:"]+ ["• "+x for x in p.get("unlocked",["Default"]) ]
            lines += ["","Cosmetics include Arch Molotov, 2000 Visits Skin, Ember Fists, Glitch Key and wraps."]
            self._s3_panel("SEASON 3 // SKINS",lines,(255,150,210))
        elif self.state=="play":
            if not self.console.open:
                self.time+=dt; self.update(dt*self.cfg["timescale"])
            self.draw()
        else: self.draw_menu()
        frames+=1
Game.run=_s3_run



# Season 3 Reloaded: playable menu systems built on the existing Pygame game.
S3_EXTRA_ITEMS = [
    {"name":"Alien Dual Pistols","type":"weapon","price":900,"desc":"Dual energy pistols; no firing cooldown (demo)."},
    {"name":"Alien Rifle","type":"weapon","price":1200,"desc":"Energy rifle with controlled fire rate."},
    {"name":"Flare Gun","type":"weapon","price":500,"desc":"Signal flare sidearm."},
    {"name":"Medkit","type":"gear","price":350,"desc":"Practice gear item."},
    {"name":"Karambit - Neon","type":"knife skin","price":700,"desc":"Original curved knife cosmetic."},
    {"name":"Balisong - Circuit","type":"knife skin","price":700,"desc":"Original butterfly-knife cosmetic."},
    {"name":"Energy Bundle","type":"bundle","price":1500,"desc":"Alien-themed cosmetic bundle."},
    {"name":"Skin Case","type":"case","price":400,"desc":"Unlocks an original cosmetic."},
    {"name":"Weapon Charm - Orbit","type":"charm","price":250,"desc":"A cosmetic charm preview item."},
    {"name":"Wave Emote","type":"emote","price":200,"desc":"A lobby emote."},
]

def _s3_wallet_init(original):
    def wrapped(self,*a,**kw):
        original(self,*a,**kw)
        p=self.s3_profile
        p.setdefault('coins',1500); p.setdefault('inventory',['Default']); p.setdefault('platform','PC')
        p.setdefault('equipped_skin','Default'); p.setdefault('mobile_console',False)
        self.s3_page='home'; self.s3_shop_index=0
        try:
            self.s3_vote_index = int(p.get('last_map', 0))
        except (TypeError, ValueError):
            self.s3_vote_index = 0
        if not 0 <= self.s3_vote_index < len(MAPS):
            self.s3_vote_index = 0
        self.s3_notice='Season 3 Reloaded | H: Lobby  J: Shop  K: Backpack  R: Range  V: Map vote  F2: Mobile console'
        self.s3_notice_until=_s3_time.time()+8
        _s3_save_profile(self)
    return wrapped
Game.__init__=_s3_wallet_init(Game.__init__)

_s3_prev_event=Game.handle_event
def _s3_extended_event(self,ev):
    if ev.type==pygame.KEYDOWN and (self.chat.open or self.console.open):
        return _s3_prev_event(self,ev)
    p=getattr(self,'s3_profile',{})
    if ev.type==pygame.KEYDOWN and hasattr(self,'s3_profile'):
        pages={'h':'lobby','j':'shop','k':'backpack','r':'range','v':'vote','g':'weapons','o':'settings'}
        if ev.key==pygame.K_F2:
            p['mobile_console']=not p.get('mobile_console',False); _s3_save_profile(self)
            self.s3_message='Mobile console '+('enabled' if p['mobile_console'] else 'disabled'); self.s3_message_until=_s3_time.time()+3
            return
        if self.state in ('lobby','shop','backpack','range','vote','weapons','settings','mobileconsole'):
            if ev.key in (pygame.K_ESCAPE,pygame.K_BACKSPACE):
                self.state='menu'; pygame.mouse.set_visible(True); return
            if self.state=='shop':
                if ev.key in (pygame.K_DOWN,pygame.K_RIGHT): self.s3_shop_index=(self.s3_shop_index+1)%len(S3_EXTRA_ITEMS)
                elif ev.key in (pygame.K_UP,pygame.K_LEFT): self.s3_shop_index=(self.s3_shop_index-1)%len(S3_EXTRA_ITEMS)
                elif ev.key in (pygame.K_RETURN,pygame.K_SPACE):
                    item=S3_EXTRA_ITEMS[self.s3_shop_index]
                    if item['name'] in p['inventory']: self.s3_message='Already owned: '+item['name']
                    elif p['coins']<item['price']: self.s3_message='Not enough coins for '+item['name']
                    else:
                        p['coins']-=item['price']; p['inventory'].append(item['name']); self.s3_message='Purchased '+item['name']; _s3_save_profile(self)
                    self.s3_message_until=_s3_time.time()+3
                return
            if self.state=='backpack':
                if ev.key in (pygame.K_DOWN,pygame.K_RIGHT): self.s3_shop_index=(self.s3_shop_index+1)%max(1,len(p['inventory']))
                elif ev.key in (pygame.K_UP,pygame.K_LEFT): self.s3_shop_index=(self.s3_shop_index-1)%max(1,len(p['inventory']))
                elif ev.key in (pygame.K_RETURN,pygame.K_SPACE) and p['inventory']:
                    p['equipped_skin']=p['inventory'][self.s3_shop_index]; _s3_save_profile(self)
                    self.s3_message='Equipped '+p['equipped_skin']; self.s3_message_until=_s3_time.time()+3
                return
            if self.state=='vote':
                if ev.key in (pygame.K_LEFT,pygame.K_UP): self.s3_vote_index=(self.s3_vote_index-1)%len(MAPS)
                elif ev.key in (pygame.K_RIGHT,pygame.K_DOWN): self.s3_vote_index=(self.s3_vote_index+1)%len(MAPS)
                elif ev.key in (pygame.K_RETURN,pygame.K_SPACE):
                    self.menu_sel=self.s3_vote_index
                    if hasattr(self, "v6_begin_sequential_loadout"):
                        self.v6_begin_sequential_loadout(self.menu_sel)
                    else:
                        self.start_map(self.menu_sel)
                    _s3_save_profile(self)
                    return
            if self.state=='range':
                if ev.key==pygame.K_RETURN: self.start_map(self.menu_sel)
                return
            return
        if self.state=='menu' and ev.key in (pygame.K_h,pygame.K_j,pygame.K_k,pygame.K_r,pygame.K_v,pygame.K_g,pygame.K_o):
            self.state=pages[pygame.key.name(ev.key)]; pygame.mouse.set_visible(True); self.s3_shop_index=0; return
    _s3_prev_event(self,ev)
Game.handle_event=_s3_extended_event

_s3_prev_draw_menu=Game.draw_menu
def _s3_rich_menu(self):
    _s3_prev_draw_menu(self)
    s=self.screen
    p=self.s3_profile
    # footer navigation bar drawn after the original map cards
    pygame.draw.rect(s,(4,8,18),(0,H-76,W,38))
    nav='H LOBBY   J SHOP   K BACKPACK   G WEAPONS   R RANGE   V MAP VOTE   O SETTINGS   F2 MOBILE CONSOLE'
    s.blit(self.font.render(nav,True,CYAN),(24,H-70))
    s.blit(self.font.render('LEVEL %d  |  %s  |  COINS %d  |  SKIN %s  |  %s'%(min(100,1+p.get('xp',0)//100),_s3_rank(p.get('xp',0)),p.get('coins',0),p.get('equipped_skin','Default'),p.get('platform','PC')),True,WHITE),(24,H-42))
Game.draw_menu=_s3_rich_menu

def _s3_draw_extra(self):
    p=self.s3_profile; s=self.screen
    self.v7_click_actions = []
    s.fill((5,9,20))
    pygame.draw.rect(s,(12,22,40),(45,35,W-90,H-70),border_radius=14)
    title={'lobby':'SNIPER//NET // PLAYER LOBBY','shop':'FIELD SHOP // SEASON 3','backpack':'BACKPACK // YOUR INVENTORY','range':'SHOOTING RANGE','vote':'VOTE FOR THE NEXT MAP','weapons':'WEAPON LOADOUT','settings':'SETTINGS & PLATFORM','mobileconsole':'MOBILE DEVELOPER CONSOLE'}[self.state]
    s.blit(self.big.render(title,True,CYAN),(75,58))
    lines=[]
    if self.state=='lobby':
        lines=['LEVEL %d / 100'%min(100,1+p.get('xp',0)//100),'RANK: '+_s3_rank(p.get('xp',0)),'XP: %d  |  COINS: %d'%(p.get('xp',0),p.get('coins',0)),'Equipped cosmetic: '+p.get('equipped_skin','Default'),'Platform detected: '+p.get('platform','PC'),'','[PLAY] Use V to vote for a map, then choose a map with arrows and Enter.','[RANGE] Press R to enter practice range.','[SHOP] Press J to buy unlocks with earned demo coins.','[BACKPACK] Press K to equip owned items.']
    elif self.state=='shop':
        lines=['Coins: %d'%p.get('coins',0),'Use UP/DOWN to browse; ENTER to purchase.','']
        for i,it in enumerate(S3_EXTRA_ITEMS): lines.append(('▶ ' if i==self.s3_shop_index else '  ')+('%s — %d coins'%(it['name'],it['price']))+('  [OWNED]' if it['name'] in p['inventory'] else ''))
        lines+=['','Demo purchases are local only; no real-money payment is connected.']
    elif self.state=='backpack':
        lines=['Use UP/DOWN then ENTER to equip selected item.','Equipped: '+p.get('equipped_skin','Default'),'']
        for i,it in enumerate(p['inventory']): lines.append(('▶ ' if i==self.s3_shop_index%max(1,len(p['inventory'])) else '  ')+it)
    elif self.state=='range':
        lines=['Practice area using your current weapon and controls.','Targets are represented by the existing enemy practice arena.','Press ENTER to start a practice run on '+MAPS[self.menu_sel%len(MAPS)]['name']+'.','ESC to return to lobby.']
    elif self.state=='vote':
        lines=['Arrow keys to select; ENTER to start on the selected map.','']
        for i,m in enumerate(MAPS): lines.append(('▶ ' if i==self.s3_vote_index else '  ')+m['name']+' — '+m['desc'].split('\n')[0])
        lines+=['','Voting is local in this build; shared online votes need a server.']
    elif self.state=='weapons':
        lines=['Starting loadout: AR/Rifle, handgun, fists, grenades.','Season 3 playable weapon prototypes:']
        lines += [('%d. %s — %g damage, %d-round magazine'%(i+1,w['name'],w['damage'],w['mag'])) for i,w in enumerate(S3_WEAPONS)]
        lines += ['','Press 1–6 in gameplay to equip a prototype.','Alien Dual Pistols / Alien Rifle / Flare Gun are shop inventory prototypes, not yet combat-integrated.']
    elif self.state=='settings':
        lines=['Platform detection: '+p.get('platform','PC'),'F2 toggles the mobile console overlay setting.','Keyboard: WASD/arrows move, mouse aim, click fire.','Mobile touch controls are not implemented in this Pygame desktop build.','Settings are saved locally.']
    else:
        lines=['Mobile console toggle: '+('ON' if p.get('mobile_console') else 'OFF'),'Console status: UI prototype; command execution is not connected.','F2 toggles visibility setting.','This does not make the desktop Pygame game run on a phone.']
    def press(keycode):
        self.v7_event(pygame.event.Event(
            pygame.KEYDOWN, {"key": keycode, "mod": 0, "unicode": ""}))
    def shop_click(idx):
        self.s3_shop_index = idx
        press(pygame.K_RETURN)
    def backpack_click(idx):
        self.s3_shop_index = idx
        press(pygame.K_RETURN)
    def vote_click(idx):
        self.s3_vote_index = idx
        press(pygame.K_RETURN)
    if self.state == 'shop':
        for i in range(len(S3_EXTRA_ITEMS)):
            self.v7_click_actions.append((
                pygame.Rect(80, 125 + (3 + i) * 28 - 2, W - 160, 26),
                lambda idx=i: shop_click(idx)))
    elif self.state == 'backpack':
        for i in range(len(p['inventory'])):
            self.v7_click_actions.append((
                pygame.Rect(80, 125 + (3 + i) * 28 - 2, W - 160, 26),
                lambda idx=i: backpack_click(idx)))
    elif self.state == 'vote':
        for i in range(len(MAPS)):
            self.v7_click_actions.append((
                pygame.Rect(80, 125 + (2 + i) * 28 - 2, W - 160, 26),
                lambda idx=i: vote_click(idx)))
    elif self.state == 'range':
        self.v7_click_actions.append((
            pygame.Rect(80, 125 + 2 * 28 - 2, W - 160, 26),
            lambda: self.start_map(self.menu_sel)))
    elif self.state == 'lobby':
        for i, line in enumerate(lines):
            if line.startswith('[PLAY]'):
                self.v7_click_actions.append((
                    pygame.Rect(80, 125 + i * 28 - 2, W - 160, 26),
                    lambda: setattr(self, 'state', 'vote')))
            elif line.startswith('[RANGE]'):
                self.v7_click_actions.append((
                    pygame.Rect(80, 125 + i * 28 - 2, W - 160, 26),
                    lambda: setattr(self, 'state', 'range')))
            elif line.startswith('[SHOP]'):
                self.v7_click_actions.append((
                    pygame.Rect(80, 125 + i * 28 - 2, W - 160, 26),
                    lambda: setattr(self, 'state', 'shop')))
            elif line.startswith('[BACKPACK]'):
                self.v7_click_actions.append((
                    pygame.Rect(80, 125 + i * 28 - 2, W - 160, 26),
                    lambda: setattr(self, 'state', 'backpack')))
    elif self.state in ('settings', 'mobileconsole'):
        self.v7_click_actions.append((
            pygame.Rect(80, 125 + 28 - 2, W - 160, 26),
            lambda: press(pygame.K_F2)))
    self.v7_click_actions.append((
        pygame.Rect(80, H - 82, W - 160, 28), lambda: press(pygame.K_ESCAPE)))
    y=125
    for line in lines:
        col=YELLOW if line.startswith('▶') else (GREY if '[OWNED]' in line or 'not yet' in line.lower() else WHITE)
        s.blit(self.font.render(line,True,col),(90,y)); y+=28
    if _s3_time.time()<getattr(self,'s3_message_until',0): s.blit(self.font.render(self.s3_message,True,GREEN),(90,H-100))
    s.blit(self.font.render('ESC/BACKSPACE: main menu  |  UP/DOWN: browse  |  ENTER: select',True,GREY),(90,H-75))
    pygame.display.flip()

_s3_prev_run=Game.run
def _s3_full_run(self,max_frames=None):
    frames=0
    while max_frames is None or frames<max_frames:
        dt=min(self.clock.tick(FPS)/1000.0,0.05)
        for ev in pygame.event.get(): self.handle_event(ev)
        self.poll_net(); self.console.update(dt)
        if self.state in ('lobby','shop','backpack','range','vote','weapons','settings','mobileconsole'):
            _s3_draw_extra(self)
        elif self.state=='battlepass':
            p=self.s3_profile; lines=['XP: %d'%p.get('xp',0),'Rank: '+_s3_rank(p.get('xp',0)),'Coins: %d'%p.get('coins',0)] + ['Level %02d — %s — %d XP'%(i+1,reward,threshold) for i,(threshold,reward) in enumerate(S3_REWARDS)]
            self._s3_panel('SEASON 3 // BATTLE PASS',lines,YELLOW)
        elif self.state=='armory':
            lines=['Choose a weapon with keys 1–6:']+['%d. %-12s Damage %5g | Mag %2d | Reload %.1fs'%(i+1,w['name'],w['damage'],w['mag'],w['reload']) for i,w in enumerate(S3_WEAPONS)]
            self._s3_panel('SEASON 3 // ARMORY',lines)
        elif self.state=='skins':
            self._s3_panel('SEASON 3 // SKINS',['Skin Tickets: %d'%self.s3_profile.get('skin_tickets',0),'Equipped: '+self.s3_profile.get('equipped_skin','Default'),'Owned: '+', '.join(self.s3_profile.get('inventory',['Default']))])
        elif self.state=='play':
            if not self.console.open: self.time+=dt; self.update(dt*self.cfg['timescale'])
            self.draw()
        else: self.draw_menu()
        frames+=1
Game.run=_s3_full_run


# === Season 3 gameplay pass: functional sidearms, alien weapons, healing, melee ===
# These are gameplay systems, not menu-only labels. Keys: 7 flare, 8 alien duals,
# 9 alien rifle, X medkit, C knife. Alien gear must be owned in the local shop.
S3_WEAPONS.extend([
    {"name":"Flare Gun", "damage":55, "cooldown":0.85, "spread":0.012, "mag":1, "reserve":8, "reload":1.25, "color":(255,95,70)},
    {"name":"Alien Dual Pistols", "damage":20, "cooldown":0.0, "spread":0.045, "mag":9999, "reserve":9999, "reload":0.0, "color":(150,255,110), "infinite":True},
    {"name":"Alien Rifle", "damage":42, "cooldown":0.38, "spread":0.018, "mag":9999, "reserve":9999, "reload":0.0, "color":(100,255,220), "infinite":True},
    {"name":"Scare Gun", "damage":0, "cooldown":1.05, "spread":0.02, "mag":2, "reserve":10, "reload":2.1, "color":(255,140,50)},
    {"name":"Permafrost", "damage":22.5, "cooldown":0.12, "spread":0.028, "mag":30, "reserve":150, "reload":1.7, "color":(120,220,255)},
])
_s3_base_shoot = Game.shoot
def _s3_real_shoot(self):
    if not hasattr(self, 's3_weapon') or self.s3_weapon < 6:
        return _s3_base_shoot(self)
    p=self.player; w=S3_WEAPONS[self.s3_weapon]
    if p.hp<=0 or p.cooldown>0 or p.reload_t>0: return
    owned=set(self.s3_profile.get('inventory',[])) | set(self.s3_profile.get('unlocked',[]))
    if self.s3_weapon in (7,8) and w['name'] not in owned:
        self.float_text('LOCKED — buy '+w['name']+' in Shop',(p.cx,p.rect.y-28),RED); return
    if not w.get('infinite') and p.mag<=0:
        self.float_text('RELOAD! (R)',(p.cx,p.rect.y-20),RED); return
    if not w.get('infinite'): p.mag-=1
    p.cooldown=w['cooldown'] * (0.35 if self.cfg.get('rapid') else 1.0)
    origin=self.muzzle_pos(self.aim_angle()); angle=self.aim_angle()
    end,hit=self.cast(origin,angle+random.uniform(-w['spread'],w['spread']))
    self.tracers.append([origin,end,0.30,w['color']])
    if hit:
        e,head=hit; e.hp-=w['damage']*(1.5 if head else 1); e.flash=0.18
        self.burst(end,w['color'],12,220)
        if e.hp<=0 and e in self.enemies:
            self.enemies.remove(e); self.kills+=1; self.score+=100
            self.s3_profile['kills']=self.s3_profile.get('kills',0)+1
            _s3_award(self,150 if head else 100,'kill')
            self.burst(e.rect.center,(255,220,100),22,280)
            self.float_text('HEADSHOT!' if head else '+100 XP',(e.rect.centerx,e.rect.y-12),YELLOW)
    else: self.burst(end,w['color'],5,130)
    self.shake=max(self.shake,4)
Game.shoot=_s3_real_shoot

_s3_base_handle=Game.handle_event
def _s3_gameplay_keys(self,ev):
    if ev.type==pygame.KEYDOWN and hasattr(self,'s3_profile') and self.state=='play' and not self.chat.open and not self.console.open:
        if ev.key==pygame.K_x:
            now=_s3_time.time(); ready=getattr(self,'s3_medkit_ready',0)
            if now < ready: self.float_text('MEDKIT READY IN %ds'%int(ready-now+1),(self.player.cx,self.player.rect.y-25),YELLOW)
            elif self.player.hp>=self.player.max_hp: self.float_text('HEALTH IS FULL',(self.player.cx,self.player.rect.y-25),CYAN)
            else:
                self.player.hp=min(self.player.max_hp,self.player.hp+45); self.s3_medkit_ready=now+12
                self.burst(self.player.rect.center,(70,255,130),18,180); self.float_text('+45 HEALTH',(self.player.cx,self.player.rect.y-25),GREEN)
            return
        if ev.key==pygame.K_c:
            # Short-range knife strike; targets must be close and in front of the player.
            p=self.player; reach=100; facing=1 if pygame.mouse.get_pos()[0] >= W//2 else -1
            victims=[e for e in self.enemies if abs(e.rect.centery-p.rect.centery)<75 and 0 < (e.rect.centerx-p.rect.centerx)*facing < reach]
            if victims:
                e=min(victims,key=lambda q:abs(q.rect.centerx-p.rect.centerx)); e.hp-=65; e.flash=.2
                self.burst(e.rect.center,(255,255,255),10,180)
                if e.hp<=0 and e in self.enemies:
                    self.enemies.remove(e); self.kills+=1; self.score+=100; _s3_award(self,100,'knife kill')
                self.float_text('KNIFE HIT',(e.rect.centerx,e.rect.y-15),WHITE)
            else: self.float_text('KNIFE: get closer and face target',(p.cx,p.rect.y-25),GREY)
            return
        if pygame.K_1<=ev.key<=pygame.K_9:
            idx=ev.key-pygame.K_1
            if idx<len(S3_WEAPONS):
                w=S3_WEAPONS[idx]; owned=set(self.s3_profile.get('inventory',[]))|set(self.s3_profile.get('unlocked',[]))
                if idx in (7,8) and w['name'] not in owned:
                    self.s3_message='LOCKED: buy '+w['name']+' in the shop'; self.s3_message_until=_s3_time.time()+3; return
                self.s3_weapon=idx; self.player.mag_size=w['mag']; self.player.mag=w['mag']; self.player.reserve=w['reserve']
                self.s3_message='EQUIPPED: '+w['name']; self.s3_message_until=_s3_time.time()+2
                return
    return _s3_base_handle(self,ev)
Game.handle_event=_s3_gameplay_keys

_s3_base_hud=Game.draw_hud
def _s3_real_hud(self):
    _s3_base_hud(self)
    if hasattr(self,'s3_weapon'):
        p=self.player; now=_s3_time.time(); w=S3_WEAPONS[self.s3_weapon]
        lines=[('X  MEDKIT  +45 HP  (12s cooldown)',(80,255,130)),('C  KNIFE  close-range melee',WHITE)]
        for i,(txt,col) in enumerate(lines): self.screen.blit(self.font.render(txt,True,col),(20,122+i*22))
        if now < getattr(self,'s3_medkit_ready',0):
            self.screen.blit(self.font.render('MEDKIT: %ds'%int(self.s3_medkit_ready-now+1),True,GREEN),(20,166))
        # Draw a weapon-coloured reticle so weapon choice is visible in combat.
        mx,my=pygame.mouse.get_pos(); pygame.draw.circle(self.screen,w['color'],(mx,my),7,1)
        pygame.draw.line(self.screen,w['color'],(mx-11,my),(mx-4,my),2); pygame.draw.line(self.screen,w['color'],(mx+4,my),(mx+11,my),2)
Game.draw_hud=_s3_real_hud

# ============================================================================
# SNIPER//NET V5 — tactical renderer, trickshots, practice mode, Avatar Lab
# Keyboard-only UI. No clickable buttons are added anywhere.
# ============================================================================
V5_AVATAR_COLORS = [
    (40, 230, 255), (255, 60, 190), (160, 80, 255), (80, 255, 120),
    (255, 205, 60), (255, 90, 70), (245, 245, 255), (30, 35, 55),
    (0, 120, 255), (255, 130, 30), (120, 255, 210), (210, 80, 255),
    (255, 120, 170), (130, 180, 255), (180, 255, 80), (120, 120, 140),
]
V5_COLOR_NAMES = ["CYAN", "PINK", "VIOLET", "LIME", "GOLD", "EMBER", "WHITE",
                  "SHADOW", "BLUE", "ORANGE", "MINT", "MAGENTA", "ROSE",
                  "ICE", "ACID", "STEEL"]
V5_CHARACTERS = [
    ("SOLDIER", "Soldier 1", "soldier1"),
    ("HITMAN", "Hitman 1", "hitman1"),
    ("SURVIVOR", "Survivor 1", "survivor1"),
    ("BLUE", "Man Blue", "manBlue"),
    ("OLD", "Man Old", "manOld"),
    ("BROWN", "Man Brown", "manBrown"),
    ("WOMAN", "Woman Green", "womanGreen"),
    ("ROBOT", "Robot 1", "robot1"),
    ("ZOMBIE", "Zombie 1", "zoimbie1"),
]
V5_CROSSHAIRS = ["Outline", "Light", "Dark", "Glow"]
V5_GUNS = {
    0: ("weapon_silencer.png", 18),
    1: ("weapon_gun.png", 14),
    2: ("weapon_machine.png", 16),
    3: ("weapon_machine.png", 18),
    4: ("weapon_gun.png", 12),
    5: None,
    6: ("weapon_gun.png", 12),
    7: ("weapon_gun.png", 12),
    8: ("weapon_machine.png", 16),
    9: ("weapon_gun.png", 16),
}
V5_PROGRESS_KEYS = ("xp", "kills", "matches", "skin_tickets", "goodie_bags",
                    "unlocked", "equipped", "claimed", "flick_shots",
                    "trickshot_combo", "trickshot_best", "trickshots_total")
V5_DEFAULT_AVATAR = {
    "skin": (205, 150, 110), "shirt": (40, 230, 255),
    "pants": (30, 35, 55), "hair": (30, 20, 25),
    "accent": (255, 60, 190),
}
V5_AVATAR_PARTS = ("CHARACTER", "SKIN", "SHIRT", "PANTS", "HAIR", "ACCENT", "CROSSHAIR")
V5_AVATAR_COLOR_KEYS = ("skin", "shirt", "pants", "hair", "accent")

_v5_combat_shoot = Game.shoot  # last real weapon/shoot handler (Season 3 gameplay)
_v5_clock = pygame.time.get_ticks


def _v5_now():
    return _v5_clock() / 1000.0


def _v5_angle_delta(a, b):
    return (b - a + math.pi) % (2 * math.pi) - math.pi


def _v5_rgb(value, fallback):
    try:
        return (int(value[0]), int(value[1]), int(value[2]))
    except (TypeError, IndexError, ValueError):
        return fallback

# ============================================================================
# V5 FEATURE LAYER
# Installed last so it owns the final shoot/update/draw/menu/run behaviour.
# ============================================================================
class V5Features:
    # ----- lazy state + cached assets -------------------------------------- #
    def v5_ensure(self):
        if getattr(self, "v5_state_ready", False):
            return
        self.v5_state_ready = True
        self.v5_base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        self.v5_cache = {}
        self.v5_body_cache = {}
        self.v5_enemy_cache = {}
        self.v5_gun_cache = {}
        self.v5_rot_cache = {}
        self.v5_scope_cache = {}
        self.v5_cross_cache = {}
        self.v5_fx = pygame.Surface((W, H), pygame.SRCALPHA)
        self.v5_scrim = pygame.Surface((W, H), pygame.SRCALPHA)
        self.v5_lowhp = pygame.Surface((W, H), pygame.SRCALPHA)
        for i in range(90):
            a = int(110 * (1 - i / 90.0) ** 2)
            if a > 0:
                pygame.draw.rect(self.v5_lowhp, (190, 20, 20, a),
                                 (i, i, W - 2 * i, H - 2 * i), 1)
        self.v5_facing = 1
        self.v5_view_ox = self.v5_view_oy = 0.0
        self.v5_scope_k = 0.0
        self.v5_scoped_since = None
        self.v5_was_scoped = False
        self.v5_mouse_samples = []
        self.v5_muzzle = None
        self.v5_hitmarker = 0.0
        self.v5_recoil = 0.0
        self.v5_aim_override = None
        self.v5_aim_override_until = 0.0
        self.v5_rings = []
        self.v5_banner = ("", 0.0)
        self.v5_combo = 0
        self.v5_last_trick_t = -10.0
        self.v5_last_shot_t = -10.0
        self.v5_practice = False
        self.v5_aimbot = False
        self.v5_practice_snapshot = None
        self.v5_avatar_part = 0
        self.v5_avatar_return = "menu"

        prof = getattr(self, "s3_profile", None)
        if prof is None:
            prof = _s3_default_profile()
            self.s3_profile = prof
        av = prof.setdefault("avatar", {})
        for key, value in V5_DEFAULT_AVATAR.items():
            av.setdefault(key, value)
        prof.setdefault("sniper_character", "soldier1")
        prof.setdefault("crosshair_style", "Outline")
        prof.setdefault("trickshots_total", 0)
        prof.setdefault("trickshot_best", 0)
        prof.setdefault("trickshot_combo", 0)
        prof.setdefault("flick_shots", 0)

    def _v5_load(self, rel):
        self.v5_ensure()
        if rel in self.v5_cache:
            return self.v5_cache[rel]
        path = os.path.join(self.v5_base, *rel.split("/"))
        try:
            img = pygame.image.load(path).convert_alpha()
        except (OSError, pygame.error):
            img = None
        self.v5_cache[rel] = img
        return img

    def _v5_character(self):
        prefix = self.s3_profile.get("sniper_character", "soldier1")
        for entry in V5_CHARACTERS:
            if entry[2] == prefix:
                return entry
        return V5_CHARACTERS[0]

    def _v5_avatar_colors(self):
        av = self.s3_profile.get("avatar", {})
        return {k: _v5_rgb(av.get(k, d), d) for k, d in V5_DEFAULT_AVATAR.items()}

    def v5_body_surface(self, facing):
        self.v5_ensure()
        char = self._v5_character()
        colors = self._v5_avatar_colors()
        key = (facing, char[2], tuple(colors[k] for k in V5_AVATAR_COLOR_KEYS))
        if key in self.v5_body_cache:
            return self.v5_body_cache[key]
        raw = self._v5_load("kenney_top-down-shooter/PNG/%s/%s_stand.png" % (char[1], char[2]))
        if raw is None:
            self.v5_body_cache[key] = None
            return None
        h = 50
        w = max(1, int(round(raw.get_width() * h / max(1, raw.get_height()))))
        surf = pygame.transform.smoothscale(raw, (w, h)).convert_alpha()
        if facing < 0:
            surf = pygame.transform.flip(surf, True, False)

        ov = pygame.Surface((w, h), pygame.SRCALPHA)

        def band(color, x0, y0, x1, y1, radius):
            rr = pygame.Rect(int(w * x0), int(h * y0),
                             max(1, int(w * (x1 - x0))), max(1, int(h * (y1 - y0))))
            pygame.draw.rect(ov, (*color, 232), rr, border_radius=radius)

        band(colors["hair"], 0.16, 0.01, 0.84, 0.26, 3)
        band(colors["skin"], 0.24, 0.20, 0.76, 0.42, 3)
        band(colors["shirt"], 0.14, 0.40, 0.86, 0.74, 4)
        band(colors["pants"], 0.20, 0.72, 0.80, 1.00, 3)
        band(colors["accent"], 0.34, 0.50, 0.66, 0.57, 1)
        mask = pygame.mask.from_surface(surf)
        sil = mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
        ov.blit(sil, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf = surf.copy()
        surf.blit(ov, (0, 0))
        self.v5_body_cache[key] = surf
        return surf

    def v5_enemy_surface(self, mode, facing):
        self.v5_ensure()
        key = (mode, facing)
        if key in self.v5_enemy_cache:
            return self.v5_enemy_cache[key]
        raw = self._v5_load("kenney_top-down-shooter/PNG/Survivor 1/survivor1_gun.png")
        if raw is None:
            self.v5_enemy_cache[key] = None
            return None
        h = 48
        w = max(1, int(round(raw.get_width() * h / max(1, raw.get_height()))))
        surf = pygame.transform.smoothscale(raw, (w, h)).convert_alpha()
        if facing < 0:
            surf = pygame.transform.flip(surf, True, False)
        tint = {"normal": (255, 118, 118), "stun": (130, 200, 255),
                "flash": (255, 255, 255)}.get(mode, (255, 118, 118))
        surf.fill((*tint, 255), special_flags=pygame.BLEND_RGBA_MULT)
        if mode == "flash":
            surf.fill((120, 120, 120, 0), special_flags=pygame.BLEND_RGBA_ADD)
        self.v5_enemy_cache[key] = surf
        return surf

    def v5_current_gun(self):
        self.v5_ensure()
        idx = int(getattr(self, "s3_weapon", 0))
        if idx in self.v5_gun_cache:
            return self.v5_gun_cache[idx]
        spec = V5_GUNS.get(idx)
        if not spec:
            self.v5_gun_cache[idx] = None
            return None
        raw = self._v5_load("kenney_top-down-shooter/PNG/" + spec[0])
        if raw is None:
            self.v5_gun_cache[idx] = None
            return None
        h = spec[1]
        w = max(1, int(round(raw.get_width() * h / max(1, raw.get_height()))))
        img = pygame.transform.smoothscale(raw, (w, h))
        self.v5_gun_cache[idx] = img
        return img

    def v5_rotated_gun(self, gun, ang):
        deg = int(round(math.degrees(ang))) % 360
        key = (id(gun), deg)
        rot = self.v5_rot_cache.get(key)
        if rot is None:
            rot = pygame.transform.rotate(gun, -deg)
            self.v5_rot_cache[key] = rot
        return rot

    def v5_crosshair_style(self):
        style = self.s3_profile.get("crosshair_style", "Outline")
        return style if style in V5_CROSSHAIRS else "Outline"

    def v5_crosshair_image(self, size=40, scope=False):
        self.v5_ensure()
        # The scope always uses the bright reticle: the player's hip-fire style
        # can be Dark, which would vanish against the dark lens.
        pack = "Light" if scope else self.v5_crosshair_style()
        fname = "crosshair-160.png" if scope else "crosshair-177.png"
        key = (pack, fname, size)
        if key in self.v5_cross_cache:
            return self.v5_cross_cache[key]
        raw = self._v5_load("kenney_crosshair-pack/PNG/%s/%s" % (pack, fname))
        if raw is None:
            self.v5_cross_cache[key] = None
            return None
        img = pygame.transform.smoothscale(raw, (size, size))
        self.v5_cross_cache[key] = img
        return img

    def v5_accent(self):
        return self._v5_avatar_colors()["accent"]

    def v5_weapon_name(self):
        idx = int(getattr(self, "s3_weapon", 0))
        if 0 <= idx < len(S3_WEAPONS):
            return S3_WEAPONS[idx]["name"]
        return "Sniper"

    def v5_weapon_color(self):
        idx = int(getattr(self, "s3_weapon", 0))
        if 0 <= idx < len(S3_WEAPONS):
            return S3_WEAPONS[idx]["color"]
        return YELLOW

    # ----- scope ---------------------------------------------------------- #
    def _v5_scope_mask(self, r):
        key = ("mask", r)
        cached = self.v5_scope_cache.get(key)
        if cached is not None:
            return cached
        if r == self.scope_r:
            surf = self.scope_mask
        else:
            surf = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
            pygame.draw.circle(surf, (255, 255, 255, 255), (r, r), r)
        self.v5_scope_cache[key] = surf
        return surf

    def _v5_scope_vignette(self, r):
        key = ("vig", r)
        cached = self.v5_scope_cache.get(key)
        if cached is not None:
            return cached
        surf = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
        steps = max(8, r // 8)
        for i in range(steps):
            t = i / float(steps)
            a = int(120 * (1 - t) ** 1.5)
            if a > 0:
                pygame.draw.circle(surf, (0, 0, 0, a), (r, r), max(1, r - 1 - i), 2)
        self.v5_scope_cache[key] = surf
        return surf

    def v5_render_scope_lens(self, mx, my, r, zoom):
        if r <= 2:
            return None
        size = max(8, int(2 * r / max(1.0, zoom)))
        src = pygame.Surface((size, size))
        src.fill((8, 10, 16))
        area = pygame.Rect(mx - size // 2, my - size // 2, size, size)
        clip = area.clip(self.screen.get_rect())
        if clip.w > 0 and clip.h > 0:
            src.blit(self.screen, (clip.x - area.x, clip.y - area.y), clip)
        lens = pygame.transform.smoothscale(src, (2 * r, 2 * r))
        lens.blit(self._v5_scope_mask(r), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        lens.blit(self._v5_scope_vignette(r), (0, 0))
        return lens

    # ----- combat feedback ------------------------------------------------ #
    def v5_fire_feedback(self, origin, ang, color, hit):
        self.v5_muzzle = (origin, ang, 0.09)
        self.v5_recoil = 0.12
        if hit:
            self.v5_hitmarker = 0.18

    def v5_draw_muzzle(self, cx, cy):
        if not self.v5_muzzle:
            return
        origin, ang, life = self.v5_muzzle
        if life <= 0:
            return
        sx, sy = origin[0] - cx, origin[1] - cy
        d = (math.cos(ang), math.sin(ang))
        p = (math.cos(ang + 0.45), math.sin(ang + 0.45))
        n = (math.cos(ang - 0.45), math.sin(ang - 0.45))
        size = 7 + int(9 * min(1.0, life / 0.09))
        pygame.draw.circle(self.screen, (255, 244, 190), (int(sx), int(sy)), max(2, size // 2))
        pygame.draw.circle(self.screen, (255, 176, 70), (int(sx), int(sy)), max(1, size // 3))
        pygame.draw.line(self.screen, (255, 226, 140),
                         (sx - d[0] * 4, sy - d[1] * 4),
                         (sx + d[0] * (size + 7), sy + d[1] * (size + 7)), 2)
        pygame.draw.line(self.screen, (255, 210, 120),
                         (sx, sy), (sx + p[0] * size, sy + p[1] * size), 1)
        pygame.draw.line(self.screen, (255, 210, 120),
                         (sx, sy), (sx + n[0] * size, sy + n[1] * size), 1)

    def v5_draw_crosshair(self):
        if self.state != "play" or self.console.open or self.chat.open or self.player.hp <= 0:
            return
        k = max(0.0, min(1.0, self.v5_scope_k))
        alpha = int(255 * (1.0 - k))
        if alpha <= 6:
            return
        mx, my = pygame.mouse.get_pos()
        img = self.v5_crosshair_image(40)
        if img is not None:
            im = img.copy()
            im.set_alpha(alpha)
            self.screen.blit(im, im.get_rect(center=(mx, my)))
            return
        col = (235, 245, 250)
        pygame.draw.circle(self.screen, col, (mx, my), 10, 1)
        for a, b in (((mx - 16, my), (mx - 6, my)), ((mx + 6, my), (mx + 16, my)),
                     ((mx, my - 16), (mx, my - 6)), ((mx, my + 6), (mx, my + 16))):
            pygame.draw.line(self.screen, col, a, b, 1)
        pygame.draw.circle(self.screen, self.v5_accent(), (mx, my), 1)

    def v5_draw_hitmarker(self):
        if self.v5_hitmarker <= 0 or self.state != "play":
            return
        mx, my = pygame.mouse.get_pos()
        alpha = int(255 * min(1.0, self.v5_hitmarker / 0.18 * 1.4))
        surf = pygame.Surface((64, 64), pygame.SRCALPHA)
        col = (255, 246, 210, alpha)
        for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            pygame.draw.line(surf, col, (32 + dx * 16, 32 + dy * 16),
                             (32 + dx * 26, 32 + dy * 26), 3)
        self.screen.blit(surf, (mx - 32, my - 32))

    def v5_draw_low_health(self):
        p = self.player
        if p.hp <= 0 or p.hp >= p.max_hp * 0.35:
            return
        frac = 1.0 - (p.hp / max(1.0, p.max_hp * 0.35))
        self.v5_lowhp.set_alpha(int(40 + 90 * max(0.0, min(1.0, frac))))
        self.screen.blit(self.v5_lowhp, (0, 0))

    # ----- per-frame simulation ------------------------------------------- #
    def v5_update(self, dt):
        _v5_prev_update(self, dt)
        self.v5_ensure()
        now = _v5_now()
        mx, my = pygame.mouse.get_pos()
        try:
            aim = self.aim_angle()
        except Exception:
            aim = 0.0
        self.v5_mouse_samples.append((now, mx, my, aim))
        cut = now - 0.6
        self.v5_mouse_samples = [s for s in self.v5_mouse_samples if s[0] >= cut][-90:]

        scoped = self.scoped()
        target = 1.0 if scoped else 0.0
        self.v5_scope_k += (target - self.v5_scope_k) * min(1.0, max(0.0, dt) * 14.0)
        if self.v5_scope_k < 0.002:
            self.v5_scope_k = 0.0
        elif self.v5_scope_k > 0.998:
            self.v5_scope_k = 1.0
        if scoped and not self.v5_was_scoped:
            self.v5_scoped_since = now
        if not scoped:
            self.v5_scoped_since = None
        self.v5_was_scoped = scoped

        if self.v5_muzzle:
            o, a, life = self.v5_muzzle
            life -= dt
            self.v5_muzzle = (o, a, life) if life > 0 else None
        self.v5_hitmarker = max(0.0, self.v5_hitmarker - dt)
        self.v5_recoil = max(0.0, self.v5_recoil - dt)
        for ring in self.v5_rings:
            ring[2] -= dt
        self.v5_rings = [r for r in self.v5_rings if r[2] > 0]

    # ----- trickshot scoring (successful hits only) ----------------------- #
    def _v5_flick_info(self, now):
        hist = [s for s in self.v5_mouse_samples if now - s[0] <= 0.35]
        best = 0.0
        for i in range(len(hist)):
            t0, x0, y0, _ = hist[i]
            for j in range(i + 1, len(hist)):
                t1, x1, y1, _ = hist[j]
                span = t1 - t0
                if span < 0.012 or span > FLICK_WINDOW_S:
                    continue
                dist = math.hypot(x1 - x0, y1 - y0)
                if dist / span >= FLICK_MIN_SPEED_PX_S:
                    best = max(best, dist)
        flick = best >= FLICK_MIN_TRAVEL_PX
        turn = False
        if hist:
            aim_now = hist[-1][3]
            for s in hist:
                if abs(math.degrees(_v5_angle_delta(s[3], aim_now))) >= TURN_MIN_DEGREES:
                    turn = True
                    break
        return flick, turn

    def v5_detect_tricks(self, now):
        flick, turn = self._v5_flick_info(now)
        quick = bool(self.scoped() and self.v5_scoped_since is not None and
                     (now - self.v5_scoped_since) <= QUICKSCOPE_MAX_S)
        air = (not self.player.on_ground) and self.player.hp > 0
        return flick, turn, quick, air

    def v5_award_trick(self, now):
        flick, turn, quick, air = self.v5_detect_tricks(now)
        if not (flick or turn or quick or air):
            return
        if now - getattr(self, "v5_last_trick_t", -10.0) <= TRICK_COMBO_WINDOW_S:
            combo = getattr(self, "v5_combo", 0) + 1
        else:
            combo = 1
        self.v5_combo = combo
        self.v5_last_trick_t = now
        tags = []
        if flick:
            tags.append("FLICK")
        if quick:
            tags.append("QUICK")
        if air:
            tags.append("AIR")
        if turn:
            tags.append("TURN")
        reward = 50
        reward += 80 if flick else 0
        reward += 60 if quick else 0
        reward += 60 if air else 0
        reward += 90 if turn else 0
        reward += min(100, combo * 10)

        if self.v5_practice:
            self.v5_banner = (" + ".join(tags) + "   [PRACTICE - NO XP]", now + 2.0)
            return
        prof = self.s3_profile
        if flick:
            prof["flick_shots"] = int(prof.get("flick_shots", 0)) + 1
        prof["trickshots_total"] = int(prof.get("trickshots_total", 0)) + 1
        prof["trickshot_combo"] = combo
        prof["trickshot_best"] = max(int(prof.get("trickshot_best", 0)), combo)
        _s3_award(self, reward, "trickshot")
        _s3_save_profile(self)
        msg = " + ".join(tags) + "  +%d XP" % reward
        if combo > 1:
            msg += "  x%d" % combo
        self.v5_banner = (msg, now + 2.2)
        self.float_text(msg, (self.player.cx, self.player.rect.y - 60), YELLOW)

    def v5_pick_assist_angle(self):
        o = self.gun_origin()
        best = None
        for e in self.enemies:
            if e.hp <= 0:
                continue
            sx = e.rect.centerx - self.cam[0]
            sy = e.rect.centery - self.cam[1]
            if not (-20 <= sx <= W + 20 and -20 <= sy <= H + 20):
                continue
            ty = e.rect.y + 10
            target = (e.rect.centerx, ty)
            if not self.los(o, target):
                continue
            dist = math.hypot(target[0] - o[0], target[1] - o[1])
            if dist > self.cfg["enemy_range"]:
                continue
            if best is None or dist < best[0]:
                best = (dist, math.atan2(target[1] - o[1], target[0] - o[0]))
        return best[1] if best else None

    def v5_shoot(self):
        self.v5_ensure()
        if self.state != "play" or self.chat.open or self.console.open:
            return
        p = self.player
        if p.hp <= 0:
            return
        idx = int(getattr(self, "s3_weapon", 0))
        if not (0 <= idx < len(S3_WEAPONS)):
            return
        w = S3_WEAPONS[idx]
        if p.cooldown > 0 or p.reload_t > 0:
            return
        owned = set(self.s3_profile.get("inventory", [])) | set(self.s3_profile.get("unlocked", []))
        if idx in (7, 8) and w["name"] not in owned:
            return
        if not w.get("infinite") and not self.cfg["infammo"] and p.mag <= 0:
            return

        now = _v5_now()
        self.v5_last_shot_t = now
        if self.v5_practice and self.v5_aimbot:
            assist = self.v5_pick_assist_angle()
            if assist is not None:
                self.v5_aim_override = assist
                self.v5_aim_override_until = now + 0.12

        before = [(e, (e.rect.centerx, e.rect.centery), max(0, e.hp)) for e in self.enemies]
        kills0 = self.kills
        _v5_combat_shoot(self)

        current = {id(e) for e in self.enemies}
        killed = [pos for e, pos, hp in before if id(e) not in current]
        before_hp = sum(hp for _, _, hp in before)
        after_hp = sum(max(0, e.hp) for e in self.enemies)
        hit = self.kills > kills0 or after_hp < before_hp

        ang = self.aim_angle()
        origin = self.muzzle_pos(ang)
        self.v5_fire_feedback(origin, ang, self.v5_weapon_color(), hit)
        if hit:
            for pos in killed:
                self.v5_rings.append([pos[0], pos[1], 0.35, 0.35, (255, 200, 90)])
            self.v5_award_trick(now)
        else:
            self.v5_combo = 0
        self.v5_aim_override = None
        self.v5_aim_override_until = 0.0

    # ----- HUD + menu ----------------------------------------------------- #
    def v5_draw_hud(self):
        _s3_original_draw_hud(self)
        s = self.screen
        now = _v5_now()
        if hasattr(self, "s3_message") and _s3_time.time() < getattr(self, "s3_message_until", 0):
            img = self.font.render(str(self.s3_message), True, YELLOW)
            box = pygame.Surface((img.get_width() + 20, 26), pygame.SRCALPHA)
            box.fill((0, 0, 0, 150))
            x = W // 2 - box.get_width() // 2
            s.blit(box, (x, 112))
            s.blit(img, (x + 10, 115))
        if self.v5_banner[0] and now < self.v5_banner[1]:
            img = self.med.render(self.v5_banner[0], True, YELLOW)
            shadow = self.med.render(self.v5_banner[0], True, (0, 0, 0))
            x = W // 2 - img.get_width() // 2
            s.blit(shadow, (x + 2, 148))
            s.blit(img, (x, 146))
        p = self.player
        if p.hp > 0:
            if hasattr(self, "v6_utility_hint"):
                txt = self.v6_utility_hint()
                left = self.v6_util_ready.get(self.v6_utility_id(), 0.0) - _v5_now()
            else:
                left = getattr(self, "s3_medkit_ready", 0) - _s3_time.time()
                txt = "X MEDKIT READY" if left <= 0 else "X MEDKIT %ds" % int(left)
            img = self.font.render(txt, True, GREEN if left <= 0 else GREY)
            s.blit(img, (W - img.get_width() - 20, H - 50))

    def v5_card_rect(self, i):
        return pygame.Rect(32 + (i % MENU_COLS) * 310,
                           158 + (i // MENU_COLS) * 248, 286, 236)

    def v5_draw_menu(self, flip=True):
        self.v5_ensure()
        self.v7_click_actions = []
        s = self.screen
        s.blit(self.menu_bg, (0, 0))
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 44))
        s.blit(shade, (0, 0))

        title = self.big.render("SNIPER//NET", True, GREEN)
        shadow = self.big.render("SNIPER//NET", True, (0, 0, 0))
        tx = W // 2 - title.get_width() // 2
        s.blit(shadow, (tx + 2, 22))
        s.blit(title, (tx, 20))
        sub = self.font.render("V5 TACTICAL ARENA  //  CLICK OR KEYBOARD NAVIGATION", True, GREY)
        s.blit(sub, (W // 2 - sub.get_width() // 2, 76))

        prof = self.s3_profile
        elo = int(prof.get("elo", V7_ELO_START) or V7_ELO_START)
        _badge = (prof.get("season_badges") or [{}])[-1].get("rank", "")
        _lvl = "LVL %d" % _v7_level(prof.get("xp", 0))
        _pres = int(prof.get("prestige", 0) or 0)
        if _pres:
            _lvl += "  P%d" % _pres
        _sum1 = self.font.render(
            "RANK %s   ELO %d   %s" % (_v7_rank_name(elo), elo, _lvl),
            True, WHITE)
        _sum2 = self.font.render(
            "%s%s   COINS %d   KILLS %d" % (
                V7_SEASON, (" BADGE " + _badge) if _badge else "",
                prof.get("coins", 0), prof.get("kills", 0)),
            True, (200, 180, 120) if _badge else GREY)
        s.blit(_sum1, (W - 24 - _sum1.get_width(), 22))
        s.blit(_sum2, (W - 24 - _sum2.get_width(), 44))

        line = ""
        color = YELLOW
        if hasattr(self, "s3_message") and _s3_time.time() < getattr(self, "s3_message_until", 0):
            line = str(self.s3_message)
        elif self.v5_practice:
            line = "PRACTICE MODE ACTIVE - XP PAUSED"
        if line:
            mimg = self.font.render(line, True, color)
            s.blit(mimg, (W // 2 - mimg.get_width() // 2, 124))

        def map_click(idx):
            self.menu_sel = idx
            self.start_map(idx)
        for i, m in enumerate(MAPS):
            r = self.card_rect(i)
            self.v7_click_actions.append((r, lambda idx=i: map_click(idx)))
            sel = i == self.menu_sel
            card = pygame.Surface(r.size, pygame.SRCALPHA)
            card.fill((8, 12, 22, 232 if sel else 165))
            s.blit(card, r.topleft)
            pygame.draw.rect(s, m["accent"] if sel else (52, 62, 82), r, 2 if sel else 1)
            if sel:
                pygame.draw.rect(s, m["accent"], (r.x + 1, r.y + 1, r.w - 2, 3))
            if i < len(self.thumbs):
                s.blit(self.thumbs[i], (r.x + 13, r.y + 10))
            name = self.med.render(("> " if sel else "  ") + m["name"], True,
                                   WHITE if sel else (205, 210, 220))
            s.blit(name, (r.x + 13, r.y + 166))
            dims = self.font.render("%d x %d" % (m["w"], m["h"]), True, m["accent"])
            pad = 5
            dimr = pygame.Rect(0, 0, dims.get_width() + pad * 2, dims.get_height() + 2)
            dimr.topright = (r.right - 8, r.y + 14)
            pill = pygame.Surface(dimr.size, pygame.SRCALPHA)
            pill.fill((4, 8, 16, 205))
            s.blit(pill, dimr.topleft)
            pygame.draw.rect(s, m["accent"], dimr, 1)
            s.blit(dims, (dimr.x + pad, dimr.y + 1))
            desc = self.font.render(m["desc"].split("\n")[0], True, GREY)
            s.blit(desc, (r.x + 13, r.y + 202))

        pygame.draw.rect(s, (4, 8, 16), (0, H - 62, W, 62))
        pygame.draw.line(s, (30, 50, 70), (0, H - 62), (W, H - 62), 1)
        def footer(segments, y, color):
            imgs = [self.font.render(label, True, color) for label, _ in segments]
            gap = 18
            total = sum(img.get_width() for img in imgs) + gap * (len(imgs) - 1)
            x = W // 2 - total // 2
            for (label, keycode), img in zip(segments, imgs):
                s.blit(img, (x, y))
                if keycode is not None:
                    self.v7_click_actions.append((
                        pygame.Rect(x, y - 3, img.get_width(), img.get_height() + 6),
                        lambda k=keycode: self.v7_event(pygame.event.Event(
                            pygame.KEYDOWN, {"key": k, "mod": 0, "unicode": ""}))))
                x += img.get_width() + gap

        footer([("CLICK / ARROWS / W S choose", None),
                ("ENTER play", pygame.K_RETURN),
                ("ESC resume" if self.started else "ESC quit", pygame.K_ESCAPE),
                ("A avatar lab", pygame.K_a), ("` console", pygame.K_BACKQUOTE),
                ("T chat", pygame.K_t)], H - 50, CYAN)
        footer([("H lobby", pygame.K_h), ("J shop", pygame.K_j),
                ("K backpack", pygame.K_k), ("R range", pygame.K_r),
                ("G weapons", pygame.K_g), ("O settings", pygame.K_o),
                ("N medals", pygame.K_n), ("P arsenal", pygame.K_p),
                ("Y finishes", pygame.K_y), ("X course", pygame.K_x)], H - 26, GREY)
        self.draw_timer()
        if self.chat.open:
            self.chat.draw(self.screen)
        self.console.draw(self.screen)
        if flip:
            pygame.display.flip()

    # ----- Avatar Lab (keyboard only) ------------------------------------- #
    def v5_avatar_open(self):
        self.v5_ensure()
        self.v5_avatar_return = self.state if self.state in ("menu", "lobby", "settings") else "menu"
        self.v5_avatar_part = 0
        self.state = "avatar"
        pygame.mouse.set_visible(True)

    def v5_avatar_save(self):
        self.v5_ensure()
        if "avatar" not in self.s3_profile:
            self.s3_profile["avatar"] = dict(V5_DEFAULT_AVATAR)
        _s3_save_profile(self)

    def v5_avatar_step(self, step):
        part = self.v5_avatar_part
        prof = self.s3_profile
        if part == 0:
            prefix = prof.get("sniper_character", "soldier1")
            idx = next((i for i, e in enumerate(V5_CHARACTERS) if e[2] == prefix), 0)
            prof["sniper_character"] = V5_CHARACTERS[(idx + step) % len(V5_CHARACTERS)][2]
            return
        if part == len(V5_AVATAR_PARTS) - 1:
            style = self.v5_crosshair_style()
            idx = V5_CROSSHAIRS.index(style)
            prof["crosshair_style"] = V5_CROSSHAIRS[(idx + step) % len(V5_CROSSHAIRS)]
            return
        key = V5_AVATAR_COLOR_KEYS[part - 1]
        av = prof.setdefault("avatar", {})
        cur = _v5_rgb(av.get(key, V5_DEFAULT_AVATAR[key]), V5_DEFAULT_AVATAR[key])
        try:
            idx = V5_AVATAR_COLORS.index(cur)
        except ValueError:
            idx = 0
        av[key] = V5_AVATAR_COLORS[(idx + step) % len(V5_AVATAR_COLORS)]

    def v5_avatar_value(self, i):
        if i == 0:
            return self._v5_character()[1]
        if i == len(V5_AVATAR_PARTS) - 1:
            return self.v5_crosshair_style().upper()
        key = V5_AVATAR_COLOR_KEYS[i - 1]
        col = self._v5_avatar_colors()[key]
        try:
            return V5_COLOR_NAMES[V5_AVATAR_COLORS.index(col)]
        except ValueError:
            return "CUSTOM"

    def v5_avatar_key(self, ev):
        if ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self.v5_avatar_save()
            self.state = self.v5_avatar_return
            self.s3_message = "AVATAR SAVED"
            self.s3_message_until = _s3_time.time() + 2.5
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.v5_avatar_save()
            self.state = "menu"
            self.s3_message = "AVATAR SAVED"
            self.s3_message_until = _s3_time.time() + 3
            return
        if ev.key == pygame.K_TAB:
            self.v5_avatar_part = (self.v5_avatar_part + 1) % len(V5_AVATAR_PARTS)
            return
        if ev.key in (pygame.K_UP, pygame.K_DOWN):
            self.v5_avatar_step(1 if ev.key == pygame.K_UP else -1)

    def v5_draw_avatar(self):
        self.v5_ensure()
        self.v7_click_actions = []
        s = self.screen
        s.fill((7, 10, 24))
        for x in range(0, W, 48):
            pygame.draw.line(s, (15, 28, 48), (x, 0), (x, H), 1)
        for y in range(0, H, 48):
            pygame.draw.line(s, (15, 28, 48), (0, y), (W, y), 1)
        title = self.big.render("AVATAR LAB", True, CYAN)
        s.blit(title, (W // 2 - title.get_width() // 2, 22))
        sub = self.font.render(
            "TAB channel   UP/DOWN change   ENTER save   ESC back   (keyboard only)",
            True, GREY)
        s.blit(sub, (W // 2 - sub.get_width() // 2, 78))

        panel = pygame.Rect(64, 112, 536, 536)
        pygame.draw.rect(s, (9, 14, 26), panel, border_radius=12)
        pygame.draw.rect(s, (40, 80, 120), panel, 1, border_radius=12)
        cxp = panel.centerx
        cyp = panel.y + 300
        for rad in (170, 130, 90):
            pygame.draw.circle(s, (28, 52, 72), (cxp, cyp), rad, 1)
        body = self.v5_body_surface(1)
        body_rect = None
        if body is not None:
            big = pygame.transform.scale(body, (body.get_width() * 4, body.get_height() * 4))
            body_rect = big.get_rect(midbottom=(cxp, panel.y + 424))
            s.blit(big, body_rect)
        else:
            note = self.font.render("optional character art missing - fallback in use", True, YELLOW)
            s.blit(note, (cxp - note.get_width() // 2, cyp))
        gun = self.v5_current_gun()
        if gun is not None and body_rect is not None:
            gp = pygame.transform.scale(gun, (gun.get_width() * 3, gun.get_height() * 3))
            gr = gp.get_rect(center=(body_rect.centerx + 22, body_rect.centery + 18))
            s.blit(gp, gr)

        rx = 648
        y = 132
        for i, label in enumerate(V5_AVATAR_PARTS):
            sel = i == self.v5_avatar_part
            self.v7_click_actions.append((
                pygame.Rect(rx - 8, y - 4, 500, 28),
                lambda idx=i: setattr(self, "v5_avatar_part", idx)))
            line = "%s %-10s %s" % (">" if sel else " ", label, self.v5_avatar_value(i))
            img = self.font.render(line, True, CYAN if sel else WHITE)
            s.blit(img, (rx, y))
            if sel:
                for bx, mark, step in ((rx + 420, "<", -1), (rx + 458, ">", 1)):
                    br = pygame.Rect(bx, y - 4, 30, 28)
                    pygame.draw.rect(s, (16, 40, 56), br, border_radius=3)
                    pygame.draw.rect(s, CYAN, br, 1, border_radius=3)
                    mark_img = self.font.render(mark, True, CYAN)
                    s.blit(mark_img, mark_img.get_rect(center=br.center))
                    self.v7_click_actions.append((
                        br, lambda amount=step: self.v5_avatar_step(amount)))
            if 1 <= i <= 5:
                swatch = self._v5_avatar_colors()[V5_AVATAR_COLOR_KEYS[i - 1]]
                pygame.draw.rect(s, swatch, (rx + 230, y + 2, 16, 16), border_radius=3)
                pygame.draw.rect(s, (90, 100, 115), (rx + 230, y + 2, 16, 16), 1, border_radius=3)
            if i == len(V5_AVATAR_PARTS) - 1:
                tile = pygame.Rect(rx + 222, y - 2, 24, 24)
                pygame.draw.rect(s, (105, 115, 130), tile, border_radius=4)
                pygame.draw.rect(s, (70, 80, 95), tile, 1, border_radius=4)
                ch = self.v5_crosshair_image(20)
                if ch is not None:
                    s.blit(ch, ch.get_rect(center=tile.center))
            y += 30

        info = self.font.render(
            "Character art + colors are saved in season3_save.json.", True, GREY)
        s.blit(info, (rx, y + 12))
        info2 = self.font.render(
            "The preview uses the exact in-game body sprite and rifle.", True, GREY)
        s.blit(info2, (rx, y + 38))

        ccx, ccy = 1135, 470
        pygame.draw.circle(s, (105, 115, 130), (ccx, ccy), 84)
        pygame.draw.circle(s, (70, 80, 95), (ccx, ccy), 84, 2)
        ch = self.v5_crosshair_image(96)
        if ch is not None:
            s.blit(ch, ch.get_rect(center=(ccx, ccy)))
        else:
            pygame.draw.circle(s, WHITE, (ccx, ccy), 30, 1)
        cap = self.font.render("CROSSHAIR: " + self.v5_crosshair_style().upper(), True, CYAN)
        s.blit(cap, (ccx - cap.get_width() // 2, ccy + 98))

        for bx, label, keycode in (
                (648, "< SAVE / BACK", pygame.K_ESCAPE),
                (852, "SAVE & MENU", pygame.K_RETURN)):
            br = pygame.Rect(bx, 578, 188, 38)
            pygame.draw.rect(s, (16, 40, 56), br, border_radius=4)
            pygame.draw.rect(s, CYAN, br, 1, border_radius=4)
            img = self.font.render(label, True, CYAN)
            s.blit(img, img.get_rect(center=br.center))
            self.v7_click_actions.append((br, lambda k=keycode: self.v7_event(
                pygame.event.Event(pygame.KEYDOWN, {"key": k, "mod": 0, "unicode": ""}))))
        foot = self.font.render(
            "CLICK a channel or arrows   TAB channel   ENTER save   ESC back", True, GREY)
        s.blit(foot, (W // 2 - foot.get_width() // 2, H - 38))
        self.draw_timer()
        if self.chat.open:
            self.chat.draw(self.screen)
        self.console.draw(self.screen)
        pygame.display.flip()

    # ----- events + main loop --------------------------------------------- #
    def v5_event(self, ev):
        self.v5_ensure()
        if ev.type == pygame.KEYDOWN and not self.chat.open and not self.console.open:
            if self.state == "avatar":
                self.v5_avatar_key(ev)
                return
            if ev.key == pygame.K_a and self.state in ("menu", "lobby", "settings"):
                self.v5_avatar_open()
                return
        return _v5_prev_event(self, ev)

    def v5_run(self, max_frames=None):
        frames = 0
        while max_frames is None or frames < max_frames:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            for ev in pygame.event.get():
                self.handle_event(ev)
            self.poll_net()
            self.console.update(dt)
            st = self.state
            if st == "play":
                if not self.console.open:
                    self.time += dt
                    self.update(dt * self.cfg["timescale"])
                self.draw()
            elif st == "avatar":
                self.v5_draw_avatar()
            elif st == "loadout":
                self.draw()
                self.v6_draw_loadout()
                pygame.display.flip()
            elif st in ("lobby", "shop", "backpack", "range", "vote",
                        "weapons", "settings", "mobileconsole"):
                _s3_draw_extra(self)
                self.chat.draw(self.screen)
                self.console.draw(self.screen)
                pygame.display.flip()
            elif st == "battlepass":
                self.v7_click_actions = []
                p = self.s3_profile
                lines = ["XP: %d" % p.get("xp", 0),
                         "Rank: " + _s3_rank(p.get("xp", 0)),
                         "Coins: %d" % p.get("coins", 0)]
                lines += ["Level %02d - %s - %d XP" % (i + 1, reward, threshold)
                          for i, (threshold, reward) in enumerate(S3_REWARDS)]
                self._s3_panel("SEASON 3 // BATTLE PASS", lines, YELLOW)
                self.v7_button(pygame.Rect(W - 116, H - 48, 100, 30), pygame.K_ESCAPE)
                if self.chat.open:
                    self.chat.draw(self.screen)
                self.console.draw(self.screen)
                pygame.display.flip()
            elif st == "armory":
                self.v7_click_actions = []
                lines = ["CLICK a weapon row or use number keys 1-9 to equip."]
                lines += ["%s %d. %-18s Damage %5g | Mag %2d | Reload %.1fs" % (
                    ">" if i == self.s3_weapon else " ", i + 1, w["name"],
                    w["damage"], w["mag"], w["reload"])
                    for i, w in enumerate(S3_WEAPONS)]
                self._s3_panel("SEASON 3 // ARMORY", lines)
                for i in range(len(S3_WEAPONS)):
                    keycode = pygame.K_1 + i if i < 9 else pygame.K_0
                    self.v7_click_actions.append((
                        pygame.Rect(90, 173 + i * 32, 1100, 30),
                        lambda k=keycode: self.v7_press(k)))
                self.v7_button(pygame.Rect(W - 116, H - 48, 100, 30), pygame.K_ESCAPE)
                if self.chat.open:
                    self.chat.draw(self.screen)
                self.console.draw(self.screen)
                pygame.display.flip()
            elif st == "skins":
                self.v7_click_actions = []
                self._s3_panel("SEASON 3 // SKINS", [
                    "Skin Tickets: %d" % self.s3_profile.get("skin_tickets", 0),
                    "CLICK here or press ENTER to spend a ticket.",
                    "Equipped: " + self.s3_profile.get("equipped_skin", "Default"),
                    "Owned: " + ", ".join(self.s3_profile.get("inventory", ["Default"]))])
                self.v7_button(pygame.Rect(90, 173, 1100, 30),
                               pygame.K_RETURN, label="SPEND TICKET")
                self.v7_button(pygame.Rect(W - 116, H - 48, 100, 30), pygame.K_ESCAPE)
                if self.chat.open:
                    self.chat.draw(self.screen)
                self.console.draw(self.screen)
                pygame.display.flip()
            else:
                self.draw_menu()
            frames += 1

    # ----- practice mode + local aim assist -------------------------------- #
    def v5_end_practice(self, save=True):
        if not getattr(self, "v5_practice", False):
            self.v5_aimbot = False
            return
        snap = getattr(self, "v5_practice_snapshot", None) or {}
        for key, value in snap.items():
            self.s3_profile[key] = json.loads(json.dumps(value))
        self.v5_practice = False
        self.v5_aimbot = False
        self.v5_practice_snapshot = None
        if save:
            _s3_save_profile(self)

    def v5_cmd_practice(self, args):
        """practice [on|off] - practice mode; pauses XP and allows local aim assist"""
        self.v5_ensure()
        if args:
            value = args[0].lower()
            if value not in ("on", "off", "1", "0", "true", "false", "yes", "no"):
                self.console.say("usage: practice on | practice off", YELLOW)
                return
            want = value in ("on", "1", "true", "yes")
        else:
            want = not self.v5_practice
        if want and not self.v5_practice:
            snap = {}
            for key in V5_PROGRESS_KEYS:
                if key in self.s3_profile:
                    snap[key] = json.loads(json.dumps(self.s3_profile[key]))
            self.v5_practice_snapshot = snap
            self.v5_practice = True
            self.console.say(
                "PRACTICE ON - XP/progression paused. aimbot is now allowed (practice only).",
                YELLOW)
        elif not want and self.v5_practice:
            self.v5_end_practice(save=True)
            self.console.say("PRACTICE OFF - progression restored; aim assist disabled.", CYAN)
        else:
            self.console.say("practice is already " + ("ON" if self.v5_practice else "OFF"), GREY)

    def v5_cmd_aimbot(self, args):
        """aimbot [on|off] - local aim assist; practice mode only"""
        self.v5_ensure()
        if not self.v5_practice:
            self.console.say("aimbot is practice-only. Run: practice on", RED)
            return
        if args:
            value = args[0].lower()
            if value not in ("on", "off", "1", "0", "true", "false", "yes", "no"):
                self.console.say("usage: aimbot on | aimbot off", YELLOW)
                return
            want = value in ("on", "1", "true", "yes")
        else:
            want = not self.v5_aimbot
        self.v5_aimbot = want
        if want:
            self.console.say(
                "AIMBOT ON (PRACTICE ONLY) - snaps one shot at a visible local target. XP paused.",
                CYAN)
        else:
            self.console.say("AIMBOT OFF", CYAN)

    def v5_quit(self):
        try:
            if getattr(self, "v5_practice", False):
                self.v5_end_practice(save=True)
        finally:
            _v5_prev_quit(self)


# Capture the pre-V5 handlers, then make V5 the final layer.
_v5_prev_event = Game.handle_event
_v5_prev_update = Game.update
_v5_prev_quit = Game.quit
_v5_save_profile_orig = _s3_save_profile
_v5_award_orig = _s3_award


def _v5_save_profile_gate(g):
    # While practice is active, only cosmetics are persisted; progression on
    # disk always reflects the snapshot taken when practice was enabled.
    if getattr(g, "v5_practice", False) and getattr(g, "v5_practice_snapshot", None):
        live = {k: g.s3_profile.get(k) for k in V5_PROGRESS_KEYS if k in g.s3_profile}
        for k, v in g.v5_practice_snapshot.items():
            g.s3_profile[k] = json.loads(json.dumps(v))
        try:
            _v5_save_profile_orig(g)
        finally:
            for k in V5_PROGRESS_KEYS:
                if k in live:
                    g.s3_profile[k] = live[k]
                elif k in g.s3_profile:
                    del g.s3_profile[k]
        return
    _v5_save_profile_orig(g)


def _v5_award_gate(g, amount, reason="XP"):
    if getattr(g, "v5_practice", False):
        return
    return _v5_award_orig(g, amount, reason)


_s3_save_profile = _v5_save_profile_gate
_s3_award = _v5_award_gate

for _v5_name, _v5_fn in list(vars(V5Features).items()):
    if callable(_v5_fn) and (_v5_name.startswith("v5_") or _v5_name.startswith("_v5_")):
        setattr(Game, _v5_name, _v5_fn)

Game.shoot = V5Features.v5_shoot
Game.handle_event = V5Features.v5_event
Game.update = V5Features.v5_update
Game.draw_hud = V5Features.v5_draw_hud
Game.draw_menu = V5Features.v5_draw_menu
Game.card_rect = V5Features.v5_card_rect
Game.run = V5Features.v5_run
Game.quit = V5Features.v5_quit
Game.cmd_practice = V5Features.v5_cmd_practice
Game.cmd_aimbot = V5Features.v5_cmd_aimbot


# ============================================================================
# SNIPER//NET V6 - centralized weapon registry, melee (Scythe included) and a
# keyboard-only in-match loadout with persistent four slots.
# Guns reuse their tuned Season 3 stats; V6 only adds categories/slots around
# them, so damage, reloads and multiplayer-facing values stay in one place.
# No clickable buttons: TAB opens the loadout, arrows choose, ENTER equips.
# ============================================================================
V6_GUN_META = {
    0: {"id": "sniper", "cat": "primary",
        "ability": "Hitscan precision rifle. Hold Q / right mouse to scope; Shift steadies sway. 150 body / 225 head."},
    1: {"id": "assault_rifle", "cat": "primary",
        "ability": "Full-auto carbine, 24-round mag. Balanced range and recoil."},
    2: {"id": "burst_rifle", "cat": "primary",
        "ability": "Three-round burst per trigger pull with a 0.42s cycle."},
    3: {"id": "shotgun", "cat": "primary",
        "ability": "Six-pellet cone. Strongest at point blank."},
    4: {"id": "smg", "cat": "primary",
        "ability": "Full-auto spray; 18 damage per round, wide spread."},
    8: {"id": "alien_rifle", "cat": "primary",
        "ability": "Fast energy rifle with infinite ammo. Must be owned in the shop."},
    10: {"id": "permafrost", "cat": "primary",
        "ability": "Rapid frost-focused carbine. 22.5 damage per round with a 30-round magazine."},
    6: {"id": "flare_gun", "cat": "secondary",
        "ability": "Single heavy flare round; slow reload."},
    7: {"id": "alien_duals", "cat": "secondary",
        "ability": "Twin energy pistols: hold fire for rapid shots, infinite ammo. Must be owned."},
    5: {"id": "molotov", "cat": "secondary",
        "ability": "Thrown bottle; area blast under 150 px."},
    9: {"id": "scare_gun", "cat": "secondary",
        "ability": "Key 0. Fires a pyrotechnic canister that ignites the ground on impact. Burning patches deal 45 damage every 0.7s for 6.5s."},
}
V6_PRIMARY_ORDER = [0, 1, 2, 3, 4, 8, 10]
V6_SECONDARY_ORDER = [6, 7, 5, 9]

V6_MELEE = {
    "fists": {"id": "fists", "name": "Fists", "damage": 32, "cooldown": 0.34,
              "range": 72, "arc": 130, "targets": 1, "head": 1.2,
              "color": (240, 240, 245), "size": (1, 1),
              "ability": "Fast jab. While equipped, press jump again in mid-air to double jump."},
    "knife": {"id": "knife", "name": "Knife", "damage": 65, "cooldown": 0.50,
              "range": 100, "arc": 100, "targets": 1, "head": 1.35,
              "color": (235, 245, 255), "size": (28, 10),
              "ability": "Quick slash in a tight arc. Reliable close finisher."},
    "katana": {"id": "katana", "name": "Katana", "damage": 82, "cooldown": 0.62,
               "range": 126, "arc": 120, "targets": 1, "head": 1.4, "lunge": 18,
               "color": (150, 235, 255), "size": (60, 10),
               "ability": "Sweeping slash that lunges 18 px. A strike opens a 0.3s deflect window: enemy fire is sent back at the shooter."},
    "axe": {"id": "axe", "name": "Battle Axe", "damage": 140, "cooldown": 1.05,
            "range": 132, "arc": 85, "targets": 2, "head": 1.3,
            "color": (255, 170, 90), "size": (46, 30),
            "ability": "Heavy cleave that can strike up to 2 targets. Slow recovery."},
    "chainsaw": {"id": "chainsaw", "name": "Chainsaw", "damage": 30, "cooldown": 0.20,
                 "range": 90, "arc": 70, "targets": 1, "head": 1.0,
                 "color": (255, 110, 70), "size": (44, 18),
                 "ability": "Hold C to keep revving: one bite every 0.2s. Equipped perk: +35% movement speed."},
    "scythe": {"id": "scythe", "name": "Scythe", "damage": 110, "cooldown": 0.95,
               "range": 150, "arc": 230, "targets": 99, "head": 1.25,
               "color": (210, 120, 255), "size": (70, 30),
               "ability": "Wide 230-degree reaper sweep that cleaves every target. Each strike launches you upward for vertical movement."},
    "camest": {"id": "camest", "name": "Camest", "damage": 35, "cooldown": 0.9,
               "range": 0, "arc": 0, "targets": 1, "head": 1.0,
               "color": (150, 220, 120), "size": (16, 20),
               "ability": "Thrown can: bounces off floors and walls for 9s. Enemies touching it take 35 damage every 0.5s. Up to 3 cans out at once."},
}
V6_MELEE_ORDER = ["fists", "knife", "katana", "axe", "chainsaw", "scythe", "camest"]

V6_UTILS = {
    "medkit": {"id": "medkit", "name": "Medkit", "cooldown": 12.0,
               "ability": "Restore 45 HP without exceeding max health. 12s cooldown."},
    "frag": {"id": "frag", "name": "Frag Grenade", "cooldown": 12.0,
             "damage": 110, "radius": 150, "fuse": 1.4,
             "ability": "Arcing throw; bounces off floors, then a timed blast with falloff. Walls block the blast."},
    "caltrops": {"id": "caltrops", "name": "Caltrops", "cooldown": 10.0, "life": 8.0,
                 "ability": "Drops a spike strip where you stand. Enemies crossing it are slowed and take 12 damage every 0.5s for 8s."},
    "shield": {"id": "shield", "name": "Shield Burst", "cooldown": 15.0, "duration": 2.0,
               "ability": "Projects a 2s energy shell that absorbs all incoming damage."},
}
V6_UTILITY_ORDER = ["medkit", "frag", "caltrops", "shield"]
V6_DEFAULT_LOADOUT = {"primary": 0, "secondary": 6, "melee": "knife", "utility": "medkit"}
V6_SLOT_NAMES = ("PRIMARY", "SECONDARY", "MELEE", "UTILITY")

_v6_prev_event = Game.handle_event
_v6_prev_update = Game.update
_v6_prev_hud = Game.draw_hud
_v6_prev_start_map = Game.start_map
_v6_prev_damage_player = Game.damage_player
_v6_prev_shoot = Game.shoot


def _v6_angdiff(a, b):
    return (b - a + math.pi) % (2 * math.pi) - math.pi


def _v6_wrap(text, width, measure=None):
    lines, cur = [], ""
    for word in str(text).split():
        trial = (cur + " " + word).strip()
        if cur and (measure(trial) > width if measure else len(trial) > width):
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines or [""]


class V6Features:
    # ----- state, persistence and validation ------------------------------ #
    def v6_ensure(self):
        if getattr(self, "v6_state_ready", False):
            return
        self.v6_state_ready = True
        self.v6_melee_cd = 0.0
        self.v6_util_ready = {"medkit": 0.0, "frag": 0.0}
        self.v6_swing = None
        self.v6_slashes = []
        self.v6_frags = []
        self.v6_scare_shots = []
        self.v6_fires = []
        self.v6_cans = []
        self.v6_air_jump_used = False
        self.v6_deflect_until = 0.0
        self.v6_feed = []
        self.v6_streak = 0
        self.v6_streak_best = 0
        self.v6_dash_cd = 0.0
        self.v6_dash_until = 0.0
        self.v6_dash_ghosts = []
        self.v6_hit_dirs = []
        self.v6_wave_seen = int(getattr(self, "wave", 1))
        self.v6_lo_cat = 0
        self.v6_lo_idx = 0
        self.v6_lo_msg = ("", 0.0)
        self.v6_lo_return = "play"
        self.v6_lo_sequential = False
        self.v6_lo_map = int(getattr(self, "map_idx", 0))
        self.v6_melee_cache = {}
        self.v6_melee_rot_cache = {}
        self.v6_fx = pygame.Surface((W, H), pygame.SRCALPHA)
        prof = getattr(self, "s3_profile", None)
        if prof is None:
            prof = _s3_default_profile()
            self.s3_profile = prof
        prof["loadout"] = self.v6_sanitize(prof.get("loadout"))

    def v6_gun_owned(self, idx):
        try:
            w = S3_WEAPONS[int(idx)]
        except (IndexError, TypeError, ValueError):
            return False
        prof = getattr(self, "s3_profile", {}) or {}
        if w["name"] in ("Alien Dual Pistols", "Alien Rifle"):
            owned = set(prof.get("inventory", [])) | set(prof.get("unlocked", []))
            return w["name"] in owned
        return True

    def v6_sanitize(self, data):
        clean = dict(V6_DEFAULT_LOADOUT)
        if not isinstance(data, dict):
            return clean
        for slot, pool in (("primary", V6_PRIMARY_ORDER), ("secondary", V6_SECONDARY_ORDER)):
            value = data.get(slot)
            if isinstance(value, int) and not isinstance(value, bool) \
                    and value in pool and self.v6_gun_owned(value):
                clean[slot] = value
        melee = data.get("melee")
        if isinstance(melee, str) and melee in V6_MELEE:
            clean["melee"] = melee
        util = data.get("utility")
        if isinstance(util, str) and util in V6_UTILS:
            clean["utility"] = util
        return clean

    def v6_get_loadout(self):
        self.v6_ensure()
        ld = self.s3_profile.get("loadout")
        clean = self.v6_sanitize(ld)
        if ld != clean:
            self.s3_profile["loadout"] = clean
        return self.s3_profile["loadout"]

    def v6_equip_gun(self, idx, remember=True):
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return False
        if not (0 <= idx < len(S3_WEAPONS)) or not self.v6_gun_owned(idx):
            return False
        w = S3_WEAPONS[idx]
        p = self.player
        self.s3_weapon = idx
        p.mag_size = w["mag"]
        p.mag = w["mag"]
        p.reserve = w["reserve"]
        p.reload_t = 0.0
        if remember:
            slot = V6_GUN_META[idx]["cat"]
            ld = self.v6_get_loadout()
            if ld.get(slot) != idx:
                ld[slot] = idx
                _s3_save_profile(self)
        return True

    def v6_melee_id(self):
        mid = self.v6_get_loadout().get("melee", "knife")
        return mid if mid in V6_MELEE else "knife"

    def v6_utility_id(self):
        uid = self.v6_get_loadout().get("utility", "medkit")
        return uid if uid in V6_UTILS else "medkit"

    def v6_utility_hint(self):
        uid = self.v6_utility_id()
        left = self.v6_util_ready.get(uid, 0.0) - _v5_now()
        name = V6_UTILS[uid]["name"].upper()
        if left <= 0:
            return "X  %s READY" % name
        return "X  %s %ds" % (name, int(left + 0.999))

    # ----- kill feed, streaks and dash ------------------------------------ #
    def v6_register_kill(self, source, head=False, count=1):
        self.v5_ensure()
        now = _v5_now()
        for _ in range(max(1, int(count))):
            self.v6_feed.append(["YOU  x  HOSTILE  [%s]%s" % (source, "  HS" if head else ""),
                                 (235, 240, 245), 5.0])
            self.v6_streak += 1
            self.v6_streak_best = max(self.v6_streak_best, self.v6_streak)
            bonus = {2: 25, 3: 50, 4: 75}.get(self.v6_streak,
                                              100 if self.v6_streak >= 5 else 0)
            if bonus:
                self.score += bonus
                label = {2: "DOUBLE KILL", 3: "TRIPLE KILL",
                         4: "MULTI KILL"}.get(self.v6_streak,
                                              "RAMPAGE x%d" % self.v6_streak)
                self.float_text("%s  +%d" % (label, bonus),
                                (self.player.cx, self.player.rect.y - 44), YELLOW)
                self.v5_banner = (label + "  +%d" % bonus, now + 1.8)
        self.v6_feed = self.v6_feed[-6:]

    def v6_shoot(self):
        self.v6_ensure()
        if int(getattr(self, "s3_weapon", 0)) == 9:
            return self.v6_scare_fire()
        kills0 = int(getattr(self, "kills", 0))
        result = _v6_prev_shoot(self)
        n = int(getattr(self, "kills", 0)) - kills0
        if n > 0 and self.state == "play":
            self.v6_register_kill(self.v5_weapon_name(), count=n)
        return result

    def v6_scare_fire(self):
        p = self.player
        w = S3_WEAPONS[9]
        if p.hp <= 0 or p.cooldown > 0 or p.reload_t > 0:
            return
        if p.mag <= 0:
            self.float_text("RELOAD! (R)", (p.rect.centerx, p.rect.y - 20), RED)
            return
        if not self.cfg["infammo"]:
            p.mag -= 1
        p.cooldown = w["cooldown"] * (0.35 if self.cfg.get("rapid") else 1.0)
        ang = self.aim_angle()
        origin = self.muzzle_pos(ang)
        sp = random.uniform(-w["spread"], w["spread"])
        if len(self.v6_scare_shots) < 6:
            self.v6_scare_shots.append([origin[0], origin[1],
                                        math.cos(ang + sp) * 900.0,
                                        math.sin(ang + sp) * 900.0, 3.0])
        self.burst(origin, w["color"], 6, 130)
        self.shake = max(self.shake, 3)

    def v6_dash(self, direction=None):
        self.v6_ensure()
        if self.state != "play" or self.chat.open or self.console.open:
            return False
        p = self.player
        now = _v5_now()
        if p.hp <= 0 or now < self.v6_dash_cd:
            return False
        if direction is None:
            d = 0
            v = 0
            try:
                keys = pygame.key.get_pressed()
                d = int(bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])) - \
                    int(bool(keys[pygame.K_a] or keys[pygame.K_LEFT]))
                v = int(bool(keys[pygame.K_s] or keys[pygame.K_DOWN])) - \
                    int(bool(keys[pygame.K_w] or keys[pygame.K_UP]))
            except (IndexError, TypeError, AttributeError):
                d = 0
                v = 0
            if d == 0 and v == 0:
                d = 1 if math.cos(self.aim_angle()) >= 0 else -1
        else:
            d, v = direction
        length = max(1.0, math.hypot(d, v))
        dx, dy = d / length, v / length
        p.vx = dx * 760.0
        if v:
            p.vy = dy * 760.0
            if v < 0:
                p.on_ground = False
        self.v6_dash_cd = now + 2.2
        self.v6_dash_until = now + 0.18
        self.v6_dash_ghosts.append([p.cx, p.rect.centery, 0.22, 0.22])
        self.burst((p.cx - dx * 12, p.rect.centery - dy * 12),
                   (120, 220, 255), 10, 180)
        self.float_text("DASH", (p.cx, p.rect.y - 24), (120, 220, 255))
        return True

    # ----- in-match actions ----------------------------------------------- #
    def v6_swap(self):
        if self.state != "play" or self.player.hp <= 0:
            return
        ld = self.v6_get_loadout()
        prim, sec = ld["primary"], ld["secondary"]
        cur = int(getattr(self, "s3_weapon", 0))
        target = sec if cur != sec else prim
        if target == cur or not self.v6_gun_owned(target):
            self.float_text("NO SECOND SLOT", (self.player.cx, self.player.rect.y - 26), GREY)
            return
        self.v6_equip_gun(target, remember=False)
        self.s3_message = "SLOT: " + S3_WEAPONS[target]["name"]
        self.s3_message_until = _s3_time.time() + 2

    def v6_cycle_melee(self):
        if self.state != "play":
            return
        ld = self.v6_get_loadout()
        cur = ld.get("melee", "knife")
        if cur not in V6_MELEE_ORDER:
            cur = "knife"
        nxt = V6_MELEE_ORDER[(V6_MELEE_ORDER.index(cur) + 1) % len(V6_MELEE_ORDER)]
        ld["melee"] = nxt
        _s3_save_profile(self)
        self.s3_message = "MELEE: " + V6_MELEE[nxt]["name"]
        self.s3_message_until = _s3_time.time() + 2

    def v6_note_gun_switch(self):
        idx = int(getattr(self, "s3_weapon", 0))
        meta = V6_GUN_META.get(idx)
        if not meta:
            return
        ld = self.v6_get_loadout()
        slot = meta["cat"]
        if ld.get(slot) != idx:
            ld[slot] = idx
            _s3_save_profile(self)

    def v6_melee_targets(self, origin, ang, m):
        half = math.radians(m["arc"]) / 2.0
        found = []
        for e in list(self.enemies):
            if e.hp <= 0:
                continue
            c = (e.rect.centerx, e.rect.centery)
            dx, dy = c[0] - origin[0], c[1] - origin[1]
            dist = math.hypot(dx, dy)
            if dist > m["range"] + 16:
                continue
            if abs(_v6_angdiff(ang, math.atan2(dy, dx))) > half:
                continue
            if not self.los(origin, c):
                continue
            head = False
            hc = e.head.center
            # Crits only when the swing ray actually passes through the head,
            # not merely when the target is somewhere inside a wide arc.
            off = abs((hc[0] - origin[0]) * math.sin(ang) -
                      (hc[1] - origin[1]) * math.cos(ang))
            if off <= 8.0 and math.hypot(hc[0] - origin[0], hc[1] - origin[1]) <= m["range"] + 16:
                head = self.los(origin, hc)
            found.append((dist, e, head))
        found.sort(key=lambda t: t[0])
        limit = max(1, int(m.get("targets", 1)))
        return [(e, head) for _, e, head in found[:limit]]

    def v6_hurt_enemy(self, e, dmg, head, source, explosive=False):
        if e not in self.enemies or e.hp <= 0:
            return
        dmg = int(round(max(1.0, dmg)))
        e.hp -= dmg
        e.flash = 0.18
        col = (255, 210, 120) if explosive else ((255, 245, 205) if head else (255, 130, 130))
        self.float_text("%s-%d" % ("CRIT " if head else "", dmg),
                        (e.rect.centerx, e.rect.y - 10), col)
        self.burst(e.rect.center, col, 8, 160)
        self.v5_hitmarker = max(self.v5_hitmarker, 0.18)
        if e.hp <= 0:
            self.enemies.remove(e)
            self.kills += 1
            self.score += 100
            self.s3_profile["kills"] = int(self.s3_profile.get("kills", 0)) + 1
            _s3_award(self, 150 if head else 100, source + " kill")
            self.burst(e.rect.center, (255, 220, 100), 22, 280)
            self.float_text("HEADSHOT!" if head else "ELIMINATED",
                            (e.rect.centerx, e.rect.y - 12), YELLOW)
            self.v5_rings.append([e.rect.centerx, e.rect.centery, 0.35, 0.35, (255, 200, 90)])
            self.v6_register_kill(source, head)

    def v6_damage_player(self, n):
        self.v6_ensure()
        if (self.state == "play" and self.player.hp > 0
                and not self.cfg.get("god")
                and self.v6_melee_id() == "katana"
                and _v5_now() < self.v6_deflect_until):
            self.v6_katana_deflect(n)
            return
        hp0 = self.player.hp
        result = _v6_prev_damage_player(self, n)
        if self.player.hp < hp0:
            self.v6_streak = 0
            eye = (self.player.cx, self.player.rect.centery)
            best = None
            for e in self.enemies:
                if e.hp <= 0:
                    continue
                c = (e.rect.centerx, e.rect.centery)
                d = math.hypot(c[0] - eye[0], c[1] - eye[1])
                if self.los(eye, c) and (best is None or d < best[0]):
                    best = (d, c)
            if best is not None:
                ang = math.atan2(best[1][1] - eye[1], best[1][0] - eye[0])
                self.v6_hit_dirs.append([ang, 0.9, 0.9])
                self.v6_hit_dirs = self.v6_hit_dirs[-4:]
        return result

    def v6_katana_deflect(self, n):
        p = self.player
        self.v6_deflect_until = 0.0
        origin = (p.cx, p.rect.y + 16)
        target, best = None, 900.0
        for e in self.enemies:
            if e.hp <= 0:
                continue
            c = (e.rect.centerx, e.rect.centery)
            d = math.hypot(c[0] - origin[0], c[1] - origin[1])
            if d < best and self.los(origin, c):
                best, target = d, e
        self.burst(origin, (150, 235, 255), 12, 240)
        self.float_text("KATANA DEFLECT", (p.cx, p.rect.y - 26), (150, 235, 255))
        self.v5_hitmarker = max(self.v5_hitmarker, 0.15)
        if target is not None:
            self.tracers.append([origin, (target.rect.centerx, target.rect.centery),
                                 0.12, (150, 235, 255)])
            self.v6_hurt_enemy(target, max(12.0, n * 3.0), False, "katana deflect")

    def v6_melee_attack(self, quiet=False):
        self.v6_ensure()
        if self.state != "play" or self.chat.open or self.console.open:
            return False
        p = self.player
        if p.hp <= 0:
            return False
        now = _v5_now()
        if now < self.v6_melee_cd:
            if not quiet:
                self.float_text("%s READY IN %.1fs" % (V6_MELEE[self.v6_melee_id()]["name"].upper(),
                                                       self.v6_melee_cd - now),
                                (p.cx, p.rect.y - 26), YELLOW)
            return False
        mid = self.v6_melee_id()
        m = V6_MELEE[mid]
        ang = self.aim_angle()
        origin = self.gun_origin()
        self.v6_melee_cd = now + m["cooldown"]
        if mid == "camest":
            return self.v6_throw_can(origin, ang, quiet)
        self.v6_swing = {"id": mid, "ang": ang, "t": 0.0,
                         "dur": max(0.14, min(0.30, m["cooldown"] * 0.7))}
        self.v6_slashes.append([origin[0], origin[1], ang, math.radians(m["arc"]) / 2.0,
                                m["range"], m["color"], 0.22, 0.22])
        if mid == "katana":
            self.v6_deflect_until = now + 0.30
        elif mid == "scythe":
            p.vy = min(p.vy, -560.0)
            p.on_ground = False
            if not quiet:
                self.float_text("REAPER ASCENT", (p.cx, p.rect.y - 26), m["color"])
        if m.get("lunge"):
            nx = max(0.0, min(self.world_w - p.w, p.x + math.cos(ang) * m["lunge"]))
            ny = max(0.0, min(self.world_h - p.h, p.y + math.sin(ang) * m["lunge"]))
            nr = pygame.Rect(int(nx), int(ny), p.w, p.h)
            if not any(nr.colliderect(pl) for pl in self.platforms):
                p.x, p.y = nx, ny
                p.rect.topleft = (int(nx), int(ny))
        victims = self.v6_melee_targets(origin, ang, m)
        for e, head in victims:
            self.v6_hurt_enemy(e, m["damage"] * (m["head"] if head else 1.0), head, m["name"])
        if victims:
            self.v5_hitmarker = max(self.v5_hitmarker, 0.2)
            self.shake = max(self.shake, 2.5)
            self.burst(origin, (255, 255, 255), 6, 120)
            if len(victims) > 1:
                self.float_text("%s CLEAVE x%d" % (m["name"].upper(), len(victims)),
                                (p.cx, p.rect.y - 28), m["color"])
        elif not quiet:
            self.float_text(m["name"].upper() + ": OUT OF RANGE", (p.cx, p.rect.y - 26), GREY)
        return bool(victims)

    def v6_throw_can(self, origin, ang, quiet=False):
        if len(self.v6_cans) >= 3:
            if not quiet:
                self.float_text("3 CANS ALREADY OUT", (self.player.cx, self.player.rect.y - 26), YELLOW)
            return False
        m = V6_MELEE["camest"]
        self.v6_cans.append([origin[0], origin[1],
                             math.cos(ang) * 760.0, math.sin(ang) * 760.0 - 120.0,
                             9.0, {}])
        self.burst(origin, m["color"], 8, 160)
        if not quiet:
            self.float_text("CAMEST THROWN", (self.player.cx, self.player.rect.y - 26), m["color"])
        return True

    def v6_use_utility(self):
        self.v6_ensure()
        if self.state != "play" or self.chat.open or self.console.open:
            return False
        p = self.player
        if p.hp <= 0:
            return False
        uid = self.v6_utility_id()
        spec = V6_UTILS[uid]
        now = _v5_now()
        left = self.v6_util_ready.get(uid, 0.0) - now
        if left > 0:
            self.float_text("%s READY IN %ds" % (spec["name"].upper(), int(left + 0.999)),
                            (p.cx, p.rect.y - 26), YELLOW)
            return False
        if uid == "medkit":
            if p.hp >= p.max_hp:
                self.float_text("HEALTH IS FULL", (p.cx, p.rect.y - 25), CYAN)
                return False
            p.hp = min(p.max_hp, p.hp + 45)
            self.v6_util_ready["medkit"] = now + spec["cooldown"]
            self.s3_medkit_ready = now + spec["cooldown"]
            self.burst(p.rect.center, (70, 255, 130), 18, 180)
            self.float_text("+45 HEALTH", (p.cx, p.rect.y - 25), GREEN)
            return True
        if uid == "caltrops":
            calts = getattr(self, "v7_calts", None)
            if calts is None:
                calts = self.v7_calts = []
            if len(calts) >= 3:
                self.float_text("MAX CALTROPS", (p.cx, p.rect.y - 26), YELLOW)
                return False
            calts.append([float(p.cx), float(p.rect.bottom - 4), spec["life"], 0.0])
            self.v6_util_ready["caltrops"] = now + spec["cooldown"]
            self.float_text("CALTROPS DOWN", (p.cx, p.rect.y - 26), (190, 220, 120))
            return True
        if uid == "shield":
            self.v7_shield_until = now + spec["duration"]
            self.v6_util_ready["shield"] = now + spec["cooldown"]
            self.v5_rings.append([p.cx, p.rect.centery, 0.35, 0.35, (120, 220, 255)])
            self.burst(p.rect.center, (120, 220, 255), 16, 200)
            self.float_text("SHIELD UP", (p.cx, p.rect.y - 26), (120, 220, 255))
            return True
        if len(self.v6_frags) >= 5:
            self.float_text("MAX ACTIVE FRAGS", (p.cx, p.rect.y - 26), YELLOW)
            return False
        ang = self.aim_angle()
        origin = self.muzzle_pos(ang)
        self.v6_frags.append([origin[0], origin[1], math.cos(ang) * 760.0,
                              math.sin(ang) * 760.0 - 140.0, spec["fuse"]])
        self.v6_util_ready["frag"] = now + spec["cooldown"]
        self.burst(origin, (255, 170, 90), 8, 140)
        self.float_text("FRAG OUT", (p.cx, p.rect.y - 28), (255, 150, 90))
        return True

    def v6_explode(self, x, y):
        spec = V6_UTILS["frag"]
        radius = spec["radius"]
        self.v5_rings.append([x, y, 0.5, 0.5, (255, 170, 80)])
        self.v5_rings.append([x, y, 0.3, 0.3, (255, 240, 180)])
        self.burst((x, y), (255, 170, 80), 28, 320)
        self.shake = max(self.shake, 9)
        for e in list(self.enemies):
            if e.hp <= 0:
                continue
            c = (e.rect.centerx, e.rect.centery)
            dist = math.hypot(c[0] - x, c[1] - y)
            if dist > radius:
                continue
            if not self.los((x, y), c):
                continue
            falloff = 1.0 - 0.65 * min(1.0, dist / max(1.0, radius))
            self.v6_hurt_enemy(e, spec["damage"] * falloff, False, "Frag", explosive=True)
        self.float_text("BOOM", (x, y - 30), (255, 190, 110))

    # ----- in-match loadout overlay --------------------------------------- #
    def v6_items(self, cat):
        if cat == 0:
            return list(V6_PRIMARY_ORDER)
        if cat == 1:
            return list(V6_SECONDARY_ORDER)
        if cat == 2:
            return list(V6_MELEE_ORDER)
        return list(V6_UTILITY_ORDER)

    def v6_equipped_value(self, cat):
        ld = self.v6_get_loadout()
        return (ld["primary"], ld["secondary"], ld["melee"], ld["utility"])[cat]

    def v6_equipped_index(self, cat):
        items = self.v6_items(cat)
        try:
            return items.index(self.v6_equipped_value(cat))
        except ValueError:
            return 0

    def v6_item_name(self, cat, item):
        if cat <= 1:
            return S3_WEAPONS[item]["name"]
        if cat == 2:
            return V6_MELEE[item]["name"]
        return V6_UTILS[item]["name"]

    def v6_item_locked(self, cat, item):
        return cat <= 1 and not self.v6_gun_owned(item)

    def v6_open_loadout(self):
        self.v6_ensure()
        self.v6_lo_return = "play"
        self.v6_lo_sequential = False
        self.v6_lo_map = int(getattr(self, "map_idx", 0))
        self.v6_lo_cat = 0
        self.v6_lo_idx = self.v6_equipped_index(0)
        self.v6_lo_msg = ("", 0.0)
        self.state = "loadout"
        pygame.mouse.set_visible(True)

    def v6_begin_sequential_loadout(self, idx):
        self.v6_ensure()
        self.v6_lo_return = "vote"
        self.v6_lo_sequential = True
        self.v6_lo_map = int(idx)
        self.v6_lo_cat = 0
        self.v6_lo_idx = self.v6_equipped_index(0)
        self.v6_lo_msg = ("", 0.0)
        self.state = "loadout"
        pygame.mouse.set_visible(True)

    def v6_close_loadout(self):
        if self.v6_lo_sequential:
            self.state = "vote"
            self.s3_vote_index = self.v6_lo_map
            pygame.mouse.set_visible(True)
        else:
            self.state = self.v6_lo_return if self.v6_lo_return == "play" else "play"
            pygame.mouse.set_visible(False)
        self.v6_lo_sequential = False

    def v6_loadout_key(self, ev):
        k = ev.key
        if self.v6_lo_sequential:
            if k in (pygame.K_TAB, pygame.K_ESCAPE, pygame.K_BACKSPACE):
                self.v6_close_loadout()
                return
            items = self.v6_items(self.v6_lo_cat)
            if k in (pygame.K_UP, pygame.K_w, pygame.K_LEFT, pygame.K_a):
                self.v6_lo_idx = (self.v6_lo_idx - 1) % len(items)
                return
            if k in (pygame.K_DOWN, pygame.K_s, pygame.K_RIGHT, pygame.K_d):
                self.v6_lo_idx = (self.v6_lo_idx + 1) % len(items)
                return
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.v6_equip_selected()
            return
        if k in (pygame.K_TAB, pygame.K_ESCAPE):
            self.v6_close_loadout()
            return
        if k in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            step = 1 if k in (pygame.K_RIGHT, pygame.K_d) else -1
            self.v6_lo_cat = (self.v6_lo_cat + step) % 4
            self.v6_lo_idx = self.v6_equipped_index(self.v6_lo_cat)
            return
        if pygame.K_1 <= k <= pygame.K_4:
            self.v6_lo_cat = k - pygame.K_1
            self.v6_lo_idx = self.v6_equipped_index(self.v6_lo_cat)
            return
        items = self.v6_items(self.v6_lo_cat)
        if k in (pygame.K_UP, pygame.K_w):
            self.v6_lo_idx = (self.v6_lo_idx - 1) % len(items)
            return
        if k in (pygame.K_DOWN, pygame.K_s):
            self.v6_lo_idx = (self.v6_lo_idx + 1) % len(items)
            return
        if k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.v6_equip_selected()

    def v6_equip_selected(self):
        cat = self.v6_lo_cat
        items = self.v6_items(cat)
        if not items:
            return
        self.v6_lo_idx = max(0, min(self.v6_lo_idx, len(items) - 1))
        item = items[self.v6_lo_idx]
        name = self.v6_item_name(cat, item)
        if self.v6_item_locked(cat, item):
            self.v6_lo_msg = ("LOCKED: buy %s in the shop first." % name, _v5_now() + 2.5)
            return
        ld = self.v6_get_loadout()
        if cat <= 1:
            ld[("primary", "secondary")[cat]] = item
            self.v6_equip_gun(item, remember=False)
        else:
            ld["melee" if cat == 2 else "utility"] = item
        _s3_save_profile(self)
        self.v6_lo_msg = ("EQUIPPED: " + name, _v5_now() + 2.0)
        self.s3_message = "EQUIPPED: " + name
        self.s3_message_until = _s3_time.time() + 2
        if self.v6_lo_sequential:
            if cat < 3:
                self.v6_lo_cat = cat + 1
                self.v6_lo_idx = self.v6_equipped_index(self.v6_lo_cat)
                self.v6_lo_msg = ("SELECT " + V6_SLOT_NAMES[self.v6_lo_cat],
                                  _v5_now() + 2.0)
            else:
                map_idx = self.v6_lo_map
                self.v6_lo_sequential = False
                prof = self.s3_profile
                prof["matches"] = int(prof.get("matches", 0) or 0) + 1
                _s3_save_profile(self)
                self.start_map(map_idx)

    def v6_detail_lines(self, cat, item):
        lines = []
        if cat <= 1:
            meta = V6_GUN_META[item]
            w = S3_WEAPONS[item]
            lines.append(("SLOT: " + V6_SLOT_NAMES[cat], CYAN))
            lines.append(("ID: " + meta["id"], GREY))
            lines.append(("DAMAGE %g   HEAD x1.5   MAG %d/%d"
                          % (w["damage"], w["mag"], w["reserve"]), WHITE))
            lines.append(("FIRE %.2fs   RELOAD %.1fs   SPREAD %.3f"
                          % (w["cooldown"], w["reload"], w["spread"]), WHITE))
            if not self.v6_gun_owned(item):
                lines.append(("LOCKED: buy it in the shop first.", RED))
        elif cat == 2:
            m = V6_MELEE[item]
            lines.append(("SLOT: MELEE", CYAN))
            lines.append(("ID: " + m["id"], GREY))
            lines.append(("DAMAGE %d   HEAD x%.2f   COOLDOWN %.2fs"
                          % (m["damage"], m["head"], m["cooldown"]), WHITE))
            targets = "ALL" if m["targets"] >= 99 else str(m["targets"])
            lines.append(("REACH %d px   ARC %d deg   TARGETS %s"
                          % (m["range"], m["arc"], targets), WHITE))
            if m.get("lunge"):
                lines.append(("LUNGE %d px per swing" % m["lunge"], WHITE))
        else:
            u = V6_UTILS[item]
            lines.append(("SLOT: UTILITY", CYAN))
            lines.append(("ID: " + u["id"], GREY))
            lines.append(("COOLDOWN %.0fs" % u["cooldown"], WHITE))
            if "damage" in u:
                lines.append(("BLAST %d dmg   RADIUS %d px   FUSE %.1fs"
                              % (u["damage"], u["radius"], u["fuse"]), WHITE))
        lines.append(("", WHITE))
        ability = (V6_GUN_META[item]["ability"] if cat <= 1 else
                   (V6_MELEE[item]["ability"] if cat == 2 else V6_UTILS[item]["ability"]))
        for ln in _v6_wrap(ability, 458, measure=lambda t: self.font.size(t)[0]):
            lines.append((ln, (200, 210, 220)))
        lines.append(("", WHITE))
        lines.append(("C strike   X use   V swap   Z cycle melee", GREY))
        return lines

    def v6_draw_loadout(self):
        self.v6_ensure()
        self.v7_click_actions = []
        s = self.screen
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 185))
        s.blit(dim, (0, 0))
        panel = pygame.Rect(130, 54, 1020, 612)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((8, 12, 22, 245))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        if self.v6_lo_sequential:
            title = "DEPLOYMENT LOADOUT // %d/4" % (self.v6_lo_cat + 1)
            tag = "PRIMARY > SECONDARY > MELEE > UTILITY"
        else:
            title = "LOADOUT // FIELD SELECT"
            tag = "MATCH PAUSED  -  CLICK OR KEYBOARD"
        s.blit(self.med.render(title, True, CYAN), (panel.x + 24, panel.y + 16))
        img = self.font.render(tag, True, GREY)
        s.blit(img, (panel.right - 24 - img.get_width(), panel.y + 26))
        tabw = (panel.w - 48 - 30) // 4
        for i, name in enumerate(V6_SLOT_NAMES):
            r = pygame.Rect(panel.x + 24 + i * (tabw + 10), panel.y + 56, tabw, 34)
            sel = i == self.v6_lo_cat
            if not self.v6_lo_sequential:
                self.v7_button(r, pygame.K_1 + i)
            pygame.draw.rect(s, (16, 34, 52) if sel else (12, 18, 28), r, border_radius=4)
            pygame.draw.rect(s, CYAN if sel else (50, 65, 85), r, 2 if sel else 1, border_radius=4)
            text = "%d %s" % (i + 1, name)
            img = self.font.render(text, True, WHITE if sel else GREY)
            s.blit(img, img.get_rect(midleft=(r.x + 8, r.centery)))
        items = self.v6_items(self.v6_lo_cat)
        self.v6_lo_idx = max(0, min(self.v6_lo_idx, len(items) - 1))
        lx, ly, lw, rowh = panel.x + 24, panel.y + 112, 440, 36
        equipped = self.v6_equipped_value(self.v6_lo_cat)
        for j, item in enumerate(items):
            r = pygame.Rect(lx, ly + j * rowh, lw, rowh - 4)
            def item_click(pick=j):
                self.v6_lo_idx = pick
                self.v7_press(pygame.K_RETURN)
            self.v7_click_actions.append((r, item_click))
            sel = j == self.v6_lo_idx
            locked = self.v6_item_locked(self.v6_lo_cat, item)
            if sel:
                pygame.draw.rect(s, (20, 44, 64), r, border_radius=3)
                pygame.draw.rect(s, CYAN, r, 1, border_radius=3)
            label = ("> " if sel else "  ") + self.v6_item_name(self.v6_lo_cat, item)
            col = GREY if locked else (WHITE if sel else (200, 210, 220))
            s.blit(self.font.render(label, True, col), (r.x + 10, r.centery - 9))
            marks = []
            if item == equipped:
                marks.append("EQUIPPED")
            if locked:
                marks.append("LOCKED")
            if marks:
                mcol = RED if locked else YELLOW
                img = self.font.render("  ".join(marks), True, mcol)
                s.blit(img, (r.right - 10 - img.get_width(), r.centery - 9))
        dx, dy = panel.x + 490, panel.y + 112
        dw = panel.w - 490 - 24
        det = pygame.Rect(dx, dy, dw, 330)
        pygame.draw.rect(s, (11, 17, 26), det, border_radius=4)
        pygame.draw.rect(s, (40, 60, 80), det, 1, border_radius=4)
        item = items[self.v6_lo_idx]
        s.blit(self.med.render(self.v6_item_name(self.v6_lo_cat, item), True, WHITE),
               (dx + 16, dy + 10))
        yy = dy + 48
        for ln, col in self.v6_detail_lines(self.v6_lo_cat, item):
            if ln:
                s.blit(self.font.render(ln, True, col), (dx + 16, yy))
            yy += 21
        msg, until = self.v6_lo_msg
        if msg and _v5_now() < until:
            s.blit(self.font.render(msg, True, YELLOW), (dx + 16, panel.bottom - 136))
        action = ("CONFIRM " + V6_SLOT_NAMES[self.v6_lo_cat]
                  if self.v6_lo_sequential else "EQUIP")
        self.v7_button(pygame.Rect(dx + 16, panel.bottom - 92, 190, 30),
                       pygame.K_RETURN, label=action)
        self.v7_button(pygame.Rect(panel.right - 120, panel.y + 8, 96, 28), pygame.K_ESCAPE)
        foot = ("UP/DOWN choose   ENTER confirm   ESC back to vote"
                if self.v6_lo_sequential else
                "CLICK slot/item to equip   TAB/ESC close")
        s.blit(self.font.render(foot, True, GREY), (panel.x + 24, panel.bottom - 36))

    # ----- per-frame update ------------------------------------------------ #
    def v6_update(self, dt):
        self.v6_ensure()
        boost = (self.state == "play" and self.player.hp > 0
                 and self.v6_melee_id() == "chainsaw")
        saved_speed = self.cfg.get("speed", 260.0)
        if boost:
            self.cfg["speed"] = saved_speed * 1.35
        try:
            _v6_prev_update(self, dt)
        finally:
            if boost:
                self.cfg["speed"] = saved_speed
        if self.player.on_ground:
            self.v6_air_jump_used = False
        now = _v5_now()
        if self.v6_swing:
            self.v6_swing["t"] += dt / max(0.01, self.v6_swing["dur"])
            if self.v6_swing["t"] >= 1.0:
                self.v6_swing = None
        for s in self.v6_slashes:
            s[6] -= dt
        self.v6_slashes = [s for s in self.v6_slashes if s[6] > 0]
        for f in self.v6_feed:
            f[2] -= dt
        self.v6_feed = [f for f in self.v6_feed if f[2] > 0]
        for gh in self.v6_dash_ghosts:
            gh[2] -= dt
        self.v6_dash_ghosts = [gh for gh in self.v6_dash_ghosts if gh[2] > 0]
        for hd in self.v6_hit_dirs:
            hd[1] -= dt
        self.v6_hit_dirs = [hd for hd in self.v6_hit_dirs if hd[1] > 0]
        if self.state == "play" and now < self.v6_dash_until:
            self.v6_dash_ghosts.append([self.player.cx, self.player.rect.centery, 0.22, 0.22])
            self.v6_dash_ghosts = self.v6_dash_ghosts[-20:]
        if self.state != "play":
            return
        wave = int(getattr(self, "wave", 1))
        if wave != self.v6_wave_seen:
            self.v6_wave_seen = wave
            if wave > 1:
                self.score += 50
                self.v5_ensure()
                self.v5_banner = ("WAVE %d  +50" % wave, now + 2.0)
                self.float_text("WAVE %d" % wave,
                                (self.player.cx, self.player.rect.y - 44), CYAN)
        for f in list(self.v6_frags):
            f[4] -= dt
            f[3] += 1500.0 * dt
            nx = f[0] + f[2] * dt
            ny = f[1] + f[3] * dt
            for pl in self.platforms:
                if not pygame.Rect(int(nx) - 5, int(ny) - 5, 10, 10).colliderect(pl):
                    continue
                if pygame.Rect(int(nx) - 5, int(f[1]) - 5, 10, 10).colliderect(pl):
                    f[2] *= -0.45
                    nx = f[0]
                if pygame.Rect(int(f[0]) - 5, int(ny) - 5, 10, 10).colliderect(pl):
                    f[3] *= -0.35
                    ny = f[1]
            f[0] = max(0.0, min(float(self.world_w), nx))
            f[1] = max(0.0, min(float(self.world_h), ny))
            if f[4] <= 0:
                self.v6_frags.remove(f)
                self.v6_explode(f[0], f[1])
        for sh in list(self.v6_scare_shots):
            sh[4] -= dt
            sh[3] += 1350.0 * dt
            nx = sh[0] + sh[2] * dt
            ny = sh[1] + sh[3] * dt
            hit = None
            r = pygame.Rect(int(nx) - 4, int(ny) - 4, 8, 8)
            for pl in self.platforms:
                if r.colliderect(pl):
                    hit = (nx, min(ny, pl.top - 2))
                    break
            if hit is None:
                for e in self.enemies:
                    if e.hp > 0 and r.colliderect(e.rect):
                        hit = (e.rect.centerx, e.rect.bottom)
                        break
            if hit is None and (nx < 2 or nx > self.world_w - 2 or ny > self.world_h - 2):
                hit = (max(4.0, min(nx, self.world_w - 4.0)), min(ny, self.world_h - 2.0))
            if hit is not None or sh[4] <= 0:
                self.v6_scare_shots.remove(sh)
                px, py = hit if hit is not None else (sh[0], sh[1])
                self.v6_fires.append([px, py, 6.5, 0.15])
                self.v6_fires = self.v6_fires[-8:]
                self.burst((px, py), (255, 130, 40), 20, 240)
                self.shake = max(self.shake, 4)
        for fz in list(self.v6_fires):
            fz[2] -= dt
            fz[3] -= dt
            if fz[3] <= 0:
                fz[3] = 0.7
                for e in list(self.enemies):
                    if e.hp <= 0:
                        continue
                    nx = max(e.rect.left, min(fz[0], e.rect.right))
                    ny = max(e.rect.top, min(fz[1], e.rect.bottom))
                    if math.hypot(nx - fz[0], ny - fz[1]) <= 44:
                        self.v6_hurt_enemy(e, 45, False, "scare fire", explosive=True)
            if fz[2] <= 0:
                self.v6_fires.remove(fz)
        for c in list(self.v6_cans):
            c[4] -= dt
            c[3] += 1500.0 * dt
            nx = c[0] + c[2] * dt
            ny = c[1] + c[3] * dt
            for pl in self.platforms:
                if not pygame.Rect(int(nx) - 6, int(ny) - 6, 12, 12).colliderect(pl):
                    continue
                if pygame.Rect(int(nx) - 6, int(c[1]) - 6, 12, 12).colliderect(pl):
                    c[2] *= -0.55
                    nx = c[0]
                if pygame.Rect(int(c[0]) - 6, int(ny) - 6, 12, 12).colliderect(pl):
                    c[3] *= -0.45
                    ny = c[1]
            if nx < 6 or nx > self.world_w - 6:
                c[2] *= -0.6
                nx = c[0]
            if ny > self.world_h - 6:
                c[3] *= -0.4
                ny = c[1]
            c[0], c[1] = nx, ny
            cr = pygame.Rect(int(c[0]) - 8, int(c[1]) - 10, 16, 20)
            for e in list(self.enemies):
                if e.hp <= 0 or not cr.colliderect(e.rect):
                    continue
                key = id(e)
                if now < c[5].get(key, 0.0):
                    continue
                c[5][key] = now + 0.5
                self.v6_hurt_enemy(e, V6_MELEE["camest"]["damage"], False, "camest")
            if c[4] <= 0:
                self.v6_cans.remove(c)
        if self.v6_melee_id() == "chainsaw" and self.player.hp > 0 \
                and not self.chat.open and not self.console.open \
                and now >= self.v6_melee_cd:
            try:
                held = bool(pygame.key.get_pressed()[pygame.K_c])
            except (IndexError, TypeError, AttributeError):
                held = False
            if held:
                self.v6_melee_attack(quiet=True)

    # ----- drawing -------------------------------------------------------- #
    def v6_melee_surface(self, mid):
        if mid in self.v6_melee_cache:
            return self.v6_melee_cache[mid]
        spec = V6_MELEE.get(mid)
        if not spec or mid == "fists":
            self.v6_melee_cache[mid] = None
            return None
        w, h = spec["size"]
        spr = pygame.Surface((w, h), pygame.SRCALPHA)
        col = spec["color"]
        steel = (205, 215, 230)
        dark = (30, 34, 44)
        wood = (112, 74, 44)
        if mid == "knife":
            pygame.draw.rect(spr, dark, (1, 3, 9, 4))
            pygame.draw.polygon(spr, steel, [(10, 2), (24, 4), (27, 5), (24, 7), (10, 8)])
            pygame.draw.polygon(spr, col, [(10, 2), (24, 4), (27, 5), (24, 7), (10, 8)], 1)
        elif mid == "katana":
            pygame.draw.rect(spr, dark, (1, 4, 13, 3))
            for x in range(3, 14, 3):
                pygame.draw.line(spr, (190, 150, 60), (x, 4), (x, 6))
            pygame.draw.rect(spr, (210, 170, 70), (14, 2, 3, 7))
            pygame.draw.polygon(spr, steel, [(17, 4), (55, 3), (59, 5), (55, 7), (17, 6)])
            pygame.draw.line(spr, col, (17, 5), (57, 5), 1)
        elif mid == "axe":
            pygame.draw.rect(spr, wood, (2, 13, 30, 4))
            pygame.draw.polygon(spr, (150, 155, 165),
                                [(28, 2), (44, 6), (44, 24), (28, 28), (32, 15)])
            pygame.draw.polygon(spr, col, [(28, 2), (44, 6), (44, 24), (28, 28), (32, 15)], 1)
            pygame.draw.line(spr, col, (44, 6), (44, 24), 2)
        elif mid == "chainsaw":
            pygame.draw.rect(spr, (78, 82, 92), (4, 4, 22, 11), border_radius=2)
            pygame.draw.rect(spr, (255, 140, 60), (1, 3, 5, 13), border_radius=1)
            pygame.draw.rect(spr, (46, 50, 58), (26, 6, 14, 6))
            for x in range(26, 40, 4):
                pygame.draw.polygon(spr, steel, [(x, 6), (x + 2, 2), (x + 4, 6)])
            pygame.draw.circle(spr, col, (10, 9), 2)
        elif mid == "scythe":
            pygame.draw.line(spr, wood, (3, 25), (52, 10), 4)
            pygame.draw.line(spr, (60, 40, 30), (3, 25), (52, 10), 1)
            pygame.draw.polygon(spr, (225, 220, 240),
                                [(49, 12), (58, 2), (70, 5), (63, 10), (53, 16)])
            pygame.draw.polygon(spr, col,
                                [(49, 12), (58, 2), (70, 5), (63, 10), (53, 16)], 1)
            pygame.draw.circle(spr, col, (50, 11), 2)
        elif mid == "camest":
            pygame.draw.rect(spr, (64, 112, 66), (3, 3, 10, 16), border_radius=2)
            pygame.draw.rect(spr, (190, 225, 150), (3, 3, 10, 16), 1, border_radius=2)
            pygame.draw.rect(spr, (232, 240, 205), (4, 7, 8, 5))
            pygame.draw.ellipse(spr, (170, 200, 140), (3, 0, 10, 5))
        self.v6_melee_cache[mid] = spr
        return spr

    def v6_melee_rot(self, mid, spr, ang):
        deg = (int(round(math.degrees(ang))) // 4 * 4) % 360
        key = (mid, deg)
        rot = self.v6_melee_rot_cache.get(key)
        if rot is None:
            rot = pygame.transform.rotate(spr, -deg)
            self.v6_melee_rot_cache[key] = rot
        return rot

    def v6_draw_back(self, cx, cy):
        if self.state != "play" or self.player.hp <= 0 or self.v6_swing:
            return
        mid = self.v6_melee_id()
        spr = self.v6_melee_surface(mid)
        if spr is None:
            return
        ang = self.aim_angle()
        pivot = self.gun_origin()
        ps = (pivot[0] - cx, pivot[1] - cy)
        back = (-math.cos(ang), -math.sin(ang))
        pos = (ps[0] + back[0] * 18, ps[1] + back[1] * 8 - 8)
        rot = self.v6_melee_rot(mid, spr, ang + math.radians(135)).copy()
        rot.set_alpha(200)
        self.screen.blit(rot, rot.get_rect(center=pos))

    def v6_draw_fx(self, cx, cy):
        self.v6_ensure()
        sw = self.v6_swing
        if sw:
            m = V6_MELEE[sw["id"]]
            spr = self.v6_melee_surface(sw["id"])
            p = max(0.0, min(1.0, sw["t"]))
            half = math.radians(m["arc"]) / 2.0
            ang = sw["ang"] - half + 2.0 * half * p
            pivot = self.gun_origin()
            ps = (pivot[0] - cx, pivot[1] - cy)
            d = (math.cos(ang), math.sin(ang))
            if spr is not None:
                rot = self.v6_melee_rot(sw["id"], spr, ang).copy()
                rot.set_alpha(int(255 - 90 * p))
                reach = spr.get_width() * 0.32
                center = (ps[0] + d[0] * (10 + reach), ps[1] + d[1] * (10 + reach))
                self.screen.blit(rot, rot.get_rect(center=center))
            else:
                hand = (int(ps[0] + d[0] * (m["range"] * 0.55)),
                        int(ps[1] + d[1] * (m["range"] * 0.55)))
                pygame.draw.circle(self.screen, m["color"], hand, 5, 2)
        if self.v6_frags:
            for f in self.v6_frags:
                sx, sy = int(f[0] - cx), int(f[1] - cy)
                if -30 < sx < W + 30 and -30 < sy < H + 30:
                    pygame.draw.circle(self.screen, (40, 52, 40), (sx, sy), 6)
                    pygame.draw.circle(self.screen, (120, 150, 90), (sx, sy), 6, 1)
                    blink = int(f[4] * 8) % 2 == 0
                    pygame.draw.circle(self.screen, (255, 70, 60) if blink else (120, 40, 40),
                                       (sx, sy - 6), 2)
        if self.v6_scare_shots:
            for sh in self.v6_scare_shots:
                sx, sy = int(sh[0] - cx), int(sh[1] - cy)
                if -20 < sx < W + 20 and -20 < sy < H + 20:
                    pygame.draw.circle(self.screen, (255, 150, 50), (sx, sy), 4)
                    pygame.draw.circle(self.screen, (255, 240, 180), (sx, sy), 2)
        if self.v6_fires:
            t = _v5_now()
            for fz in self.v6_fires:
                sx, sy = int(fz[0] - cx), int(fz[1] - cy)
                if not (-80 < sx < W + 80 and -80 < sy < H + 80):
                    continue
                flick = 0.75 + 0.25 * math.sin(t * 17.0 + fz[0] * 0.15)
                rr = max(18, int(44 * flick))
                flame = pygame.Surface((rr * 2, rr * 2), pygame.SRCALPHA)
                fade = max(0.35, min(1.0, fz[2] / 6.5))
                pygame.draw.circle(flame, (255, 90, 20, int(70 * fade)), (rr, rr), rr)
                pygame.draw.circle(flame, (255, 160, 40, int(90 * fade)), (rr, rr), int(rr * 0.66))
                pygame.draw.circle(flame, (255, 230, 120, int(120 * fade)), (rr, rr), int(rr * 0.32))
                self.screen.blit(flame, (sx - rr, sy - rr))
        if self.v6_cans:
            tt = _v5_now()
            for c in self.v6_cans:
                sx, sy = int(c[0] - cx), int(c[1] - cy)
                if not (-30 < sx < W + 30 and -30 < sy < H + 30):
                    continue
                pygame.draw.rect(self.screen, (64, 112, 66), (sx - 7, sy - 10, 14, 20), border_radius=3)
                pygame.draw.rect(self.screen, (190, 225, 150), (sx - 7, sy - 10, 14, 20), 1, border_radius=3)
                pygame.draw.rect(self.screen, (232, 240, 205), (sx - 5, sy - 5, 10, 6))
                if int(tt * 6) % 2 == 0:
                    pygame.draw.circle(self.screen, (255, 230, 120), (sx + 7, sy - 9), 2)
        if not self.v6_slashes and not self.v6_dash_ghosts:
            return
        fx = self.v6_fx
        fx.fill((0, 0, 0, 0))
        for gx, gy, life, total in self.v6_dash_ghosts:
            alpha = int(95 * max(0.0, min(1.0, life / max(0.001, total))))
            if alpha > 0:
                r = pygame.Rect(int(gx - cx - 13), int(gy - cy - 23), 26, 46)
                pygame.draw.rect(fx, (120, 220, 255, alpha), r, 2, border_radius=4)
        for sx, sy, ang, half, reach, color, life, total in self.v6_slashes:
            frac = max(0.0, min(1.0, life / max(0.001, total)))
            for k, rr in enumerate((0.6, 0.82, 1.0)):
                radius = reach * rr
                pts = []
                for i in range(13):
                    a = ang - half + (2.0 * half) * (i / 12.0)
                    pts.append((sx + math.cos(a) * radius - cx,
                                sy + math.sin(a) * radius - cy))
                alpha = int((180 - 55 * k) * frac)
                if alpha > 0:
                    pygame.draw.lines(fx, (*color, alpha), False, pts, 3 if k < 2 else 4)
        self.screen.blit(fx, (0, 0))

    # ----- HUD, events, map start ----------------------------------------- #
    def v6_draw_hud(self):
        _v6_prev_hud(self)
        self.v6_ensure()
        if self.state != "play":
            return
        ld = self.v6_get_loadout()
        now = _v5_now()
        active = int(getattr(self, "s3_weapon", 0))
        marks = []
        for slot in ("primary", "secondary"):
            marks.append(">" if active == ld[slot] else " ")
        ml = V6_MELEE[ld["melee"]]
        ut = V6_UTILS[ld["utility"]]
        ml_left = max(0.0, self.v6_melee_cd - now)
        ut_left = max(0.0, self.v6_util_ready.get(ld["utility"], 0.0) - now)
        line1 = "%s P  %-14s  %s S  %s" % (
            marks[0], S3_WEAPONS[ld["primary"]]["name"],
            marks[1], S3_WEAPONS[ld["secondary"]]["name"])
        line2 = "M  %-14s %-7s U  %s %s" % (
            ml["name"], "READY" if ml_left <= 0 else "%.1fs" % ml_left,
            ut["name"], "READY" if ut_left <= 0 else "%ds" % int(ut_left + 0.999))
        self.screen.blit(self.font.render(line1, True, GREY), (20, 180))
        self.screen.blit(self.font.render(line2, True, GREY), (20, 202))
        dash_left = max(0.0, self.v6_dash_cd - now)
        status = "G DASH %s" % ("READY" if dash_left <= 0 else "%.1fs" % dash_left)
        if self.v6_streak >= 2:
            status += "    STREAK x%d" % self.v6_streak
        self.screen.blit(self.font.render(status, True, GREY), (20, 224))
        self.screen.blit(self.font.render(
            "1 primary   2 secondary   TAB loadout   V swap   Z melee   C strike   X utility   G dash (WASD)   SPACE wall jump",
            True, (90, 105, 120)), (20, 246))
        fy = 160
        for text, col, ttl in reversed(self.v6_feed):
            img = self.font.render(text, True, col)
            if ttl < 0.8:
                img.set_alpha(max(0, int(255 * (ttl / 0.8))))
            self.screen.blit(img, (W - 20 - img.get_width(), fy))
            fy += 20
        if self.v6_hit_dirs:
            px = self.player.cx - self.cam[0]
            py = self.player.rect.centery - self.cam[1]
            for ang, life, total in self.v6_hit_dirs:
                frac = max(0.0, min(1.0, life / max(0.001, total)))
                col = (255, int(60 + 120 * frac), int(60 + 80 * frac))
                pts = []
                span = math.radians(26)
                for i in range(9):
                    a = ang - span + 2.0 * span * (i / 8.0)
                    pts.append((px + math.cos(a) * 58, py + math.sin(a) * 58))
                pygame.draw.lines(self.screen, col, False, pts, 2 + int(3 * frac))

    def v6_event(self, ev):
        self.v6_ensure()
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
            return _v6_prev_event(self, ev)
        if ev.type == pygame.KEYDOWN and not self.chat.open and not self.console.open:
            if self.state == "loadout":
                self.v6_loadout_key(ev)
                return
            if self.state == "play":
                if ev.key in (pygame.K_SPACE, pygame.K_w, pygame.K_UP) \
                        and self.v6_melee_id() == "fists" and self.player.hp > 0 \
                        and not self.player.on_ground and not self.v6_air_jump_used:
                    self.v6_air_jump_used = True
                    self.player.vy = min(self.player.vy, -self.cfg.get("jump", 650.0) * 0.92)
                    self.burst(self.player.rect.midbottom, (240, 240, 245), 8, 140)
                    self.float_text("DOUBLE JUMP",
                                    (self.player.cx, self.player.rect.y - 22), (240, 240, 245))
                    return
                if ev.key == pygame.K_TAB:
                    self.v6_open_loadout()
                    return
                if ev.key == pygame.K_v:
                    self.v6_swap()
                    return
                if ev.key == pygame.K_z:
                    self.v6_cycle_melee()
                    return
                if ev.key == pygame.K_c:
                    self.v6_melee_attack()
                    return
                if ev.key == pygame.K_x:
                    self.v6_use_utility()
                    return
                if ev.key == pygame.K_g:
                    self.v6_dash()
                    return
                if ev.key == pygame.K_0:
                    if self.v6_equip_gun(9):
                        self.float_text("SCARE GUN", (self.player.cx, self.player.rect.y - 26),
                                        S3_WEAPONS[9]["color"])
                    return
                if ev.key in (pygame.K_1, pygame.K_2):
                    ld = self.v6_get_loadout()
                    target = ld["primary"] if ev.key == pygame.K_1 else ld["secondary"]
                    if self.v6_equip_gun(target, remember=False):
                        self.s3_message = "SLOT: " + S3_WEAPONS[target]["name"]
                        self.s3_message_until = _s3_time.time() + 2
                    return
                if pygame.K_3 <= ev.key <= pygame.K_9:
                    _v6_prev_event(self, ev)
                    return
        return _v6_prev_event(self, ev)

    def v6_start_map(self, idx):
        _v6_prev_start_map(self, idx)
        self.v6_ensure()
        self.v6_melee_cd = 0.0
        self.v6_swing = None
        self.v6_slashes = []
        self.v6_frags = []
        self.v6_scare_shots = []
        self.v6_fires = []
        self.v6_cans = []
        self.v6_util_ready = {"medkit": 0.0, "frag": 0.0}
        self.v6_air_jump_used = False
        self.v6_deflect_until = 0.0
        self.v6_streak = 0
        self.v6_feed = []
        self.v6_dash_cd = 0.0
        self.v6_dash_until = 0.0
        self.v6_dash_ghosts = []
        self.v6_hit_dirs = []
        self.v6_wave_seen = int(getattr(self, "wave", 1))
        self.v6_equip_gun(self.v6_get_loadout()["primary"], remember=False)


# Install V6 as the newest layer (after V5).
for _v6_name, _v6_fn in list(vars(V6Features).items()):
    if callable(_v6_fn) and (_v6_name.startswith("v6_") or _v6_name.startswith("_v6_")):
        setattr(Game, _v6_name, _v6_fn)

Game.handle_event = V6Features.v6_event
Game.update = V6Features.v6_update
Game.draw_hud = V6Features.v6_draw_hud
Game.start_map = V6Features.v6_start_map
Game.damage_player = V6Features.v6_damage_player
Game.shoot = V6Features.v6_shoot


# ============================================================================
# SNIPER//NET V7 - game modes (FFA / TDM / Gun Game / Duel), LAN player sync,
# local accounts, match report and the RIVALS-inspired movement/cosmetic layer.
# Keyboard only; no clickable buttons anywhere.
# ============================================================================
import hashlib

V7_MODES = [("ffa", "FREE FOR ALL"), ("tdm", "TEAM DEATHMATCH"),
            ("gun_game", "GUN GAME"), ("duel", "DUEL")]
V7_MODE_NAMES = dict(V7_MODES)
V7_PING_TYPES = [
    ("enemy", "ENEMY", (255, 105, 105)),
    ("damage", "TAKE DAMAGE", (255, 185, 90)),
    ("heal", "NEED HEAL", (130, 245, 185)),
    ("go", "GO", (130, 200, 255)),
]
V7_PING_NAMES = {key: label for key, label, _ in V7_PING_TYPES}
V7_PING_COLORS = {key: color for key, _, color in V7_PING_TYPES}
V7_PING_LIFE = 5.0
V7_PING_LIMIT = 4
V7_PING_CD = 1.2
V7_GUN_LADDER = [0, 1, 2, 3, 4, 6, 9, 5]
V7_PERKS = [("none", "No perk"), ("reload", "Quick Hands: -30% reload"),
            ("speed", "Sprinter: +8% move speed"), ("dash", "Dash Capacitor: -0.5s dash cooldown")]
V7_SKIN_COLORS = [None, (255, 210, 90), (120, 225, 255), (255, 100, 205)]
V7_SKIN_NAMES = ["Standard", "Gold", "Ice", "Neon Pink"]
V7_SNIPER_SKIN_NAMES = {7: "Redline", 8: "Toxic", 9: "Glacier", 10: "Spectre"}
V7_SNIPER_SKIN_ORDER = (7, 8, 9, 10)
# CC0 sniper base by Kay Lousberg; original variants are embedded for single-file live updates.
V7_SNIPER_SKIN_PNG = {
    7: (
        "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"
    ),
    8: (
        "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"
        "1gAAAABJRU5ErkJggg=="
    ),
    9: (
        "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"
    ),
    10: (
        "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"
        "AABJRU5ErkJggg=="
    ),
}
V7_MELEE_SKIN_ORDER = ["knife", "katana", "axe", "chainsaw", "scythe", "camest"]
V7_MELEE_SKIN_COST = 250
V7_MELEE_SKIN_TINT = {1: (255, 214, 120), 2: (140, 210, 255), 3: (255, 120, 215)}
V7_PITY_LIMIT = 10
V7_DAILY_DEAL_COUNT = 3
V7_DAILY_DEAL_OFF = 0.25
V7_MASTERY_STEP = 25
V7_MASTERY_COINS = 50
V7_BOUNTY_STREAK = 5
V7_BOUNTY_COINS = 15
V7_KILL_DASH_REFUND = 0.45
V7_LAN_K = 24
V7_LAN_CD = 30.0
V7_LAN_KILL_WINDOW = 6.0
V7_TDM_TARGET = 25
V7_TDM_COLORS = {"blue": (120, 180, 255), "red": (255, 120, 120)}
V7_PLACEMENTS = 5
V7_MEDALS = [
    ("first_blood", "FIRST BLOOD", "first kill of a match"),
    ("double", "DOUBLE KILL", "two kills in one match"),
    ("headhunter", "HEADHUNTER", "3 headshot kills in one match"),
    ("clutch", "CLUTCH", "a kill below 25 hp"),
]
V7_CAMO_STEP = 50
V7_CAMO_TIER = 4
V7_CAMO_COLOR = (105, 160, 95)
V7_CAMO_GOLD = 100
V7_CAMO_DIAMOND = 200
V7_CAMO_GOLD_COLOR = (235, 190, 85)
V7_CAMO_DIAMOND_COLOR = (150, 220, 255)
V7_CAMO_NAMES = {4: "Camo", 5: "Gold Camo", 6: "Diamond Camo"}
V7_PRESTIGE_LEVEL = 50
V7_PRESTIGE_COINS = 500
V7_PRESTIGE_FINISHES = [
    (0, "AURUM", 1, (235, 190, 85)),
    (1, "VOID", 2, (175, 100, 235)),
    (2, "CHAMPION", 3, (245, 235, 205)),
]
V7_PRESTIGE_COLORS = {idx: col for idx, _name, _cost, col in V7_PRESTIGE_FINISHES}
V7_COURSE_STAGES = (3, 4, 5)
V7_COURSE_LIMIT = 45.0
V7_COURSE_HIT = 38.0
V7_COURSE_HEAD = 13.0
V7_ELITE_EVERY = 5
V7_ELITE_TYPES = ("BULWARK", "DEADEYE")
V7_ELITE_COLORS = {"BULWARK": (255, 170, 70), "DEADEYE": (255, 95, 190)}
V7_PRESET_COUNT = 3
V7_HISTORY_LIMIT = 8
V7_MAP_MEDALS = ("NONE", "BRONZE", "SILVER", "GOLD")
V7_MAP_MEDAL_COLORS = {
    0: (120, 130, 145), 1: (205, 127, 50),
    2: (190, 200, 215), 3: (255, 210, 90),
}
V7_MAP_SILVER_SCORE = 1000
V7_MAP_GOLD_SCORE = 2500
V7_MAP_SILVER_WAVE = 3
V7_MAP_GOLD_WAVE = 5
V7_CONTRACT_POOL = [
    ("kills", 10, "eliminate 10 hostiles", 120),
    ("headshots", 5, "land 5 headshot kills", 150),
    ("melee", 3, "get 3 melee kills", 120),
    ("fire", 2, "kill 2 enemies with fire", 150),
    ("kills", 15, "eliminate 15 hostiles", 180),
]
V7_CONTRACT_SET_COINS = 100
V7_CONTRACT_SET_XP = 500
MELEE_SOURCES = ("fists", "knife", "katana", "axe", "chainsaw", "scythe", "camest")
V7_DIR = os.path.dirname(os.path.abspath(__file__))
V7_GUEST_SAVE = S3_SAVE_FILE
V7_ACCOUNTS_FILE = os.path.join(V7_DIR, "accounts.json")
V7_ACCOUNT_DIR = os.path.join(V7_DIR, "accounts")
V7_XHAIR_FILE = os.path.join(V7_DIR, "crosshair.json")
V7_XHAIR_PRESETS = ["Dot", "Cross", "Long Cross", "Circle Dot", "Ring",
                    "Diamond", "Brackets", "Chevron", "X-Mark", "Plus Dot"]
V7_XHAIR_COLORS = [("white", (235, 245, 250)), ("cyan", (110, 225, 255)),
                   ("green", (130, 255, 150)), ("yellow", (255, 220, 90)),
                   ("orange", (255, 170, 80)), ("red", (255, 110, 110)),
                   ("pink", (255, 130, 220)), ("black", (8, 10, 12))]
V7_CLIP_DIR = os.path.join(V7_DIR, "clips")
V7_CLIP_KEEP = 60
V7_CLIP_FPS = 30.0
V7_CLIP_RATES = (0.5, 1.0, 2.0)
V7_ELO_START = 1000
V7_RANK_TIERS = [("BRONZE", 0), ("SILVER", 900), ("GOLD", 1100),
                 ("PLATINUM", 1300), ("DIAMOND", 1500), ("CHAMPION", 1700),
                 ("ELITE", 2000)]
V7_RANK_COLORS = {"BRONZE": (205, 127, 50), "SILVER": (190, 200, 215),
                  "GOLD": (255, 210, 90), "PLATINUM": (120, 235, 220),
                  "DIAMOND": (130, 190, 255), "CHAMPION": (255, 120, 205),
                  "ELITE": (255, 90, 90)}
V7_BUILD = "2026.12.05-080500"
V7_PATCH_HISTORY = (
    {"build": "2026.12.05-080500", "version": "BATCH BW", "date": "2026-12-05",
     "notes": "Enriches the live API snapshot for 3D clients: player.weapon_name resolves the equipped weapon index to its catalog name and net.player_count reports the live roster size, so clients no longer need to join against the catalog themselves."},
    {"build": "2026.11.30-175500", "version": "BATCH BV", "date": "2026-11-30",
     "notes": "Adds public lookup routes GET /api/v1/weapons/<id> and GET /api/v1/maps/<index-or-name> so 3D clients can fetch a single weapon or map definition directly, with honest 404s for unknown ids."},
    {"build": "2026.11.30-174500", "version": "BATCH BU", "date": "2026-11-30",
     "notes": "Adds api token and api token new console commands so 3D clients can read or rotate the API token in-game. Rotation writes a fresh 0600 token file and immediately re-authenticates the running bridge without a restart."},
    {"build": "2026.11.30-173500", "version": "BATCH BT", "date": "2026-11-30",
     "notes": "Adds a token-gated real TMD probe to the game API: GET /api/v1/tmd?probe=1 runs the actual two-server status check and verified-helper inspection, so 3D clients see honest online/offline/helper state instead of config alone."},
    {"build": "2026.11.30-172500", "version": "BATCH BS", "date": "2026-11-30",
     "notes": "Adds an optional bind address to the in-game api on command, so a 3D client on another LAN device can connect with api on 8765 0.0.0.0 while the default remains loopback-only and token-authenticated."},
    {"build": "2026.11.30-171500", "version": "BATCH BR", "date": "2026-11-30",
     "notes": "Includes the local 3D-client game API module in the verified updater release manifest, so packaged and VS Code updates deliver sniper_net_api.py alongside the game with size and SHA-256 verification."},
    {"build": "2026.11.30-170500", "version": "BATCH BQ", "date": "2026-11-30",
     "notes": "Adds a local token-authenticated game API for external 3D clients. The console command api on|off|status exposes real catalog, account, save, patch, release, TMD config, and live match snapshots over HTTP JSON and Server-Sent Events without writing career progress."},
    {"build": "2026.11.30-161000", "version": "BATCH BP", "date": "2026-11-30",
     "notes": "Validates packaged-updater release versions and SHA-256 metadata before update checks or downloads. Missing identities and malformed checksums are rejected without touching the current game."},
    {"build": "2026.11.30-154000", "version": "BATCH BO", "date": "2026-11-30",
     "notes": "Caps packaged and VS Code release metadata reads at 256 KiB and requires JSON objects. Oversized, malformed, or non-object metadata is rejected before update processing."},
    {"build": "2026.11.30-145500", "version": "BATCH BN", "date": "2026-11-30",
     "notes": "Bounds packaged-updater downloads to 64 MiB and validates release size metadata before fetching. Oversized or invalid releases are rejected without replacing the current game."},
    {"build": "2026.11.30-140700", "version": "BATCH BM", "date": "2026-11-30",
     "notes": "Verifies installed TMD helpers against the configured SHA-256 before reporting USING HELPER. Tampered, oversized, or unverified helpers are treated as unavailable and repaired only when auto-install is enabled."},
    {"build": "2026.11.30-132600", "version": "BATCH BL", "date": "2026-11-30",
     "notes": "Hardens TMD helper installation with symlink-aware confined paths, unique staged downloads, flush and fsync, permission preservation, atomic replacement, and cleanup on failure. Failed helper writes keep the previous verified helper intact."},
    {"build": "2026.11.30-125200", "version": "BATCH BK", "date": "2026-11-30",
     "notes": "Hardens VS Code workspace updates with unique staged downloads, flush and fsync, permission preservation, atomic backups, and non-destructive rollback. Partial writes, failed backups, and failed swaps clean up temporary files while keeping the previous workspace recoverable."},
    {"build": "2026.11.30-124800", "version": "BATCH BJ", "date": "2026-11-30",
     "notes": "Makes packaged updater installs transactional with verified temporary downloads, flush and fsync, atomic backups, permission preservation, unique backup names, and cleanup on failure. Interrupted writes, failed backups, and failed swaps keep the current game intact."},
    {"build": "2026.11.30-123500", "version": "BATCH BI", "date": "2026-11-30",
     "notes": "Hardens the packaged updater and release server with atomic JSON writes, flush and fsync, permission preservation, temporary-file cleanup, and rollback on failure. Update configuration and release metadata now keep the previous valid file if a write is interrupted."},
    {"build": "2026.11.30-115500", "version": "BATCH BH", "date": "2026-11-30",
     "notes": "Adds validated rolling save backups, corrupt-save quarantine, and automatic recovery from the last valid career or account mirror. Interrupted or malformed saves no longer silently discard progress, and failed recovery blocks overwrites until the file is safe."},
    {"build": "2026.11.30-111500", "version": "BATCH BG", "date": "2026-11-30",
     "notes": "Hardens JSON persistence with same-directory temporary writes, flush and fsync, atomic replacement, permission preservation, and cleanup on failure. Career, account mirror, update, crosshair, and clip saves now keep the previous valid file if a write is interrupted."},
    {"build": "2026.11.30-073000", "version": "BATCH BF", "date": "2026-11-30",
     "notes": "Adds a live release dashboard with real file sizes and SHA-256 hashes, plus VS Code tasks that check, download, verify, back up, and atomically install workspace updates without manual copy/paste."},
    {"build": "2026.11.30-063500", "version": "BATCH BE", "date": "2026-11-30",
     "notes": "Adds fifteen runtime-only console hacks: adrenaline, regeneration, damage reduction, cooldown resets, blink, launch, vacuum, repel, blast, freeze, shock, execute, FFA time skip, and temporary ghost movement. Hack damage never awards career XP, kills, score, or save progress."},
    {"build": "2026.11.29-222000", "version": "BATCH BD", "date": "2026-11-29",
     "notes": "Adds configurable two-server TMD status polling, honest online/offline and helper labels, and checksum-verified helper installation. The packaged updater and game share the same TMD client without fabricating endpoints or downloads."},
    {"build": "2026.11.29-220500", "version": "BATCH BC", "date": "2026-11-29",
     "notes": "Adds explicit solo bot-operations and multiplayer session selection with distinct procedural backgrounds. Hosting or joining switches to multiplayer, and multiplayer matches require an active lobby."},
    {"build": "2026.11.29-211800", "version": "BATCH BB", "date": "2026-11-29",
     "notes": "Makes multiplayer Free For All host-authoritative. Validated PvP kills count once, all peers synchronize the host timer and standings, and only the host can declare the final winner."},
    {"build": "2026.11.29-211500", "version": "BATCH BA", "date": "2026-11-29",
     "notes": "Adds three console hacks: rapid fire, temporary shield, and instant refill. Rapid fire scales every firearm cooldown, shield uses the existing overshield system, and refill restores the magazine and reserve without touching saves."},
    {"build": "2026.11.29-210000", "version": "BATCH AZ", "date": "2026-11-29",
     "notes": "Adds the in-game patch-notes screen with current release details and recent batch history. Open it from the main menu with F11."},
    {"build": "2026.11.29-205300", "version": "BATCH AY", "date": "2026-11-29",
     "notes": "Adds Permafrost as a primary weapon with exactly 22.5 body damage, a 30-round magazine, deployment-loadout support, and key 1 slot use."},
    {"build": "2026.11.29-204500", "version": "BATCH AX", "date": "2026-11-29",
     "notes": "Adds sequential primary, secondary, melee, and utility selection after map voting. Each confirmation auto-advances and the final choice starts the voted map."},
    {"build": "2026.11.29-203300", "version": "BATCH AW", "date": "2026-11-29",
     "notes": "Adds five-minute Free For All rounds with a live timer, highest-kills leader, death respawns that preserve the map and score, and same-map report restarts."},
)
V7_FFA_SECONDS = 300
V7_SESSION_SOLO = "solo"
V7_SESSION_MULTI = "multi"
V7_SESSION_DISABLE = "disable"
V7_SESSION_THEMES = {
    V7_SESSION_SOLO: {"accent": (80, 235, 210), "secondary": (35, 120, 130),
                      "label": "SOLO // BOT OPS"},
    V7_SESSION_MULTI: {"accent": (255, 125, 205), "secondary": (120, 70, 180),
                       "label": "MULTIPLAYER // SQUAD LINK"},
    V7_SESSION_DISABLE:{"accent": (200, 200, 200), "secondary": (100, 100, 100),
                        "label": "DISABLED // NO NETWORK"},
}
V7_DAILY_STREAK_BASE = 50
V7_DAILY_STREAK_MAX = 250
V7_LEADERBOARD_SORTS = (("elo", "ELO"), ("level", "LEVEL"), ("kills", "KILLS"),
                        ("accuracy", "ACC"))
V7_ACHIEVEMENTS = (
    ("first_blood", "FIRST BLOOD", "kills", 25, 100, "Eliminate 25 hostiles"),
    ("deadeye", "DEADEYE", "headshots", 50, 200, "Land 50 headshot kills"),
    ("veteran", "VETERAN", "matches", 25, 250, "Complete 25 matches"),
    ("victor", "VICTOR", "wins", 10, 300, "Win 10 matches"),
    ("relentless", "RELENTLESS", "best_streak", 10, 250, "Reach a 10-kill streak"),
    ("explorer", "EXPLORER", "maps", 3, 150, "Play 3 different maps"),
    ("arsenal", "ARSENAL", "mastery", 5, 200, "Earn mastery on 5 weapons"),
    ("multitasker", "MULTITASKER", "modes", 3, 200, "Play 3 different modes"),
    ("elite", "ELITE", "level", 10, 400, "Reach account level 10"),
    ("centurion", "CENTURION", "kills", 100, 500, "Eliminate 100 hostiles"),
)
V7_UPDATE_DIR = os.path.join(V7_DIR, "updates")
V7_UPDATE_CFG = os.path.join(V7_UPDATE_DIR, "updater.json")
V7_UPDATE_TICK = 90.0
V7_TMD_DIR = os.path.join(V7_DIR, "updater")
V7_TMD_CFG = os.path.join(V7_TMD_DIR, "tmd_config.json")
V7_TMD_TICK = 45.0
V7_HACK_SPEED_MULT = 1.6
V7_HACK_REGEN_RATE = 15.0
V7_HACK_AEGIS_MULT = 0.5
V7_HACK_BLAST_RADIUS = 420.0
V7_SEASON = "S4"
V7_SEASON_SOFT = 0.5
V7_RANKUP_COINS = {"SILVER": 800, "GOLD": 3000, "PLATINUM": 6000,
                   "DIAMOND": 8000, "CHAMPION": 10000, "ELITE": 12000,
                   "tryhard": 15000}


def _v7_rank_name(elo):
    name = "BRONZE"
    for tier, floor in V7_RANK_TIERS:
        if elo >= floor:
            name = tier
    return name


def _v7_rank_color(elo):
    return V7_RANK_COLORS.get(_v7_rank_name(elo), (200, 200, 200))


def _v7_level(xp):
    return 1 + max(0, int(xp or 0)) // 100

_v7_prev_event = Game.handle_event
_v7_prev_update = Game.update
_v7_prev_hud = Game.draw_hud
_v7_prev_menu = Game.draw_menu
_v7_prev_start = Game.start_map
_v7_prev_reset = Game.reset
_v7_prev_damage = Game.damage_player
_v7_prev_shoot = Game.shoot
_v7_prev_cast = Game.cast
_v7_prev_spawn_wave = Game.spawn_wave
_v7_prev_reload = Game.reload
_v7_prev_dash = Game.v6_dash
_v7_prev_melee_surface = Game.v6_melee_surface
_v7_prev_shopdraw = _s3_draw_extra
_v7_prev_kill = Game.v6_register_kill
_v7_prev_fx = Game.v6_draw_fx
_v7_prev_gun = Game.v5_current_gun
_v7_prev_hurt = Game.v6_hurt_enemy
_v7_prev_hitmarker = Game.v5_draw_hitmarker
_v7_prev_poll = Game.poll_net
_v7_prev_host_handle = Net._host_handle
_v7_prev_cmd_host = Game.cmd_host
_v7_prev_cmd_join = Game.cmd_join
_v7_prev_loadout_key = Game.v6_loadout_key
_v7_prev_loadout_draw = Game.v6_draw_loadout


V7_DB_FILE = os.path.join(V7_DIR, "accounts.db")
_v7_db_ready = False


def _v7_db():
    global _v7_db_ready
    os.makedirs(V7_DIR, exist_ok=True)
    con = sqlite3.connect(V7_DB_FILE, timeout=5)
    con.execute("""CREATE TABLE IF NOT EXISTS accounts(
        name TEXT PRIMARY KEY, salt TEXT NOT NULL, hash TEXT NOT NULL,
        created TEXT NOT NULL, profile TEXT NOT NULL)""")
    con.execute("CREATE TABLE IF NOT EXISTS meta("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('last', '')")
    if not _v7_db_ready:
        _v7_db_ready = True
        if os.path.isfile(V7_ACCOUNTS_FILE):
            # old json account list is superseded by the db; keep it as a backup
            bak = V7_ACCOUNTS_FILE + ".pre-sqlite.bak"
            n = 1
            while os.path.exists(bak):
                bak = V7_ACCOUNTS_FILE + ".pre-sqlite.%d.bak" % n
                n += 1
            try:
                os.replace(V7_ACCOUNTS_FILE, bak)
            except OSError:
                pass
    return con


def _v7_db_set_last(name):
    try:
        con = _v7_db()
        try:
            con.execute("UPDATE meta SET value=? WHERE key='last'", (name,))
            con.commit()
        finally:
            con.close()
        return True
    except (sqlite3.Error, OSError):
        return False


def _v7_db_last():
    try:
        con = _v7_db()
        try:
            row = con.execute("SELECT value FROM meta WHERE key='last'").fetchone()
        finally:
            con.close()
        return row[0] if row else ""
    except (sqlite3.Error, OSError):
        return ""


def _v7_db_account(name):
    try:
        con = _v7_db()
        try:
            row = con.execute("SELECT salt, hash, profile FROM accounts WHERE name=?",
                              (name,)).fetchone()
        finally:
            con.close()
        if not row:
            return None
        try:
            prof = json.loads(row[2]) if row[2] else {}
        except ValueError:
            prof = {}
        return {"salt": row[0], "hash": row[1],
                "profile": prof if isinstance(prof, dict) else {}}
    except (sqlite3.Error, OSError):
        return None


def _v7_db_upsert(name, salt, digest, prof):
    try:
        con = _v7_db()
        try:
            con.execute("INSERT INTO accounts(name, salt, hash, created, profile) "
                        "VALUES(?,?,?,?,?)",
                        (name, salt, digest,
                         datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         json.dumps(prof)))
            con.execute("UPDATE meta SET value=? WHERE key='last'", (name,))
            con.commit()
            return True
        finally:
            con.close()
    except (sqlite3.Error, OSError, TypeError):
        return False


def _v7_db_delete(name):
    try:
        con = _v7_db()
        try:
            con.execute("DELETE FROM accounts WHERE name=?", (name,))
            con.commit()
        finally:
            con.close()
        return True
    except (sqlite3.Error, OSError):
        return False


def _v7_profile_db_save(name, prof):
    if not name:
        return False
    try:
        con = _v7_db()
        try:
            con.execute("UPDATE accounts SET profile=? WHERE name=?",
                        (json.dumps(prof), name))
            con.commit()
        finally:
            con.close()
        return True
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return False


def _v7_account_exists(name):
    return _v7_db_account(name) is not None


def _v7_mirror_path(name):
    info = _v7_db_account(name) or {}
    return os.path.join(V7_ACCOUNT_DIR, "acc_%s.json" % (info.get("hash") or "account")[:10])


def _v7_mirror_write(name, prof):
    try:
        _s3_atomic_write_json(_v7_mirror_path(name), prof, backup=True)
        return True
    except OSError:
        return False


def _v7_career_default():
    return {"kills": 0, "headshots": 0, "deaths": 0, "shots": 0, "hits": 0,
            "matches": 0, "wins": 0, "best_streak": 0, "playtime": 0,
            "win_streak": 0, "best_win_streak": 0, "modes": {}}


def _v7_map_default():
    return {"runs": 0, "clears": 0, "best_score": 0, "best_wave": 0,
            "best_time": None, "medal": 0}


def _v7_ensure_record_profile(prof):
    career = prof.setdefault("career", {})
    if not isinstance(career, dict):
        career = {}
        prof["career"] = career
    for key, value in _v7_career_default().items():
        if key == "modes":
            if not isinstance(career.get(key), dict):
                career[key] = {}
        else:
            career.setdefault(key, value)
    maps = prof.setdefault("map_stats", {})
    if not isinstance(maps, dict):
        maps = {}
        prof["map_stats"] = maps
    history = prof.setdefault("match_history", [])
    if not isinstance(history, list):
        prof["match_history"] = []


def _v7_default_account_profile():
    prof = _s3_default_profile()
    prof.update({"xp": 0, "coins": 0, "kills": 0, "matches": 0,
                 "elo": V7_ELO_START, "elo_peak": V7_ELO_START,
                 "ranked_matches": 0, "ranked_wins": 0, "elo_last": 0})
    prof.setdefault("inventory", [])
    prof.setdefault("unlocked", [])
    prof.setdefault("gun_skins", {})
    prof.setdefault("melee_skins", {})
    prof.setdefault("case_pity", 0)
    prof.setdefault("daily", {})
    prof.setdefault("mastery", {})
    prof.setdefault("presets", [None] * V7_PRESET_COUNT)
    prof.setdefault("camo_hs", {})
    prof.setdefault("camos", [])
    prof.setdefault("prestige", 0)
    prof.setdefault("prestige_tokens", 0)
    prof.setdefault("prestige_unlocks", [])
    prof.setdefault("prestige_finish", None)
    prof.setdefault("training_course", {"runs": 0, "completes": 0,
                                        "best_score": 0, "best_time": None})
    _v7_ensure_record_profile(prof)
    return prof


def _v7_account_record(prof):
    career = prof.get("career")
    if not isinstance(career, dict):
        career = {}
    xp = max(0, int(prof.get("xp", 0) or 0))
    elo = max(0, int(prof.get("elo", V7_ELO_START) or V7_ELO_START))
    shots = max(0, int(career.get("shots", 0) or 0))
    hits = max(0, int(career.get("hits", 0) or 0))
    accuracy = min(100.0, 100.0 * hits / shots) if shots else 0.0
    return {"elo": elo, "rank": _v7_rank_name(elo),
            "color": _v7_rank_color(elo), "peak": max(
                elo, int(prof.get("elo_peak", elo) or elo)),
            "level": _v7_level(xp), "xp": xp,
            "kills": max(0, int(career.get("kills", 0) or 0),
                         int(prof.get("kills", 0) or 0)),
            "wins": max(0, int(career.get("wins", 0) or 0),
                        int(prof.get("ranked_wins", 0) or 0)),
            "matches": max(0, int(career.get("matches", 0) or 0),
                           int(prof.get("ranked_matches", 0) or 0),
                           int(prof.get("matches", 0) or 0)),
            "shots": shots, "hits": hits, "accuracy": accuracy}


def _v7_accounts_read():
    data = {"accounts": {}, "last": _v7_db_last()}
    try:
        con = _v7_db()
        try:
            rows = con.execute("SELECT name, salt, hash FROM accounts "
                               "ORDER BY name").fetchall()
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        rows = []
    for name, salt, digest in rows:
        data["accounts"][name] = {
            "salt": salt, "hash": digest,
            "file": os.path.join("accounts", "acc_%s.json" % digest[:10])}
    return data


def _v7_accounts_write(data):
    ok = True
    for name, info in data.get("accounts", {}).items():
        if not _v7_account_exists(name):
            ok = _v7_db_upsert(name, info.get("salt", ""), info.get("hash", ""),
                               _v7_default_account_profile()) and ok
    last = data.get("last", "")
    if last:
        ok = _v7_db_set_last(last) and ok
    return ok


def _v7_hash(pin, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"),
                               bytes.fromhex(salt_hex), 60000).hex()


def _v7_net_teamscore_msg(self, by="", victim=""):
    scores = getattr(self, "_v7_team_scores", {"blue": 0, "red": 0})
    return {"t": "teamscore", "blue": int(scores.get("blue", 0)),
            "red": int(scores.get("red", 0)),
            "winner": getattr(self, "_v7_tdm_winner", ""),
            "by": str(by)[:16], "victim": str(victim)[:16]}


def _v7_net_ffa_rows(net):
    rows = []
    for raw_name, raw_kills in (getattr(net, "_v7_ffa_scores", {}) or {}).items():
        name = str(raw_name)[:16]
        if not name:
            continue
        try:
            kills = max(0, int(raw_kills))
        except (TypeError, ValueError):
            continue
        rows.append({"name": name, "kills": kills, "score": kills * 100,
                     "local": name == net.name})
    if not rows:
        rows.append({"name": net.name, "kills": 0, "score": 0, "local": True})
    rows.sort(key=lambda row: (-row["kills"], -row["score"],
                               row["name"].casefold()))
    return rows


def _v7_net_ffa_msg(net):
    until = float(getattr(net, "_v7_ffa_until", 0.0) or 0.0)
    done = bool(getattr(net, "_v7_ffa_done", False))
    standings = getattr(net, "_v7_ffa_standings", None) if done else None
    if not standings:
        standings = _v7_net_ffa_rows(net)
    return {"t": "ffa_sync", "match_id": str(getattr(net, "_v7_ffa_match_id", "")),
            "map": int(getattr(net, "_v7_ffa_map", -1)),
            "remaining": 0 if done else max(0, int(math.ceil(until - _v5_now()))) if until else 0,
            "scores": {row["name"]: row["kills"] for row in standings},
            "standings": standings, "done": done,
            "winner": str(getattr(net, "_v7_ffa_winner", ""))}


def _v7_net_ffa_sync(net, force=False):
    if net.mode != "host" or getattr(net, "v7_mode", "ffa") != "ffa":
        return False
    if not float(getattr(net, "_v7_ffa_until", 0.0) or 0.0):
        return False
    now = _v5_now()
    if force or now - float(getattr(net, "_v7_ffa_last_sync", 0.0)) >= 1.0:
        net._v7_ffa_last_sync = now
        net._host_emit(_v7_net_ffa_msg(net))
        return True
    return False


def _v7_net_score_pvpko(self, msg, victim=None):
    victim = str(victim if victim is not None else msg.get("victim", "?"))[:16]
    by = str(msg.get("by", "?"))[:16]
    if not victim or victim == "?" or not by or by == "?" or by == victim:
        return
    relay = dict(msg, name=victim, victim=victim)
    now = _v5_now()
    hits = getattr(self, "_v7_last_hit", None)
    if hits is None:
        hits = self._v7_last_hit = {}
    last = hits.pop(victim, None)
    verified = bool(last and last[0] == by and now - last[1] <= V7_LAN_KILL_WINDOW + 1.0)
    if getattr(self, "v7_mode", "ffa") == "tdm" and verified:
        teams = getattr(self, "_v7_teams", {})
        killer_team = teams.get(by)
        victim_team = teams.get(victim)
        scores = getattr(self, "_v7_team_scores", None)
        if scores is None:
            scores = self._v7_team_scores = {"blue": 0, "red": 0}
        winner = getattr(self, "_v7_tdm_winner", "")
        if (not winner and killer_team in V7_TDM_COLORS
                and victim_team in V7_TDM_COLORS and killer_team != victim_team):
            scores[killer_team] = min(V7_TDM_TARGET, int(scores.get(killer_team, 0)) + 1)
            if scores[killer_team] >= V7_TDM_TARGET:
                self._v7_tdm_winner = killer_team
            self._host_emit(_v7_net_teamscore_msg(self, by, victim))
    elif getattr(self, "v7_mode", "ffa") == "ffa" and verified \
            and not getattr(self, "_v7_ffa_done", False):
        scores = getattr(self, "_v7_ffa_scores", None)
        if scores is None:
            scores = self._v7_ffa_scores = {}
        scores[by] = max(0, int(scores.get(by, 0))) + 1
        _v7_net_ffa_sync(self, force=True)
    self._host_emit(relay)


def _v7_net_host_handle(self, c, msg):
    t = msg.get("t")
    if t == "state":
        with self.lock:
            name = self.clients.get(c, "?")
        if getattr(self, "v7_mode", "ffa") == "ffa" and name != "?" \
                and not getattr(self, "_v7_ffa_done", False):
            state_match = str(msg.get("match_id", ""))[:64]
            if state_match and state_match == getattr(self, "_v7_ffa_match_id", ""):
                scores = getattr(self, "_v7_ffa_scores", None)
                if scores is None:
                    scores = self._v7_ffa_scores = {}
                try:
                    kills = max(0, int(msg.get("kills", 0)))
                except (TypeError, ValueError, OverflowError):
                    kills = 0
                scores[name] = max(int(scores.get(name, 0)), kills)
                _v7_net_ffa_sync(self)
        self._host_emit(dict(msg, name=name))
        return
    if t == "pvpko":
        with self.lock:
            name = self.clients.get(c, "?")
        if name != "?":
            _v7_net_score_pvpko(self, msg)
        return
    if t == "hit":
        with self.lock:
            name = self.clients.get(c, "?")
        target = str(msg.get("target", ""))[:16]
        if name != "?" and target and target != name:
            hits = getattr(self, "_v7_last_hit", None)
            if hits is None:
                hits = self._v7_last_hit = {}
            hits[target] = (name, _v5_now())
        self._host_emit(dict(msg, by=name, relay=True))
        return
    if t == "ping":
        with self.lock:
            name = self.clients.get(c, "?")
        self._host_emit(dict(msg, by=name, relay=True))
        return
    if t == "hello":
        _v7_prev_host_handle(self, c, msg)
        with self.lock:
            name = self.clients.get(c, "?")
        teams = getattr(self, "_v7_teams", None)
        if teams is None:
            teams = self._v7_teams = {}
        teams.setdefault(self.name, getattr(self, "v7_team", "blue"))
        if name != "?":
            blue = sum(1 for v in teams.values() if v == "blue")
            red = sum(1 for v in teams.values() if v == "red")
            teams[name] = "blue" if blue <= red else "red"
        self._send(c, {"t": "team", "team": teams.get(name, "red")})
        mode = getattr(self, "v7_mode", "ffa")
        self._send(c, {"t": "mode", "mode": mode})
        if mode == "tdm":
            self._send(c, _v7_net_teamscore_msg(self))
        elif mode == "ffa" and float(getattr(self, "_v7_ffa_until", 0.0) or 0.0):
            scores = getattr(self, "_v7_ffa_scores", None)
            if scores is None:
                scores = self._v7_ffa_scores = {}
            if name != "?":
                scores.setdefault(name, 0)
            self._send(c, _v7_net_ffa_msg(self))
        try:
            peer_elo = int(msg.get("elo"))
        except (TypeError, ValueError):
            peer_elo = None
        if peer_elo is not None and name != "?":
            self._host_emit({"t": "elo", "name": name, "elo": peer_elo})
        host_elo = getattr(self, "elo", None)
        if isinstance(host_elo, int):
            self._send(c, {"t": "elo", "name": self.name, "elo": host_elo})
        return
    _v7_prev_host_handle(self, c, msg)


def _v7_clip_director(clip):
    pos = max(0.0, float(clip.get("pos", 0.0) or 0.0))
    rate = float(clip.get("rate", 1.0) or 1.0)
    if rate not in V7_CLIP_RATES:
        rate = 1.0
    clip["pos"] = pos
    clip["paused"] = bool(clip.get("paused", False))
    clip["rate"] = rate
    return clip


def _v7_clip_frame_pos(clip, t):
    frames = clip.get("frames") or []
    shot = max(0, min(int(clip.get("shot", len(frames) - 1)), len(frames) - 1))
    if shot <= 0:
        return 0.0
    rw = max(0.0, float(clip.get("rw", 0.0)))
    pl = max(0.0, float(clip.get("pl", 0.0)))
    if rw > 0 and t < rw:
        return (1.0 - t / rw) * shot
    if pl > 0 and t < rw + pl:
        u = max(0.0, min(1.0, (t - rw) / pl))
        return (1.0 - (1.0 - u) ** 2.2) * shot
    return float(shot)


class V7Features:
    def v7_press(self, keycode, mod=0):
        self.v7_event(pygame.event.Event(
            pygame.KEYDOWN, {"key": keycode, "mod": mod, "unicode": ""}))

    def v7_button(self, rect, keycode, mod=0, label=None):
        labels = {pygame.K_ESCAPE: "BACK", pygame.K_RETURN: "SELECT",
                  pygame.K_KP_ENTER: "SELECT", pygame.K_SPACE: "STANDARD",
                  pygame.K_b: "MAPS", pygame.K_c: "CAREER"}
        text = label or labels.get(keycode, pygame.key.name(keycode).upper())
        pygame.draw.rect(self.screen, (16, 40, 56), rect, border_radius=3)
        pygame.draw.rect(self.screen, CYAN, rect, 1, border_radius=3)
        img = self.font.render(text, True, CYAN)
        self.screen.blit(img, img.get_rect(center=rect.center))
        self.v7_click_actions.append((rect, lambda: self.v7_press(keycode, mod)))

    def v7_open_patchnotes(self):
        self.v7_ensure()
        self.v7_patch_sel = 0
        self.state = "patchnotes"
        pygame.mouse.set_visible(True)

    def v7_patch_entries(self):
        entries = []
        seen = set()
        meta_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "updater", "version.json")
        try:
            with open(meta_path, "r", encoding="utf-8") as handle:
                meta = json.load(handle)
            version = str(meta.get("version") or "").strip()
            notes = str(meta.get("notes") or "").strip()
            if version and notes:
                entries.append({"build": version, "version": "CURRENT RELEASE",
                                "date": str(meta.get("published_at") or ""),
                                "notes": notes})
                seen.update((version, V7_BUILD))
        except (OSError, ValueError, TypeError):
            pass
        for item in V7_PATCH_HISTORY:
            build = str(item.get("build") or "")
            if build and build not in seen:
                entries.append(dict(item))
                seen.add(build)
        return entries

    def v7_patch_key(self, ev):
        entries = self.v7_patch_entries()
        if not entries:
            entries = [dict(V7_PATCH_HISTORY[0])]
        if ev.key in (pygame.K_UP, pygame.K_w):
            self.v7_patch_sel = (self.v7_patch_sel - 1) % len(entries)
            return True
        if ev.key in (pygame.K_DOWN, pygame.K_s):
            self.v7_patch_sel = (self.v7_patch_sel + 1) % len(entries)
            return True
        if ev.key == pygame.K_HOME:
            self.v7_patch_sel = 0
            return True
        if ev.key == pygame.K_END:
            self.v7_patch_sel = len(entries) - 1
            return True
        if ev.key in (pygame.K_ESCAPE, pygame.K_F11, pygame.K_BACKSPACE):
            self.state = "menu"
            pygame.mouse.set_visible(False)
            return True
        return False

    def v7_draw_patchnotes(self):
        self.v7_click_actions = []
        s = self.screen
        s.fill((5, 9, 18))
        entries = self.v7_patch_entries()
        self.v7_patch_sel = max(0, min(self.v7_patch_sel, len(entries) - 1))
        s.blit(self.med.render("PATCH NOTES // RELEASE ARCHIVE", True, CYAN),
               (60, 42))
        s.blit(self.font.render("INSTALLED BUILD " + V7_BUILD, True, GREY),
               (62, 82))
        left = pygame.Rect(60, 126, 320, 470)
        right = pygame.Rect(404, 126, 816, 470)
        pygame.draw.rect(s, (10, 18, 30), left, border_radius=5)
        pygame.draw.rect(s, (35, 65, 88), left, 1, border_radius=5)
        pygame.draw.rect(s, (10, 18, 30), right, border_radius=5)
        pygame.draw.rect(s, (35, 65, 88), right, 1, border_radius=5)
        for i, entry in enumerate(entries[:7]):
            row = pygame.Rect(left.x + 12, left.y + 12 + i * 62,
                              left.w - 24, 54)
            selected = i == self.v7_patch_sel
            pygame.draw.rect(s, (18, 44, 62) if selected else (12, 23, 37),
                             row, border_radius=3)
            pygame.draw.rect(s, CYAN if selected else (45, 62, 82), row, 1,
                             border_radius=3)
            label = entry.get("version") or entry.get("build") or "UNKNOWN"
            s.blit(self.font.render(label, True, WHITE if selected else GREY),
                   (row.x + 12, row.y + 7))
            detail = entry.get("build") or ""
            s.blit(self.font.render(detail[:38], True, CYAN if selected else GREY),
                   (row.x + 12, row.y + 29))
            self.v7_click_actions.append(
                (row, lambda i=i: setattr(self, "v7_patch_sel", i)))
        entry = entries[self.v7_patch_sel]
        s.blit(self.med.render(entry.get("version") or "RELEASE", True, WHITE),
               (right.x + 28, right.y + 24))
        meta = "BUILD " + str(entry.get("build") or "UNKNOWN")
        if entry.get("date"):
            meta += "   //   " + entry["date"]
        s.blit(self.font.render(meta, True, CYAN), (right.x + 28, right.y + 62))
        pygame.draw.line(s, (40, 70, 96), (right.x + 28, right.y + 96),
                         (right.right - 28, right.y + 96), 1)
        notes = str(entry.get("notes") or "No release notes are available.")
        lines = _v6_wrap(notes, right.w - 56,
                         lambda text: self.font.size(text)[0])
        y = right.y + 120
        for line in lines[:12]:
            s.blit(self.font.render(line, True, (205, 216, 228)),
                   (right.x + 28, y))
            y += 27
        self.v7_button(pygame.Rect(60, 628, 160, 36), pygame.K_F11,
                       label="BACK  F11")
        s.blit(self.font.render(
            "UP/DOWN choose release   CLICK row to inspect   F11/ESC back",
            True, GREY), (250, 638))

    # ----- state + accounts ------------------------------------------------ #
    def v7_ensure(self):
        if getattr(self, "v7_state_ready", False):
            self.v7_session_gate()
            return
        self.v7_state_ready = True
        self.v7_click_actions = []
        self.v7_remotes = {}
        self.v7_session_pref = V7_SESSION_SOLO
        self.v7_session_overlays = {}
        self.v7_teams = {}
        self.v7_team = "blue"
        self.v7_net_t = 0.0
        self.v7_slide_until = 0.0
        self.v7_slide_cd = 0.0
        self.v7_slide_hits = set()
        self.v7_mantle_until = 0.0
        self.v7_mantle_buf = 0.0
        self.v7_dash_buf = 0.0
        self.v7_dash_buf_dir = (0, 0)
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_cd = 0.0
        self.v7_wall_jump_lock = 0.0
        self.v7_wall_jump_vx = 0.0
        self.v7_wall_slide_active = False
        self.v7_wall_slide_side = 0
        self.v7_wall_slide_lock = 0.0
        self.v7_fast_fall_until = 0.0
        self.v7_fast_fall_active = False
        self.v7_smoke = []
        self.v7_pads = []
        self.v7_pad_cd = [0.0, 0.0, 0.0]
        self.v7_crates = []
        self.v7_crate_t = 8.0
        self.v7_calts = []
        self.v7_shield_until = 0.0
        self.v7_hack_speed_until = 0.0
        self.v7_hack_regen_until = 0.0
        self.v7_hack_aegis_until = 0.0
        self.v7_hack_ghost_until = 0.0
        self.v7_frag_charge = None
        self.v7_scoreboard = False
        self.v7_leaderboard_sort = "elo"
        self.v7_leaderboard_sel = 0
        self.v7_leaderboard_cache = []
        self.v7_achievement_sel = 0
        self.v7_achievement_msg = ("", 0.0)
        self.v7_daily_msg = ("", 0.0)
        self.v7_report_saved = False
        self.v7_report_open = False
        self.v7_match_t0 = _v5_now()
        self.v7_ffa_until = 0.0
        self.v7_ffa_done = False
        self.v7_ffa_winner = ""
        self.v7_ffa_standings = []
        self.v7_ffa_scores = {}
        self.v7_match_id = ""
        self.v7_gg_idx = 0
        self.v7_gg_done = False
        self.v7_duel_round = 0
        self.v7_duel_wait = 0.0
        self.v7_team_scores = {"blue": 0, "red": 0}
        self.v7_tdm_winner = ""
        self.v7_tdm_msg = ("", 0.0)
        self.v7_skin_cache = {}
        self.v7_sniper_skin_cache = {}
        self.v7_skin_sel = 0
        self.v7_skin_msg = ("", 0.0)
        self.v7_melee_skin_cache = {}
        self.v7_daily_cache = ("", {})
        self.v7_mastery_msg = ("", 0.0)
        self.v7_bounty_msg = ("", 0.0)
        self.v7_net_elos = {}
        self.v7_pings = []
        self.v7_ping_menu = False
        self.v7_ping_sel = 0
        self.v7_ping_cd = 0.0
        self.v7_ping_msg = ("", 0.0)
        self.v7_last_attacker = ("", 0.0)
        self.v7_lan_cd = {}
        self.v7_lan_msg = ("", 0.0)
        self.v7_xp_log = {}
        self.v7_revenge = False
        self.v7_mk_msg = ("", 0.0)
        self.v7_medal_seen = set()
        self.v7_medal_msg = ("", 0.0)
        self.v7_showcase_sel = 0
        self.v7_showcase_spin = False
        self.v7_pshop_sel = 0
        self.v7_pshop_msg = ("", 0.0)
        self.v7_course_result = None
        self.v7_course_targets = []
        self.v7_course_msg = ("", 0.0)
        self.v7_match_stats = {"shots": 0, "hits": 0, "kills": 0,
                               "headshots": 0, "deaths": 0}
        self.v7_career_shot_hit = False
        self.v7_gun_head_kills = 0
        self.v7_match_recorded = False
        self.v7_record_result = None
        self.v7_map_sel = 0
        self.v7_history_sel = 0
        self.v7_patch_sel = 0
        self.v7_elite_wave = False
        self.v7_elite_due = False
        self.v7_elite_msg = ("", 0.0)
        self.v7_elite_clears = 0
        self.v7_match_kills = 0
      self.v7_head_kills = 0
        self.v7_host_ip = "setup"
        self.v7_acc_sel = 0
        self.v7_acc_input = ""
        self.v7_acc_msg = ("", 0.0)
        self.v7_acc_stage = "list"
        self.v7_acc_gate_ready = False
        self.v7_acc_new_name = ""
        self.v7_acc_pending = ""
        self.v7_clip_on = False
        self.v7_clip_rec = True
        self.v7_clip_frames = []
        self.v7_clip_acc = 0.0
        self.v7_clip = None
        self.v7_clip_last = None
        self.v7_clip_count = 0
        self.v7_last_head = None
        self.v7_case_anim = None
        self.v7_case_last = None
        self.v7_case_msg = ("", 0.0)
        self.v7_case_font = None
        self.v7_xhair_menu = False
        self.v7_xhair_sel = 0
        self.v7_xhair_index = 0
        self.v7_xhair_color = 0
        self.v7_xhair_scale = 1.0
        self.v7_xhair_off = False
        self.v7_xhair_custom = []
        self.v7_xhair_cache = {}
        self.v7_xhair_input = None
        self.v7_xhair_msg = ("", 0.0)
        self.v7_xhair_loaded = False
        self.v7_clip_scan = pygame.Surface((W, H), pygame.SRCALPHA)
        for y in range(0, H, 4):
            self.v7_clip_scan.fill((0, 0, 0, 26), (0, y, W, 1))
        self.v7_vig = pygame.Surface((W, H), pygame.SRCALPHA)
        self.v7_auto_login()
        prof = getattr(self, "s3_profile", None)
        if prof is None:
            # Early construction: load the real profile instead of writing a
            # default over it (v7_ensure can run before the S3 init wrapper).
            prof = _s3_load_profile()
            self.s3_profile = prof
        self.v7_mode = prof.get("mode", "ffa")
        if self.v7_mode not in V7_MODE_NAMES:
            self.v7_mode = "ffa"
        try:
            last_map = int(prof.get("last_map", 0))
        except (TypeError, ValueError):
            last_map = 0
        if 0 <= last_map < len(MAPS):
            self.v7_map_sel = last_map
            self.s3_vote_index = last_map
            if getattr(self, "state", None) == "menu":
                self.menu_sel = last_map
        self.v7_perk = prof.get("perk", "none")
        if self.v7_perk not in [k for k, _ in V7_PERKS]:
            self.v7_perk = "none"
        prof.setdefault("gun_skins", {})
        prof.setdefault("melee_skins", {})
        prof.setdefault("case_pity", 0)
        prof.setdefault("daily", {})
        prof.setdefault("mastery", {})
        prof.setdefault("presets", [None] * V7_PRESET_COUNT)
        prof.setdefault("camo_hs", {})
        prof.setdefault("camos", [])
        prof.setdefault("prestige", 0)
        prof.setdefault("prestige_tokens", 0)
        prof.setdefault("prestige_unlocks", [])
        prof.setdefault("prestige_finish", None)
        prof.setdefault("training_course", {"runs": 0, "completes": 0,
                                            "best_score": 0, "best_time": None})
        _v7_ensure_record_profile(prof)
        prof.setdefault("streak_top", [])
        prof.setdefault("contract_day", "")
        prof.setdefault("contracts", [])
        prof.setdefault("contract_set_day", "")
        prof.setdefault("contract_sets", 0)
        prof.setdefault("achievements_claimed", [])
        prof.setdefault("daily_streak_day", "")
        prof.setdefault("daily_streak_claimed_day", "")
        prof.setdefault("daily_streak", 0)
        self.v7_account = prof.get("_account") or "GUEST"
        self.v7_contracts_refresh()
        self.v7_rank_init()
        self.v7_season_check()
        self.v7_elo_delta = 0
        self.v7_rankup = None
        self.v7_season_msg = ("", 0.0)
        self.v7_mvp_last = "-"
        self.v7_hit = ("", 0.0)
        self.v7_acc_stats = {}
        self.v7_acc_stats_refresh()
        self.v7_update_cfg_load()
        self.v7_update_q = queue.Queue()
        self.v7_update_busy = False
        self.v7_update_next = 0.0
        self.v7_live_version = V7_BUILD
        self.v7_live_msg = ("", 0.0)
        self.v7_tmd_q = queue.Queue()
        self.v7_tmd_busy = False
        self.v7_tmd_next = 0.0
        self.v7_tmd_status = {"state": "not_configured",
                              "label": "TMD NOT CONFIGURED",
                              "servers": [], "active": None,
                              "helper_installed": False}
        if not getattr(self, "v7_session", None):
            self.v7_session_gate()
        self.v7_xhair_load()

    def v7_session_gate(self):
        if getattr(self, "v7_session", None):
            return
        if getattr(self, "state", "menu") not in ("menu", "accounts"):
            return
        self.state = "accounts"
        if getattr(self, "v7_acc_gate_ready", False):
            return
        self.v7_acc_gate_ready = True
        self.v7_acc_stage = "list"
        self.v7_acc_pending = ""
        self.v7_acc_input = ""
        self.s3_message = ""
        self.s3_message_until = 0.0
        names = sorted(_v7_accounts_read().get("accounts", {}))
        self.v7_acc_msg = (("SIGN IN TO PLAY" if names else
                            "NO ACCOUNT YET - PRESS N TO CREATE"),
                           _v5_now() + 600)

    def v7_auto_login(self):
        if getattr(self, "v7_session", None):
            return
        last = _v7_db_last()
        if not last or not _v7_account_exists(last):
            return
        self.v7_login_account(last, announce=False)

    def v7_login_account(self, name, announce=False, save_first=True):
        info = _v7_db_account(name)
        if info is None:
            return False
        prof = info["profile"] or _v7_default_account_profile()
        prof.pop("_account", None)
        _v7_mirror_write(name, prof)
        _v7_db_set_last(name)
        self.v7_switch_to(_v7_mirror_path(name), name, announce,
                          save_first=save_first)
        return bool(getattr(self, "v7_session", None) == name)

    def v7_switch_to(self, path, label, announce=False, save_first=True):
        if save_first and getattr(self, "s3_profile", None) is not None:
            try:
                _s3_save_profile(self)
            except (OSError, TypeError, ValueError):
                pass
        globals()["S3_SAVE_FILE"] = path
        self.s3_profile = _s3_load_profile()
        prof = self.s3_profile
        prof["_account"] = label
        prof["loadout"] = self.v6_sanitize(prof.get("loadout"))
        _v7_ensure_record_profile(prof)
        self.v7_account = label
        self.v7_session = label if label != "GUEST" else None
        self.v7_mode = prof.get("mode", "ffa")
        if self.v7_mode not in V7_MODE_NAMES:
            self.v7_mode = "ffa"
        try:
            last_map = int(prof.get("last_map", 0))
        except (TypeError, ValueError):
            last_map = 0
        if 0 <= last_map < len(MAPS):
            self.v7_map_sel = last_map
            self.s3_vote_index = last_map
            if getattr(self, "state", None) == "menu":
                self.menu_sel = last_map
        self.v7_perk = prof.get("perk", "none")
        if self.v7_perk not in [k for k, _ in V7_PERKS]:
            self.v7_perk = "none"
        self.v7_contracts_refresh()
        self.v7_rank_init()
        try:
            _s3_save_profile(self)
        except (OSError, TypeError, ValueError):
            pass
        self.v7_acc_stats_refresh()
        self.state = "menu"
        if S3_RECOVERY_NOTICE:
            self.s3_message = S3_RECOVERY_NOTICE
            self.s3_message_until = _s3_time.time() + 10
        elif announce:
            self.s3_message = "ACCOUNT: " + label
            self.s3_message_until = _s3_time.time() + 3

    def v7_accounts_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        stage = self.v7_acc_stage
        if stage == "list":
            names = sorted(_v7_accounts_read().get("accounts", {}).keys())
            if ev.key in (pygame.K_UP, pygame.K_DOWN) and names:
                step = 1 if ev.key == pygame.K_DOWN else -1
                self.v7_acc_sel = (self.v7_acc_sel + step) % len(names)
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and names:
                self.v7_acc_pending = names[self.v7_acc_sel]
                self.v7_acc_input = ""
                self.v7_acc_stage = "pin"
            elif ev.key == pygame.K_n or (not names and ev.key in (
                    pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)):
                self.v7_acc_stage = "name"
                self.v7_acc_input = ""
            elif ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                if getattr(self, "v7_session", None):
                    self.state = "menu"
                else:
                    self.v7_acc_msg = ("SIGN IN OR PRESS N TO CREATE",
                                       _v5_now() + 2.5)
            return
        if ev.key == pygame.K_ESCAPE:
            self.v7_acc_stage = "list"
            self.v7_acc_input = ""
            return
        if ev.key == pygame.K_BACKSPACE:
            self.v7_acc_input = self.v7_acc_input[:-1]
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            val = self.v7_acc_input
            if stage == "name":
                if len(val) < 2:
                    self.v7_acc_msg = ("NAME: 2-12 LETTERS/DIGITS", _v5_now() + 2.5)
                    return
                self.v7_acc_new_name = val
                self.v7_acc_input = ""
                self.v7_acc_stage = "newpin"
            elif stage == "newpin":
                if len(val) < 4:
                    self.v7_acc_msg = ("PIN MUST BE 4+ CHARACTERS", _v5_now() + 2.5)
                    return
                self.v7_acc_create(self.v7_acc_new_name, val)
            elif stage == "pin":
                self.v7_acc_login(self.v7_acc_pending, val)
            return
        ch = getattr(ev, "unicode", "")
        if ch and ch.isprintable() and ch != " " and len(self.v7_acc_input) < 12:
            if stage == "name" and (ch.isalnum() or ch in "-_"):
                self.v7_acc_input += ch
            elif stage in ("pin", "newpin") and ch.isalnum():
                self.v7_acc_input += ch

    def v7_accounts_mouse(self, ev):
        if self.v7_acc_stage != "list":
            return
        names = sorted(_v7_accounts_read().get("accounts", {}).keys())
        x, y = W // 2 - 300, 160
        for i, name in enumerate(names[:10]):
            if pygame.Rect(x, y + i * 34, 600, 30).collidepoint(ev.pos):
                self.v7_acc_sel = i
                self.v7_acc_pending = name
                self.v7_acc_input = ""
                self.v7_acc_stage = "pin"
                return
        if getattr(self, "v7_acc_create_rect", pygame.Rect(0, 0, 0, 0)).collidepoint(ev.pos):
            self.v7_acc_stage = "name"
            self.v7_acc_input = ""

    def v7_acc_create(self, name, pin):
        name = (name or "").strip()
        if not (2 <= len(name) <= 12):
            self.v7_acc_msg = ("NAME: 2-12 LETTERS/DIGITS", _v5_now() + 2.5)
            self.v7_acc_stage = "name"
            self.v7_acc_input = ""
            return
        if _v7_account_exists(name):
            self.v7_acc_msg = ("NAME TAKEN", _v5_now() + 2.5)
            self.v7_acc_stage = "name"
            self.v7_acc_input = ""
            return
        salt = os.urandom(8).hex()
        digest = _v7_hash(pin, salt)
        if not _v7_db_upsert(name, salt, digest, _v7_default_account_profile()):
            self.v7_acc_msg = ("COULD NOT WRITE ACCOUNT", _v5_now() + 3)
            return
        self.v7_login_account(name, announce=True)
        self.v7_acc_stage = "list"
        self.v7_acc_input = ""
        names = sorted(_v7_accounts_read().get("accounts", {}))
        self.v7_acc_sel = names.index(name) if name in names else 0
        self.v7_acc_msg = ("CREATED + LOGGED IN: " + name, _v5_now() + 3)

    def v7_acc_login(self, name, pin):
        info = _v7_db_account(name)
        if info is None:
            self.v7_acc_msg = ("NO SUCH ACCOUNT", _v5_now() + 2.5)
            self.v7_acc_stage = "list"
            return
        if _v7_hash(pin, info["salt"]) != info["hash"]:
            self.v7_acc_msg = ("WRONG PIN", _v5_now() + 2.5)
            self.v7_acc_input = ""
            return
        self.v7_login_account(name, announce=True)
        self.v7_acc_stage = "list"
        self.v7_acc_input = ""
        self.v7_acc_msg = ("LOGGED IN: " + name, _v5_now() + 3)

    # ----- ranks: level, elo, ladder --------------------------------------- #
    def v7_rank_init(self):
        prof = getattr(self, "s3_profile", None)
        if prof is None:
            return
        elo = int(prof.get("elo", V7_ELO_START) or V7_ELO_START)
        prof["elo"] = elo
        prof.setdefault("elo_peak", elo)
        prof.setdefault("ranked_matches", 0)
        prof.setdefault("ranked_wins", 0)
        prof.setdefault("elo_last", 0)
        prof.setdefault("season", V7_SEASON)
        prof.setdefault("season_badges", [])

    def v7_season_check(self):
        prof = getattr(self, "s3_profile", None)
        if prof is None:
            return False
        cur = str(prof.get("season", V7_SEASON) or V7_SEASON)
        if cur == V7_SEASON:
            return False
        old_elo = int(prof.get("elo", V7_ELO_START) or V7_ELO_START)
        badge = {"season": cur, "rank": _v7_rank_name(old_elo),
                 "elo": old_elo, "level": _v7_level(prof.get("xp", 0))}
        badges = prof.setdefault("season_badges", [])
        badges.append(badge)
        del badges[:-8]
        new_elo = V7_ELO_START + int(round(
            (old_elo - V7_ELO_START) * V7_SEASON_SOFT))
        new_elo = max(100, min(3000, new_elo))
        prof["elo"] = new_elo
        prof["elo_peak"] = max(new_elo, int(prof.get("elo_peak", new_elo)))
        prof["season"] = V7_SEASON
        prof["ranked_matches"] = 0
        prof["ranked_wins"] = 0
        prof["elo_last"] = 0
        self.v7_season_msg = ("SEASON %s - %s BADGE SAVED - ELO %d -> %d"
                              % (V7_SEASON, badge["rank"], old_elo, new_elo),
                              _v5_now() + 10.0)
        _s3_save_profile(self)
        return True

    def v7_rank_stats(self):
        self.v7_rank_init()
        prof = self.s3_profile
        elo = int(prof.get("elo", V7_ELO_START))
        return {"elo": elo, "rank": _v7_rank_name(elo),
                "color": _v7_rank_color(elo),
                "peak": int(prof.get("elo_peak", elo)),
                "level": _v7_level(prof.get("xp", 0)),
                "xp": int(prof.get("xp", 0)),
                "matches": int(prof.get("ranked_matches", 0)),
                "wins": int(prof.get("ranked_wins", 0)),
                "last": int(prof.get("elo_last", 0))}

    def v7_profile_stats(self, path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                prof = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(prof, dict):
            return None
        elo = int(prof.get("elo", V7_ELO_START) or V7_ELO_START)
        return {"elo": elo, "rank": _v7_rank_name(elo),
                "level": _v7_level(prof.get("xp", 0)),
                "peak": int(prof.get("elo_peak", elo))}

    def v7_acc_stats_refresh(self):
        live = self.v7_rank_stats()
        active = getattr(self, "v7_session", None) or "GUEST"
        stats = {}
        for name in _v7_accounts_read().get("accounts", {}):
            prof = (_v7_db_account(name) or {}).get("profile") or {}
            stats[name] = _v7_account_record(prof)
        stats[active] = dict(live, **_v7_account_record(self.s3_profile or {}))
        self.v7_acc_stats = stats

    def v7_leaderboard_rows(self):
        self.v7_acc_stats_refresh()
        names = set(_v7_accounts_read().get("accounts", {}))
        rows = [dict(st, name=name) for name, st in self.v7_acc_stats.items()
                if name in names and st]
        sort = getattr(self, "v7_leaderboard_sort", "elo")
        if sort not in dict(V7_LEADERBOARD_SORTS):
            sort = "elo"
        if sort == "level":
            rows.sort(key=lambda row: (-row["level"], -row["xp"],
                                       -row["kills"], row["name"].lower()))
        elif sort == "kills":
            rows.sort(key=lambda row: (-row["kills"], -row["wins"],
                                       -row["elo"], row["name"].lower()))
        elif sort == "accuracy":
            rows.sort(key=lambda row: (-row["accuracy"], -row["shots"],
                                       -row["kills"], row["name"].lower()))
        else:
            rows.sort(key=lambda row: (-row["elo"], -row["kills"],
                                       row["name"].lower()))
        for i, row in enumerate(rows[:8]):
            row["place"] = i + 1
        self.v7_leaderboard_total = len(rows)
        return rows[:8]

    def v7_leaderboard_refresh(self):
        self.v7_leaderboard_cache = self.v7_leaderboard_rows()
        self.v7_leaderboard_sel = max(0, min(
            self.v7_leaderboard_sel, len(self.v7_leaderboard_cache) - 1))

    def v7_open_leaderboard(self):
        self.state = "goleaderboard"
        self.v7_leaderboard_sort = "elo"
        self.v7_leaderboard_sel = 0
        self.v7_leaderboard_refresh()

    def v7_leaderboard_set_sort(self, sort):
        if sort not in dict(V7_LEADERBOARD_SORTS):
            return
        self.v7_leaderboard_sort = sort
        self.v7_leaderboard_sel = 0
        self.v7_leaderboard_refresh()

    def v7_leaderboard_key(self, ev):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
            step = -1 if ev.button == 4 else 1
            self.v7_leaderboard_sel = max(0, min(
                len(self.v7_leaderboard_cache) - 1,
                self.v7_leaderboard_sel + step))
            return
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_F7):
            self.state = "menu"
            return
        if ev.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            order = [key for key, _label in V7_LEADERBOARD_SORTS]
            idx = order.index(self.v7_leaderboard_sort)
            step = -1 if ev.key in (pygame.K_LEFT, pygame.K_a) else 1
            self.v7_leaderboard_set_sort(order[(idx + step) % len(order)])
            return
        if pygame.K_1 <= ev.key <= pygame.K_4:
            self.v7_leaderboard_set_sort(
                V7_LEADERBOARD_SORTS[ev.key - pygame.K_1][0])
            return
        if ev.key in (pygame.K_UP, pygame.K_w, pygame.K_DOWN, pygame.K_s):
            step = -1 if ev.key in (pygame.K_UP, pygame.K_w) else 1
            self.v7_leaderboard_sel = max(0, min(
                len(self.v7_leaderboard_cache) - 1,
                self.v7_leaderboard_sel + step))
            return
        if ev.key == pygame.K_HOME:
            self.v7_leaderboard_sel = 0
        elif ev.key == pygame.K_END:
            self.v7_leaderboard_sel = max(0, len(self.v7_leaderboard_cache) - 1)

    def v7_achievement_rows(self):
        prof = self.s3_profile if isinstance(self.s3_profile, dict) else {}
        career = prof.get("career") if isinstance(prof.get("career"), dict) else {}
        maps = prof.get("map_stats") if isinstance(prof.get("map_stats"), dict) else {}
        mastery = prof.get("mastery") if isinstance(prof.get("mastery"), dict) else {}
        modes = career.get("modes") if isinstance(career.get("modes"), dict) else {}
        claims = prof.get("achievements_claimed")
        claimed = set(x for x in claims if isinstance(x, str)) if isinstance(claims, list) else set()

        def number(mapping, key):
            try:
                return max(0, int(mapping.get(key, 0) or 0))
            except (TypeError, ValueError):
                return 0

        values = {
            "kills": max(number(career, "kills"), number(prof, "kills")),
            "headshots": number(career, "headshots"),
            "matches": max(number(career, "matches"), number(prof, "matches"),
                           number(prof, "ranked_matches")),
            "wins": max(number(career, "wins"), number(prof, "ranked_wins")),
            "best_streak": number(career, "best_streak"),
            "maps": sum(1 for rec in maps.values()
                        if isinstance(rec, dict) and number(rec, "runs") > 0),
            "mastery": sum(1 for value in mastery.values() if number({"v": value}, "v") > 0),
            "modes": sum(1 for rec in modes.values()
                         if isinstance(rec, dict) and number(rec, "matches") > 0),
            "level": _v7_level(prof.get("xp", 0)),
        }
        rows = []
        for aid, name, metric, goal, reward, desc in V7_ACHIEVEMENTS:
            value = values[metric]
            rows.append({"id": aid, "name": name, "metric": metric, "goal": goal,
                         "reward": reward, "desc": desc, "value": value,
                         "complete": value >= goal, "claimed": aid in claimed})
        self.v7_achievement_sel = max(0, min(
            int(getattr(self, "v7_achievement_sel", 0) or 0), len(rows) - 1))
        return rows

    def v7_open_achievements(self):
        rows = self.v7_achievement_rows()
        ready = next((i for i, row in enumerate(rows)
                      if row["complete"] and not row["claimed"]), None)
        if ready is not None:
            self.v7_achievement_sel = ready
        self.v7_achievement_msg = ("", 0.0)
        self.state = "goachievements"

    def v7_achievement_key(self, ev):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (4, 5):
            rows = self.v7_achievement_rows()
            step = -1 if ev.button == 4 else 1
            self.v7_achievement_sel = max(0, min(
                len(rows) - 1, self.v7_achievement_sel + step))
            return
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_a, pygame.K_F7):
            self.state = "menu"
            return
        if ev.key in (pygame.K_UP, pygame.K_w, pygame.K_DOWN, pygame.K_s,
                      pygame.K_LEFT, pygame.K_RIGHT):
            rows = self.v7_achievement_rows()
            step = -1 if ev.key in (pygame.K_UP, pygame.K_w, pygame.K_LEFT) else 1
            self.v7_achievement_sel = max(0, min(
                len(rows) - 1, self.v7_achievement_sel + step))
            return
        if ev.key == pygame.K_HOME:
            self.v7_achievement_sel = 0
            return
        if ev.key == pygame.K_END:
            self.v7_achievement_sel = max(0, len(self.v7_achievement_rows()) - 1)
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.v7_claim_achievement()

    def v7_claim_achievement(self):
        rows = self.v7_achievement_rows()
        row = rows[self.v7_achievement_sel]
        if not row["complete"]:
            self.v7_achievement_msg = ("NOT COMPLETE YET", _v5_now() + 2.0)
            return False
        if row["claimed"]:
            self.v7_achievement_msg = ("REWARD ALREADY CLAIMED", _v5_now() + 2.0)
            return False
        prof = self.s3_profile
        claims = prof.get("achievements_claimed")
        if not isinstance(claims, list):
            claims = []
            prof["achievements_claimed"] = claims
        if row["id"] in claims:
            return False
        claims.append(row["id"])
        prof["coins"] = max(0, int(prof.get("coins", 0) or 0)) + row["reward"]
        self.v7_achievement_msg = ("CLAIMED  +%d COINS" % row["reward"],
                                   _v5_now() + 3.0)
        _s3_save_profile(self)
        return True

    def v7_daily_streak_status(self, today=None):
        prof = self.s3_profile if isinstance(self.s3_profile, dict) else {}
        day = today or datetime.now().strftime("%Y-%m-%d")
        last = str(prof.get("daily_streak_day", "") or "")
        claimed_day = str(prof.get("daily_streak_claimed_day", "") or "")
        try:
            stored = max(0, int(prof.get("daily_streak", 0) or 0))
        except (TypeError, ValueError):
            stored = 0
        try:
            last_date = datetime.strptime(last, "%Y-%m-%d").date()
            today_date = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            streak = 1
        else:
            if last_date == today_date:
                streak = max(1, stored)
            elif last_date == today_date - timedelta(days=1):
                streak = max(1, stored + 1)
            else:
                streak = 1
        return {"day": day, "streak": streak,
                "reward": min(V7_DAILY_STREAK_MAX,
                              V7_DAILY_STREAK_BASE * streak),
                "available": claimed_day != day}

    def v7_claim_daily_streak(self, today=None):
        status = self.v7_daily_streak_status(today)
        if not status["available"]:
            self.v7_daily_msg = ("DAILY REWARD ALREADY CLAIMED", _v5_now() + 2.5)
            return False
        prof = self.s3_profile
        prof["daily_streak_day"] = status["day"]
        prof["daily_streak_claimed_day"] = status["day"]
        prof["daily_streak"] = status["streak"]
        prof["coins"] = max(0, int(prof.get("coins", 0) or 0)) + status["reward"]
        self.v7_daily_msg = ("DAILY DAY %d  +%d COINS" % (
            status["streak"], status["reward"]), _v5_now() + 3.0)
        _s3_save_profile(self)
        return True

    def v7_ranked_finish(self):
        prof = getattr(self, "s3_profile", None)
        if prof is None:
            return
        self.v7_rank_init()
        elo = int(prof["elo"])
        old_rank = _v7_rank_name(elo)
        kills = int(getattr(self, "kills", 0))
        wave = int(getattr(self, "wave", 1))
        opp = 900 + 40 * max(0, wave - 1) + 8 * kills
        expected = 1.0 / (1.0 + 10 ** ((opp - elo) / 400.0))
        won = self.v7_match_won()
        raw = (28.0 * (1.0 - expected)) if won else (-24.0 * expected)
        delta = max(-35, min(35, int(round(raw))))
        prof["elo"] = max(100, elo + delta)
        prof["elo_peak"] = max(int(prof.get("elo_peak", elo)), prof["elo"])
        prof["ranked_matches"] = int(prof.get("ranked_matches", 0)) + 1
        if delta > 0:
            prof["ranked_wins"] = int(prof.get("ranked_wins", 0)) + 1
        prof["elo_last"] = delta
        self.v7_elo_delta = delta
        self.v7_rankup = None
        self.v7_apply_rankup(old_rank)
        _s3_save_profile(self)
        self.v7_acc_stats_refresh()

    def v7_apply_rankup(self, old_rank):
        prof = self.s3_profile
        new_rank = _v7_rank_name(prof["elo"])
        if new_rank == old_rank:
            return None
        rank_idx = [t for t, _ in V7_RANK_TIERS].index(new_rank)
        coins = V7_RANKUP_COINS.get(new_rank, 100 * rank_idx)
        prof["coins"] = int(prof.get("coins", 0)) + coins
        prof.setdefault("inventory", []).append("Skin Case")
        self.v7_rankup = (old_rank, new_rank, coins)
        return new_rank

    def cmd_rank(self, args):
        """rank [board|lan] - level, elo and competitive rank for this account"""
        self.v7_ensure()
        sub = args[0].lower() if args else ""
        if sub in ("lan", "lobby", "net"):
            self.v7_lan_board()
            return
        if sub in ("board", "list", "top"):
            self.v7_acc_stats_refresh()
            rows = sorted(((st.get("elo", 0), name, st)
                           for name, st in self.v7_acc_stats.items() if st),
                          reverse=True)
            self.console.say("rank board - local accounts:", CYAN)
            for i, (elo, name, st) in enumerate(rows[:8]):
                self.console.say("  %d. %-12s %-9s %4d   LVL %d" % (
                    i + 1, name[:12], st.get("rank", "?"), elo,
                    st.get("level", 1)), WHITE)
            return
        st = self.v7_rank_stats()
        self.console.say("rank: %s   elo %d (peak %d)   level %d   %d matches, %d wins"
                         % (st["rank"], st["elo"], st["peak"], st["level"],
                            st["matches"], st["wins"]), st["color"])
        self.console.say("  rank board | account screen: F3", DGREEN)
        self.console.say("  rank lan   - lobby ladder with peer elo", DGREEN)

    def cmd_prestige(self, args):
        """prestige [confirm] - level 50+ reset for a permanent badge"""
        self.v7_ensure()
        prof = self.s3_profile
        lvl = _v7_level(prof.get("xp", 0))
        pres = int(prof.get("prestige", 0) or 0)
        sub = args[0].lower() if args else ""
        if sub != "confirm":
            self.console.say("prestige %d   level %d/%d   the reset pays %d coins"
                             % (pres, lvl, V7_PRESTIGE_LEVEL,
                                V7_PRESTIGE_COINS + 250 * pres), CYAN)
            self.console.say("  prestige confirm - level to 1, keeps elo/skins/coins",
                             DGREEN)
            return
        if lvl < V7_PRESTIGE_LEVEL:
            self.console.say("prestige refused: level %d of %d"
                             % (lvl, V7_PRESTIGE_LEVEL), RED)
            return
        coins = V7_PRESTIGE_COINS + 250 * pres
        prof["prestige"] = pres + 1
        prof["prestige_tokens"] = int(prof.get("prestige_tokens", 0) or 0) + 1
        prof["xp"] = 0
        prof["coins"] = int(prof.get("coins", 0)) + coins
        _s3_save_profile(self)
        self.v7_acc_stats_refresh()
        self.s3_message = "PRESTIGE %d  +1 TOKEN  +%d COINS" % (pres + 1, coins)
        self.s3_message_until = _s3_time.time() + 3
        self.console.say("PRESTIGE %d - badge +1 token earned, level reset, +%d coins"
                         % (pres + 1, coins), YELLOW)

    def cmd_season(self, args):
        """season - current season, soft elo reset and saved badges"""
        self.v7_ensure()
        st = self.v7_rank_stats()
        self.console.say("season %s   elo %d   new season keeps half the "
                         "distance to 1000" % (V7_SEASON, st["elo"]), CYAN)
        badges = self.s3_profile.get("season_badges", [])
        if badges:
            for b in badges[-4:]:
                elo = int(b.get("elo", 0))
                self.console.say("  badge %-3s  %-8s %4d   LVL %d" % (
                    b.get("season", "?"), b.get("rank", "?"), elo,
                    int(b.get("level", 1))), _v7_rank_color(elo))
        else:
            self.console.say("  no archived season badges yet", GREY)

    def cmd_reset(self, args):
        """reset confirm - wipe this account (xp, elo, coins, inventory)"""
        self.v7_ensure()
        name = getattr(self, "v7_session", None)
        if not name:
            self.console.say("reset: sign in first (F3)", RED)
            return
        if not args or args[0].lower() not in ("confirm", "yes"):
            self.console.say("reset: this wipes every stat on '%s' - "
                             "type 'reset confirm'" % name, YELLOW)
            return
        prof = _v7_default_account_profile()
        if not _v7_profile_db_save(name, prof):
            self.console.say("reset: database write failed", RED)
            return
        self.v7_login_account(name, save_first=False)
        self.console.say("account reset: %s  (level 1, elo %d, 0 coins)"
                         % (name, V7_ELO_START), GREEN)

    # ----- TMD status + verified helper ------------------------------------ #
    @staticmethod
    def v7_tmd_client_module():
        path = os.path.join(V7_TMD_DIR, "tmd_client.py")
        if not os.path.isfile(path):
            return None
        name = "sniper_net_tmd_client"
        mod = sys.modules.get(name)
        if mod is not None and os.path.abspath(getattr(mod, "__file__", "")) == path:
            return mod
        import importlib.util as _ilu
        spec = _ilu.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            return None
        mod = _ilu.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod

    def v7_tmd_check(self, force=False, install=False):
        if getattr(self, "v7_tmd_busy", False):
            return
        now = _v5_now()
        if not force and now < getattr(self, "v7_tmd_next", 0.0):
            return
        self.v7_tmd_busy = True
        self.v7_tmd_next = now + V7_TMD_TICK
        threading.Thread(target=self.v7_tmd_worker, args=(install,),
                         daemon=True).start()

    def v7_tmd_worker(self, install=False):
        status = {"state": "not_configured", "label": "TMD NOT CONFIGURED",
                  "servers": [], "active": None, "helper_installed": False}
        try:
            client = self.v7_tmd_client_module()
            if client is not None:
                cfg = client.load_config(V7_TMD_CFG)
                if install:
                    result = client.install_helper(cfg, V7_TMD_DIR)
                    status = client.probe(cfg, V7_TMD_DIR)
                    if not result.get("ok"):
                        status["state"] = result.get("state", "helper_not_configured")
                        status["label"] = result.get("label", "HELPER NOT CONFIGURED")
                        status["helper_error"] = result.get("error", "")
                    else:
                        status["state"] = "helper_active"
                        status["label"] = result.get("label", "USING HELPER")
                        status["helper_installed"] = True
                else:
                    status = client.ensure_helper(cfg, V7_TMD_DIR)
        except Exception as exc:
            status["state"] = "error"
            status["label"] = "TMD STATUS ERROR"
            status["helper_error"] = str(exc)
        self.v7_tmd_q.put((status, install))

    def v7_tmd_update(self, dt):
        box = getattr(self, "v7_tmd_q", None)
        if box is None:
            self.v7_tmd_q = box = queue.Queue()
        try:
            status, install = box.get_nowait()
        except queue.Empty:
            status = None
        if status is not None:
            previous = getattr(self, "v7_tmd_status", {}).get("label", "")
            self.v7_tmd_status = status
            self.v7_tmd_busy = False
            if install or status.get("label") != previous:
                try:
                    self.console.say("TMD: " + status.get("label", "UNKNOWN"),
                                     GREEN if status.get("state") in
                                     ("online", "helper_active") else YELLOW)
                except Exception:
                    pass
            active = status.get("active") or {}
            update_url = str(active.get("update_url") or "").rstrip("/")
            if update_url and not getattr(self, "v7_update_url", ""):
                self.v7_update_url = update_url
                self.v7_update_on = True
                self.v7_update_next = 0.0
                self.v7_update_cfg_save()
                try:
                    self.console.say("TMD update source: " + update_url, GREEN)
                except Exception:
                    pass
        if _v5_now() >= getattr(self, "v7_tmd_next", 0.0):
            self.v7_tmd_check(force=True)

    def cmd_tmd(self, args):
        """tmd status | check | install-helper"""
        self.v7_ensure()
        sub = args[0].lower() if args else "status"
        if sub in ("install", "install-helper", "helper"):
            self.v7_tmd_check(force=True, install=True)
            self.console.say("TMD: installing configured helper after SHA-256 verification ...")
        elif sub in ("check", "refresh", "now"):
            self.v7_tmd_check(force=True)
            self.console.say("TMD: checking configured servers ...")
        elif sub == "status":
            status = getattr(self, "v7_tmd_status", {})
            self.console.say(status.get("label", "TMD NOT CONFIGURED"))
            for row in status.get("servers", []):
                self.console.say("  %s %s%s" % (
                    row.get("name", "TMD"),
                    "ONLINE" if row.get("online") else "OFFLINE",
                    (" %dms" % row["latency_ms"])
                    if row.get("latency_ms") is not None else ""))
        else:
            self.console.say("tmd status | check | install-helper")

    # ----- runtime console hacks ------------------------------------------ #
    def v7_hack_ready(self):
        self.v7_ensure()
        return self.state == "play" and self.player.hp > 0

    def v7_hack_duration(self, args, default, maximum=60.0):
        return max(1.0, min(maximum, float(args[0]) if args else default))

    def v7_hack_damage_enemy(self, enemy, damage, color=(255, 120, 90)):
        if enemy not in self.enemies or getattr(enemy, "hp", 0) <= 0:
            return False
        enemy.hp -= max(1, int(round(damage)))
        enemy.flash = 0.18
        self.burst(enemy.rect.center, color, 8, 170)
        if enemy.hp <= 0:
            self.enemies.remove(enemy)
            self.v7_hit = ("KILL", _v5_now() + 0.34)
            self.float_text("HACK ELIM", (enemy.rect.centerx, enemy.rect.y - 12),
                            (255, 190, 90))
        else:
            self.v7_hit = ("BODY", _v5_now() + 0.2)
        return True

    def v7_hack_move_enemies(self, radius, distance, pull):
        moved = 0
        px, py = self.player.cx, self.player.rect.centery
        for enemy in list(self.enemies):
            if getattr(enemy, "hp", 0) <= 0:
                continue
            ex, ey = enemy.rect.centerx, enemy.rect.centery
            dx, dy = px - ex, py - ey
            length = math.hypot(dx, dy)
            if length <= 0.001 or length > radius:
                continue
            amount = min(distance, length * 0.65) * (-1 if pull else 1)
            enemy.x += dx / length * amount
            enemy.rect.x = int(round(enemy.x))
            moved += 1
        return moved

    def v7_hack_update(self, dt):
        if self.state == "play" and self.player.hp > 0 \
                and _v5_now() < self.v7_hack_regen_until:
            self.player.hp = min(self.player.max_hp,
                                 self.player.hp + V7_HACK_REGEN_RATE * max(0.0, dt))

    def v7_hack_reset(self):
        self.v7_hack_speed_until = 0.0
        self.v7_hack_regen_until = 0.0
        self.v7_hack_aegis_until = 0.0
        self.v7_hack_ghost_until = 0.0

    def cmd_adrenaline(self, args):
        """adrenaline [seconds] - +60% movement speed (default 10s, max 60s)"""
        if not self.v7_hack_ready():
            self.console.say("adrenaline requires a live match", YELLOW)
            return
        seconds = self.v7_hack_duration(args, 10.0)
        self.v7_hack_speed_until = _v5_now() + seconds
        self.console.say("adrenaline active for %.1fs" % seconds, CYAN)

    def cmd_regen(self, args):
        """regen [seconds]  - regenerate 15 health per second (default 10s)"""
        if not self.v7_hack_ready():
            self.console.say("regen requires a live match", YELLOW)
            return
        seconds = self.v7_hack_duration(args, 10.0)
        self.v7_hack_regen_until = _v5_now() + seconds
        self.console.say("regeneration active for %.1fs" % seconds, GREEN)

    def cmd_aegis(self, args):
        """aegis [seconds]  - halve incoming damage (default 12s, max 60s)"""
        if not self.v7_hack_ready():
            self.console.say("aegis requires a live match", YELLOW)
            return
        seconds = self.v7_hack_duration(args, 12.0)
        self.v7_hack_aegis_until = _v5_now() + seconds
        self.console.say("aegis active for %.1fs" % seconds, CYAN)

    def cmd_dashreset(self, args):
        """dashreset        - clear the dash cooldown"""
        self.v6_ensure()
        self.v6_dash_cd = 0.0
        self.console.say("dash cooldown cleared", CYAN)

    def cmd_utilityreset(self, args):
        """utilityreset     - clear every utility cooldown"""
        self.v6_ensure()
        for utility in self.v6_util_ready:
            self.v6_util_ready[utility] = 0.0
        self.s3_medkit_ready = 0.0
        self.console.say("utility cooldowns cleared", CYAN)

    def cmd_blink(self, args):
        """blink [distance] - phase forward without crossing solid platforms"""
        if not self.v7_hack_ready():
            self.console.say("blink requires a live match", YELLOW)
            return
        distance = max(40.0, min(500.0, float(args[0]) if args else 220.0))
        p = self.player
        angle = self.aim_angle()
        dx, dy = math.cos(angle), math.sin(angle)
        origin = (p.cx, p.rect.centery)
        moved = 0.0
        while moved < distance:
            step = min(8.0, distance - moved)
            nx = max(0.0, min(self.world_w - p.w, p.x + dx * step))
            ny = max(0.0, min(self.world_h - p.h, p.y + dy * step))
            candidate = p.rect.move(int(round(nx - p.x)), int(round(ny - p.y)))
            if not self.cfg.get("noclip") and any(
                    candidate.colliderect(platform) for platform in self.platforms):
                break
            p.x, p.y = nx, ny
            p.rect.topleft = (int(round(nx)), int(round(ny)))
            moved += step
        p.vx = p.vy = 0.0
        p.on_ground = False
        self.v5_rings.append([origin[0], origin[1], 0.3, 0.3, (120, 220, 255)])
        self.v5_rings.append([p.cx, p.rect.centery, 0.35, 0.35, (120, 220, 255)])
        self.burst((p.cx, p.rect.centery), (120, 220, 255), 14, 210)
        self.console.say("blinked %.0f pixels" % moved, CYAN)

    def cmd_launch(self, args):
        """launch           - impulse upward with at least 900 units of force"""
        if not self.v7_hack_ready():
            self.console.say("launch requires a live match", YELLOW)
            return
        self.player.vy = -max(900.0, float(self.cfg.get("jump", 650.0)))
        self.player.on_ground = False
        self.burst(self.player.rect.center, (120, 220, 255), 16, 240)
        self.console.say("launch impulse applied", CYAN)

    def cmd_vacuum(self, args):
        """vacuum [radius]  - pull nearby enemies toward you (default 360)"""
        if not self.v7_hack_ready():
            self.console.say("vacuum requires a live match", YELLOW)
            return
        radius = max(80.0, min(800.0, float(args[0]) if args else 360.0))
        moved = self.v7_hack_move_enemies(radius, 170.0, True)
        self.console.say("vacuum moved %d enemies" % moved, CYAN)

    def cmd_repel(self, args):
        """repel [radius]   - push nearby enemies away (default 360)"""
        if not self.v7_hack_ready():
            self.console.say("repel requires a live match", YELLOW)
            return
        radius = max(80.0, min(800.0, float(args[0]) if args else 360.0))
        moved = self.v7_hack_move_enemies(radius, 190.0, False)
        self.console.say("repel moved %d enemies" % moved, CYAN)

    def cmd_blast(self, args):
        """blast [damage]  - radial runtime damage (default 80, max 500)"""
        if not self.v7_hack_ready():
            self.console.say("blast requires a live match", YELLOW)
            return
        damage = max(1.0, min(500.0, float(args[0]) if args else 80.0))
        x, y = self.player.cx, self.player.rect.centery
        hit = 0
        for enemy in list(self.enemies):
            dist = math.hypot(enemy.rect.centerx - x, enemy.rect.centery - y)
            if dist <= V7_HACK_BLAST_RADIUS:
                scaled = damage * (1.0 - 0.5 * dist / V7_HACK_BLAST_RADIUS)
                hit += int(self.v7_hack_damage_enemy(enemy, scaled))
        self.v5_rings.append([x, y, 0.55, 0.55, (255, 150, 80)])
        self.burst((x, y), (255, 150, 80), 30, 340)
        self.shake = max(self.shake, 8)
        self.console.say("blast hit %d enemies" % hit, YELLOW)

    def cmd_freeze(self, args):
        """freeze [seconds] - stun every enemy (default 8s, max 30s)"""
        if not self.v7_hack_ready():
            self.console.say("freeze requires a live match", YELLOW)
            return
        seconds = self.v7_hack_duration(args, 8.0, 30.0)
        for enemy in self.enemies:
            if getattr(enemy, "hp", 0) > 0:
                enemy.stun = max(float(getattr(enemy, "stun", 0.0)), seconds)
        self.console.say("froze %d enemies for %.1fs" % (len(self.enemies), seconds), CYAN)

    def cmd_shock(self, args):
        """shock [damage]  - damage and stun the nearest enemy (default 120)"""
        if not self.v7_hack_ready():
            self.console.say("shock requires a live match", YELLOW)
            return
        damage = max(1.0, min(500.0, float(args[0]) if args else 120.0))
        if not self.enemies:
            self.console.say("shock found no target", YELLOW)
            return
        target = min(self.enemies, key=lambda enemy: math.hypot(
            enemy.rect.centerx - self.player.cx,
            enemy.rect.centery - self.player.rect.centery))
        self.v7_hack_damage_enemy(target, damage, (120, 220, 255))
        if target in self.enemies:
            target.stun = max(float(getattr(target, "stun", 0.0)), 2.0)
        self.console.say("shock discharged", CYAN)

    def cmd_execute(self, args):
        """execute [percent] - eliminate enemies at or below 25% health"""
        if not self.v7_hack_ready():
            self.console.say("execute requires a live match", YELLOW)
            return
        percent = max(1.0, min(100.0, float(args[0]) if args else 25.0))
        killed = 0
        for enemy in list(self.enemies):
            if 0 < enemy.hp <= enemy.max_hp * percent / 100.0:
                killed += int(self.v7_hack_damage_enemy(enemy, enemy.hp, (255, 80, 80)))
        self.console.say("executed %d low-health enemies" % killed, YELLOW)

    def cmd_timeskip(self, args):
        """timeskip [seconds] - advance the FFA timer (default 30s, max 300s)"""
        if not self.v7_hack_ready() or self.v7_mode != "ffa" \
                or self.net.mode == "client" or getattr(self, "v7_ffa_done", False):
            self.console.say("timeskip requires an active host or solo FFA timer", YELLOW)
            return
        until = float(getattr(self, "v7_ffa_until", 0.0) or 0.0)
        if until <= _v5_now():
            self.console.say("FFA timer is not running", YELLOW)
            return
        seconds = max(1.0, min(300.0, float(args[0]) if args else 30.0))
        now = _v5_now()
        self.v7_ffa_until = max(now, until - seconds)
        if self.net.mode == "host":
            self.net._v7_ffa_until = self.v7_ffa_until
            self.v7_ffa_host_sync(force=True)
        self.console.say("FFA timer advanced by %.0fs" % seconds, YELLOW)

    def cmd_ghost(self, args):
        """ghost [seconds] - phase through platforms (default 8s, max 30s)"""
        if not self.v7_hack_ready():
            self.console.say("ghost requires a live match", YELLOW)
            return
        seconds = self.v7_hack_duration(args, 8.0, 30.0)
        self.v7_hack_ghost_until = _v5_now() + seconds
        self.console.say("ghost movement active for %.1fs" % seconds, CYAN)

    # ----- live updates (hot apply, no restart) ---------------------------- #
    def v7_update_cfg_load(self):
        url, on = "", True
        try:
            with open(V7_UPDATE_CFG, encoding="utf-8") as f:
                cfg = json.load(f)
            url = str(cfg.get("url", "") or "")
            on = bool(cfg.get("on", True))
        except (OSError, ValueError):
            pass
        self.v7_update_url = url
        self.v7_update_on = on

    def v7_update_cfg_save(self):
        try:
            _s3_atomic_write_json(V7_UPDATE_CFG,
                                  {"url": getattr(self, "v7_update_url", ""),
                                   "on": bool(getattr(self, "v7_update_on", True))})
        except OSError:
            pass

    def v7_update_check(self, force=False):
        url = (getattr(self, "v7_update_url", "") or "").strip()
        if not url or getattr(self, "v7_update_busy", False):
            return
        if not force and not getattr(self, "v7_update_on", True):
            return
        self.v7_update_busy = True
        threading.Thread(target=self.v7_update_worker, args=(url,),
                         daemon=True).start()

    def v7_update_worker(self, url):
        try:
            import hashlib as _hash
            import urllib.request as _url
            base = url.rstrip("/")
            with _url.urlopen(base + "/version.json", timeout=5) as r:
                meta = json.loads(r.read().decode("utf-8"))
            ver = str(meta.get("version", "")).strip()
            sha = str(meta.get("sha256", "")).strip().lower()
            if not ver or ver == getattr(self, "v7_live_version", ""):
                return
            os.makedirs(V7_UPDATE_DIR, exist_ok=True)
            safe = "".join(c if (c.isalnum() or c in "._-") else "_"
                           for c in ver)[:60]
            path = os.path.join(V7_UPDATE_DIR, "live-%s.py" % safe)
            need = True
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    need = bool(sha) and \
                        _hash.sha256(f.read()).hexdigest() != sha
            if need:
                with _url.urlopen(base + "/download", timeout=30) as r:
                    data = r.read()
                if sha and _hash.sha256(data).hexdigest() != sha:
                    return
                part = path + ".part"
                with open(part, "wb") as f:
                    f.write(data)
                os.replace(part, path)
            self.v7_update_q.put((path, ver))
        except Exception:
            pass
        finally:
            self.v7_update_busy = False

    def v7_live_apply(self, path, version=""):
        """swap this running Game onto new code without restarting"""
        tag = "sniper_live_%d" % int(_v5_now() * 1000)
        try:
            import importlib.util as _ilu
            import sys as _sys
            spec = _ilu.spec_from_file_location(tag, path)
            if spec is None or spec.loader is None:
                return False, "cannot load file"
            mod = _ilu.module_from_spec(spec)
            _sys.modules[tag] = mod
            spec.loader.exec_module(mod)
            new_cls = getattr(mod, "Game", None)
            if new_cls is None:
                self.v7_live_drop(tag)
                return False, "no Game class in update"
            gg_state = (int(getattr(self, "v7_gg_idx", 0)),
                        bool(getattr(self, "v7_gg_done", False)))
            report_open = bool(getattr(self, "v7_report_open", False))
            old = globals()
            for key in ("V7_DIR", "S3_SAVE_FILE", "V7_GUEST_SAVE",
                        "V7_ACCOUNT_DIR", "V7_DB_FILE", "V7_XHAIR_FILE",
                        "V7_CLIP_DIR", "V7_UPDATE_DIR", "V7_UPDATE_CFG",
                        "V7_TMD_DIR", "V7_TMD_CFG"):
                if key in old:
                    setattr(mod, key, old[key])
            try:
                _s3_save_profile(self)
            except (OSError, TypeError, ValueError):
                pass
            self.__class__ = new_cls
        except Exception as ex:
            self.v7_live_drop(tag)
            return False, "load failed: %s" % ex
        self.v5_state_ready = False
        self.v6_state_ready = False
        self.v7_state_ready = False
        for fn in ("v5_ensure", "v6_ensure", "v7_ensure"):
            try:
                getattr(self, fn)()
            except Exception:
                pass
        self.v7_gg_idx, self.v7_gg_done = gg_state
        self.v7_report_open = report_open
        self.v7_live_version = version or os.path.basename(path)
        self.v7_live_msg = ("UPDATE LIVE: " + self.v7_live_version,
                            _v5_now() + 8.0)
        self.s3_message = "UPDATE LIVE: " + self.v7_live_version
        self.s3_message_until = _s3_time.time() + 8
        try:
            self.console.say("live update applied: %s - no restart needed"
                             % self.v7_live_version, GREEN)
        except Exception:
            pass
        return True, self.v7_live_version

    @staticmethod
    def v7_live_drop(tag):
        import sys as _sys
        _sys.modules.pop(tag, None)

    def v7_live_update(self, dt):
        self.v7_session_gate()
        self.v7_tmd_update(dt)
        box = getattr(self, "v7_update_q", None)
        if box is None:
            self.v7_update_q = box = queue.Queue()
        item = None
        try:
            item = box.get_nowait()
        except queue.Empty:
            pass
        if item:
            ok, info = self.v7_live_apply(item[0], item[1])
            if ok:
                return
            self.v7_live_msg = ("UPDATE REJECTED: " + info, _v5_now() + 8.0)
            try:
                self.console.say("live update rejected: %s" % info, RED)
            except Exception:
                pass
        now = _v5_now()
        if getattr(self, "v7_update_url", "") and \
                getattr(self, "v7_update_on", True) and \
                now >= getattr(self, "v7_update_next", 0.0):
            self.v7_update_next = now + V7_UPDATE_TICK
            self.v7_update_check()

    def cmd_update(self, args):
        """update host HOST[:PORT] | on | off | now | status - live, no restart"""
        self.v7_ensure()
        sub = args[0].lower() if args else "status"
        if sub in ("host", "server", "url"):
            if len(args) < 2:
                self.console.say("update server: %s" % (
                    getattr(self, "v7_update_url", "") or "none"))
                return
            host = args[1].strip()
            if not host.lower().startswith(("http://", "https://")):
                host = "http://" + host
                if host.count(":") == 1:
                    host += ":8080"
            self.v7_update_url = host.rstrip("/")
            self.v7_update_on = True
            self.v7_update_next = 0.0
            self.v7_update_cfg_save()
            self.console.say("update server: %s" % self.v7_update_url, GREEN)
        elif sub in ("on", "off"):
            self.v7_update_on = sub == "on"
            self.v7_update_next = 0.0
            self.v7_update_cfg_save()
            self.console.say("auto update: %s" %
                             ("ON" if self.v7_update_on else "OFF"))
        elif sub in ("now", "check", "apply"):
            if not getattr(self, "v7_update_url", ""):
                self.console.say("update: set the host first - "
                                 "update host 192.168.1.5", YELLOW)
                return
            self.v7_update_check(force=True)
            self.console.say("update: checking %s ..." % self.v7_update_url)
        elif sub == "status":
            self.console.say("build %s   server %s   auto %s" % (
                getattr(self, "v7_live_version", V7_BUILD),
                getattr(self, "v7_update_url", "") or "none",
                "on" if getattr(self, "v7_update_on", True) else "off"))
        else:
            self.console.say("update host HOST[:PORT] | on | off | now | status")

    # ----- modes, perks, contracts ---------------------------------------- #
    def v7_cycle_mode(self, step=1):
        keys = [k for k, _ in V7_MODES]
        cur = keys.index(self.v7_mode) if self.v7_mode in keys else 0
        self.v7_mode = keys[(cur + step) % len(keys)]
        if self.net.mode == "host":
            self.net.v7_mode = self.v7_mode
            self.net._host_emit({"t": "mode", "mode": self.v7_mode})
        self.v7_reset_tdm(broadcast=True)
        self.v7_reset_gun_game()
        self.s3_profile["mode"] = self.v7_mode
        _s3_save_profile(self)
        self.s3_message = "MODE: " + V7_MODE_NAMES[self.v7_mode]
        self.s3_message_until = _s3_time.time() + 3

    def v7_cycle_perk(self):
        keys = [k for k, _ in V7_PERKS]
        cur = keys.index(self.v7_perk) if self.v7_perk in keys else 0
        self.v7_perk = keys[(cur + 1) % len(keys)]
        self.s3_profile["perk"] = self.v7_perk
        _s3_save_profile(self)
        self.s3_message = "PERK: " + dict(V7_PERKS)[self.v7_perk]
        self.s3_message_until = _s3_time.time() + 3

    def v7_contracts_refresh(self):
        prof = self.s3_profile
        today = datetime.now().strftime("%Y-%m-%d")
        if prof.get("contract_day") == today and prof.get("contracts"):
            return
        rng = random.Random(int(today.replace("-", "")))
        picks = rng.sample(V7_CONTRACT_POOL, 3)
        prof["contract_day"] = today
        prof["contracts"] = [{"kind": k, "need": n, "text": txt, "prog": 0,
                              "reward": rw, "paid": False}
                             for k, n, txt, rw in picks]
        _s3_save_profile(self)

    def v7_contract_kill(self, source, head, count):
        self.v7_contracts_refresh()
        prof = self.s3_profile
        contracts = prof.get("contracts", [])
        complete_before = bool(contracts) and all(
            c.get("paid") for c in contracts)
        src = (source or "").lower()
        amount = max(1, int(count))
        dirty = False
        for c in contracts:
            if c.get("paid"):
                continue
            hit = (c.get("kind") == "kills"
                   or (c.get("kind") == "headshots" and head)
                   or (c.get("kind") == "melee" and src in MELEE_SOURCES)
                   or (c.get("kind") == "fire" and "fire" in src))
            if not hit:
                continue
            c["prog"] = min(int(c.get("need", 1)), int(c.get("prog", 0)) + amount)
            dirty = True
            if c["prog"] >= int(c.get("need", 1)):
                c["paid"] = True
                prof["coins"] = int(prof.get("coins", 0)) + int(c.get("reward", 0))
                _s3_award(self, 250, "contract")
                self.float_text("CONTRACT DONE  +%d COINS" % c.get("reward", 0),
                                (self.player.cx, self.player.rect.y - 46), YELLOW)
        complete_now = bool(contracts) and all(c.get("paid") for c in contracts)
        today = prof.get("contract_day", datetime.now().strftime("%Y-%m-%d"))
        if complete_now and not complete_before and prof.get("contract_set_day") != today:
            prof["contract_set_day"] = today
            prof["contract_sets"] = int(prof.get("contract_sets", 0)) + 1
            prof["coins"] = int(prof.get("coins", 0)) + V7_CONTRACT_SET_COINS
            _s3_award(self, V7_CONTRACT_SET_XP, "contract_set")
            self.float_text("DAILY SET  +%d COINS" % V7_CONTRACT_SET_COINS,
                            (self.player.cx, self.player.rect.y - 76), GREEN)
            dirty = True
        if dirty:
            _s3_save_profile(self)

    def v7_contracts_key(self, ev):
        if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_l):
            self.state = "menu"

    def v7_draw_contracts(self):
        self.v7_contracts_refresh()
        self.v7_click_actions = []
        s = self.screen
        s.fill((3, 7, 14))
        prof = self.s3_profile
        contracts = prof.get("contracts", [])
        done = sum(1 for c in contracts if c.get("paid"))
        total = len(contracts)
        title = self.big.render("DAILY CONTRACTS // FIELD OPERATIONS", True, CYAN)
        s.blit(title, (W // 2 - title.get_width() // 2, 28))
        date = self.font.render(prof.get("contract_day", ""), True, GREY)
        s.blit(date, (W // 2 - date.get_width() // 2, 82))
        summary = self.font.render("COMPLETED  %d / %d     SETS CLEARED  %d" %
                                   (done, total, int(prof.get("contract_sets", 0))),
                                   True, WHITE)
        s.blit(summary, (W // 2 - summary.get_width() // 2, 108))
        for i, c in enumerate(contracts[:3]):
            panel = pygame.Rect(130, 146 + i * 126, W - 260, 112)
            box = pygame.Surface(panel.size, pygame.SRCALPHA)
            box.fill((8, 20, 32, 245))
            s.blit(box, panel.topleft)
            paid = bool(c.get("paid"))
            col = GREEN if paid else CYAN
            pygame.draw.rect(s, col, panel, 1, border_radius=4)
            label = "%02d   %s" % (i + 1, c.get("text", "contract").upper())
            s.blit(self.font.render(label, True, WHITE), (panel.x + 18, panel.y + 14))
            status = "COMPLETE" if paid else "IN PROGRESS"
            s.blit(self.font.render(status, True, col), (panel.right - 142, panel.y + 14))
            need = max(1, int(c.get("need", 1)))
            prog = min(need, max(0, int(c.get("prog", 0))))
            bar = pygame.Rect(panel.x + 18, panel.y + 50, panel.width - 36, 14)
            pygame.draw.rect(s, (24, 43, 58), bar)
            if prog:
                pygame.draw.rect(s, col, (bar.x, bar.y, int(bar.width * prog / need), bar.height))
            progress = self.font.render("%d / %d" % (prog, need), True, WHITE)
            s.blit(progress, (panel.right - 92, panel.y + 74))
            reward = self.font.render("REWARD  %d COINS + 250 XP" %
                                      int(c.get("reward", 0)), True, (255, 215, 120))
            s.blit(reward, (panel.x + 18, panel.y + 74))
        bonus_day = prof.get("contract_set_day", "")
        bonus_paid = bool(total) and bonus_day == prof.get("contract_day", "")
        bonus = ("SET BONUS  +%d COINS + %d XP   //   %s" %
                 (V7_CONTRACT_SET_COINS, V7_CONTRACT_SET_XP,
                  "CLAIMED" if bonus_paid else "COMPLETE ALL THREE"))
        s.blit(self.font.render(bonus, True, GREEN if bonus_paid else YELLOW),
               (W // 2 - self.font.size(bonus)[0] // 2, 536))
        self.v7_button(pygame.Rect(W // 2 - 90, 606, 180, 36),
                       pygame.K_l, label="BACK [L]")
        foot = self.font.render("PROGRESS SAVES AFTER EVERY QUALIFYING KILL   //   L / ESC BACK",
                                True, GREY)
        s.blit(foot, (W // 2 - foot.get_width() // 2, 664))

    def v7_reset_gun_game(self):
        self.v7_gg_idx = 0
        self.v7_gg_done = False
        if self.v7_mode == "gun_game":
            self.v6_equip_gun(V7_GUN_LADDER[0], remember=False)

    def v7_open_report(self):
        self.v7_report_open = True

    def v7_gg_advance(self, count=1):
        if self.v7_mode != "gun_game" or self.v7_gg_done or self.state != "play":
            return
        self.v7_gg_idx = min(len(V7_GUN_LADDER), self.v7_gg_idx + 1)
        if self.v7_gg_idx >= len(V7_GUN_LADDER):
            self.v7_gg_idx = len(V7_GUN_LADDER)
            self.v7_gg_done = True
            self.score += 500
            self.v5_banner = ("GUN GAME CHAMPION", _v5_now() + 4.0)
            self.float_text("GUN GAME CHAMPION!", (self.player.cx, self.player.rect.y - 50), YELLOW)
            self.v7_open_report()
            return
        idx = V7_GUN_LADDER[self.v7_gg_idx]
        self.v6_equip_gun(idx, remember=False)
        self.s3_message = "GUN GAME %d/%d: %s" % (self.v7_gg_idx + 1, len(V7_GUN_LADDER),
                                                  S3_WEAPONS[idx]["name"])
        self.s3_message_until = _s3_time.time() + 2.5
        self.float_text("GUN GAME: " + S3_WEAPONS[idx]["name"],
                        (self.player.cx, self.player.rect.y - 46), CYAN)

    def v7_medal(self, key):
        prof = self.s3_profile
        medals = prof.setdefault("medals", {})
        medals[key] = int(medals.get(key, 0) or 0) + 1
        label = next((n for k, n, _d in V7_MEDALS if k == key), key.upper())
        self.v7_medal_msg = ("MEDAL  " + label, _v5_now() + 2.5)
        if self.state == "play":
            self.float_text(label, (self.player.cx, self.player.rect.y - 88),
                            (255, 220, 120))
        _s3_save_profile(self)

    def v7_medal_kill(self, head, count=1):
        seen = self.v7_medal_seen
        n = max(1, int(count))
        first = int(getattr(self, "v7_match_kills", 0) or 0) == 0
        self.v7_match_kills = int(getattr(self, "v7_match_kills", 0) or 0) + n
        if first and "first_blood" not in seen:
            seen.add("first_blood")
            self.v7_medal("first_blood")
        if int(getattr(self, "v6_streak", 0) or 0) >= 2 and "double" not in seen:
            seen.add("double")
            self.v7_medal("double")
        if head:
            self.v7_head_kills = int(getattr(self, "v7_head_kills", 0) or 0) + n
            if self.v7_head_kills >= 3 and "headhunter" not in seen:
                seen.add("headhunter")
                self.v7_medal("headhunter")
        if self.player.hp <= 25 and "clutch" not in seen:
            seen.add("clutch")
            self.v7_medal("clutch")

    def v7_medals_key(self, ev):
        if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_n):
            self.state = "menu"

    def v7_draw_medals(self):
        self.v7_click_actions = []
        s = self.screen
        s.fill((3, 7, 14))
        head = self.big.render("MEDALS // SERVICE RECORD", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 30))
        prof = self.s3_profile
        medals = prof.get("medals") or {}
        total = sum(int(v or 0) for v in medals.values())
        s.blit(self.font.render("TOTAL EARNED %d" % total, True, YELLOW),
               (W // 2 - 300, 76))
        y = 116
        for key, label, desc in V7_MEDALS:
            n = int(medals.get(key, 0) or 0)
            col = (255, 220, 120) if n else (120, 130, 145)
            s.blit(self.font.render("%-11s x%-4d  %s" % (label, n, desc), True, col),
                   (W // 2 - 300, y))
            y += 30
        self.v7_button(pygame.Rect(W // 2 - 60, 610, 120, 34), pygame.K_ESCAPE)

    # ----- career records + map mastery ----------------------------------- #
    def v7_reset_match_stats(self):
        self.v7_match_stats = {"shots": 0, "hits": 0, "kills": 0,
                               "headshots": 0, "deaths": 0}
        self.v7_career_shot_hit = False
        self.v7_gun_head_kills = 0
        self.v7_match_recorded = False
        self.v7_record_result = None
        self.v7_report_open = False

    def v7_ffa_rows(self):
        scores = None
        if self.v7_mode == "ffa":
            if self.net.mode == "host":
                scores = getattr(self.net, "_v7_ffa_scores", None)
            elif self.net.mode == "client":
                scores = getattr(self, "v7_ffa_scores", None)
        if scores is not None:
            rows = []
            for raw_name, raw_kills in scores.items():
                name = str(raw_name)[:16]
                if not name:
                    continue
                try:
                    kills = max(0, int(raw_kills))
                except (TypeError, ValueError):
                    continue
                rows.append({"name": name, "kills": kills,
                             "score": int(self.score) if name == self.net.name
                             else kills * 100,
                             "local": name == self.net.name})
            if not rows:
                rows.append({"name": self.net.name, "kills": int(self.kills),
                             "score": int(self.score), "local": True})
            rows.sort(key=lambda row: (-row["kills"], -row["score"],
                                       row["name"].casefold()))
            return rows
        rows = [{"name": "YOU", "kills": max(0, int(getattr(self, "kills", 0))),
                 "score": max(0, int(getattr(self, "score", 0))), "local": True}]
        for name, info in getattr(self, "v7_remotes", {}).items():
            try:
                rows.append({"name": str(name)[:16],
                             "kills": max(0, int(info.get("kills", 0))),
                             "score": max(0, int(info.get("score", 0))),
                             "local": False})
            except (TypeError, ValueError):
                continue
        rows.sort(key=lambda row: (-row["kills"], -row["score"],
                                   row["name"].casefold()))
        return rows

    def v7_ffa_status(self):
        rows = self.v7_ffa_rows()
        until = float(getattr(self, "v7_ffa_until", 0.0) or 0.0)
        remaining = max(0, int(math.ceil(until - _v5_now()))) if until else 0
        return {"remaining": remaining, "rows": rows,
                "leader": rows[0] if rows else None,
                "done": bool(getattr(self, "v7_ffa_done", False)),
                "winner": str(getattr(self, "v7_ffa_winner", ""))}

    def v7_ffa_host_sync(self, force=False):
        if self.net.mode != "host" or self.v7_mode != "ffa":
            return False
        scores = getattr(self.net, "_v7_ffa_scores", None)
        if scores is None:
            scores = self.net._v7_ffa_scores = {}
        scores[self.net.name] = max(int(scores.get(self.net.name, 0)),
                                    int(self.kills))
        return _v7_net_ffa_sync(self.net, force=force)

    def v7_ffa_sync_msg(self):
        if self.net.mode != "host":
            return None
        return _v7_net_ffa_msg(self.net)

    def v7_ffa_apply_sync(self, msg):
        if self.v7_mode != "ffa" or self.net.mode not in ("host", "client") \
                or self.state != "play":
            return False
        try:
            map_idx = int(msg.get("map"))
            remaining = int(msg.get("remaining", 0))
        except (TypeError, ValueError, OverflowError):
            return False
        if map_idx != self.map_idx or not isinstance(msg.get("scores"), dict) \
                or len(msg["scores"]) > 32 or not 0 <= remaining <= V7_FFA_SECONDS:
            return False
        match_id = str(msg.get("match_id", ""))[:64]
        done = msg.get("done")
        if not match_id or not isinstance(done, bool):
            return False
        scores = {}
        for raw_name, raw_kills in msg["scores"].items():
            name = str(raw_name)[:16]
            if not name:
                return False
            try:
                kills = int(raw_kills)
            except (TypeError, ValueError, OverflowError):
                return False
            if kills < 0 or kills > 1000000:
                return False
            scores[name] = kills
        if self.net.name not in scores:
            return False
        winner = str(msg.get("winner", ""))[:16]
        if done:
            if not winner:
                winner = "DRAW"
            if winner != "DRAW" and winner not in scores:
                return False
        elif winner:
            return False
        old_id = str(getattr(self, "v7_match_id", ""))
        was_done = bool(getattr(self, "v7_ffa_done", False))
        if (not old_id or old_id != match_id) and not (done and was_done):
            self.v7_reset()
        self.v7_match_id = match_id
        self.v7_ffa_scores = scores
        self.kills = scores[self.net.name]
        if self.net.mode == "client" and (not was_done or old_id != match_id):
            now = _v5_now()
            self.v7_match_t0 = now - (V7_FFA_SECONDS - remaining)
            self.v7_ffa_until = now + remaining if not done else now
        self.v7_ffa_done = done
        self.v7_ffa_winner = winner
        self.v7_ffa_standings = self.v7_ffa_rows() if done else []
        if done and not was_done:
            self.v7_open_report()
        return True

    def v7_ffa_finish(self):
        if self.v7_mode != "ffa" or getattr(self, "v7_ffa_done", False) \
                or self.net.mode == "client":
            return False
        if self.net.mode == "host":
            scores = getattr(self.net, "_v7_ffa_scores", None)
            if scores is None:
                scores = self.net._v7_ffa_scores = {}
            scores[self.net.name] = max(int(scores.get(self.net.name, 0)),
                                        int(self.kills))
        rows = self.v7_ffa_rows()
        top_kills = rows[0]["kills"] if rows else 0
        leaders = [row for row in rows if row["kills"] == top_kills]
        self.v7_ffa_standings = rows
        self.v7_ffa_winner = leaders[0]["name"] if len(leaders) == 1 else "DRAW"
        self.v7_ffa_done = True
        if self.net.mode == "host":
            self.net._v7_ffa_done = True
            self.net._v7_ffa_winner = self.v7_ffa_winner
            self.net._v7_ffa_standings = [dict(row) for row in rows]
            _v7_net_ffa_sync(self.net, force=True)
        self.v7_open_report()
        return True

    def v7_ffa_tick(self):
        if self.v7_mode != "ffa" or self.state != "play" \
                or getattr(self, "v7_ffa_done", False) \
                or self.net.mode == "client":
            return False
        if self.net.mode == "host":
            self.v7_ffa_host_sync()
        until = float(getattr(self, "v7_ffa_until", 0.0) or 0.0)
        if until and _v5_now() >= until:
            return self.v7_ffa_finish()
        return False

    def v7_match_won(self):
        if self.v7_mode == "gun_game":
            return bool(self.v7_gg_done)
        if self.v7_mode == "tdm" and self.net.mode in ("host", "client"):
            return bool(self.v7_tdm_winner) and self.v7_tdm_winner == self.v7_team
        if self.v7_mode == "ffa":
            winner = getattr(self, "v7_ffa_winner", "")
            return bool(getattr(self, "v7_ffa_done", False)) and (
                winner == "YOU" or (self.net.mode in ("host", "client")
                                    and winner == self.net.name))
        return (int(getattr(self, "kills", 0)) >= 5
                or int(getattr(self, "wave", 1)) >= 2)

    def v7_match_rating(self):
        if not self.v7_match_won():
            return "-"
        if int(getattr(self, "kills", 0)) >= 8 \
                or int(getattr(self, "v6_streak_best", 0)) >= 5:
            return "S"
        return "A" if int(getattr(self, "kills", 0)) >= 5 else "B"

    def v7_map_record(self, idx, create=False):
        maps = self.s3_profile.setdefault("map_stats", {})
        current = maps.get(str(idx))
        rec = dict(current) if isinstance(current, dict) else {}
        for key, value in _v7_map_default().items():
            rec.setdefault(key, value)
        if create:
            maps[str(idx)] = rec
        return rec

    def v7_map_medal(self, rec):
        if int(rec.get("clears", 0) or 0) <= 0:
            return 0
        if (int(rec.get("best_score", 0) or 0) >= V7_MAP_GOLD_SCORE
                or int(rec.get("best_wave", 0) or 0) >= V7_MAP_GOLD_WAVE):
            return 3
        if (int(rec.get("best_score", 0) or 0) >= V7_MAP_SILVER_SCORE
                or int(rec.get("best_wave", 0) or 0) >= V7_MAP_SILVER_WAVE):
            return 2
        return 1

    def v7_career_accuracy(self):
        career = self.s3_profile.get("career", {})
        shots = int(career.get("shots", 0) or 0)
        hits = int(career.get("hits", 0) or 0)
        return min(100.0, 100.0 * hits / shots) if shots else 0.0

    def v7_apply_win_streak(self, won):
        career = self.s3_profile.setdefault("career", {})
        if not isinstance(career, dict):
            career = {}
            self.s3_profile["career"] = career
        try:
            current = max(0, int(career.get("win_streak", 0) or 0))
        except (TypeError, ValueError):
            current = 0
        try:
            best = max(0, int(career.get("best_win_streak", 0) or 0))
        except (TypeError, ValueError):
            best = 0
        current = current + 1 if won else 0
        record = current > best
        best = max(best, current)
        career["win_streak"] = current
        career["best_win_streak"] = best
        return current, best, record

    def v7_record_match(self):
        if getattr(self, "v7_match_recorded", False):
            return None
        self.v7_match_recorded = True
        prof = self.s3_profile
        _v7_ensure_record_profile(prof)
        career = prof["career"]
        stats = getattr(self, "v7_match_stats", {}) or {}
        kills = max(0, int(getattr(self, "kills", 0)),
                    int(stats.get("kills", 0) or 0))
        headshots = max(0, int(stats.get("headshots", 0) or 0))
        deaths = max(0, int(stats.get("deaths", 0) or 0))
        shots = max(0, int(stats.get("shots", 0) or 0))
        hits = max(0, int(stats.get("hits", 0) or 0))
        secs = max(0, int(_v5_now() - getattr(self, "v7_match_t0", _v5_now())))
        streak = max(0, int(getattr(self, "v6_streak_best", 0)))
        score = max(0, int(getattr(self, "score", 0)))
        wave = max(1, int(getattr(self, "wave", 1)))
        won = self.v7_match_won()
        rating = self.v7_match_rating()
        mode = getattr(self, "v7_mode", "ffa")
        if mode not in V7_MODE_NAMES:
            mode = "ffa"
        map_idx = int(getattr(self, "map_idx", 0))
        map_idx = max(0, min(len(MAPS) - 1, map_idx))
        map_name = MAPS[map_idx]["name"]
        rec = self.v7_map_record(map_idx, create=True)
        old_map = dict(rec)
        old_kills = int(career.get("kills", 0) or 0)
        old_deaths = int(career.get("deaths", 0) or 0)
        old_shots = int(career.get("shots", 0) or 0)
        old_hits = int(career.get("hits", 0) or 0)
        old_streak = int(career.get("best_streak", 0) or 0)
        win_streak, best_win_streak, new_win_best = self.v7_apply_win_streak(won)

        career["kills"] = old_kills + kills
        career["headshots"] = int(career.get("headshots", 0) or 0) + headshots
        career["deaths"] = old_deaths + deaths
        career["shots"] = old_shots + shots
        career["hits"] = old_hits + hits
        career["matches"] = int(career.get("matches", 0) or 0) + 1
        career["wins"] = int(career.get("wins", 0) or 0) + (1 if won else 0)
        career["best_streak"] = max(old_streak, streak)
        career["playtime"] = int(career.get("playtime", 0) or 0) + secs
        modes = career.setdefault("modes", {})
        if not isinstance(modes, dict):
            modes = {}
            career["modes"] = modes
        mode_rec = modes.setdefault(mode, {"matches": 0, "wins": 0, "kills": 0})
        mode_rec["matches"] = int(mode_rec.get("matches", 0) or 0) + 1
        mode_rec["wins"] = int(mode_rec.get("wins", 0) or 0) + (1 if won else 0)
        mode_rec["kills"] = int(mode_rec.get("kills", 0) or 0) + kills

        rec["runs"] = int(rec.get("runs", 0) or 0) + 1
        rec["clears"] = int(rec.get("clears", 0) or 0) + (1 if won else 0)
        rec["best_score"] = max(int(rec.get("best_score", 0) or 0), score)
        rec["best_wave"] = max(int(rec.get("best_wave", 0) or 0), wave)
        if won and (rec.get("best_time") is None
                    or secs < int(rec.get("best_time"))):
            rec["best_time"] = secs
        earned = 0
        if won:
            if score >= V7_MAP_GOLD_SCORE or wave >= V7_MAP_GOLD_WAVE:
                earned = 3
            elif score >= V7_MAP_SILVER_SCORE or wave >= V7_MAP_SILVER_WAVE:
                earned = 2
            else:
                earned = 1
        rec["medal"] = max(int(rec.get("medal", 0) or 0), earned)

        bests = []
        if score > int(old_map.get("best_score", 0) or 0) and score > 0:
            bests.append(("SCORE", str(score)))
        if wave > int(old_map.get("best_wave", 0) or 0) and wave > 1:
            bests.append(("WAVE", str(wave)))
        old_time = old_map.get("best_time")
        if won and secs > 0 and (old_time is None or secs < int(old_time)):
            bests.append(("FASTEST", "%d:%02d" % divmod(secs, 60)))
        if streak > old_streak and streak > 0:
            bests.append(("STREAK", "x%d" % streak))
        if earned > int(old_map.get("medal", 0) or 0) and earned:
            bests.append(("MEDAL", V7_MAP_MEDALS[earned]))

        entry = {"at": datetime.now().isoformat(timespec="seconds"),
                 "map": map_name, "mode": mode, "kills": kills,
                 "headshots": headshots, "deaths": deaths, "shots": shots,
                 "hits": hits, "streak": streak, "score": score,
                 "wave": wave, "won": bool(won), "rating": rating,
                 "time": secs}
        history = prof.setdefault("match_history", [])
        history.insert(0, entry)
        del history[V7_HISTORY_LIMIT:]
        self.v7_record_result = {"map": map_name, "medal": earned,
                                 "matches": int(career["matches"]),
                                 "win_streak": win_streak,
                                 "best_win_streak": best_win_streak,
                                 "new_win_best": new_win_best,
                                 "bests": bests[:3]}
        _s3_save_profile(self)
        return entry

    def v7_recent_matches(self):
        history = self.s3_profile.get("match_history", [])
        if not isinstance(history, list):
            return []
        return [entry for entry in history if isinstance(entry, dict)][:V7_HISTORY_LIMIT]

    def v7_recent_form(self, limit=5):
        entries = self.v7_recent_matches()[:max(1, min(int(limit), V7_HISTORY_LIMIT))]
        return " ".join("W" if entry.get("won") else "L"
                        for entry in reversed(entries)) or "-"

    def v7_history_clamp(self):
        entries = self.v7_recent_matches()
        sel = max(0, min(int(getattr(self, "v7_history_sel", 0) or 0),
                         max(0, len(entries) - 1)))
        self.v7_history_sel = sel
        return entries

    def v7_history_select(self, delta):
        entries = self.v7_history_clamp()
        if entries:
            self.v7_history_sel = (self.v7_history_sel + delta) % len(entries)

    def v7_history_accuracy(self, entry):
        if "shots" not in entry:
            return None
        shots = max(0, int(entry.get("shots", 0) or 0))
        if not shots:
            return 0.0
        hits = max(0, min(shots, int(entry.get("hits", 0) or 0)))
        return 100.0 * hits / shots

    def v7_match_benchmarks(self, entry):
        prof = self.s3_profile if isinstance(self.s3_profile, dict) else {}
        career = prof.get("career") if isinstance(prof.get("career"), dict) else {}

        def number(mapping, key):
            try:
                return max(0, int(mapping.get(key, 0) or 0))
            except (TypeError, ValueError):
                return 0

        matches = max(number(career, "matches"), number(prof, "matches"),
                      number(prof, "ranked_matches"))
        kills = max(number(career, "kills"), number(prof, "kills"))
        deaths = number(career, "deaths")
        heads = number(career, "headshots")
        shots = number(career, "shots")
        hits = min(shots, number(career, "hits"))
        entry_kills = number(entry, "kills")
        entry_deaths = number(entry, "deaths")
        entry_heads = number(entry, "headshots")
        entry_shots = number(entry, "shots")
        entry_hits = min(entry_shots, number(entry, "hits"))
        career_kd = kills / deaths if deaths else float(kills)
        entry_kd = entry_kills / entry_deaths if entry_deaths else float(entry_kills)
        entry_accuracy = (100.0 * entry_hits / entry_shots
                          if "shots" in entry and entry_shots else
                          0.0 if "shots" in entry else None)
        specs = (
            ("kills", float(entry_kills),
             float(kills) / matches if matches else None, 1, False),
            ("kd", entry_kd, career_kd if matches else None, 2, False),
            ("head_rate", 100.0 * entry_heads / entry_kills if entry_kills else 0.0,
             100.0 * heads / kills if matches and kills else None, 1, True),
            ("accuracy", entry_accuracy,
             100.0 * hits / shots if matches and shots else None, 1, True),
        )
        rows = {}
        for key, value, average, digits, percent in specs:
            average_txt = ("--" if average is None else
                           "AVG %.*f%s" % (digits, average, "%" if percent else ""))
            delta = 0.0 if value is None or average is None else value - average
            direction = (1 if delta > 0.0001 else -1 if delta < -0.0001 else 0)
            delta_txt = ("" if value is None or average is None else
                         "%.*f" % (digits, 0.0) if direction == 0 else
                         "%+.*f" % (digits, delta))
            rows[key] = {"average": average_txt,
                         "delta": delta_txt,
                         "direction": direction,
                         "color": GREEN if direction > 0 else
                                  RED if direction < 0 else GREY}
        return rows

    def v7_history_open(self):
        if not self.v7_history_clamp():
            return False
        self.state = "gomatchdetail"
        return True

    def v7_match_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_c, pygame.K_RETURN,
                      pygame.K_KP_ENTER, pygame.K_SPACE):
            self.state = "gocareer"
            return
        if ev.key in (pygame.K_UP, pygame.K_w, pygame.K_LEFT):
            self.v7_history_select(-1)
        elif ev.key in (pygame.K_DOWN, pygame.K_s, pygame.K_RIGHT):
            self.v7_history_select(1)
        elif pygame.K_1 <= ev.key <= pygame.K_9:
            entries = self.v7_history_clamp()
            idx = ev.key - pygame.K_1
            if idx < len(entries):
                self.v7_history_sel = idx

    def v7_career_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_c):
            self.state = "menu"
        elif ev.key == pygame.K_b:
            self.state = "gomaps"
            self.v7_map_sel = max(0, min(len(MAPS) - 1,
                                        int(getattr(self, "map_idx", 0))))
        elif ev.key in (pygame.K_UP, pygame.K_w):
            self.v7_history_select(-1)
        elif ev.key in (pygame.K_DOWN, pygame.K_s):
            self.v7_history_select(1)
        elif pygame.K_1 <= ev.key <= pygame.K_9:
            entries = self.v7_history_clamp()
            idx = ev.key - pygame.K_1
            if idx < len(entries):
                self.v7_history_sel = idx
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.v7_history_open()

    def v7_maps_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_b):
            self.state = "menu"
            return
        if ev.key == pygame.K_c:
            self.state = "gocareer"
            return
        if ev.key in (pygame.K_UP, pygame.K_w):
            self.v7_map_sel = (self.v7_map_sel - 1) % len(MAPS)
        elif ev.key in (pygame.K_DOWN, pygame.K_s):
            self.v7_map_sel = (self.v7_map_sel + 1) % len(MAPS)
        elif pygame.K_1 <= ev.key <= pygame.K_9 \
                and ev.key - pygame.K_1 < len(MAPS):
            self.v7_map_sel = ev.key - pygame.K_1
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.start_map(self.v7_map_sel)

    def v7_draw_career(self):
        self.v7_click_actions = []
        s = self.screen
        prof = getattr(self, "s3_profile", {})
        career = prof.get("career", {})
        panel = pygame.Rect(W // 2 - 430, 64, 860, 590)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 242))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        title = self.med.render("CAREER RECORD  [C]", True, CYAN)
        s.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 14))
        kills = int(career.get("kills", 0) or 0)
        heads = int(career.get("headshots", 0) or 0)
        deaths = int(career.get("deaths", 0) or 0)
        matches = int(career.get("matches", 0) or 0)
        wins = int(career.get("wins", 0) or 0)
        kd = kills / deaths if deaths else float(kills)
        win_rate = 100.0 * wins / matches if matches else 0.0
        play = int(career.get("playtime", 0) or 0)
        summary = [
            ("KILLS", str(kills)), ("HEADSHOTS", str(heads)),
            ("DEATHS", str(deaths)), ("K/D", "%.2f" % kd),
            ("ACCURACY", "%.1f%%" % self.v7_career_accuracy()),
            ("MATCHES", str(matches)), ("WINS", str(wins)),
            ("WIN RATE", "%.1f%%" % win_rate),
            ("KILL STREAK", "x%d" % int(career.get("best_streak", 0) or 0)),
            ("WIN STREAK", "x%d" % int(career.get("win_streak", 0) or 0)),
            ("BEST WIN", "x%d" % int(career.get("best_win_streak", 0) or 0)),
            ("PLAYTIME", "%d:%02d" % divmod(play, 60)),
        ]
        for i, (label, value) in enumerate(summary):
            col = i % 2
            row = i // 2
            x = panel.x + 28 + col * 410
            y = panel.y + 62 + row * 28
            s.blit(self.font.render(label, True, GREY), (x, y))
            img = self.font.render(value, True, WHITE)
            s.blit(img, (x + 150 - img.get_width(), y))
        y = panel.y + 220
        s.blit(self.font.render("MODE RECORDS", True, (150, 220, 255)),
               (panel.x + 28, y))
        y += 28
        modes = career.get("modes", {})
        for key, label in V7_MODES:
            rec = modes.get(key, {}) if isinstance(modes, dict) else {}
            txt = "%-16s  M%3d  W%3d  K%5d" % (
                label, int(rec.get("matches", 0) or 0),
                int(rec.get("wins", 0) or 0), int(rec.get("kills", 0) or 0))
            s.blit(self.font.render(txt, True, WHITE), (panel.x + 28, y))
            y += 23
        y += 12
        entries = self.v7_history_clamp()
        heading = "RECENT MATCHES   FORM  %s" % self.v7_recent_form()
        if entries:
            heading += "  %d/%d" % (self.v7_history_sel + 1, len(entries))
        s.blit(self.font.render(heading, True, (255, 210, 90)),
               (panel.x + 28, y))
        y += 26
        if not entries:
            s.blit(self.font.render("No completed matches recorded yet.", True, GREY),
                   (panel.x + 28, y))
        else:
            start = max(0, min(self.v7_history_sel - 2, len(entries) - 5))
            for idx in range(start, min(start + 5, len(entries))):
                entry = entries[idx]
                row = pygame.Rect(panel.x + 20, y - 4, 820, 21)
                selected = idx == self.v7_history_sel
                if selected:
                    pygame.draw.rect(s, (24, 52, 76), row)
                self.v7_click_actions.append(
                    (row, lambda pick=idx: setattr(self, "v7_history_sel", pick)))
                stamp = str(entry.get("at", ""))[5:16]
                result = "WIN " if entry.get("won") else "LOSS"
                col = (150, 255, 190) if entry.get("won") else (255, 135, 135)
                txt = "%s %s  %-18s %-16s %s  K%-3d HS%-3d D%-2d  %5d" % (
                    ">" if selected else " ", stamp,
                    str(entry.get("map", "?"))[:18],
                    V7_MODE_NAMES.get(entry.get("mode"), "FFA")[:16], result,
                    int(entry.get("kills", 0) or 0),
                    int(entry.get("headshots", 0) or 0),
                    int(entry.get("deaths", 0) or 0), int(entry.get("score", 0) or 0))
                s.blit(self.font.render(txt, True, col), (panel.x + 28, y))
                y += 21
        self.v7_button(pygame.Rect(panel.x, panel.y + 560, 210, 30), pygame.K_ESCAPE)
        self.v7_button(pygame.Rect(panel.x + 210, panel.y + 560, 240, 30), pygame.K_b)
        if entries:
            self.v7_button(pygame.Rect(panel.x + 450, panel.y + 560, 210, 30),
                           pygame.K_RETURN, label="INSPECT [ENTER]")
        pygame.draw.rect(s, (3, 7, 18), (0, H - 54, W, 54))
        foot = self.font.render(
            "CLICK: match / INSPECT   UP/DOWN select   ENTER inspect   ESC/C back   B maps",
            True, GREY)
        s.blit(foot, (panel.centerx - foot.get_width() // 2, H - 42))

    def v7_draw_match_detail(self):
        self.v7_click_actions = []
        entries = self.v7_history_clamp()
        if not entries:
            self.state = "gocareer"
            self.v7_draw_career()
            return
        entry = entries[self.v7_history_sel]
        s = self.screen
        panel = pygame.Rect(W // 2 - 430, 64, 860, 590)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 246))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        title = self.med.render("MATCH INSPECTOR  [C]", True, CYAN)
        s.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 14))
        won = bool(entry.get("won"))
        result = "VICTORY" if won else "DEFEAT"
        result_col = (150, 255, 190) if won else (255, 135, 135)
        s.blit(self.med.render(result, True, result_col),
               (panel.x + 28, panel.y + 62))
        rating = str(entry.get("rating", "-") or "-")
        rating_img = self.med.render("RATING " + rating, True, (255, 210, 90))
        s.blit(rating_img, (panel.x + 822 - rating_img.get_width(), panel.y + 62))
        map_name = str(entry.get("map", "?"))
        mode_name = V7_MODE_NAMES.get(entry.get("mode"), "FFA")
        s.blit(self.font.render("%s  //  %s" % (map_name, mode_name), True, WHITE),
               (panel.x + 28, panel.y + 102))
        s.blit(self.font.render(str(entry.get("at", "Unknown date")), True, GREY),
               (panel.x + 28, panel.y + 128))
        legend = self.font.render("CAREER AVG   DELTA", True, GREY)
        s.blit(legend, (panel.x + 822 - legend.get_width(), panel.y + 128))
        kills = max(0, int(entry.get("kills", 0) or 0))
        deaths = max(0, int(entry.get("deaths", 0) or 0))
        heads = max(0, int(entry.get("headshots", 0) or 0))
        kd = kills / deaths if deaths else float(kills)
        head_rate = 100.0 * heads / kills if kills else 0.0
        accuracy = self.v7_history_accuracy(entry)
        accuracy_txt = "--" if accuracy is None else "%.1f%%" % accuracy
        secs = max(0, int(entry.get("time", 0) or 0))
        benchmarks = self.v7_match_benchmarks(entry)
        rows = [
            ("KILLS", str(kills), "kills"), ("DEATHS", str(deaths), None),
            ("K/D", "%.2f" % kd, "kd"), ("HEADSHOTS", str(heads), None),
            ("HEADSHOT RATE", "%.1f%%" % head_rate, "head_rate"),
            ("SCORE", str(max(0, int(entry.get("score", 0) or 0))), None),
            ("WAVE", str(max(1, int(entry.get("wave", 1) or 1))), None),
            ("ACCURACY", accuracy_txt, "accuracy"),
            ("BEST STREAK", "x%d" % max(0, int(entry.get("streak", 0) or 0)), None),
            ("DURATION", "%d:%02d" % divmod(secs, 60), None),
        ]
        for i, (label, value, benchmark_key) in enumerate(rows):
            col = i % 2
            row = i // 2
            x = panel.x + 28 + col * 410
            y = panel.y + 174 + row * 38
            s.blit(self.font.render(label, True, GREY), (x, y))
            s.blit(self.font.render(value, True, WHITE), (x, y + 17))
            if benchmark_key is not None:
                benchmark = benchmarks[benchmark_key]
                avg_img = self.font.render(benchmark["average"], True, GREY)
                avg_x = x + 92
                s.blit(avg_img, (avg_x, y + 17))
                if benchmark["delta"]:
                    delta_img = self.font.render(benchmark["delta"], True,
                                                 benchmark["color"])
                    s.blit(delta_img, (avg_x + avg_img.get_width() + 8, y + 17))
        bar_y = panel.y + 390
        for label, value, col in (("ACCURACY", accuracy, CYAN),
                                  ("HEADSHOT RATE", head_rate, (255, 210, 90))):
            s.blit(self.font.render(label, True, GREY), (panel.x + 28, bar_y))
            pygame.draw.rect(s, (25, 35, 48),
                             (panel.x + 190, bar_y + 3, 480, 14))
            if value is not None:
                pygame.draw.rect(s, col,
                                 (panel.x + 190, bar_y + 3,
                                  int(480 * max(0.0, min(100.0, value)) / 100.0), 14))
            value_txt = "NOT RECORDED" if value is None else "%.1f%%" % value
            s.blit(self.font.render(value_txt, True, col),
                   (panel.x + 690, bar_y))
            bar_y += 34
        if "shots" not in entry:
            s.blit(self.font.render("Legacy match: shot accuracy was not stored.", True, GREY),
                   (panel.x + 28, panel.y + 462))
        self.v7_button(pygame.Rect(panel.x + 28, panel.y + 520, 220, 34),
                       pygame.K_UP, label="PREV [UP]")
        self.v7_button(pygame.Rect(panel.x + 268, panel.y + 520, 220, 34),
                       pygame.K_DOWN, label="NEXT [DOWN]")
        self.v7_button(pygame.Rect(panel.x + 600, panel.y + 520, 232, 34),
                       pygame.K_c, label="CAREER [C]")
        pygame.draw.rect(s, (3, 7, 18), (0, H - 54, W, 54))
        foot = self.font.render(
            "AVG = career average   UP/DOWN or W/S change match   ENTER/ESC/C back",
            True, GREY)
        s.blit(foot, (panel.centerx - foot.get_width() // 2, H - 42))

    def v7_draw_maps(self):
        self.v7_click_actions = []
        s = self.screen
        prof = getattr(self, "s3_profile", {})
        sel = max(0, min(len(MAPS) - 1, int(getattr(self, "v7_map_sel", 0))))
        panel = pygame.Rect(W // 2 - 430, 64, 860, 590)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 242))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        title = self.med.render("MAP MASTERY  [B]", True, CYAN)
        s.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 14))
        for i, meta in enumerate(MAPS):
            y = panel.y + 66 + i * 58
            self.v7_click_actions.append((
                pygame.Rect(panel.x + 14, y - 5, 350, 50),
                lambda idx=i: setattr(self, "v7_map_sel", idx)))
            if i == sel:
                pygame.draw.rect(s, (28, 54, 78), (panel.x + 14, y - 5, 350, 50))
            rec = self.v7_map_record(i)
            medal = self.v7_map_medal(rec)
            col = V7_MAP_MEDAL_COLORS[medal] if i == sel else GREY
            s.blit(self.font.render("%d  %s" % (i + 1, meta["name"]), True, col),
                   (panel.x + 26, y))
            s.blit(self.font.render("%-6s  RUNS %d  CLEARS %d" % (
                V7_MAP_MEDALS[medal], int(rec.get("runs", 0) or 0),
                int(rec.get("clears", 0) or 0)), True, col),
                   (panel.x + 26, y + 22))
        rec = self.v7_map_record(sel)
        medal = self.v7_map_medal(rec)
        rx = panel.x + 400
        if 0 <= sel < len(getattr(self, "thumbs", [])):
            s.blit(self.thumbs[sel], (rx, panel.y + 70))
        name = self.med.render(MAPS[sel]["name"], True, WHITE)
        s.blit(name, (rx, panel.y + 238))
        medal_img = self.med.render(V7_MAP_MEDALS[medal], True,
                                    V7_MAP_MEDAL_COLORS[medal])
        s.blit(medal_img, (rx, panel.y + 278))
        best_time = rec.get("best_time")
        time_txt = "-" if best_time is None else "%d:%02d" % divmod(int(best_time), 60)
        rows = [
            ("RUNS", str(int(rec.get("runs", 0) or 0))),
            ("CLEARS", str(int(rec.get("clears", 0) or 0))),
            ("BEST SCORE", str(int(rec.get("best_score", 0) or 0))),
            ("BEST WAVE", str(int(rec.get("best_wave", 0) or 0))),
            ("FASTEST CLEAR", time_txt),
        ]
        y = panel.y + 322
        for label, value in rows:
            s.blit(self.font.render(label, True, GREY), (rx, y))
            img = self.font.render(value, True, WHITE)
            s.blit(img, (rx + 390 - img.get_width(), y))
            y += 27
        if int(rec.get("runs", 0) or 0) == 0:
            s.blit(self.font.render("No runs recorded yet.", True, GREY),
                   (rx, panel.y + 478))
        self.v7_button(pygame.Rect(panel.x + 400, panel.y + 550, 180, 32),
                       pygame.K_RETURN, label="PLAY")
        self.v7_button(pygame.Rect(panel.x + 590, panel.y + 550, 130, 32), pygame.K_c)
        self.v7_button(pygame.Rect(panel.x + 720, panel.y + 550, 140, 32), pygame.K_ESCAPE)
        pygame.draw.rect(s, (3, 7, 18), (0, H - 54, W, 54))
        foot = self.font.render("CLICK: map / PLAY / CAREER / BACK   ENTER play", True, GREY)
        s.blit(foot, (panel.centerx - foot.get_width() // 2, H - 42))

    def v7_register_kill(self, source, head=False, count=1):
        result = _v7_prev_kill(self, source, head, count)
        self.v7_ensure()
        if self.state == "play":
            self.v7_dash_recharge(count)
            stats = getattr(self, "v7_match_stats", None)
            if stats is not None:
                stats["kills"] = int(stats.get("kills", 0)) + max(1, int(count))
                if head:
                    stats["headshots"] = int(stats.get("headshots", 0)) + max(1, int(count))
        self.v7_contract_kill(source, head, count)
        self.v7_gg_advance(count)
        self.v7_mastery_add(source, count)
        if self.state == "play" and getattr(self, "v7_revenge", False):
            self.v7_revenge = False
            self.v7_mk_msg = ("REVENGE", _v5_now() + 2.0)
            self.float_text("REVENGE", (self.player.cx, self.player.rect.y - 74),
                            (255, 120, 220))
        if self.state == "play":
            self.v7_medal_kill(head, count)
        if self.state == "play" \
                and int(getattr(self, "v6_streak", 0)) >= V7_BOUNTY_STREAK:
            gain = V7_BOUNTY_COINS * max(1, int(count))
            prof = self.s3_profile
            prof["coins"] = int(prof.get("coins", 0)) + gain
            self.v7_bounty_msg = ("BOUNTY +%d" % gain, _v5_now() + 1.8)
            self.float_text("BOUNTY +%d" % gain,
                            (self.player.cx, self.player.rect.y - 60), (255, 210, 90))
            _s3_save_profile(self)
        if not getattr(self, "v7_in_shoot", False):
            self.v7_clip_trigger(head=head, weapon=source)
        return result

    def v7_mastery_add(self, source, count=1):
        if not source:
            return
        prof = self.s3_profile
        m = prof.setdefault("mastery", {})
        old = int(m.get(source, 0) or 0)
        new = old + max(1, int(count))
        m[source] = new
        lv0, lv1 = old // V7_MASTERY_STEP, new // V7_MASTERY_STEP
        if lv1 > lv0:
            gain = V7_MASTERY_COINS * (lv1 - lv0)
            prof["coins"] = int(prof.get("coins", 0)) + gain
            self.v7_mastery_msg = ("%s MASTERY LVL %d  +%d COINS"
                                   % (source.upper(), lv1, gain), _v5_now() + 2.5)
            if self.state == "play":
                self.float_text("MASTERY LVL %d  +%d" % (lv1, gain),
                                (self.player.cx, self.player.rect.y - 44),
                                (150, 220, 255))
            _s3_save_profile(self)

    def v7_hurt_enemy(self, e, dmg, head, source, explosive=False):
        self.v7_ensure()
        hp0 = int(getattr(e, "hp", 0) or 0)
        result = _v7_prev_hurt(self, e, dmg, head, source, explosive)
        if self.state == "play" and getattr(self, "v7_in_shoot", False) \
                and hp0 > 0 and int(dmg) > 0:
            self.v7_career_shot_hit = True
        if hp0 > 0:
            if int(getattr(e, "hp", 0)) <= 0 or e not in self.enemies:
                self.v7_hit = ("KILL", _v5_now() + 0.34)
            else:
                self.v7_hit = ("HEAD" if head else "BODY", _v5_now() + 0.2)
        return result

    def v7_draw_hitmarker(self):
        if self.state != "play":
            return
        kind, until = getattr(self, "v7_hit", ("", 0.0))
        now = _v5_now()
        if kind and now < until:
            alpha = int(255 * min(1.0, (until - now) / 0.12))
            if kind == "KILL":
                col, size, w = (255, 76, 76, alpha), 20, 4
            elif kind == "HEAD":
                col, size, w = (255, 190, 70, alpha), 16, 4
            else:
                col, size, w = (255, 246, 210, alpha), 12, 3
            surf = pygame.Surface((72, 72), pygame.SRCALPHA)
            for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                pygame.draw.line(surf, col, (36 + dx * 8, 36 + dy * 8),
                                 (36 + dx * size, 36 + dy * size), w)
            if kind == "KILL":
                pygame.draw.circle(surf, col, (36, 36), 24, 2)
            mx, my = pygame.mouse.get_pos()
            self.screen.blit(surf, (mx - 36, my - 36))
            return
        if self.v5_hitmarker > 0:
            _v7_prev_hitmarker(self)

    def v7_note_streak(self, best):
        if best <= 0:
            return
        prof = self.s3_profile
        top = prof.setdefault("streak_top", [])
        top.append(int(best))
        top.sort(reverse=True)
        del top[5:]
        _s3_save_profile(self)

    def v7_spawn_wave(self, n=None):
        self.v7_ensure()
        if getattr(self, "v7_mode", "ffa") == "duel":
            return
        if self.v7_elite_due and not any(
                getattr(e, "elite", None) for e in self.enemies):
            self.score += 250
            self.player.reserve += 12
            self.v7_elite_clears += 1
            self.v7_elite_due = False
            msg = "ELITE WAVE CLEAR  +250 SCORE  +12 AMMO"
            self.v7_elite_msg = (msg, _v5_now() + 3.0)
            self.float_text("ELITE CLEAR +250", (self.player.cx, self.player.rect.y - 54),
                            (255, 210, 100))
            self.s3_message = msg
            self.s3_message_until = _s3_time.time() + 3
        before = {id(e) for e in self.enemies}
        result = _v7_prev_spawn_wave(self, n)
        elite = (self.state == "play" and self.wave % V7_ELITE_EVERY == 0
                 and not getattr(self, "v5_practice", False))
        fresh = [e for e in self.enemies if id(e) not in before]
        self.v7_elite_wave = bool(elite and fresh)
        if self.v7_elite_wave:
            for enemy, kind in zip(fresh[:2], V7_ELITE_TYPES):
                enemy.elite = kind
                if kind == "BULWARK":
                    enemy.hp = enemy.max_hp = 200
                    enemy.speed *= 0.8
                else:
                    enemy.hp = enemy.max_hp = 140
                    enemy.aim_time *= 0.7
                    enemy.speed *= 1.15
            self.v7_elite_due = True
            self.v7_elite_msg = ("ELITE WAVE  -  BULWARK + DEADEYE", _v5_now() + 3.0)
        return result

    # ----- movement + world pickups --------------------------------------- #
    def v7_wall_side(self, reach=4):
        p = self.player
        probes = ((1, pygame.Rect(p.rect.right, p.rect.y + 4,
                                  reach, p.h - 8)),
                  (-1, pygame.Rect(p.rect.left - reach, p.rect.y + 4,
                                   reach, p.h - 8)))
        for side, probe in probes:
            if any(probe.colliderect(pl) for pl in self.platforms):
                return side
        return 0

    def v7_mantle(self):
        p = self.player
        now = _v5_now()
        if self.state != "play" or p.hp <= 0 or p.on_ground \
                or self.chat.open or self.console.open \
                or now < self.v7_mantle_until:
            return False
        for pl in self.platforms:
            if pl.w < 40 or p.rect.top < pl.top + 8 \
                    or p.rect.bottom > pl.top + 54:
                continue
            target_x = None
            if p.vx >= 0 and -22 <= p.rect.right - pl.left <= 6:
                target_x = pl.left + 16
            elif p.vx <= 0 and -22 <= pl.right - p.rect.left <= 6:
                target_x = pl.right - p.w - 16
            if target_x is None:
                continue
            momentum = p.vx * 0.35
            p.teleport(target_x, pl.top - p.h)
            p.vx = momentum
            p.vy = 0.0
            p.on_ground = True
            self.v7_mantle_until = now + 0.45
            self.v7_mantle_buf = 0.0
            self.v7_wall_jump_buf = 0.0
            self.v7_wall_jump_lock = 0.0
            self.v7_fast_fall_active = False
            self.burst(p.rect.midbottom, (170, 225, 255), 12, 180)
            self.float_text("MANTLE", (p.cx, p.rect.y - 24), (170, 225, 255))
            return True
        return False

    def v7_buffer_mantle(self):
        self.v7_ensure()
        p = self.player
        now = _v5_now()
        if self.state != "play" or p.hp <= 0 or p.on_ground \
                or self.chat.open or self.console.open \
                or self.cfg.get("fly") or self.cfg.get("noclip") \
                or now < self.v7_mantle_until or abs(p.vx) <= 40.0:
            return False
        for pl in self.platforms:
            if pl.w < 40 or p.rect.top < pl.top + 8 \
                    or p.rect.bottom > pl.top + 54:
                continue
            if p.vx > 0 and -34 <= p.rect.right - pl.left <= 6:
                self.v7_mantle_buf = now + 0.15
                return True
            if p.vx < 0 and -34 <= pl.right - p.rect.left <= 6:
                self.v7_mantle_buf = now + 0.15
                return True
        return False

    def v7_mantle_buffer_update(self):
        self.v7_ensure()
        now = _v5_now()
        if now < self.v7_mantle_buf and self.v7_mantle():
            return True
        if now >= self.v7_mantle_buf:
            self.v7_mantle_buf = 0.0
        return False

    def v7_buffer_wall_jump(self):
        self.v7_ensure()
        p = self.player
        now = _v5_now()
        if self.state != "play" or p.hp <= 0 or p.on_ground \
                or self.chat.open or self.console.open \
                or self.cfg.get("fly") or self.cfg.get("noclip") \
                or now < self.v7_wall_jump_cd or abs(p.vx) <= 40.0:
            return False
        side = self.v7_wall_side(34)
        if not side or p.vx * side <= 40.0:
            return False
        self.v7_wall_jump_buf = now + 0.15
        return True

    def v7_wall_jump_buffer_update(self):
        self.v7_ensure()
        now = _v5_now()
        if now < self.v7_wall_jump_buf and self.v7_wall_jump():
            return True
        if now >= self.v7_wall_jump_buf:
            self.v7_wall_jump_buf = 0.0
        return False

    def v7_wall_jump(self):
        self.v7_ensure()
        p = self.player
        now = _v5_now()
        if self.state != "play" or p.hp <= 0 or p.on_ground \
                or self.chat.open or self.console.open \
                or self.cfg.get("fly") or self.cfg.get("noclip") \
                or now < self.v7_wall_jump_cd:
            return False
        side = self.v7_wall_side()
        if not side:
            return False
        jump = max(1.0, float(self.cfg.get("jump", 650.0)))
        p.vy = min(float(p.vy), -jump * 0.95)
        p.vx = -side * 340.0
        p.on_ground = False
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_cd = now + 0.18
        self.v7_wall_jump_lock = now + 0.12
        self.v7_wall_jump_vx = p.vx
        self.v7_wall_slide_active = False
        self.v7_wall_slide_side = 0
        self.v7_fast_fall_active = False
        self.burst(p.rect.center, (220, 240, 255), 10, 180)
        self.float_text("WALL JUMP", (p.cx, p.rect.y - 24), (220, 240, 255))
        return True

    def v7_wall_slide_update(self):
        self.v7_ensure()
        p = self.player
        now = _v5_now()
        active = False
        side = 0
        if self.state == "play" and p.hp > 0 and not p.on_ground \
                and not self.chat.open and not self.console.open \
                and not self.cfg.get("fly") and not self.cfg.get("noclip") \
                and not self.v7_fast_fall_active and p.vy >= 0 \
                and now >= self.v7_wall_slide_lock:
            try:
                keys = pygame.key.get_pressed()
                move = int(bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])) - \
                    int(bool(keys[pygame.K_a] or keys[pygame.K_LEFT]))
            except (IndexError, TypeError, AttributeError):
                move = 0
            if move:
                side = self.v7_wall_side()
                if side == move:
                    active = True
                    p.vy = min(float(p.vy), 180.0)
        if active and not self.v7_wall_slide_active:
            contact_x = p.rect.right if side > 0 else p.rect.left
            self.burst((contact_x, p.rect.centery), (190, 225, 255), 6, 100)
            self.float_text("WALL SLIDE", (p.cx, p.rect.y - 24), (190, 225, 255))
        self.v7_wall_slide_active = active
        self.v7_wall_slide_side = side if active else 0
        return active

    def v7_fast_fall(self):
        p = self.player
        now = _v5_now()
        if self.state != "play" or p.hp <= 0 or p.on_ground \
                or self.chat.open or self.console.open or self.cfg.get("fly") \
                or now < self.v7_fast_fall_until:
            return False
        p.vy = max(1100.0, float(p.vy))
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_lock = 0.0
        self.v7_wall_slide_active = False
        self.v7_wall_slide_side = 0
        self.v7_wall_slide_lock = now + 0.35
        self.v7_fast_fall_active = True
        self.v7_fast_fall_until = now + 0.35
        self.burst((p.cx, p.rect.bottom - 6), (180, 205, 255), 8, 140)
        self.float_text("FAST FALL", (p.cx, p.rect.y - 24), (180, 205, 255))
        return True

    def v7_dash_recharge(self, count=1):
        self.v7_ensure()
        p = self.player
        if self.state != "play" or p.hp <= 0 \
                or self.chat.open or self.console.open:
            return 0.0
        now = _v5_now()
        remaining = max(0.0, self.v6_dash_cd - now)
        refund = min(remaining, V7_KILL_DASH_REFUND * max(1, int(count)))
        if refund <= 0.0:
            return 0.0
        self.v6_dash_cd = max(now, self.v6_dash_cd - refund)
        self.float_text("DASH RECHARGE", (p.cx, p.rect.y - 104),
                        (150, 255, 190))
        return refund

    def v7_hard_land(self):
        p = self.player
        if self.state != "play" or p.hp <= 0 or not p.on_ground \
                or not self.v7_fast_fall_active:
            return False
        self.v7_fast_fall_active = False
        now = _v5_now()
        refund = min(0.35, max(0.0, self.v6_dash_cd - now))
        if refund > 0.0:
            self.v6_dash_cd = max(now, self.v6_dash_cd - refund)
        self.v7_smoke.append([p.rect.midbottom[0], p.rect.midbottom[1], 0.0])
        self.burst(p.rect.midbottom, (190, 205, 225), 12, 180)
        self.float_text("HARD LANDING", (p.cx, p.rect.y - 26),
                        (185, 210, 255))
        if refund > 0.0:
            self.float_text("DASH REFUND", (p.cx, p.rect.y - 64),
                            (150, 255, 190))
        self.shake = max(self.shake, 5)
        return True

    def v7_dash_jump(self):
        self.v7_ensure()
        p = self.player
        now = _v5_now()
        if self.state != "play" or p.hp <= 0 or p.on_ground \
                or self.chat.open or self.console.open \
                or self.cfg.get("fly") or self.cfg.get("noclip") \
                or now >= self.v6_dash_until:
            return False
        jump = max(1.0, float(self.cfg.get("jump", 650.0)))
        p.vy = min(float(p.vy), -jump)
        p.on_ground = False
        self.v6_dash_until = 0.0
        self.v7_mantle_buf = 0.0
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_lock = 0.0
        self.v7_wall_slide_active = False
        self.v7_wall_slide_side = 0
        self.v7_wall_slide_lock = now + 0.18
        self.v7_fast_fall_active = False
        self.burst(p.rect.midbottom, (180, 225, 255), 10, 170)
        self.float_text("DASH JUMP", (p.cx, p.rect.y - 48), (180, 225, 255))
        return True

    def v7_dash_status(self):
        remaining = max(0.0, self.v6_dash_cd - _v5_now())
        if remaining <= 0.0:
            return {"text": "DASH READY", "color": (150, 255, 190),
                    "remaining": 0.0}
        seconds = math.ceil(remaining * 10.0) / 10.0
        return {"text": "DASH %.1fs" % seconds, "color": (120, 220, 255),
                "remaining": remaining}

    def v7_dash_direction(self):
        d = 0
        v = 0
        try:
            keys = pygame.key.get_pressed()
            d = int(bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])) - \
                int(bool(keys[pygame.K_a] or keys[pygame.K_LEFT]))
            v = int(bool(keys[pygame.K_s] or keys[pygame.K_DOWN])) - \
                int(bool(keys[pygame.K_w] or keys[pygame.K_UP]))
        except (IndexError, TypeError, AttributeError):
            d = 0
            v = 0
        if d == 0 and v == 0:
            d = 1 if math.cos(self.aim_angle()) >= 0 else -1
        return d, v

    def v7_buffer_dash(self):
        self.v7_ensure()
        now = _v5_now()
        if self.state != "play" or self.player.hp <= 0 \
                or self.chat.open or self.console.open:
            return False
        remaining = self.v6_dash_cd - now
        if remaining < 0.0 or remaining > 0.15:
            return False
        self.v7_dash_buf_dir = self.v7_dash_direction()
        self.v7_dash_buf = now + 0.15
        return True

    def v7_dash_buffer_update(self):
        self.v7_ensure()
        if not self.v7_dash_buf:
            return False
        now = _v5_now()
        if self.state != "play" or self.player.hp <= 0 \
                or self.chat.open or self.console.open:
            self.v7_dash_buf = 0.0
            self.v7_dash_buf_dir = (0, 0)
            return False
        if now >= self.v6_dash_cd and self.v7_dash(self.v7_dash_buf_dir):
            return True
        if now >= self.v7_dash_buf:
            self.v7_dash_buf = 0.0
            self.v7_dash_buf_dir = (0, 0)
        return False

    def v7_dash(self, direction=None):
        result = _v7_prev_dash(self, direction)
        if result:
            self.v7_dash_buf = 0.0
            self.v7_dash_buf_dir = (0, 0)
            self.v7_mantle_buf = 0.0
            self.v7_wall_jump_buf = 0.0
            self.v7_wall_jump_lock = 0.0
            self.v7_wall_slide_active = False
            self.v7_wall_slide_side = 0
            self.v7_wall_slide_lock = _v5_now() + 0.18
        if result:
            self.v7_fast_fall_active = False
        if result and self.v7_perk == "dash":
            self.v6_dash_cd = max(_v5_now(), self.v6_dash_cd - 0.5)
            self.float_text("DASH CAPACITOR", (self.player.cx, self.player.rect.y - 40),
                            (120, 220, 255))
        return result

    def v7_reload(self):
        p = self.player
        before = p.reload_t
        result = _v7_prev_reload(self)
        if before <= 0 and self.v7_perk == "reload" and p.reload_t > 0:
            p.reload_t *= 0.7
            p.reload_total = max(0.01, p.reload_total * 0.7)
            self.float_text("QUICK HANDS", (p.cx, p.rect.y - 26), (120, 255, 170))
        return result

    def v7_live_accuracy(self):
        p = self.player
        if self.state != "play" or p.hp <= 0:
            return None
        stats = self.v7_match_stats
        shots = max(0, int(stats.get("shots", 0) or 0))
        hits = max(0, min(shots, int(stats.get("hits", 0) or 0)))
        accuracy = 100.0 * hits / shots if shots else None
        text = ("ACC --  0/0" if accuracy is None else
                "ACC %.1f%%  %d/%d" % (accuracy, hits, shots))
        return {"shots": shots, "hits": hits, "accuracy": accuracy,
                "text": text}

    def v7_reload_status(self):
        p = self.player
        if p.hp <= 0 or p.reload_t <= 0:
            return None
        total = max(0.01, float(getattr(p, "reload_total", 1.8)))
        remaining = max(0.0, float(p.reload_t))
        progress = max(0.0, min(1.0, 1.0 - remaining / total))
        return {"percent": int(round(progress * 100)),
                "remaining": remaining,
                "text": "RELOADING %d%%  %.1fs" % (
                    int(round(progress * 100)), remaining)}

    def v7_ammo_status(self):
        p = self.player
        if p.hp <= 0 or p.reload_t > 0 or self.cfg.get("infammo"):
            return None
        if int(p.reserve) <= 0:
            return None
        mag = max(0, int(p.mag))
        if mag == 0:
            return {"level": "empty", "text": "EMPTY - RELOAD [R]",
                    "color": RED}
        threshold = max(1, (max(1, int(p.mag_size)) + 3) // 4)
        if mag <= threshold:
            return {"level": "low", "text": "LOW AMMO - RELOAD [R]",
                    "color": (255, 190, 70)}
        return None

    def v7_spawn_duel(self):
        e = self.spawn_enemy()
        if e is None:
            return
        hp = 220 + 60 * max(0, self.v7_duel_round - 1)
        e.hp = e.max_hp = hp
        try:
            e.speed = float(getattr(e, "speed", 90.0)) * 1.15
        except (TypeError, ValueError):
            pass
        self.s3_message = "DUEL ROUND %d  -  %d HP" % (self.v7_duel_round, hp)
        self.s3_message_until = _s3_time.time() + 3

    def v7_reset_duel(self):
        self.v7_duel_round = 1
        self.v7_duel_wait = 0.0
        self.enemies = []
        self.spawn_wave(0)
        self.v7_spawn_duel()

    def v7_reset_tdm(self, broadcast=False):
        self.v7_team_scores = {"blue": 0, "red": 0}
        self.v7_tdm_winner = ""
        self.v7_tdm_msg = ("", 0.0)
        if self.net.mode == "host":
            self.net._v7_team_scores = dict(self.v7_team_scores)
            self.net._v7_tdm_winner = ""
            self.net._v7_last_hit = {}
            if broadcast and self.v7_mode == "tdm":
                self.net._host_emit(_v7_net_teamscore_msg(self.net))

    def v7_tdm_apply(self, msg):
        if self.v7_mode != "tdm":
            return False
        try:
            blue, red = int(msg.get("blue")), int(msg.get("red"))
        except (TypeError, ValueError):
            return False
        if not (0 <= blue <= V7_TDM_TARGET and 0 <= red <= V7_TDM_TARGET):
            return False
        winner = msg.get("winner", "")
        if winner not in ("", "blue", "red"):
            return False
        scores = {"blue": blue, "red": red}
        if winner:
            other = "red" if winner == "blue" else "blue"
            if scores[winner] != V7_TDM_TARGET or scores[other] >= V7_TDM_TARGET:
                return False
        elif blue >= V7_TDM_TARGET or red >= V7_TDM_TARGET:
            return False
        self.v7_team_scores = scores
        self.v7_tdm_winner = winner
        by = str(msg.get("by", ""))[:16]
        victim = str(msg.get("victim", ""))[:16]
        now = _v5_now()
        if winner:
            self.v7_tdm_msg = ("%s WINS  %d - %d" % (winner.upper(), blue, red), now + 5.0)
        elif by == self.net.name and victim and victim != self.net.name:
            self.v7_tdm_msg = ("TEAM KILL  %s  ->  %d - %d" % (victim, blue, red), now + 2.2)
        return True

    # ----- net sync -------------------------------------------------------- #
    def v7_poll_net(self):
        self.v7_ensure()
        pending = []
        while True:
            try:
                msg = self.net.inbox.get_nowait()
            except queue.Empty:
                break
            t = msg.get("t")
            if t == "state":
                self.v7_apply_remote(msg)
                continue
            if t == "hit":
                self.v7_net_hit(msg)
                continue
            if t == "ping":
                self.v7_ping_apply(msg)
                continue
            if t == "teamscore":
                self.v7_tdm_apply(msg)
                continue
            if t == "ffa_sync":
                self.v7_ffa_apply_sync(msg)
                continue
            if t == "team":
                team = msg.get("team")
                if team in V7_TDM_COLORS:
                    self.v7_team = team
                    self.v7_teams[self.net.name] = team
                continue
            if t == "mode":
                mode = msg.get("mode")
                if mode in V7_MODE_NAMES and mode != self.v7_mode:
                    self.v7_mode = mode
                    self.v7_reset_gun_game()
                continue
            if t == "elo":
                name = msg.get("name")
                try:
                    peer_elo = int(msg.get("elo"))
                except (TypeError, ValueError):
                    peer_elo = None
                if peer_elo is not None and name and name != self.net.name:
                    self.v7_net_elos[name] = peer_elo
                continue
            if t == "pvpko":
                self.v7_lan_result(msg)
                continue
            pending.append(msg)
        for msg in pending:
            self.net.inbox.put(msg)
        _v7_prev_poll(self)

    def v7_apply_remote(self, msg):
        name = msg.get("name")
        if not name or name == self.net.name:
            return
        try:
            self.v7_remotes[name] = {
                "x": float(msg.get("x", 0)), "y": float(msg.get("y", 0)),
                "hp": int(msg.get("hp", 100)), "w": int(msg.get("w", 0)),
                "team": msg.get("team", "red"), "score": int(msg.get("score", 0)),
                "kills": int(msg.get("kills", 0)), "seen": _v5_now()}
        except (TypeError, ValueError):
            pass
        try:
            peer_elo = int(msg.get("elo"))
        except (TypeError, ValueError):
            peer_elo = None
        if peer_elo is not None:
            self.v7_net_elos[name] = peer_elo

    def v7_net_hit(self, msg):
        self.v7_ensure()
        by = str(msg.get("by", "?"))[:16]
        if msg.get("target") != self.net.name or by == self.net.name:
            return
        if self.v7_mode == "tdm":
            attacker = self.v7_remotes.get(by)
            if attacker is None or attacker.get("team") == self.v7_team:
                return
        try:
            dmg = int(msg.get("dmg", 10))
        except (TypeError, ValueError):
            return
        if self.state == "play" and self.player.hp > 0:
          now = _v5_now()
            self.v7_last_attacker = (by, now)
            if self.net.mode == "host":
                hits = getattr(self.net, "_v7_last_hit", None)
                if hits is None:
                    hits = self.net._v7_last_hit = {}
                hits[self.net.name] = (by, now)
            self.damage_player(dmg)
            self.chat.sys("%s hit you for %d" % (by, dmg))

    # ----- tactical pings -------------------------------------------------- #
    def v7_ping_apply(self, msg):
        kind = msg.get("kind")
        if kind not in V7_PING_NAMES:
            return False
        try:
            x, y = float(msg.get("x")), float(msg.get("y"))
        except (TypeError, ValueError):
            return False
        if not math.isfinite(x) or not math.isfinite(y):
            return False
        if x < 0 or y < 0 or x > self.world_w or y > self.world_h:
            return False
        by = str(msg.get("by", "?"))[:16] or "?"
        now = _v5_now()
        for old in self.v7_pings:
            if (old.get("by") == by and old.get("kind") == kind
                    and abs(old.get("x", 0) - x) < 0.5
                    and abs(old.get("y", 0) - y) < 0.5
                    and now - old.get("born", 0.0) < 0.5):
                old["until"] = now + V7_PING_LIFE
                return True
        self.v7_pings.append({"kind": kind, "x": x, "y": y, "by": by,
                              "born": now, "until": now + V7_PING_LIFE})
        del self.v7_pings[:-V7_PING_LIMIT]
        return True

    def v7_ping_send(self):
        self.v7_ensure()
        now = _v5_now()
        if self.state != "play" or self.player.hp <= 0:
            return False
        if self.net.mode not in ("host", "client"):
            self.s3_message = "TACTICAL PINGS ARE LAN ONLY"
            self.s3_message_until = _s3_time.time() + 2.5
            return False
        if now < self.v7_ping_cd:
            return False
        kind = V7_PING_TYPES[self.v7_ping_sel][0]
        x, y = self.mouse_world()
        x = max(0.0, min(float(self.world_w), x))
        y = max(0.0, min(float(self.world_h), y))
        self.v7_net_send({"t": "ping", "kind": kind, "x": x, "y": y})
        self.v7_ping_apply({"t": "ping", "kind": kind, "x": x, "y": y,
                            "by": self.net.name})
        self.v7_ping_cd = now + V7_PING_CD
        self.v7_ping_msg = ("PING SENT  %s" % V7_PING_NAMES[kind], now + 1.6)
        self.v7_ping_menu = False
        self.chat.sys("ping: %s" % V7_PING_NAMES[kind])
        return True

    def v7_ping_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_u):
            self.v7_ping_menu = False
            return
        if ev.key in (pygame.K_UP, pygame.K_LEFT, pygame.K_w, pygame.K_a):
            self.v7_ping_sel = (self.v7_ping_sel - 1) % len(V7_PING_TYPES)
            return
        if ev.key in (pygame.K_DOWN, pygame.K_RIGHT, pygame.K_s, pygame.K_d):
            self.v7_ping_sel = (self.v7_ping_sel + 1) % len(V7_PING_TYPES)
            return
        if pygame.K_1 <= ev.key <= pygame.K_4:
            self.v7_ping_sel = ev.key - pygame.K_1
            self.v7_ping_send()
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.v7_ping_send()

    def v7_reset_pings(self):
        self.v7_pings = []
        self.v7_ping_menu = False
        self.v7_ping_sel = 0
        self.v7_ping_cd = 0.0
        self.v7_ping_msg = ("", 0.0)

    def v7_draw_pings(self):
        now = _v5_now()
        self.v7_pings = [p for p in self.v7_pings if now < p.get("until", 0.0)]
        for ping in self.v7_pings:
            x = max(26, min(W - 26, int(ping["x"] - self.cam[0])))
            y = max(70, min(H - 46, int(ping["y"] - self.cam[1])))
            col = V7_PING_COLORS[ping["kind"]]
            radius = 18 + int(3 * math.sin(now * 7))
            pygame.draw.circle(self.screen, col, (x, y), radius, 2)
            pygame.draw.polygon(self.screen, col,
                                [(x, y - 8), (x + 8, y), (x, y + 8), (x - 8, y)])
            label = "%s  %s" % (ping["by"], V7_PING_NAMES[ping["kind"]])
            img = self.font.render(label, True, col)
            lx = max(8, min(W - img.get_width() - 8, x + 24))
            ly = y + 20 if y < H - 90 else y - 30
            backing = pygame.Surface((img.get_width() + 8, img.get_height() + 6),
                                     pygame.SRCALPHA)
            backing.fill((3, 7, 18, 210))
            self.screen.blit(backing, (lx - 4, ly - 3))
            self.screen.blit(img, (lx, ly))

    def v7_draw_ping_menu(self):
        self.v7_click_actions = []
        s = self.screen
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((2, 5, 12, 155))
        s.blit(shade, (0, 0))
        panel = pygame.Rect(W // 2 - 250, 210, 500, 350)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 248))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (70, 170, 210), panel, 2)
        title = self.med.render("TACTICAL PING  [U]", True, CYAN)
        s.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 18))
        for i, (_, label, col) in enumerate(V7_PING_TYPES):
            y = panel.y + 74 + i * 52
            def ping_click(pick=i):
                self.v7_ping_sel = pick
                self.v7_ping_send()
            self.v7_click_actions.append((
                pygame.Rect(panel.x + 20, y - 7, 460, 44), ping_click))
            if i == self.v7_ping_sel:
                pygame.draw.rect(s, (25, 54, 78), (panel.x + 20, y - 7, 460, 44))
            img = self.font.render("%d  %s" % (i + 1, label), True,
                                   col if i == self.v7_ping_sel else GREY)
            s.blit(img, (panel.x + 42, y))
        self.v7_button(pygame.Rect(panel.right - 112, panel.y + 8, 96, 28),
                       pygame.K_ESCAPE)
        foot = self.font.render("CLICK a ping to send   ENTER send   ESC/U close", True, GREY)
        s.blit(foot, (panel.centerx - foot.get_width() // 2, panel.y + 310))

    def v7_pvp_report(self):
        if not self.v7_remotes:
            return
        idx = int(getattr(self, "s3_weapon", 0))
        if idx == 9:
            return
        w = S3_WEAPONS[idx]
        dmg = w["damage"] * (6 if idx == 3 else 3 if idx == 2 else 1)
        origin = self.muzzle_pos(self.aim_angle())
        ang = self.aim_angle()
        best = None
        for name, info in self.v7_remotes.items():
            if int(info.get("hp", 100)) <= 0:
                continue
            if self.v7_mode == "tdm" and info.get("team") == self.v7_team:
                continue
            dx, dy = info["x"] - origin[0], info["y"] - origin[1]
            dist = math.hypot(dx, dy)
            if dist > 2400 or math.cos(ang) * dx + math.sin(ang) * dy <= 0:
                continue
            if abs(dx * math.sin(ang) - dy * math.cos(ang)) > 22:
                continue
            if not self.los(origin, (info["x"], info["y"])):
                continue
            if best is None or dist < best[0]:
                best = (dist, name)
        if best is None:
            return
        payload = {"t": "hit", "target": best[1], "dmg": int(dmg), "by": self.net.name}
        if self.net.mode == "host":
            self.net.v7_mode = self.v7_mode
            teams = getattr(self.net, "_v7_teams", None)
            if teams is None:
                teams = self.net._v7_teams = {}
            teams.setdefault(self.net.name, self.v7_team)
            hits = getattr(self.net, "_v7_last_hit", None)
            if hits is None:
                hits = self.net._v7_last_hit = {}
            hits[best[1]] = (self.net.name, _v5_now())
            self.net._host_emit(payload)
        elif self.net.mode == "client":
            self.net._send(self.net.sock, payload)
        self.float_text("PVP HIT", (self.player.cx, self.player.rect.y - 26), CYAN)

    def v7_broadcast_state(self):
        p = self.player
        if self.net.mode == "host" and self.v7_mode == "ffa":
            self.v7_ffa_host_sync()
        elo = int(self.s3_profile.get("elo", V7_ELO_START) or V7_ELO_START)
        self.net.elo = elo
        msg = {"t": "state", "name": self.net.name, "x": p.cx, "y": p.rect.centery,
               "hp": p.hp, "team": self.v7_team, "w": int(getattr(self, "s3_weapon", 0)),
               "score": int(self.score), "kills": int(self.kills),
               "mode": self.v7_mode, "elo": elo,
               "match_id": str(getattr(self, "v7_match_id", ""))[:64]}
        if self.net.mode == "host":
            self.net.v7_mode = self.v7_mode
            self.net._host_emit(msg)
        elif self.net.mode == "client":
            self.net._send(self.net.sock, msg)

    # ----- ranked LAN (peer elo) ------------------------------------------- #
    def v7_net_send(self, msg):
        if self.net.mode == "host":
            self.net._host_emit(msg)
        elif self.net.mode == "client":
            self.net._send(self.net.sock, msg)

    def v7_net_sync_elo(self):
        try:
            elo = int(self.s3_profile.get("elo", V7_ELO_START) or V7_ELO_START)
        except (AttributeError, TypeError, ValueError):
            elo = V7_ELO_START
        self.net.elo = elo

    def v7_prepare_lan(self):
        self.v7_session_pref = V7_SESSION_MULTI
        self.net.v7_mode = self.v7_mode
        self.net._v7_teams = {self.net.name: self.v7_team}
        self.net._v7_ffa_scores = {}
        self.net._v7_ffa_until = 0.0
        self.net._v7_ffa_done = False
        self.net._v7_ffa_winner = ""
        self.net._v7_ffa_standings = []
        self.net._v7_ffa_match_id = ""
        self.net._v7_ffa_map = -1
        self.net._v7_ffa_last_sync = 0.0
        self.v7_reset_tdm()

    def v7_cmd_host(self, args):
        """host [port]      - open a lobby others can join (ranked LAN)"""
        self.v7_ensure()
        self.v7_tmd_check(force=True)
        self.v7_net_sync_elo()
        self.v7_prepare_lan()
        return _v7_prev_cmd_host(self, args)

    def v7_cmd_join(self, args):
        """join <ip> [port] - join a lobby (ranked LAN)"""
        self.v7_ensure()
        self.v7_tmd_check(force=True)
        self.v7_session_pref = V7_SESSION_MULTI
        self.v7_net_sync_elo()
        return _v7_prev_cmd_join(self, args)

    def v7_lan_result(self, msg):
        self.v7_ensure()
        self.v6_ensure()
        by = str(msg.get("by", ""))[:16]
        victim = str(msg.get("victim", ""))[:16]
        if not by or not victim or by == victim:
            return
        if self.state == "play":
            color = (DGREEN if by == self.net.name else
                     RED if victim == self.net.name else GREY)
            self.v6_feed.append(["%s  x  %s" % (by, victim), color, 5.0])
            self.v6_feed = self.v6_feed[-6:]
        if by == self.net.name and victim != self.net.name:
            self.v7_lan_settle(victim, True, msg.get("elo"))

    def v7_lan_settle(self, name, win, peer_elo=None):
        prof = getattr(self, "s3_profile", None)
        if prof is None or not name:
            return None
        self.v7_rank_init()
        if peer_elo is None:
            peer_elo = self.v7_net_elos.get(name, V7_ELO_START)
        try:
            peer_elo = int(peer_elo)
        except (TypeError, ValueError):
            peer_elo = V7_ELO_START
        now = _v5_now()
        if now < self.v7_lan_cd.get(name, 0.0):
            return None
        elo = int(prof["elo"])
        expected = 1.0 / (1.0 + 10 ** ((peer_elo - elo) / 400.0))
        matches = int(prof.get("ranked_matches", 0) or 0)
        placed = matches >= V7_PLACEMENTS
        k = V7_LAN_K if placed else V7_LAN_K * 2
        raw = k * ((1.0 - expected) if win else -expected)
        delta = int(round(raw))
        if delta == 0:
            delta = 1 if win else -1
        old_rank = _v7_rank_name(elo)
        prof["elo"] = max(100, elo + delta)
        prof["elo_peak"] = max(int(prof.get("elo_peak", elo)), prof["elo"])
        prof["ranked_matches"] = matches + 1
        if win:
            prof["ranked_wins"] = int(prof.get("ranked_wins", 0)) + 1
            if self.state == "play":
                self.v7_dash_recharge()
        prof["elo_last"] = delta
        self.v7_lan_cd[name] = now + V7_LAN_CD
        self.v7_apply_rankup(old_rank)
        if placed:
            self.v7_lan_msg = ("RANKED LAN %s vs %s   ELO %+d"
                               % ("WIN" if win else "LOSS", str(name)[:12], delta),
                               now + 3.0)
        elif matches + 1 >= V7_PLACEMENTS:
            self.v7_lan_msg = ("PLACEMENTS DONE %s vs %s   ELO %+d"
                               % ("WIN" if win else "LOSS", str(name)[:12], delta),
                               now + 3.5)
        else:
            self.v7_lan_msg = ("PLACEMENT %d/%d %s   ELO %+d"
                               % (matches + 1, V7_PLACEMENTS,
                                  "WIN" if win else "LOSS", delta),
                               now + 3.0)
        _s3_save_profile(self)
        self.v7_acc_stats_refresh()
        self.net.elo = int(prof["elo"])
        return delta

    def v7_lan_board(self):
        elo = int(self.s3_profile.get("elo", V7_ELO_START) or V7_ELO_START)
        rows = [(elo, self.net.name, "YOU")]
        for name, peer_elo in self.v7_net_elos.items():
            if name != self.net.name:
                rows.append((int(peer_elo), name, ""))
        rows.sort(reverse=True)
        self.console.say("LAN RANKED - lobby ladder:", CYAN)
        for i, (e, name, tag) in enumerate(rows[:10]):
            self.console.say("  %d. %-12s %-9s %4d %s" % (
                i + 1, name[:12], _v7_rank_name(e), e, tag),
                _v7_rank_color(e))
        if self.net.mode not in ("host", "client"):
            self.console.say("  (offline - run host or join <ip> first)", GREY)
        else:
            self.console.say("  %s   pvp kills trade elo (30s per opponent)"
                             % self.net.mode.upper(), DGREEN)
        matches = int(self.s3_profile.get("ranked_matches", 0) or 0)
        if matches < V7_PLACEMENTS:
            self.console.say("  PLACEMENTS %d/%d - double elo swing until placed"
                             % (matches, V7_PLACEMENTS), YELLOW)

    # ----- shooting / damage ---------------------------------------------- #
    def v7_gun_hit(self, head, killed):
        if self.state != "play" or not getattr(self, "v7_in_shoot", False):
            return
        self.v7_career_shot_hit = True
        if killed and head:
            self.v7_gun_head_kills = int(getattr(self, "v7_gun_head_kills", 0)) + 1

    def v7_shoot(self):
        self.v7_ensure()
        if self.v7_clip is not None:
            return
        cd0 = self.player.cooldown
        k0 = int(getattr(self, "kills", 0))
        self.v7_last_head = None
        attempted = self.state == "play" and self.player.hp > 0 and cd0 <= 0
        if attempted and self.player.reload_t <= 0 and self.player.mag <= 0 \
                and self.player.reserve > 0:
            self.v7_reload()
            return False
        if attempted:
            self.v7_career_shot_hit = False
            self.v7_gun_head_kills = 0
        self.v7_in_shoot = True
        try:
            result = _v7_prev_shoot(self)
        finally:
            self.v7_in_shoot = False
        fired = attempted and self.player.cooldown > 0
        if fired:
            stats = getattr(self, "v7_match_stats", None)
            if stats is not None:
                stats["shots"] = int(stats.get("shots", 0)) + 1
                if self.v7_career_shot_hit:
                    stats["hits"] = int(stats.get("hits", 0)) + 1
                stats["headshots"] = (int(stats.get("headshots", 0))
                                      + int(self.v7_gun_head_kills))
        if int(getattr(self, "kills", 0)) > k0:
            info = self.v7_last_head
            fresh = info is not None and _v5_now() - info[1] <= 0.3
            self.v7_clip_trigger(info[3] if fresh else None,
                                 head=bool(info[2]) if fresh else False,
                                 weapon=self.v5_weapon_name())
            if fresh and info[2]:
                self.v7_camo_add(self.v5_weapon_name())
        if self.net.mode in ("host", "client") and cd0 <= 0 \
                and self.player.cooldown > 0 and self.player.hp > 0:
            self.v7_pvp_report()
        return result

    def v7_damage_player(self, n):
        self.v7_ensure()
        if self.state == "play" and self.player.hp > 0 \
                and _v5_now() < self.v7_shield_until:
            self.burst(self.player.rect.center, (120, 220, 255), 8, 160)
            self.float_text("SHIELD ABSORB", (self.player.cx, self.player.rect.y - 28),
                            (120, 220, 255))
            return
        if self.state == "play" and self.player.hp > 0 and n > 0 \
                and _v5_now() < self.v7_hack_aegis_until:
            n = max(1.0, float(n) * V7_HACK_AEGIS_MULT)
            self.float_text("AEGIS", (self.player.cx, self.player.rect.y - 28),
                            (120, 220, 255))
        streak = int(getattr(self, "v6_streak", 0))
        was_alive = self.player.hp > 0
        was_play = self.state == "play"
        result = _v7_prev_damage(self, n)
        if streak >= V7_BOUNTY_STREAK and self.player.hp <= 0:
            self.v7_bounty_msg = ("BOUNTY LOST x%d" % streak, _v5_now() + 3.0)
        if was_alive and was_play and self.player.hp <= 0:
            stats = getattr(self, "v7_match_stats", None)
            if stats is not None:
                stats["deaths"] = int(stats.get("deaths", 0)) + 1
            if not (self.v7_mode == "ffa"
                    and not getattr(self, "v7_ffa_done", False)):
                self.v7_death_recap()
            self.v7_revenge = True
        if was_alive and was_play and self.player.hp <= 0 \
                and self.net.mode in ("host", "client"):
            name, ts = self.v7_last_attacker
            if name and _v5_now() - ts <= V7_LAN_KILL_WINDOW:
                elo = int(self.s3_profile.get("elo", V7_ELO_START) or V7_ELO_START)
                report = {"t": "pvpko", "victim": self.net.name,
                          "by": name, "elo": elo}
                if self.net.mode == "host":
                    _v7_net_score_pvpko(self.net, report, self.net.name)
                else:
                    self.v7_net_send(report)
                self.v7_lan_settle(name, False)
                self.v7_last_attacker = ("", 0.0)
        return result

    # ----- skins ----------------------------------------------------------- #
    def v7_gun_skin_name(self, idx, tier):
        if idx == 0 and tier in V7_SNIPER_SKIN_NAMES:
            return V7_SNIPER_SKIN_NAMES[tier]
        if 0 <= tier < len(V7_SKIN_NAMES):
            return V7_SKIN_NAMES[tier]
        return V7_CAMO_NAMES.get(tier, "Standard")

    def v7_gun_skin_order(self, idx):
        order = list(range(len(V7_SKIN_COLORS)))
        if idx == 0:
            order.extend(V7_SNIPER_SKIN_ORDER)
        if idx in (self.s3_profile.get("camos") or []):
            order.extend(range(self.v7_camo_tier(idx), self.v7_camo_tier(idx) + 1))
        return order

    def v7_sniper_skin_image(self, tier, size):
        cache = getattr(self, "v7_sniper_skin_cache", None)
        if cache is None:
            cache = self.v7_sniper_skin_cache = {}
        key = (tier, size)
        cached = cache.get(key)
        if cached is None:
            raw = pygame.image.load(io.BytesIO(base64.b64decode(
                V7_SNIPER_SKIN_PNG[tier]))).convert_alpha()
            cached = (raw if raw.get_size() == size
                      else pygame.transform.smoothscale(raw, size))
            cache[key] = cached
        return cached

    def v7_tint_gun(self, idx, img):
        if img is None:
            return img
        try:
            skin = int(self.s3_profile.get("gun_skins", {}).get(str(idx), 0))
        except (TypeError, ValueError):
            skin = 0
        try:
            finish = int(self.s3_profile.get("prestige_finish"))
        except (TypeError, ValueError):
            finish = -1
        if finish in V7_PRESTIGE_COLORS:
            col = V7_PRESTIGE_COLORS[finish]
            skin = 100 + finish
        elif idx == 0 and skin in V7_SNIPER_SKIN_NAMES:
            return self.v7_sniper_skin_image(skin, img.get_size())
        elif skin == V7_CAMO_TIER:
            col = V7_CAMO_COLOR
        elif skin == V7_CAMO_TIER + 1:
            col = V7_CAMO_GOLD_COLOR
        elif skin == V7_CAMO_TIER + 2:
            col = V7_CAMO_DIAMOND_COLOR
        elif 0 <= skin < len(V7_SKIN_COLORS):
            col = V7_SKIN_COLORS[skin]
        else:
            return img
        if col is None:
            return img
        key = (idx, skin)
        cached = self.v7_skin_cache.get(key)
        if cached is None:
            cached = img.copy()
            cached.fill(col + (255,), special_flags=pygame.BLEND_RGBA_MULT)
            self.v7_skin_cache[key] = cached
        return cached

    def v7_course_targets_for(self, stage):
        count = V7_COURSE_STAGES[stage]
        gap = (H - 350) / max(1, count - 1)
        targets = []
        for i in range(count):
            targets.append({"x": W // 2, "y": 190 + i * gap,
                            "phase": i * 1.71 + stage * 0.83,
                            "speed": 1.45 + stage * 0.32 + (i % 2) * 0.18,
                            "amp": 135 + stage * 28, "done": False})
        return targets

    def v7_course_reset(self):
        prof = self.s3_profile
        rec = prof.setdefault("training_course", {"runs": 0, "completes": 0,
                                                  "best_score": 0, "best_time": None})
        rec["runs"] = int(rec.get("runs", 0) or 0) + 1
        self.v7_course_stage = 0
        self.v7_course_sel = 0
        self.v7_course_score = 0
        self.v7_course_hits = 0
        self.v7_course_shots = 0
        self.v7_course_streak = 0
        self.v7_course_start = _v5_now()
        self.v7_course_next_shot = 0.0
        self.v7_course_result = None
        self.v7_course_targets = self.v7_course_targets_for(0)
        self.v7_course_msg = ("STAGE 1 - TIME THE CENTER BAND", _v5_now() + 2.0)
        _s3_save_profile(self)

    def v7_course_tick(self, now=None):
        if self.v7_course_result is not None:
            return
        now = _v5_now() if now is None else now
        for target in self.v7_course_targets:
            target["x"] = (W // 2 + target["amp"] *
                           math.sin(now * target["speed"] + target["phase"]))
        if now - self.v7_course_start >= V7_COURSE_LIMIT:
            self.v7_course_finish(False, now)

    def v7_course_finish(self, completed, now=None):
        if self.v7_course_result is not None:
            return
        now = _v5_now() if now is None else now
        elapsed = max(0.0, now - self.v7_course_start)
        if completed:
            self.v7_course_score += max(0, 1500 - int(elapsed * 25))
        rec = self.s3_profile.setdefault("training_course", {})
        rec["runs"] = int(rec.get("runs", 0) or 0)
        if completed:
            rec["completes"] = int(rec.get("completes", 0) or 0) + 1
            rec["best_score"] = max(int(rec.get("best_score", 0) or 0),
                                    int(self.v7_course_score))
            old = rec.get("best_time")
            if old is None or elapsed < float(old):
                rec["best_time"] = round(elapsed, 2)
        self.v7_course_result = {"completed": bool(completed),
                                 "score": int(self.v7_course_score),
                                 "time": round(elapsed, 2)}
        _s3_save_profile(self)

    def v7_course_select(self, delta):
        alive = [i for i, target in enumerate(self.v7_course_targets)
                 if not target["done"]]
        if not alive:
            return
        if self.v7_course_sel in alive:
            pos = alive.index(self.v7_course_sel)
        else:
            pos = -1 if delta > 0 else 0
        self.v7_course_sel = alive[(pos + delta) % len(alive)]

    def v7_course_fire(self):
        now = _v5_now()
        self.v7_course_tick(now)
        if self.v7_course_result is not None or now < self.v7_course_next_shot:
            return
        weapon = S3_WEAPONS[int(getattr(self, "s3_weapon", 0)) % len(S3_WEAPONS)]
        self.v7_course_next_shot = now + float(weapon["cooldown"])
        self.v7_course_shots += 1
        if not self.v7_course_targets:
            return
        if self.v7_course_sel >= len(self.v7_course_targets) or \
                self.v7_course_targets[self.v7_course_sel]["done"]:
            self.v7_course_select(1)
        target = self.v7_course_targets[self.v7_course_sel]
        offset = abs(target["x"] - W // 2)
        if offset <= V7_COURSE_HIT:
            target["done"] = True
            self.v7_course_hits += 1
            self.v7_course_streak += 1
            head = offset <= V7_COURSE_HEAD
            points = 100 + (50 if head else 0) + min(100, (self.v7_course_streak - 1) * 10)
            self.v7_course_score += points
            self.v7_course_msg = (("HEADSHOT +%d" if head else "HIT +%d") % points,
                                  now + 0.8)
            if all(item["done"] for item in self.v7_course_targets):
                self.v7_course_stage += 1
                if self.v7_course_stage >= len(V7_COURSE_STAGES):
                    self.v7_course_finish(True, now)
                else:
                    self.v7_course_targets = self.v7_course_targets_for(self.v7_course_stage)
                    self.v7_course_sel = 0
                    self.v7_course_msg = ("STAGE %d" % (self.v7_course_stage + 1), now + 1.2)
        else:
            self.v7_course_streak = 0
            self.v7_course_msg = ("MISS", now + 0.6)

    def v7_course_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if self.console.open:
            if ev.key == pygame.K_BACKQUOTE:
                return _v7_prev_event(self, ev)
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_x):
            self.state = "menu"
            return
        if self.v7_course_result is not None:
            if ev.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
                self.v7_course_reset()
            return
        if ev.key in (pygame.K_LEFT, pygame.K_UP, pygame.K_a):
            self.v7_course_select(-1)
        elif ev.key in (pygame.K_RIGHT, pygame.K_DOWN, pygame.K_d):
            self.v7_course_select(1)
        elif ev.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
            self.v7_course_fire()

    def v7_draw_course(self):
        self.v7_click_actions = []
        s = self.screen
        self.v7_course_tick()
        s.fill((5, 10, 18))
        now = _v5_now()
        elapsed = now - self.v7_course_start
        accuracy = 100 if not self.v7_course_shots else round(
            100.0 * self.v7_course_hits / self.v7_course_shots)
        s.blit(self.font.render("TRAINING COURSE", True, CYAN), (28, 24))
        s.blit(self.font.render("STAGE %d/%d   SCORE %d   TIME %.1fs   ACC %d%%" %
                                (min(self.v7_course_stage + 1, len(V7_COURSE_STAGES)),
                                 len(V7_COURSE_STAGES), self.v7_course_score,
                                 elapsed, accuracy), True, YELLOW), (28, 58))
        band = pygame.Surface((V7_COURSE_HIT * 2, H - 170), pygame.SRCALPHA)
        band.fill((90, 220, 160, 28))
        s.blit(band, (W // 2 - V7_COURSE_HIT, 140))
        pygame.draw.line(s, (110, 240, 190), (W // 2, 140), (W // 2, H - 30), 2)
        for i, target in enumerate(self.v7_course_targets):
            if not target["done"]:
                tr = pygame.Rect(int(target["x"]) - 30, int(target["y"]) - 30, 60, 60)
                def target_click(idx=i):
                    self.v7_course_sel = idx
                    self.v7_course_fire()
                self.v7_click_actions.append((tr, target_click))
            col = (75, 105, 95) if target["done"] else (
                (255, 220, 100) if i == self.v7_course_sel else (235, 95, 95))
            pygame.draw.line(s, (28, 42, 58), (80, target["y"]), (W - 80, target["y"]), 1)
            pygame.draw.circle(s, col, (int(target["x"]), int(target["y"])), 27, 2)
            pygame.draw.circle(s, col, (int(target["x"]), int(target["y"])), 10)
            label = self.font.render("%02d" % (i + 1), True, col)
            s.blit(label, (int(target["x"]) - label.get_width() // 2,
                           int(target["y"]) - 52))
            if target["done"]:
                pygame.draw.line(s, (120, 255, 170),
                                 (int(target["x"]) - 12, int(target["y"])),
                                 (int(target["x"]) + 12, int(target["y"])), 4)
        msg, until = self.v7_course_msg
        if msg and now < until:
            img = self.font.render(msg, True, GREEN)
            s.blit(img, img.get_rect(center=(W // 2, 112)))
        weapon = S3_WEAPONS[int(getattr(self, "s3_weapon", 0)) % len(S3_WEAPONS)]
        s.blit(self.font.render("WEAPON %s   COOLDOWN %.2fs" %
                                (weapon["name"], weapon["cooldown"]), True, GREY),
               (28, H - 58))
        if self.v7_course_result is None:
            foot = "ARROWS / A D select target   SPACE fire   ESC abandon"
        else:
            clear = self.v7_course_result["completed"]
            panel = pygame.Rect(W // 2 - 300, H // 2 - 165, 600, 330)
            pygame.draw.rect(s, (10, 20, 32), panel)
            pygame.draw.rect(s, GREEN if clear else RED, panel, 2)
            title = "COURSE CLEAR" if clear else "TIME UP"
            img = self.font.render(title, True, GREEN if clear else RED)
            s.blit(img, img.get_rect(center=(W // 2, panel.y + 42)))
            rec = self.s3_profile.get("training_course", {})
            lines = ["SCORE %d" % self.v7_course_result["score"],
                     "TIME %.2fs" % self.v7_course_result["time"],
                     "ACCURACY %d%%" % accuracy,
                     "BEST SCORE %d" % int(rec.get("best_score", 0) or 0),
                     "BEST TIME %s" % ("-" if rec.get("best_time") is None
                                        else "%.2fs" % float(rec["best_time"]))]
            for i, text in enumerate(lines):
                img = self.font.render(text, True, WHITE)
                s.blit(img, img.get_rect(center=(W // 2, panel.y + 92 + i * 34)))
            self.v7_button(pygame.Rect(W // 2 - 260, panel.y + 270, 180, 38),
                           pygame.K_RETURN, label="RETRY")
            foot = "CLICK: retry / abandon   ENTER retry   ESC menu"
        self.v7_button(pygame.Rect(W - 110, 8, 92, 32), pygame.K_ESCAPE)
        img = self.font.render(foot, True, GREY)
        s.blit(img, img.get_rect(center=(W // 2, H - 26)))

    def v7_finish_name(self):
        try:
            finish = int(self.s3_profile.get("prestige_finish"))
        except (TypeError, ValueError):
            return "STANDARD"
        for idx, name, _cost, _col in V7_PRESTIGE_FINISHES:
            if idx == finish:
                return name
        return "STANDARD"

    def v7_showcase_sprite(self, idx):
        old = int(getattr(self, "s3_weapon", 0))
        try:
            self.s3_weapon = idx
            img = _v7_prev_gun(self)
        finally:
            self.s3_weapon = old
        return self.v7_tint_gun(idx, img)

    def v7_pshop_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_y):
            self.state = "menu"
            return
        if ev.key in (pygame.K_UP, pygame.K_w):
            self.v7_pshop_sel = (self.v7_pshop_sel - 1) % len(V7_PRESTIGE_FINISHES)
            return
        if ev.key in (pygame.K_DOWN, pygame.K_s):
            self.v7_pshop_sel = (self.v7_pshop_sel + 1) % len(V7_PRESTIGE_FINISHES)
            return
        prof = self.s3_profile
        if ev.key == pygame.K_SPACE:
            prof["prestige_finish"] = None
            _s3_save_profile(self)
            self.v7_pshop_msg = ("STANDARD FINISH EQUIPPED", _v5_now() + 2.0)
            return
        if ev.key not in (pygame.K_RETURN, pygame.K_KP_ENTER):
            return
        idx, name, cost, _col = V7_PRESTIGE_FINISHES[self.v7_pshop_sel]
        unlocks = prof.setdefault("prestige_unlocks", [])
        if idx not in unlocks:
            tokens = int(prof.get("prestige_tokens", 0) or 0)
            if tokens < cost:
                self.v7_pshop_msg = ("NEED %d TOKEN(S)" % (cost - tokens),
                                     _v5_now() + 2.0)
                return
            prof["prestige_tokens"] = tokens - cost
            unlocks.append(idx)
        prof["prestige_finish"] = idx
        _s3_save_profile(self)
        self.v7_pshop_msg = (name + " EQUIPPED ACCOUNT-WIDE", _v5_now() + 2.0)
        self.console.say("prestige finish equipped: " + name.lower(), YELLOW)

    def v7_draw_pshop(self):
        self.v7_click_actions = []
        s = self.screen
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((2, 5, 12, 232))
        s.blit(shade, (0, 0))
        panel = pygame.Rect(W // 2 - 390, 90, 780, 610)
        pygame.draw.rect(s, (10, 18, 31), panel)
        pygame.draw.rect(s, (85, 105, 150), panel, 2)
        s.blit(self.font.render("PRESTIGE FINISHES", True, CYAN),
               (panel.x + 28, panel.y + 24))
        prof = self.s3_profile
        tokens = int(prof.get("prestige_tokens", 0) or 0)
        s.blit(self.font.render("TOKENS  %d   ACTIVE  %s" %
                                (tokens, self.v7_finish_name()), True, YELLOW),
               (panel.x + 28, panel.y + 60))
        unlocks = prof.get("prestige_unlocks", [])
        for i, (idx, name, cost, col) in enumerate(V7_PRESTIGE_FINISHES):
            y = panel.y + 112 + i * 116
            row = pygame.Rect(panel.x + 24, y, panel.width - 48, 96)
            def finish_click(idx=i):
                self.v7_pshop_sel = idx
                self.v7_press(pygame.K_RETURN)
            self.v7_click_actions.append((row, finish_click))
            if i == self.v7_pshop_sel:
                pygame.draw.rect(s, (29, 43, 65), row)
                pygame.draw.rect(s, col, row, 2)
            else:
                pygame.draw.rect(s, (20, 29, 44), row)
            state = "ACTIVE" if prof.get("prestige_finish") == idx else (
                "OWNED" if idx in unlocks else "%d TOKEN(S)" % cost)
            s.blit(self.font.render(name, True, col), (row.x + 18, row.y + 16))
            s.blit(self.font.render(state, True, GREY), (row.x + 18, row.y + 50))
            pygame.draw.rect(s, col, (row.right - 72, row.y + 26, 42, 42), 2)
        msg, until = self.v7_pshop_msg
        if msg and _v5_now() < until:
            s.blit(self.font.render(msg, True, YELLOW),
                   (panel.x + 28, panel.y + 490))
        self.v7_button(pygame.Rect(panel.x + 24, panel.y + 518, 180, 32), pygame.K_SPACE)
        self.v7_button(pygame.Rect(panel.right - 120, panel.y + 8, 96, 28), pygame.K_ESCAPE)
        foot = "CLICK buy/equip   SPACE standard   ESC back"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (panel.centerx - img.get_width() // 2, panel.y + 558))

    def v7_showcase_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_p):
            self.state = "menu"
            return
        count = len(S3_WEAPONS)
        if ev.key in (pygame.K_UP, pygame.K_LEFT, pygame.K_w):
            self.v7_showcase_sel = (self.v7_showcase_sel - 1) % count
        elif ev.key in (pygame.K_DOWN, pygame.K_RIGHT, pygame.K_s):
            self.v7_showcase_sel = (self.v7_showcase_sel + 1) % count
        elif ev.key == pygame.K_SPACE:
            self.v7_showcase_spin = not self.v7_showcase_spin

    def v7_draw_showcase(self):
        self.v7_click_actions = []
        s = self.screen
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((2, 5, 12, 236))
        s.blit(shade, (0, 0))
        panel = pygame.Rect(W // 2 - 470, 70, 940, 650)
        pygame.draw.rect(s, (10, 18, 31), panel)
        pygame.draw.rect(s, (70, 145, 180), panel, 2)
        s.blit(self.font.render("WEAPON ARSENAL", True, CYAN), (panel.x + 28, panel.y + 22))
        idx = self.v7_showcase_sel
        weapon = S3_WEAPONS[idx]
        s.blit(self.font.render("%02d  %s" % (idx + 1, weapon["name"]), True, YELLOW),
               (panel.x + 365, panel.y + 58))
        for i, item in enumerate(S3_WEAPONS):
            col = YELLOW if i == idx else GREY
            self.v7_click_actions.append((
                pygame.Rect(panel.x + 20, panel.y + 98 + i * 36, 320, 34),
                lambda pick=i: setattr(self, "v7_showcase_sel", pick)))
            s.blit(self.font.render("%02d  %s" % (i + 1, item["name"]), True, col),
                   (panel.x + 28, panel.y + 104 + i * 36))
        center = (panel.x + 570, panel.y + 220)
        img = self.v7_showcase_sprite(idx)
        if img is not None:
            scale = min(7, max(1, 360 // max(1, img.get_height())))
            preview = pygame.transform.smoothscale(
                img, (img.get_width() * scale, img.get_height() * scale))
            if self.v7_showcase_spin:
                preview = pygame.transform.rotate(preview, (_v5_now() * 55) % 360)
            s.blit(preview, preview.get_rect(center=center))
        else:
            box = pygame.Rect(center[0] - 135, center[1] - 70, 270, 140)
            pygame.draw.rect(s, (35, 48, 66), box, 2)
            msg = self.font.render("NO SPRITE PREVIEW", True, GREY)
            s.blit(msg, msg.get_rect(center=center))
        stats = [
            ("DAMAGE", "%d" % weapon["damage"]),
            ("COOLDOWN", "%.2fs" % weapon["cooldown"]),
            ("SPREAD", "%.3f" % weapon["spread"]),
            ("MAGAZINE", "%d" % weapon["mag"]),
            ("RESERVE", "%d" % weapon["reserve"]),
            ("RELOAD", "%.1fs" % weapon["reload"]),
            ("FINISH", self.v7_finish_name()),
        ]
        for i, (label, value) in enumerate(stats):
            y = panel.y + 340 + i * 32
            s.blit(self.font.render(label, True, GREY), (panel.x + 365, y))
            s.blit(self.font.render(value, True, WHITE), (panel.x + 505, y))
        self.v7_button(pygame.Rect(panel.x + 365, panel.y + 574, 190, 32),
                       pygame.K_SPACE, label="ROTATE")
        self.v7_button(pygame.Rect(panel.right - 120, panel.y + 8, 96, 28), pygame.K_ESCAPE)
        foot = "CLICK weapon / rotation / back"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (panel.centerx - img.get_width() // 2, panel.y + 610))

    def v7_camo_tier(self, idx):
        try:
            wname = S3_WEAPONS[idx]["name"]
        except (IndexError, KeyError):
            return V7_CAMO_TIER
        n = int((self.s3_profile.get("camo_hs") or {}).get(wname, 0) or 0)
        return (V7_CAMO_TIER + (1 if n >= V7_CAMO_GOLD else 0)
                + (1 if n >= V7_CAMO_DIAMOND else 0))

    def v7_preset_save(self, slot):
        presets = self.s3_profile.setdefault("presets", [None] * V7_PRESET_COUNT)
        while len(presets) < V7_PRESET_COUNT:
            presets.append(None)
        presets[slot] = dict(self.v6_get_loadout())
        _s3_save_profile(self)
        self.v6_lo_msg = ("PRESET %d SAVED" % (slot + 1), _v5_now() + 2.0)

    def v7_preset_load(self, slot):
        presets = self.s3_profile.get("presets") or []
        data = presets[slot] if slot < len(presets) else None
        if not isinstance(data, dict):
            self.v6_lo_msg = ("PRESET %d EMPTY - F5/F6/F7 save one" % (slot + 1),
                              _v5_now() + 2.5)
            return
        clean = self.v6_sanitize(data)
        self.s3_profile["loadout"] = clean
        self.v6_equip_gun(clean["primary"], remember=False)
        self.v6_lo_idx = self.v6_equipped_index(self.v6_lo_cat)
        _s3_save_profile(self)
        self.v6_lo_msg = ("PRESET %d LOADED" % (slot + 1), _v5_now() + 2.0)
        self.s3_message = "PRESET %d LOADED" % (slot + 1)
        self.s3_message_until = _s3_time.time() + 2

    def v7_loadout_key(self, ev):
        if ev.type == pygame.KEYDOWN:
            if pygame.K_F5 <= ev.key <= pygame.K_F7:
                self.v7_preset_save(ev.key - pygame.K_F5)
                return
            if pygame.K_F1 <= ev.key <= pygame.K_F3:
                self.v7_preset_load(ev.key - pygame.K_F1)
                return
        return _v7_prev_loadout_key(self, ev)

    def v7_draw_presets(self):
        s = self.screen
        presets = self.s3_profile.get("presets") or []
        parts = []
        for i in range(V7_PRESET_COUNT):
            data = presets[i] if i < len(presets) else None
            label = "%d --" % (i + 1)
            if isinstance(data, dict):
                try:
                    label = "%d %s/%s" % (
                        i + 1, S3_WEAPONS[int(data.get("primary", 0))]["name"][:7],
                        V6_MELEE.get(data.get("melee"), V6_MELEE["knife"])["name"][:6])
                except (IndexError, KeyError, TypeError, ValueError):
                    label = "%d ??" % (i + 1)
            parts.append(label)
        s.blit(self.font.render("PRESETS // CLICK LOAD OR SAVE", True, (150, 200, 255)),
               (154, 578))
        for i, label in enumerate(parts):
            lr = pygame.Rect(154 + i * 248, 604, 240, 34)
            sr = pygame.Rect(902 + i * 112, 604, 106, 34)
            for rect, text in ((lr, label + "  LOAD"), (sr, "SAVE %d" % (i + 1))):
                pygame.draw.rect(s, (14, 36, 56), rect, border_radius=3)
                pygame.draw.rect(s, (60, 150, 190), rect, 1, border_radius=3)
                s.blit(self.font.render(text, True, CYAN),
                       self.font.render(text, True, CYAN).get_rect(center=rect.center))
            self.v7_click_actions.append((lr, lambda slot=i: self.v7_preset_load(slot)))
            self.v7_click_actions.append((sr, lambda slot=i: self.v7_preset_save(slot)))

    def v7_draw_loadout(self):
        _v7_prev_loadout_draw(self)
        self.v7_draw_presets()

    def v7_current_gun(self):
        img = _v7_prev_gun(self)
        return self.v7_tint_gun(int(getattr(self, "s3_weapon", 0)), img)

    def v7_skins_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self.state = "menu"
            return
        total = len(S3_WEAPONS) + len(V7_MELEE_SKIN_ORDER)
        if ev.key in (pygame.K_UP, pygame.K_DOWN):
            step = 1 if ev.key == pygame.K_DOWN else -1
            self.v7_skin_sel = (self.v7_skin_sel + step) % total
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            idx = self.v7_skin_sel
            if idx >= len(S3_WEAPONS):
                self.v7_melee_skin_buy(V7_MELEE_SKIN_ORDER[idx - len(S3_WEAPONS)])
                return
            skins = self.s3_profile.setdefault("gun_skins", {})
            cur = int(skins.get(str(idx), 0) or 0)
            order = self.v7_gun_skin_order(idx)
            nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else order[0]
            if nxt == 0:
                skins.pop(str(idx), None)
                _s3_save_profile(self)
                self.v7_skin_msg = "SKIN REMOVED", _v5_now() + 2.5
                return
            if nxt in V7_CAMO_NAMES:
                skins[str(idx)] = nxt
                _s3_save_profile(self)
                self.v7_skin_msg = ("%s: %s (free)" % (S3_WEAPONS[idx]["name"],
                                                       V7_CAMO_NAMES[nxt].upper()),
                                    _v5_now() + 2.5)
                self.v7_skin_cache.pop((idx, cur), None)
                return
            cost = 150
            if int(self.s3_profile.get("coins", 0)) < cost:
                self.v7_skin_msg = "NEED %d COINS" % cost, _v5_now() + 2.5
                return
            self.s3_profile["coins"] = int(self.s3_profile.get("coins", 0)) - cost
            skins[str(idx)] = nxt
            _s3_save_profile(self)
            self.v7_skin_msg = "%s: %s" % (S3_WEAPONS[idx]["name"],
                                           self.v7_gun_skin_name(idx, nxt)), _v5_now() + 2.5
            self.v7_skin_cache.pop((idx, cur), None)

    # ----- daily field-shop deals ------------------------------------------ #
    def v7_daily_key(self, day=None):
        return day or _s3_time.strftime("%Y-%m-%d")

    def v7_daily_deals(self, day=None):
        key = self.v7_daily_key(day)
        cache = getattr(self, "v7_daily_cache", ("", {}))
        if cache[0] == key:
            return cache[1]
        rng = random.Random("daily-" + key)
        idx = list(range(len(S3_EXTRA_ITEMS)))
        rng.shuffle(idx)
        deals = {}
        for i in idx[:V7_DAILY_DEAL_COUNT]:
            deals[i] = max(1, int(round(S3_EXTRA_ITEMS[i]["price"]
                                        * (1.0 - V7_DAILY_DEAL_OFF))))
        self.v7_daily_cache = (key, deals)
        return deals

    def v7_daily_bought(self, day=None):
        key = self.v7_daily_key(day)
        d = self.s3_profile.get("daily", {})
        if d.get("date") != key:
            return []
        return list(d.get("bought", []))

    def v7_daily_note_buy(self, name, day=None):
        key = self.v7_daily_key(day)
        d = self.s3_profile.setdefault("daily", {})
        if d.get("date") != key:
            d.clear()
            d["date"] = key
            d["bought"] = []
        d["bought"].append(name)

    def v7_shop_deal_buy(self):
        idx = self.s3_shop_index
        deals = self.v7_daily_deals()
        if idx not in deals:
            return False
        prof = self.s3_profile
        name = S3_EXTRA_ITEMS[idx]["name"]
        if name in prof.get("inventory", []):
            return False
        price = deals[idx]
        if name in self.v7_daily_bought():
            self.s3_message = "DAILY DEAL ALREADY USED: " + name
            self.s3_message_until = _s3_time.time() + 3
            return True
        if int(prof.get("coins", 0)) < price:
            self.s3_message = "NEED %d COINS FOR %s" % (price, name)
            self.s3_message_until = _s3_time.time() + 3
            return True
        prof["coins"] = int(prof.get("coins", 0)) - price
        prof.setdefault("inventory", []).append(name)
        self.v7_daily_note_buy(name)
        _s3_save_profile(self)
        self.s3_message = "DAILY DEAL %s  -%d%%  (%d coins)" % (
            name, int(V7_DAILY_DEAL_OFF * 100), price)
        self.s3_message_until = _s3_time.time() + 3
        return True

    def v7_draw_daily_deals(self):
        if self.state != "shop":
            return
        s = self.screen
        deals = self.v7_daily_deals()
        if not deals:
            return
        bought = self.v7_daily_bought()
        panel = pygame.Rect(W - 440, 118, 380, 44 + 26 * len(deals) + 22)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((8, 14, 26, 235))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (255, 210, 90), panel, 1, border_radius=4)
        s.blit(self.font.render("DAILY DEALS  %s" % self.v7_daily_key(), True, (255, 210, 90)),
               (panel.x + 12, panel.y + 8))
        sel = getattr(self, "s3_shop_index", -1)
        cf = self.v7_case_font
        if cf is None:
            cf = self.v7_case_font = pygame.font.SysFont(FONT_NAMES, 13)
        for n, i in enumerate(sorted(deals)):
            it = S3_EXTRA_ITEMS[i]
            y = panel.y + 34 + n * 26
            def deal_click(pick=i):
                self.s3_shop_index = pick
                self.v7_shop_deal_buy()
            self.v7_click_actions.append((
                pygame.Rect(panel.x + 8, y - 3, panel.width - 16, 24), deal_click))
            used = it["name"] in bought
            col = (140, 150, 160) if used else (WHITE if i != sel else CYAN)
            txt = "%s%s%s  %dc  was %d" % (
                "> " if i == sel else "  ",
                "USED  " if used else "", it["name"], deals[i], int(it["price"]))
            s.blit(cf.render(txt, True, col), (panel.x + 12, y))
        s.blit(cf.render("select it above, ENTER buys the deal", True, GREY),
               (panel.x + 12, panel.y + 38 + 26 * len(deals)))

    def v7_draw_mastery(self):
        s = self.screen
        m = self.s3_profile.get("mastery", {})
        if not m:
            return
        rows = sorted(m.items(), key=lambda kv: -int(kv[1] or 0))[:10]
        panel = pygame.Rect(W - 440, 118, 380, 44 + 22 * len(rows) + 20)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((8, 14, 26, 235))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (120, 200, 255), panel, 1, border_radius=4)
        cf = self.v7_case_font
        if cf is None:
            cf = self.v7_case_font = pygame.font.SysFont(FONT_NAMES, 13)
        s.blit(self.font.render("WEAPON MASTERY", True, (120, 200, 255)),
               (panel.x + 12, panel.y + 8))
        for n, (name, kills) in enumerate(rows):
            kills = int(kills or 0)
            txt = "%-14s LVL %d  %d kills  next in %d" % (
                str(name)[:14], kills // V7_MASTERY_STEP, kills,
                V7_MASTERY_STEP - kills % V7_MASTERY_STEP)
            s.blit(cf.render(txt, True, WHITE), (panel.x + 12, panel.y + 34 + n * 22))
        s.blit(cf.render("+%d coins every %d kills" % (V7_MASTERY_COINS, V7_MASTERY_STEP),
                         True, GREY),
               (panel.x + 12, panel.y + 38 + len(rows) * 22))

    # ----- melee skins ------------------------------------------------------ #
    def v7_melee_skin_tier(self, mid):
        return int((self.s3_profile.get("melee_skins") or {}).get(mid, 0) or 0)

    def v7_melee_surface(self, mid):
        spr = _v7_prev_melee_surface(self, mid)
        if spr is None:
            return spr
        tier = self.v7_melee_skin_tier(mid)
        if not tier or tier not in V7_MELEE_SKIN_TINT:
            return spr
        cache = getattr(self, "v7_melee_skin_cache", None)
        if cache is None:
            cache = self.v7_melee_skin_cache = {}
        key = (mid, tier)
        if key in cache:
            return cache[key]
        col = V7_MELEE_SKIN_TINT[tier]
        out = spr.copy()
        out.fill(col, special_flags=pygame.BLEND_RGB_MULT)
        out.fill((col[0] // 4, col[1] // 4, col[2] // 4),
                 special_flags=pygame.BLEND_RGB_ADD)
        cache[key] = out
        return out

    def v7_melee_skin_buy(self, mid):
        prof = self.s3_profile
        skins = prof.setdefault("melee_skins", {})
        cur = int(skins.get(mid, 0) or 0)
        name = V6_MELEE[mid]["name"].upper()
        nxt = (cur + 1) % len(V7_SKIN_COLORS)
        if nxt == 0:
            skins.pop(mid, None)
            self.v7_skin_msg = "%s: STANDARD" % name, _v5_now() + 2.5
        elif int(prof.get("coins", 0)) < V7_MELEE_SKIN_COST:
            self.v7_skin_msg = ("NEED %d COINS" % V7_MELEE_SKIN_COST,
                                _v5_now() + 2.5)
            return
        else:
            prof["coins"] = int(prof.get("coins", 0)) - V7_MELEE_SKIN_COST
            skins[mid] = nxt
            self.v7_skin_msg = "%s: %s" % (name, V7_SKIN_NAMES[nxt]), _v5_now() + 2.5
        _s3_save_profile(self)
        cache = getattr(self, "v7_melee_skin_cache", None)
        if cache is not None:
            for k in [k for k in cache if k[0] == mid]:
                cache.pop(k, None)

    def cmd_clip(self, args):
        """clip [on|off|rec on|off|play|clear|save|list] - kill-cam replay + saved clips"""
        self.v7_ensure()
        mode = args[0].lower() if args else ""
        if mode == "rec":
            want = args[1].lower() if len(args) > 1 else ""
            if want in ("on", "off"):
                self.v7_clip_rec = (want == "on")
                self.console.say("clip recording: " + ("ON - every kill is saved to clips/"
                                                      if self.v7_clip_rec else "OFF"))
            else:
                self.console.say("clip recording is %s   usage: clip rec on|off" % (
                    "ON" if getattr(self, "v7_clip_rec", True) else "OFF"), WHITE)
            return
        if mode in ("on", "off"):
            self.v7_clip_on = (mode == "on")
            if not self.v7_clip_on:
                self.v7_clip = None
            self.console.say("clip: " + ("ON - headshot kills rewind and replay" if self.v7_clip_on
                                         else "OFF - kills still save to clips/ for the editor"))
            return
        if mode == "play":
            if not self.v7_clip_play():
                self.console.say("clip: nothing recorded yet - land a kill first", YELLOW)
                return
            self.console.say("clip: replaying last capture", CYAN)
            return
        if mode == "clear":
            self.v7_clip_frames = []
            self.v7_clip_last = None
            self.v7_clip = None
            self.console.say("clip: buffer cleared")
            return
        if mode == "save":
            last = getattr(self, "v7_clip_last", None)
            name = self.v7_clip_save(last) if last else None
            if name:
                self.console.say("clip saved: clips/%s.json  (open clip_editor.py)" % name,
                                 CYAN)
            else:
                self.console.say("clip: nothing to save yet - capture a kill first",
                                 YELLOW)
            return
        if mode == "list":
            try:
                names = sorted((n for n in os.listdir(V7_CLIP_DIR)
                                if n.startswith("clip-") and n.endswith(".json")),
                               reverse=True)
            except OSError:
                names = []
            self.console.say("clip: %d file(s) in %s" % (len(names), V7_CLIP_DIR), WHITE)
            for n in names[:6]:
                self.console.say("  " + n, DGREEN)
            if names:
                self.console.say("  edit with: python3 clip_editor.py", DGREEN)
            return
        self.console.say("clip: %s   rec %s   buffer %.1fs   captures %d" % (
            "ON" if self.v7_clip_on else "OFF",
            "ON" if getattr(self, "v7_clip_rec", True) else "OFF",
            len(self.v7_clip_frames) / 30.0, self.v7_clip_count), WHITE)
        self.console.say("  clip on | off | rec on|off | play | clear | save | list", DGREEN)

    # ----- crosshair manager ------------------------------------------------ #
    def cmd_crosshair(self, args):
        """crosshair [list|set|color|size|on|off|import|remove|menu] - crosshair manager"""
        self.v7_ensure()
        sub = args[0].lower() if args else "menu"
        entries = self.v7_xhair_entries()
        if sub == "menu":
            self.v7_xhair_open()
            return
        if sub == "list":
            self.console.say("crosshairs (%d):" % len(entries), WHITE)
            for i, e in enumerate(entries):
                mark = "*" if i == self.v7_xhair_index % max(1, len(entries)) else " "
                self.console.say(" %s %2d  %-6s %s" % (mark, i, e["kind"].upper(), e["name"]),
                                 DGREEN)
            self.console.say("  crosshair set <n|name> | crosshair import <path> | crosshair menu",
                             DGREEN)
            return
        if sub == "set":
            if len(args) < 2:
                self.console.say("usage: crosshair set <n|name>")
                return
            key = " ".join(args[1:]).strip().strip('"')
            idx = None
            if key.isdigit() and 0 <= int(key) < len(entries):
                idx = int(key)
            else:
                for i, e in enumerate(entries):
                    if e["name"].lower() == key.lower():
                        idx = i
                        break
            if idx is None:
                self.console.say("no crosshair named " + key, RED)
                return
            self.v7_xhair_sel = idx
            self.v7_xhair_apply(idx)
            self.console.say("crosshair: " + entries[idx]["name"], CYAN)
            return
        if sub == "color":
            if len(args) < 2:
                self.console.say("colors: " + ", ".join(n for n, _ in V7_XHAIR_COLORS))
                return
            idx = self.v7_xhair_color_index(args[1])
            if idx is None:
                self.console.say("unknown color " + args[1], RED)
                return
            self.v7_xhair_color = idx
            self.v7_xhair_save()
            self.console.say("crosshair color: " + V7_XHAIR_COLORS[idx][0], CYAN)
            return
        if sub == "size":
            if len(args) < 2:
                self.console.say("crosshair size = %.1fx" % self.v7_xhair_scale)
                return
            try:
                self.v7_xhair_scale = max(0.5, min(2.5, float(args[1])))
            except ValueError:
                self.console.say("size must be a number 0.5 - 2.5", RED)
                return
            self.v7_xhair_save()
            self.console.say("crosshair size: %.1fx" % self.v7_xhair_scale, CYAN)
            return
        if sub == "off":
            self.v7_xhair_off = True
            self.v7_xhair_save()
            self.console.say("crosshair: OFF", CYAN)
            return
        if sub == "on":
            self.v7_xhair_off = False
            self.v7_xhair_save()
            self.console.say("crosshair: ON", CYAN)
            return
        if sub == "import":
            if len(args) < 2:
                self.console.say("usage: crosshair import <path to png>")
                return
            msg = self.v7_xhair_import(" ".join(args[1:]))
            self.console.say("crosshair: " + msg, CYAN if msg.startswith("imported") else RED)
            return
        if sub == "remove":
            if len(args) < 2:
                self.console.say("usage: crosshair remove <n|name>")
                return
            key = " ".join(args[1:]).strip().strip('"')
            idx = None
            if key.isdigit():
                idx = int(key)
            else:
                for i, e in enumerate(entries):
                    if e["kind"] == "custom" and e["name"].lower() == key.lower():
                        idx = i
                        break
            msg = self.v7_xhair_remove(idx if idx is not None else -1)
            self.console.say("crosshair: " + msg, CYAN if msg.startswith("removed") else RED)
            return
        self.console.say("crosshair [list|set|color|size|on|off|import|remove|menu]", DGREEN)

    def v7_xhair_load(self):
        if self.v7_xhair_loaded:
            return
        self.v7_xhair_loaded = True
        try:
            with open(V7_XHAIR_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        try:
            idx = int(data.get("index", 0))
        except (TypeError, ValueError):
            idx = 0
        try:
            scale = float(data.get("scale", 1.0))
        except (TypeError, ValueError):
            scale = 1.0
        custom = [str(p) for p in data.get("custom", []) if isinstance(p, str)][:20]
        if not data:
            try:
                idx = V5_CROSSHAIRS.index(self.v5_crosshair_style())
            except ValueError:
                idx = 0
        col = self.v7_xhair_color_index(data.get("color", ""))
        if col is None:
            try:
                col = int(data.get("color", 0))
            except (TypeError, ValueError):
                col = 0
        self.v7_xhair_index = max(0, idx)
        self.v7_xhair_sel = self.v7_xhair_index
        self.v7_xhair_color = max(0, min(len(V7_XHAIR_COLORS) - 1, col))
        self.v7_xhair_scale = max(0.5, min(2.5, scale))
        self.v7_xhair_off = bool(data.get("off", False))
        self.v7_xhair_custom = custom

    def v7_xhair_save(self):
        data = {"index": int(self.v7_xhair_index),
                "color": V7_XHAIR_COLORS[self.v7_xhair_color % len(V7_XHAIR_COLORS)][0],
                "scale": round(float(self.v7_xhair_scale), 2),
                "off": bool(self.v7_xhair_off),
                "custom": list(self.v7_xhair_custom)}
        try:
            _s3_atomic_write_json(V7_XHAIR_FILE, data, indent=2)
        except OSError:
            pass

    def v7_xhair_color_index(self, name):
        key = str(name).strip().lower().lstrip("#")
        for i, (n, _) in enumerate(V7_XHAIR_COLORS):
            if n == key:
                return i
        if len(key) == 6:
            try:
                col = tuple(int(key[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                return None
            V7_XHAIR_COLORS.append(("custom#" + key, col))
            return len(V7_XHAIR_COLORS) - 1
        return None

    def v7_xhair_color_rgb(self):
        return V7_XHAIR_COLORS[self.v7_xhair_color % len(V7_XHAIR_COLORS)][1]

    def v7_xhair_color_name(self):
        return V7_XHAIR_COLORS[self.v7_xhair_color % len(V7_XHAIR_COLORS)][0]

    def v7_xhair_entries(self):
        entries = [{"kind": "pack", "name": n} for n in V5_CROSSHAIRS]
        entries += [{"kind": "preset", "name": n} for n in V7_XHAIR_PRESETS]
        for path in self.v7_xhair_custom:
            entries.append({"kind": "custom", "name": os.path.basename(path), "path": path})
        return entries

    def v7_xhair_pack_img(self, name, size):
        key = ("pack", name, size)
        if key in self.v7_xhair_cache:
            return self.v7_xhair_cache[key]
        raw = self._v5_load("kenney_crosshair-pack/PNG/%s/crosshair-177.png" % name)
        img = None
        if raw is not None:
            img = pygame.transform.smoothscale(raw, (size, size))
        self.v7_xhair_cache[key] = img
        return img

    def v7_xhair_custom_img(self, path, size):
        key = ("custom", path, size)
        if key in self.v7_xhair_cache:
            return self.v7_xhair_cache[key]
        img = None
        try:
            src = pygame.image.load(path).convert_alpha()
            box = src.get_bounding_rect()
            if 0 < box.width < src.get_width() or 0 < box.height < src.get_height():
                if box.width > 0 and box.height > 0:
                    src = src.subsurface(box).copy()
            w0, h0 = src.get_width(), src.get_height()
            if w0 > 0 and h0 > 0:
                factor = min(size / float(max(w0, h0)), 2.5)
                dims = (max(1, int(round(w0 * factor))),
                        max(1, int(round(h0 * factor))))
                img = pygame.transform.smoothscale(src, dims)
        except (pygame.error, OSError, ValueError):
            img = None
        self.v7_xhair_cache[key] = img
        return img

    def v7_xhair_preset_img(self, name, size):
        key = ("preset", name, size, tuple(self.v7_xhair_color_rgb()))
        if key in self.v7_xhair_cache:
            return self.v7_xhair_cache[key]
        base = 128
        surf = pygame.Surface((base, base), pygame.SRCALPHA)
        c = base / 2.0
        u = 10.0
        col = self.v7_xhair_color_rgb()

        def P(x, y, off=0):
            return (int(c + x * u + off), int(c + y * u + off))

        def draw_shape(color, off=0):
            w = 2
            if name == "Dot":
                pygame.draw.circle(surf, color, P(0, 0, off), 3)
            elif name == "Cross":
                for a, b in (((-1.4, 0), (-0.4, 0)), ((0.4, 0), (1.4, 0)),
                             ((0, -1.4), (0, -0.4)), ((0, 0.4), (0, 1.4))):
                    pygame.draw.line(surf, color, P(a[0], a[1], off), P(b[0], b[1], off), w)
            elif name == "Long Cross":
                for a, b in (((-2.4, 0), (-0.6, 0)), ((0.6, 0), (2.4, 0)),
                             ((0, -2.4), (0, -0.6)), ((0, 0.6), (0, 2.4))):
                    pygame.draw.line(surf, color, P(a[0], a[1], off), P(b[0], b[1], off), w)
            elif name == "Circle Dot":
                pygame.draw.circle(surf, color, P(0, 0, off), int(1.1 * u), w)
                pygame.draw.circle(surf, color, P(0, 0, off), 2)
            elif name == "Ring":
                pygame.draw.circle(surf, color, P(0, 0, off), int(1.3 * u), w)
            elif name == "Diamond":
                pts = [P(0, -1.3, off), P(1.3, 0, off), P(0, 1.3, off), P(-1.3, 0, off)]
                pygame.draw.polygon(surf, color, pts, w)
            elif name == "Brackets":
                d, a = 1.2 * u, 0.7 * u
                for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                    hx, hy = c + sx * d + off, c + sy * d + off
                    pygame.draw.line(surf, color, (hx, hy), (hx - sx * a, hy), w)
                    pygame.draw.line(surf, color, (hx, hy), (hx, hy - sy * a), w)
            elif name == "Chevron":
                pygame.draw.line(surf, color, P(0, -1.2, off), P(-0.9, -0.2, off), w)
                pygame.draw.line(surf, color, P(0, -1.2, off), P(0.9, -0.2, off), w)
            elif name == "X-Mark":
                for a, b in (((0.4, 0.4), (1.3, 1.3)), ((-0.4, 0.4), (-1.3, 1.3)),
                             ((0.4, -0.4), (1.3, -1.3)), ((-0.4, -0.4), (-1.3, -1.3))):
                    pygame.draw.line(surf, color, P(a[0], a[1], off), P(b[0], b[1], off), w)
            elif name == "Plus Dot":
                for a, b in (((-1.2, 0), (-0.4, 0)), ((0.4, 0), (1.2, 0)),
                             ((0, -1.2), (0, -0.4)), ((0, 0.4), (0, 1.2))):
                    pygame.draw.line(surf, color, P(a[0], a[1], off), P(b[0], b[1], off), w)
                pygame.draw.circle(surf, color, P(0, 0, off), 2)

        shadow = (0, 0, 0, 130)
        draw_shape(shadow, off=1)
        draw_shape(col)
        img = pygame.transform.smoothscale(surf, (size, size))
        self.v7_xhair_cache[key] = img
        return img

    def v7_xhair_surf(self, entry, scale=1.0):
        size = max(24, int(round(96 * scale)))
        if entry["kind"] == "preset":
            return self.v7_xhair_preset_img(entry["name"], size)
        if entry["kind"] == "custom":
            size = max(16, int(round(56 * scale)))
            return self.v7_xhair_custom_img(entry.get("path", ""), size)
        return self.v7_xhair_pack_img(entry["name"], size)

    def v7_draw_crosshair(self):
        if self.v7_xhair_menu or self.v7_xhair_off:
            return
        if self.state != "play" or self.console.open or self.chat.open \
                or self.player.hp <= 0:
            return
        k = max(0.0, min(1.0, self.v5_scope_k))
        alpha = int(255 * (1.0 - k))
        if alpha <= 6:
            return
        entries = self.v7_xhair_entries()
        if not entries:
            return
        entry = entries[int(self.v7_xhair_index) % len(entries)]
        img = self.v7_xhair_surf(entry, self.v7_xhair_scale)
        if img is None:
            return
        img.set_alpha(alpha)
        mx, my = pygame.mouse.get_pos()
        self.screen.blit(img, img.get_rect(center=(mx, my)))

    def v7_xhair_open(self):
        self.v7_ensure()
        self.v7_xhair_sel = int(self.v7_xhair_index)
        self.v7_xhair_input = None
        self.v7_xhair_msg = ("", 0.0)
        self.v7_xhair_menu = True
        self.console.open = False
        self.console.text = ""

    def v7_xhair_close(self):
        self.v7_xhair_menu = False
        self.v7_xhair_input = None
        self.v7_xhair_save()
        pygame.mouse.set_visible(self.state == "menu")

    def v7_xhair_note(self, text):
        self.v7_xhair_msg = (str(text), _v5_now())

    def v7_xhair_apply(self, idx=None):
        entries = self.v7_xhair_entries()
        if not entries:
            return
        if idx is not None:
            self.v7_xhair_sel = int(idx)
        self.v7_xhair_sel = max(0, min(len(entries) - 1, self.v7_xhair_sel))
        self.v7_xhair_index = self.v7_xhair_sel
        entry = entries[self.v7_xhair_index]
        if entry["kind"] == "pack":
            self.s3_profile["crosshair_style"] = entry["name"]
        self.v7_xhair_save()
        self.v7_xhair_note("APPLIED  " + entry["name"].upper())

    def v7_xhair_cycle_color(self):
        self.v7_xhair_color = (self.v7_xhair_color + 1) % len(V7_XHAIR_COLORS)
        self.v7_xhair_save()
        self.v7_xhair_note("COLOR  " + self.v7_xhair_color_name().upper())

    def v7_xhair_scale_by(self, d):
        self.v7_xhair_scale = max(0.5, min(2.5, round(self.v7_xhair_scale + d, 2)))
        self.v7_xhair_save()
        self.v7_xhair_note("SIZE  %.1fx" % self.v7_xhair_scale)

    def v7_xhair_toggle_off(self):
        self.v7_xhair_off = not self.v7_xhair_off
        self.v7_xhair_save()
        self.v7_xhair_note("CROSSHAIR OFF" if self.v7_xhair_off else "CROSSHAIR ON")

    def v7_xhair_import(self, path):
        raw = str(path).strip().strip('"').strip("'")
        if not raw:
            return "no path given"
        cand = os.path.expanduser(raw)
        candidates = [cand] if os.path.isabs(cand) else [
            os.path.join(V7_DIR, cand), os.path.join(os.getcwd(), cand)]
        found = None
        for p in candidates:
            if os.path.isfile(p):
                found = os.path.abspath(p)
                break
        if not found:
            return "file not found: " + raw
        try:
            img = pygame.image.load(found).convert_alpha()
        except (pygame.error, OSError, ValueError):
            return "not a usable image: " + os.path.basename(found)
        box = img.get_bounding_rect()
        if box.width <= 0 or box.height <= 0:
            return "image is fully transparent"
        if found not in self.v7_xhair_custom:
            self.v7_xhair_custom.append(found)
            del self.v7_xhair_custom[:-20]
        self.v7_xhair_cache = {k: v for k, v in self.v7_xhair_cache.items()
                               if k[:2] != ("custom", found)}
        entries = self.v7_xhair_entries()
        for i, e in enumerate(entries):
            if e["kind"] == "custom" and e.get("path") == found:
                self.v7_xhair_index = i
                self.v7_xhair_sel = i
                break
        self.v7_xhair_off = False
        self.v7_xhair_save()
        return "imported " + os.path.basename(found)

    def v7_xhair_remove(self, idx):
        if not isinstance(idx, int):
            return "pick a custom entry first"
        entries = self.v7_xhair_entries()
        if not (0 <= idx < len(entries)) or entries[idx]["kind"] != "custom":
            return "only custom crosshairs can be removed"
        path = entries[idx]["path"]
        if path in self.v7_xhair_custom:
            self.v7_xhair_custom.remove(path)
        self.v7_xhair_cache = {k: v for k, v in self.v7_xhair_cache.items()
                               if k[:2] != ("custom", path)}
        self.v7_xhair_index = 0
        self.v7_xhair_sel = min(self.v7_xhair_sel,
                                max(0, len(self.v7_xhair_entries()) - 1))
        self.v7_xhair_save()
        return "removed " + os.path.basename(path)

    def v7_xhair_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if self.v7_xhair_input is not None:
            if ev.key == pygame.K_ESCAPE:
                self.v7_xhair_input = None
                self.v7_xhair_note("IMPORT CANCELLED")
            elif ev.key == pygame.K_BACKSPACE:
                self.v7_xhair_input = self.v7_xhair_input[:-1]
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                text = self.v7_xhair_input
                self.v7_xhair_input = None
                self.v7_xhair_note(self.v7_xhair_import(text).upper())
            else:
                ch = getattr(ev, "unicode", "")
                if ch and ch.isprintable() and ch != "`" and len(self.v7_xhair_input) < 180:
                    self.v7_xhair_input += ch
            return
        entries = self.v7_xhair_entries()
        n = max(1, len(entries))
        self.v7_xhair_sel = max(0, min(len(entries) - 1, self.v7_xhair_sel))
        if ev.key in (pygame.K_ESCAPE, pygame.K_BACKQUOTE):
            self.v7_xhair_close()
        elif ev.key == pygame.K_UP:
            self.v7_xhair_sel = (self.v7_xhair_sel - 1) % n
        elif ev.key == pygame.K_DOWN:
            self.v7_xhair_sel = (self.v7_xhair_sel + 1) % n
        elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.v7_xhair_apply()
        elif ev.key == pygame.K_c:
            self.v7_xhair_cycle_color()
        elif ev.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
            self.v7_xhair_scale_by(0.1)
        elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.v7_xhair_scale_by(-0.1)
        elif ev.key == pygame.K_i:
            self.v7_xhair_input = ""
        elif ev.key == pygame.K_o:
            self.v7_xhair_toggle_off()
        elif ev.key == pygame.K_DELETE:
            self.v7_xhair_note(self.v7_xhair_remove(self.v7_xhair_sel).upper())

    def v7_draw_xhair_menu(self):
        self.v7_click_actions = []
        s = self.screen
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((2, 4, 10, 176))
        s.blit(shade, (0, 0))
        panel = pygame.Rect(W // 2 - 370, H // 2 - 250, 740, 500)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 244))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        s.blit(self.med.render("CROSSHAIR MANAGER", True, CYAN), (panel.x + 22, panel.y + 12))
        sub = "keyboard: UP/DOWN select   ENTER apply   I import   DEL remove"
        s.blit(self.font.render(sub, True, GREY), (panel.x + 22, panel.y + 44))
        entries = self.v7_xhair_entries()
        n = max(1, len(entries))
        sel = max(0, min(len(entries) - 1, self.v7_xhair_sel))
        active = int(self.v7_xhair_index) % n if entries else 0
        rows = [("GAME PACK", None)]
        for i, e in enumerate(entries):
            if e["kind"] == "pack":
                rows.append((e["name"], i))
        rows.append(("PRESETS", None))
        for i, e in enumerate(entries):
            if e["kind"] == "preset":
                rows.append((e["name"], i))
        rows.append(("CUSTOM - press I to import", None))
        for i, e in enumerate(entries):
            if e["kind"] == "custom":
                rows.append((e["name"], i))
        if not self.v7_xhair_custom:
            rows.append(("(nothing imported yet)", None))
        cur = 0
        for k, (_, i) in enumerate(rows):
            if i == sel:
                cur = k
                break
        visible = 15
        top = max(0, min(cur - visible // 2, max(0, len(rows) - visible)))
        lh = 22
        x = panel.x + 24
        y = panel.y + 76
        for k in range(top, min(len(rows), top + visible)):
            label, idx = rows[k]
            if idx is None:
                s.blit(self.font.render(label, True, (110, 150, 180)), (x, y))
            else:
                def xhair_click(pick=idx):
                    self.v7_xhair_sel = pick
                    self.v7_press(pygame.K_RETURN)
                self.v7_click_actions.append((
                    pygame.Rect(x - 6, y - 2, 360, lh), xhair_click))
                is_cur = idx == sel
                is_act = idx == active
                if is_cur:
                    hl = pygame.Surface((360, lh), pygame.SRCALPHA)
                    hl.fill((30, 70, 110, 190))
                    s.blit(hl, (x - 6, y - 2))
                col = WHITE if is_cur else (200, 215, 230)
                name = label if len(label) <= 26 else label[:23] + "..."
                txt = "%s %-26s" % (">" if is_cur else " ", name)
                s.blit(self.font.render(txt, True, col), (x, y))
                if is_act:
                    s.blit(self.font.render("* ACTIVE", True, (255, 220, 90)),
                           (x + 270, y))
            y += lh
        prect = pygame.Rect(panel.right - 268, panel.y + 84, 224, 224)
        pygame.draw.rect(s, (12, 16, 26), prect)
        pygame.draw.rect(s, (150, 154, 164), (prect.x, prect.centery, prect.w, prect.h // 2))
        for gx in range(prect.x, prect.right, 22):
            pygame.draw.line(s, (28, 34, 46), (gx, prect.y), (gx, prect.bottom), 1)
        for gy in range(prect.y, prect.bottom, 22):
            pygame.draw.line(s, (28, 34, 46), (prect.x, gy), (prect.right, gy), 1)
        pygame.draw.rect(s, (60, 150, 190), prect, 1)
        if entries:
            img = self.v7_xhair_surf(entries[sel], 2.0)
            if img is not None:
                s.blit(img, img.get_rect(center=prect.center))
        info_y = prect.bottom + 10
        if entries:
            e = entries[sel]
            kind = e["kind"].upper()
            s.blit(self.font.render(e["name"][:24], True, WHITE), (prect.x, info_y))
            detail = kind
            if e["kind"] == "preset":
                detail += "   " + self.v7_xhair_color_name().upper()
            s.blit(self.font.render(detail, True, (140, 200, 230)), (prect.x, info_y + 22))
        s.blit(self.font.render("size %.1fx" % self.v7_xhair_scale, True, (180, 190, 205)),
               (prect.x, info_y + 44))
        s.blit(self.font.render("state: " + ("OFF" if self.v7_xhair_off else "ON"),
                                True, (255, 150, 140) if self.v7_xhair_off else (140, 230, 170)),
               (prect.x, info_y + 66))
        for i, (keycode, label) in enumerate((
                (pygame.K_ESCAPE, "BACK"), (pygame.K_o, "ON/OFF"),
                (pygame.K_c, "COLOR"), (pygame.K_EQUALS, "SIZE +"),
                (pygame.K_MINUS, "SIZE -"), (pygame.K_i, "IMPORT"),
                (pygame.K_DELETE, "REMOVE"))):
            self.v7_button(pygame.Rect(panel.x + 24 + i * 99, panel.bottom - 94,
                                       94, 26), keycode, label=label)
        foot = "CLICK entry to apply   O on/off   C color   I import image"
        s.blit(self.font.render(foot, True, (150, 165, 185)), (panel.x + 24, panel.bottom - 34))
        now = _v5_now()
        if self.v7_xhair_input is not None:
            cursor = "_" if int(now * 2) % 2 == 0 else " "
            txt = "IMPORT PATH: " + self.v7_xhair_input + cursor
            s.blit(self.font.render(txt, True, YELLOW), (panel.x + 24, panel.bottom - 58))
        elif self.v7_xhair_msg[0] and now - self.v7_xhair_msg[1] < 4.0:
            s.blit(self.font.render(self.v7_xhair_msg[0], True, (255, 220, 120)),
                   (panel.x + 24, panel.bottom - 58))

    # ----- supply cases ----------------------------------------------------- #
    def cmd_case(self, args):
        """case [open|buy|status] - supply case unboxing (menu screens)"""
        self.v7_ensure()
        sub = args[0].lower() if args else "menu"
        if sub in ("menu", "open"):
            if self.state == "play":
                self.console.say("case: leave the match first (ESC to menu)", YELLOW)
                return
            self.state = "gocases"
            self.v7_case_anim = None
            pygame.mouse.set_visible(True)
            if sub == "open":
                if self.v7_cases_owned() <= 0 and not self.v7_case_buy(quiet=True):
                    return
                self.v7_case_open()
            return
        if sub == "buy":
            if self.v7_case_buy(quiet=True):
                self.console.say("case: bought 1  (cases %d, coins %d)"
                                 % (self.v7_cases_owned(), int(self.s3_profile.get("coins", 0))),
                                 CYAN)
            return
        if sub == "status":
            self.console.say("cases: %d unopened   opened: %d   coins: %d" % (
                self.v7_cases_owned(), int(self.s3_profile.get("cases_opened", 0)),
                int(self.s3_profile.get("coins", 0))), WHITE)
            return
        self.console.say("case [open|buy|status]   or press F8 in the menu", DGREEN)

    def v7_cases_owned(self):
        return sum(1 for x in self.s3_profile.get("inventory", []) if x == "Skin Case")

    def v7_case_buy(self, quiet=False):
        cost = 400
        if int(self.s3_profile.get("coins", 0)) < cost:
            self.v7_case_msg = ("NEED %d COINS" % cost, _v5_now() + 2.5)
            if not quiet:
                self.console.say("case: not enough coins (%d)" % cost, RED)
            return False
        self.s3_profile["coins"] = int(self.s3_profile.get("coins", 0)) - cost
        self.s3_profile.setdefault("inventory", []).append("Skin Case")
        _s3_save_profile(self)
        self.v7_case_msg = ("BOUGHT SKIN CASE", _v5_now() + 2.5)
        return True

    def v7_case_roll(self):
        prof = self.s3_profile
        pity = int(prof.get("case_pity", 0) or 0)
        forced = pity + 1 >= V7_PITY_LIMIT
        r = random.random()
        tier = 1 if r < 0.70 else (2 if r < 0.93 else 3)
        if forced and tier < 2:
            tier = 2
        skins = prof.setdefault("gun_skins", {})
        cands = [i for i in range(len(S3_WEAPONS))
                 if int(skins.get(str(i), 0) or 0) < tier]
        reward = None
        if cands:
            i = random.choice(cands)
            skins[str(i)] = tier
            self.v7_skin_cache.clear()
            reward = {"kind": "skin", "weapon": i, "skin": tier, "coins": 0}
        if reward is None and forced:
            # a pity case must still pay a skin when higher tiers remain open
            for t in (3, 2, 1):
                cands = [i for i in range(len(S3_WEAPONS))
                         if int(skins.get(str(i), 0) or 0) < t]
                if cands:
                    i = random.choice(cands)
                    skins[str(i)] = t
                    self.v7_skin_cache.clear()
                    reward = {"kind": "skin", "weapon": i, "skin": t, "coins": 0}
                    break
        if reward is None:
            coins = {1: 80, 2: 140, 3: 220}[tier]
            prof["coins"] = int(prof.get("coins", 0)) + coins
            reward = {"kind": "coins", "weapon": -1, "skin": tier, "coins": coins}
        if reward["kind"] == "skin":
            prof["case_pity"] = 0
        else:
            prof["case_pity"] = pity + 1
        return reward

    def v7_case_open(self):
        inv = self.s3_profile.get("inventory", [])
        if "Skin Case" not in inv:
            self.v7_case_msg = ("NO CASES LEFT", _v5_now() + 2.5)
            return False
        inv.remove("Skin Case")
        reward = self.v7_case_roll()
        cards = []
        for _ in range(23):
            cards.append({"weapon": random.randrange(len(S3_WEAPONS)),
                          "skin": random.choice((1, 2, 3))})
        cards.append(reward)
        self.v7_case_anim = {"start": _v5_now(), "dur": 2.4, "cards": cards}
        self.v7_case_last = reward
        self.s3_profile["cases_opened"] = int(self.s3_profile.get("cases_opened", 0)) + 1
        _s3_save_profile(self)
        return True

    def v7_case_reward_text(self, reward):
        if reward is None:
            return "READY"
        if reward["kind"] == "coins":
            return "+%d COINS" % reward["coins"]
        name = S3_WEAPONS[reward["weapon"]]["name"] if 0 <= reward["weapon"] < len(S3_WEAPONS) else "?"
        return "%s  //  %s" % (name, V7_SKIN_NAMES[reward["skin"]] if reward["skin"] < len(V7_SKIN_NAMES) else "?")

    def v7_cases_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            self.state = "menu"
            self.v7_case_anim = None
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            anim = self.v7_case_anim
            if anim is not None and _v5_now() - anim["start"] < anim["dur"]:
                anim["start"] = _v5_now() - anim["dur"]
                return
            if self.v7_cases_owned() <= 0 and not self.v7_case_buy(quiet=True):
                return
            self.v7_case_open()

    def v7_draw_cases(self):
        self.v7_click_actions = []
        s = self.screen
        s.fill((3, 7, 14))
        cf = self.v7_case_font
        if cf is None:
            cf = self.v7_case_font = pygame.font.SysFont(FONT_NAMES, 13)
        head = self.big.render("SUPPLY CASES", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 40))
        sub = self.font.render("Skin Case unboxing - original cosmetic gun skins", True, GREY)
        s.blit(sub, (W // 2 - sub.get_width() // 2, 96))
        coins = int(self.s3_profile.get("coins", 0))
        cases = self.v7_cases_owned()
        pity = int(self.s3_profile.get("case_pity", 0) or 0)
        info = "CASES %d     PITY %d/%d     COINS %d     OPENED %d" % (
            cases, pity, V7_PITY_LIMIT, coins,
            int(self.s3_profile.get("cases_opened", 0)))
        img = self.font.render(info, True, YELLOW)
        s.blit(img, (W // 2 - img.get_width() // 2, 122))
        hint = self.font.render("pity: case %d guarantees an Ice+ skin" % V7_PITY_LIMIT, True, GREY)
        s.blit(hint, (W // 2 - hint.get_width() // 2, 144))
        tier_col = {1: (255, 210, 90), 2: (120, 225, 255), 3: (255, 100, 205)}
        anim = self.v7_case_anim
        now = _v5_now()
        center_y = 300
        if anim is not None and now - anim["start"] < anim["dur"]:
            u = max(0.0, min(1.0, (now - anim["start"]) / anim["dur"]))
            pos = (len(anim["cards"]) - 1) * (1 - (1 - u) ** 3)
            cw, ch, gap = 104, 138, 16
            step = cw + gap
            base = len(anim["cards"]) - 1
            first = max(0, int(pos) - 5)
            last = min(base, int(pos) + 5)
            for i in range(first, last + 1):
                card = anim["cards"][i]
                cx = int(W // 2 + (i - pos) * step)
                rect = pygame.Rect(cx - cw // 2, center_y - ch // 2, cw, ch)
                if rect.right < 0 or rect.left > W:
                    continue
                col = tier_col.get(card["skin"], (160, 160, 160))
                if card.get("kind") == "coins":
                    col = (255, 225, 130)
                box = pygame.Surface(rect.size, pygame.SRCALPHA)
                box.fill((10, 14, 24, 240))
                s.blit(box, rect.topleft)
                pygame.draw.rect(s, col, rect, 2, border_radius=4)
                if card.get("kind") == "coins":
                    txt = self.med.render("+%d C" % card["coins"], True, col)
                    s.blit(txt, txt.get_rect(center=(rect.centerx, rect.centery)))
                else:
                    wn = S3_WEAPONS[card["weapon"]]["name"]
                    if cf.size(wn)[0] > cw - 10:
                        while wn and cf.size(wn + ".")[0] > cw - 10:
                            wn = wn[:-1]
                        wn = wn.rstrip() + "."
                    wt = cf.render(wn, True, WHITE)
                    s.blit(wt, wt.get_rect(center=(rect.centerx, rect.y + 34)))
                    pygame.draw.circle(s, col, (rect.centerx, rect.centery + 6), 18)
                    pygame.draw.circle(s, (10, 14, 24), (rect.centerx, rect.centery + 6), 15)
                    tier_name = {1: "GOLD", 2: "ICE", 3: "PINK"}.get(card["skin"], "?")
                    tt = cf.render(tier_name, True, col)
                    s.blit(tt, tt.get_rect(center=(rect.centerx, rect.bottom - 24)))
            pygame.draw.line(s, (255, 255, 255), (W // 2, center_y - 106),
                             (W // 2, center_y - 88), 2)
            pygame.draw.line(s, (255, 255, 255), (W // 2, center_y + 88),
                             (W // 2, center_y + 106), 2)
            tick = self.med.render("UNBOXING...", True, (200, 215, 235))
            s.blit(tick, (W // 2 - tick.get_width() // 2, center_y + 130))
            self.v7_button(pygame.Rect(W // 2 - 120, center_y + 154, 240, 34),
                           pygame.K_RETURN, label="SKIP")
        elif anim is not None:
            card = anim["cards"][-1]
            col = tier_col.get(card["skin"], (160, 160, 160))
            if card.get("kind") == "coins":
                col = (255, 225, 130)
            rect = pygame.Rect(W // 2 - 130, center_y - 100, 260, 200)
            box = pygame.Surface(rect.size, pygame.SRCALPHA)
            box.fill((10, 14, 24, 244))
            s.blit(box, rect.topleft)
            pygame.draw.rect(s, col, rect, 3, border_radius=5)
            rar = {1: "GOLD", 2: "ICE", 3: "NEON PINK"}.get(card["skin"], "?")
            rt = self.med.render(rar, True, col)
            s.blit(rt, (rect.centerx - rt.get_width() // 2, rect.y + 16))
            if card.get("kind") == "coins":
                label = self.v7_case_reward_text(card)
            else:
                label = S3_WEAPONS[card["weapon"]]["name"]
            name = self.med.render(label, True, WHITE)
            s.blit(name, (W // 2 - name.get_width() // 2, rect.centery + 6))
            if card.get("kind") != "coins":
                s.blit(self.font.render("unlocked for every mode", True, GREY),
                       (W // 2 - 90, rect.bottom - 34))
            again = self.med.render("CLICK open another", True, YELLOW)
            s.blit(again, (W // 2 - again.get_width() // 2, rect.bottom + 26))
            self.v7_button(pygame.Rect(W // 2 - 150, rect.bottom + 18, 300, 36),
                           pygame.K_RETURN, label="OPEN ANOTHER")
        else:
            idle = self.med.render("ENTER open a case" if cases else
                                   ("ENTER buy a case (%d coins)" % 400 if coins >= 400 else
                                    "no cases - 400 coins each"),
                                   True, WHITE if cases or coins >= 400 else (170, 170, 170))
            s.blit(idle, (W // 2 - idle.get_width() // 2, center_y - 10))
            self.v7_button(pygame.Rect(W // 2 - 150, center_y + 20, 300, 38),
                           pygame.K_RETURN, label="OPEN CASE")
            last = self.v7_case_last
            if last:
                img = self.font.render("last: " + self.v7_case_reward_text(last), True, GREY)
                s.blit(img, (W // 2 - img.get_width() // 2, center_y + 72))
        msg, until = self.v7_case_msg
        if msg and now < until:
            img = self.font.render(msg, True, GREEN)
            s.blit(img, (W // 2 - img.get_width() // 2, H - 112))
        self.v7_button(pygame.Rect(W - 104, 10, 92, 32), pygame.K_ESCAPE)
        foot = "CLICK open / skip   ESC back   //   shop also sells cases (400 coins)"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, H - 70))

    # ----- kill-cam clips -------------------------------------------------- #
    def v7_cast(self, origin, ang, maxd=2600):
        result = _v7_prev_cast(self, origin, ang, maxd)
        try:
            hit = result[1]
        except (TypeError, IndexError, KeyError):
            return result
        if hit:
            e, head = hit
            self.v7_last_head = (id(e), _v5_now(), bool(head),
                                 (float(result[0][0]), float(result[0][1])))
        return result

    def v7_clip_snapshot(self):
        p = self.player
        ang = self.aim_angle()
        mx, my = self.muzzle_pos(ang)
        return {"x": float(p.cx), "y": float(p.rect.centery),
                "aim": float(ang), "mx": mx, "my": my, "hp": int(p.hp),
                "en": [(float(e.rect.centerx), float(e.rect.centery),
                        int(max(0, e.hp)), int(max(1, getattr(e, "max_hp", 100))))
                       for e in self.enemies[:10]],
                "cx": float(self.cam[0]), "cy": float(self.cam[1])}

    def v7_clip_trigger(self, hit=None, head=False, weapon=None):
        playing = bool(getattr(self, "v7_clip_on", False))
        recording = bool(getattr(self, "v7_clip_rec", True))
        if not (playing or recording) or self.state != "play":
            return False
        if self.player.hp <= 0:
            return False
        if playing and self.v7_clip is not None:
            return False
        frames = [dict(f) for f in self.v7_clip_frames]
        frames.append(self.v7_clip_snapshot())
        if len(frames) < 2:
            frames = [frames[-1], frames[-1]]
        hx, hy = (float(hit[0]), float(hit[1])) if hit else (frames[-1]["x"], frames[-1]["y"])
        if weapon is None:
            try:
                weapon = self.v5_weapon_name()
            except AttributeError:
                weapon = ""
        self.v7_clip_count += 1
        clip = {"frames": frames, "shot": len(frames) - 1, "hit": (hx, hy),
                "head": bool(head), "weapon": str(weapon or ""),
                "num": self.v7_clip_count, "freeze": self.screen.copy(),
                "start": _v5_now(), "total": 2.9, "rw": 0.7, "pl": 1.4, "hold": 0.8}
        self.v7_clip_director(clip)
        self.v7_clip_last = clip
        self.v7_clip_frames = []
        if playing:
            self.v7_clip = clip
            self.console.say("CLIP #%d captured - %s kill-cam ready" % (
                clip["num"], "headshot" if head else "takedown"), CYAN)
        name = self.v7_clip_save(clip)
        if name:
            self.console.say("clip saved: clips/%s.json%s" % (
                name, "  (clip editor: python3 clip_editor.py)" if not playing else ""),
                DGREEN)
        return True

    def v7_clip_save(self, clip):
        if clip is None:
            return None
        try:
            os.makedirs(V7_CLIP_DIR, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            base = "clip-%04d-%s" % (int(clip.get("num", 0)), stamp)
            map_name = ""
            if 0 <= int(getattr(self, "map_idx", 0)) < len(MAPS):
                map_name = MAPS[self.map_idx]["name"]
            payload = {"version": 1, "created": _v5_now(),
                       "map": map_name, "mode": str(getattr(self, "v7_mode", "")),
                       "score": int(getattr(self, "score", 0)),
                       "wave": int(getattr(self, "wave", 1)),
                       "kills": int(getattr(self, "kills", 0)),
                       "head": bool(clip.get("head")),
                       "weapon": str(clip.get("weapon", "") or ""),
                       "hit": [float(clip["hit"][0]), float(clip["hit"][1])],
                       "num": int(clip.get("num", 0)),
                       "total": float(clip.get("total", 2.9)),
                       "rw": float(clip.get("rw", 0.7)),
                       "pl": float(clip.get("pl", 1.4)),
                       "hold": float(clip.get("hold", 0.8)),
                       "shot": int(clip.get("shot", 0)),
                       "frames": clip.get("frames", [])}
            _s3_atomic_write_json(os.path.join(V7_CLIP_DIR, base + ".json"),
                                  payload)
            try:
                freeze = clip.get("freeze")
                if freeze is not None:
                    thumb = pygame.transform.smoothscale(freeze, (320, 180))
                    pygame.image.save(thumb, os.path.join(V7_CLIP_DIR, base + ".png"))
            except (pygame.error, ValueError):
                pass
            names = [n for n in os.listdir(V7_CLIP_DIR)
                     if n.startswith("clip-") and n.endswith(".json")]

            def _clip_age(n):
                try:
                    return os.path.getmtime(os.path.join(V7_CLIP_DIR, n))
                except OSError:
                    return 0.0

            names.sort(key=_clip_age)
            for old in names[:-V7_CLIP_KEEP]:
                for path in (os.path.join(V7_CLIP_DIR, old),
                             os.path.join(V7_CLIP_DIR, old[:-5] + ".png")):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            return base
        except (OSError, TypeError, ValueError, KeyError):
            return None

    def v7_clip_director(self, clip):
        return _v7_clip_director(clip)

    def v7_clip_frame_pos(self, clip, t):
        return _v7_clip_frame_pos(clip, t)

    def v7_clip_time_for_frame(self, clip, frame, now):
        frames = clip.get("frames") or []
        shot = max(0, min(int(clip.get("shot", len(frames) - 1)), len(frames) - 1))
        if shot <= 0:
            return 0.0
        q = max(0.0, min(1.0, float(frame) / shot))
        rw = max(0.0, float(clip.get("rw", 0.0)))
        pl = max(0.0, float(clip.get("pl", 0.0)))
        times = []
        if rw > 0:
            times.append(rw * (1.0 - q))
        if pl > 0:
            times.append(rw + pl * (1.0 - (1.0 - q) ** (1.0 / 2.2)))
        return min(times, key=lambda value: abs(value - now))

    def v7_clip_pause(self):
        clip = self.v7_clip
        if clip is None:
            return False
        self.v7_clip_director(clip)
        if clip["paused"]:
            if clip["pos"] >= float(clip.get("total", 0.0)):
                clip["pos"] = 0.0
            clip["paused"] = False
        else:
            clip["paused"] = True
        clip["start"] = _v5_now() - clip["pos"]
        return clip["paused"]

    def v7_clip_seek(self, direction):
        clip = self.v7_clip
        if clip is None:
            return 0
        self.v7_clip_director(clip)
        frames = clip.get("frames") or []
        if not frames:
            clip["pos"] = 0.0
            clip["paused"] = True
            return 0
        shot = max(0, min(int(clip.get("shot", len(frames) - 1)), len(frames) - 1))
        t = min(float(clip.get("total", 0.0)), clip["pos"])
        fpos = _v7_clip_frame_pos(clip, t)
        rw = max(0.0, float(clip.get("rw", 0.0)))
        if shot > 0 and rw > 0 and t < rw:
            if direction > 0:
                target = math.ceil(fpos - 1e-6) - 1
            else:
                target = math.floor(fpos + 1e-6) + 1
        elif direction > 0:
            target = math.floor(fpos + 1e-6) + 1
        else:
            target = math.ceil(fpos - 1e-6) - 1
        target = max(0, min(shot, target))
        new_t = self.v7_clip_time_for_frame(clip, target, t)
        last_t = max(0.0, float(clip.get("total", 0.0)) - 1.0 / V7_CLIP_FPS)
        clip["pos"] = max(0.0, min(last_t, new_t))
        clip["paused"] = True
        clip["start"] = _v5_now() - clip["pos"]
        return target

    def v7_clip_rate(self, direction):
        clip = self.v7_clip
        if clip is None:
            return 1.0
        self.v7_clip_director(clip)
        try:
            idx = V7_CLIP_RATES.index(clip["rate"])
        except ValueError:
            idx = V7_CLIP_RATES.index(1.0)
        clip["rate"] = V7_CLIP_RATES[(idx + direction) % len(V7_CLIP_RATES)]
        return clip["rate"]

    def v7_clip_end(self):
        self.v7_clip = None

    def v7_clip_play(self):
        last = getattr(self, "v7_clip_last", None)
        if not last:
            return False
        clip = dict(last, start=_v5_now(), pos=0.0, paused=False, rate=1.0)
        self.v7_clip_director(clip)
        self.v7_clip = clip
        return True

    def v7_camo_add(self, wname):
        prof = self.s3_profile
        if not wname:
            return
        counts = prof.setdefault("camo_hs", {})
        n = int(counts.get(wname, 0) or 0) + 1
        counts[wname] = n
        idx = next((i for i, w in enumerate(S3_WEAPONS) if w["name"] == wname), None)
        unlocked = prof.setdefault("camos", [])
        if idx is not None and idx not in unlocked and n >= V7_CAMO_STEP:
            unlocked.append(idx)
            self.float_text("CAMO UNLOCKED", (self.player.cx, self.player.rect.y - 30),
                            (140, 210, 130))
            self.s3_message = "CAMO UNLOCKED: " + wname
            self.s3_message_until = _s3_time.time() + 3
            self.console.say("camo unlocked for %s - equip it free on the F10 skins screen"
                             % wname, (140, 210, 130))
        if idx is not None and n in (V7_CAMO_GOLD, V7_CAMO_DIAMOND):
            good = "GOLD CAMO" if n == V7_CAMO_GOLD else "DIAMOND CAMO"
            self.float_text(good, (self.player.cx, self.player.rect.y - 46),
                            V7_CAMO_GOLD_COLOR if n == V7_CAMO_GOLD
                            else V7_CAMO_DIAMOND_COLOR)
            self.s3_message = "%s UNLOCKED: %s" % (good, wname)
            self.s3_message_until = _s3_time.time() + 3
            self.console.say("%s unlocked for %s - free on the F10 skins screen"
                             % (good.lower(), wname),
                             V7_CAMO_GOLD_COLOR if n == V7_CAMO_GOLD
                             else V7_CAMO_DIAMOND_COLOR)
        _s3_save_profile(self)

    def v7_death_recap(self):
        frames = [dict(f) for f in getattr(self, "v7_clip_frames", [])]
        if not frames:
            frames = [self.v7_clip_snapshot()]
        if len(frames) < 2:
            frames = frames * 2
        frames = frames[-36:]
        killer, _ts = getattr(self, "v7_last_attacker", ("", 0.0))
        label = ("KILLED BY " + killer) if killer else "YOU WERE DOWNED"
        self.v7_clip = {"frames": frames, "shot": len(frames) - 1,
                        "hit": (self.player.cx, self.player.rect.centery),
                        "head": False, "label": label, "title": "DEATH RECAP",
                        "weapon": "", "num": int(getattr(self, "v7_clip_count", 0)),
                        "freeze": self.screen.copy(), "start": _v5_now(),
                        "total": 3.2, "rw": 0.8, "pl": 1.6, "hold": 0.8}
        self.v7_clip_director(self.v7_clip)
        self.v7_clip_frames = []

    def v7_draw_clip(self):
        clip = self.v7_clip
        if clip is None:
            return
        self.v7_click_actions = []
        if "pos" not in clip:
            clip["pos"] = max(0.0, _v5_now() - float(clip.get("start", _v5_now())))
        _v7_clip_director(clip)
        s = self.screen
        t = clip["pos"]
        rw, pl, hold = clip["rw"], clip["pl"], clip["hold"]
        if t >= clip["total"]:
            self.v7_clip_end()
            return
        frames = clip.get("frames") or []
        if not frames:
            self.v7_clip_end()
            return
        shot = max(0, min(int(clip.get("shot", len(frames) - 1)), len(frames) - 1))
        head = bool(clip.get("head", True))
        label = clip.get("label") or ("HEADSHOT" if head else "TAKEDOWN")
        accent = ((255, 90, 90) if clip.get("label")
                  else (255, 210, 90) if head else (255, 120, 100))
        try:
            s.blit(clip["freeze"], (0, 0))
        except (pygame.error, TypeError, ValueError):
            pass
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((2, 4, 10, 172))
        s.blit(shade, (0, 0))
        s.blit(self.v7_clip_scan, (0, int(t * 43.0) % 4))
        fpos = _v7_clip_frame_pos(clip, t)
        if t < rw:
            phase = "REWIND"
            u = 0.0
            zoom = 1.0
            age = -1.0
        elif t < rw + pl:
            phase = "PLAYBACK"
            u = (t - rw) / pl
            zoom = 1.0 + 0.22 * (1.0 - (1.0 - u) ** 2.0)
            age = -1.0
        else:
            phase = "FREEZE"
            u = 1.0
            zoom = 1.22
            age = t - rw - pl
        cam = (frames[-1]["cx"], frames[-1]["cy"])
        focus = (clip["hit"][0] - cam[0], clip["hit"][1] - cam[1])
        jitter = 3.0 if phase == "REWIND" else (9.0 * (1.0 - u) / 0.1 if u > 0.9 else 0.0)
        jx = int(math.sin(t * 93.0) * jitter)
        jy = int(math.cos(t * 71.0) * jitter * 0.6)

        def scr(px, py):
            x = (px - cam[0] - focus[0]) * zoom
            y = (py - cam[1] - focus[1]) * zoom
            return (int(focus[0] + x + jx), int(focus[1] + y + jy))

        i0 = max(0, min(shot, int(fpos)))
        i1 = max(0, min(shot, i0 + 1))
        frac = fpos - int(fpos)
        fa, fb = frames[i0], frames[i1]
        px = fa["x"] + (fb["x"] - fa["x"]) * frac
        py = fa["y"] + (fb["y"] - fa["y"]) * frac
        fx = pygame.Surface((W, H), pygame.SRCALPHA)

        def figure(pos, ang, col, r=5, arm=26):
            pygame.draw.circle(fx, col, (pos[0], pos[1] - 12), r)
            pygame.draw.line(fx, col, (pos[0], pos[1] - 7), (pos[0], pos[1] + 8), 3)
            pygame.draw.line(fx, col, (pos[0], pos[1] - 2),
                             (int(pos[0] + math.cos(ang) * arm),
                              int(pos[1] + math.sin(ang) * arm)), 2)

        for k in range(0, i0 + 1, 4):
            f = frames[k]
            al = 20 + int(90 * k / max(1, i0))
            pygame.draw.circle(fx, (110, 225, 255, al), scr(f["x"], f["y"]), 9, 1)
        for k in range(1, i0 + 1):
            al = 25 + int(110 * k / max(1, i0))
            pygame.draw.line(fx, (110, 225, 255, al),
                             scr(frames[k - 1]["x"], frames[k - 1]["y"]),
                             scr(frames[k]["x"], frames[k]["y"]), 2)
        pp = scr(px, py)
        for ex, ey, ehp, emhp in fb["en"]:
            ep = scr(ex, ey)
            figure(ep, math.atan2(py - ey, px - ex), (255, 95, 95, 235), 5, 20)
            pygame.draw.rect(fx, (70, 18, 18, 200), (ep[0] - 13, ep[1] - 25, 26, 3))
            pygame.draw.rect(fx, (255, 120, 120, 235),
                             (ep[0] - 13, ep[1] - 25,
                              int(26 * max(0.0, min(1.0, ehp / emhp))), 3))
        figure(pp, fb["aim"], (110, 225, 255, 255), 6, 30)
        pygame.draw.circle(fx, (110, 225, 255, 110), pp, 15, 1)
        hitp = scr(*clip["hit"])
        if phase == "PLAYBACK":
            tp = max(0.0, min(1.0, (u - 0.3) / 0.5))
        else:
            tp = 1.0 if phase == "FREEZE" else 0.0
        if tp > 0:
            a = scr(fb["mx"], fb["my"])
            end = (int(a[0] + (hitp[0] - a[0]) * tp), int(a[1] + (hitp[1] - a[1]) * tp))
            pygame.draw.line(fx, (255, 200, 90, 70), a, end, 7)
            pygame.draw.line(fx, (255, 250, 210, 235), a, end, 2)
            for k in range(1, 6):
                q = max(0.0, tp - k * 0.035)
                qx = int(a[0] + (hitp[0] - a[0]) * q)
                qy = int(a[1] + (hitp[1] - a[1]) * q)
                pygame.draw.circle(fx, (255, 232, 160, max(30, 140 - k * 22)),
                                   (qx, qy), max(1, 3 - k // 2))
            pygame.draw.circle(fx, (255, 255, 255, 255), end, 3)
            if phase == "PLAYBACK" and u < 0.45:
                for rad, al in ((12, 150), (22, 90)):
                    pygame.draw.circle(fx, (255, 240, 170, al), a, rad, 2)
        if age >= 0:
            pulse = min(1.0, age / 0.35)
            radius = int(16 + 110 * pulse)
            pygame.draw.circle(fx, accent + (int(220 * (1.0 - pulse)),),
                               hitp, max(3, radius), 2)
            pygame.draw.circle(fx, (255, 255, 255, int(200 * (1.0 - pulse))), hitp, 6)
            if age < 0.09:
                flash = pygame.Surface((W, H), pygame.SRCALPHA)
                flash.fill((255, 250, 235, int(150 * (1.0 - age / 0.09))))
                s.blit(flash, (0, 0))
        s.blit(fx, (0, 0))
        title = self.big.render(clip.get("title", "KILLCAM"), True, (255, 255, 255))
        tag = self.med.render(label, True, accent)
        weapon = str(clip.get("weapon", "") or "").upper()
        status = "PAUSED" if clip["paused"] else "PLAY"
        frame_no = max(0, min(shot, int(round(fpos))))
        ph = self.font.render("%s  //  %s  //  %gx  //  FRAME %d/%d%s" % (
            phase, status, clip["rate"], frame_no + 1, shot + 1,
            "  //  " + weapon if weapon else ""), True, (140, 220, 255))
        topw = max(620, ph.get_width() + 40)
        top = pygame.Surface((topw, 112), pygame.SRCALPHA)
        top.fill((0, 0, 0, 240))
        s.blit(top, (12, 6))
        pygame.draw.rect(s, (60, 150, 190), (12, 6, topw, 112), 1)
        tagbox = pygame.Surface((tag.get_width() + 24, tag.get_height() + 12),
                                pygame.SRCALPHA)
        tagbox.fill((0, 0, 0, 240))
        s.blit(tagbox, (W - tag.get_width() - 40, 18))
        bottom = pygame.Surface((W, 80), pygame.SRCALPHA)
        bottom.fill((0, 0, 0, 175))
        s.blit(bottom, (0, H - 80))
        s.blit(title, (26, 16))
        num = self.med.render("CLIP #%d" % clip["num"], True, (120, 220, 255))
        s.blit(num, (32 + title.get_width(), 34))
        s.blit(tag, (W - tag.get_width() - 28, 24))
        s.blit(ph, (28, 94))
        if phase == "FREEZE":
            dist = math.hypot(clip["hit"][0] - frames[shot]["x"],
                              clip["hit"][1] - frames[shot]["y"]) / 10.0
            pf = 1.0 + 0.05 * math.sin(age * 11.0)
            hs = self.big.render(label, True, accent)
            hs = pygame.transform.smoothscale(
                hs, (max(1, int(hs.get_width() * pf)), max(1, int(hs.get_height() * pf))))
            s.blit(hs, (W // 2 - hs.get_width() // 2, H // 2 - hs.get_height() // 2 - 18))
            sub = self.med.render("%.0fm   %s" % (dist, weapon), True, (235, 235, 245))
            s.blit(sub, (W // 2 - sub.get_width() // 2, H // 2 + 34))
        bar = pygame.Rect(60, H - 64, W - 120, 6)
        pygame.draw.rect(s, (36, 40, 52), bar)
        progress = max(0.0, min(1.0, t / clip["total"]))
        pygame.draw.rect(s, accent,
                         (bar.x, bar.y, int(bar.w * progress), bar.h))
        playhead = bar.x + int(bar.w * progress)
        pygame.draw.line(s, (255, 255, 255),
                         (playhead, bar.y - 5), (playhead, bar.y + 11), 2)
        for mark, col in ((rw, (110, 225, 255)), (rw + pl, (255, 255, 255))):
            x = bar.x + int(bar.w * mark / clip["total"])
            pygame.draw.line(s, col, (x, bar.y - 5), (x, bar.y + 11), 2)
        for i, (keycode, label) in enumerate((
                (pygame.K_SPACE, "PAUSE"), (pygame.K_LEFT, "FRAME <"),
                (pygame.K_RIGHT, "FRAME >"), (pygame.K_UP, "SPEED +"),
                (pygame.K_DOWN, "SPEED -"), (pygame.K_ESCAPE, "SKIP"))):
            V7Features.v7_button(self, pygame.Rect(60 + i * 116, H - 116, 108, 28),
                                 keycode, label=label)
        hint = self.font.render(
            "CLICK playback controls   SPACE pause   LEFT/RIGHT frame   ESC/ENTER skip",
            True, (185, 195, 210))
        s.blit(hint, (W // 2 - hint.get_width() // 2, H - 46))

    # ----- update ---------------------------------------------------------- #
    def v7_slide_jump(self):
        p = self.player
        if self.state != "play" or p.hp <= 0 or not p.on_ground \
                or self.chat.open or self.console.open \
                or _v5_now() >= self.v7_slide_until:
            return False
        direction = 1 if p.vx >= 0 else -1
        jump = max(1.0, float(self.cfg.get("jump", 650.0)))
        speed = max(1.0, float(self.cfg.get("speed", 260.0)))
        self.v7_slide_until = 0.0
        p.vy = -jump * 1.08
        p.vx = direction * max(abs(p.vx), speed * 1.35)
        p.on_ground = False
        self.v7_slide_hits.clear()
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_lock = 0.0
        self.v7_fast_fall_active = False
        self.burst(p.rect.midbottom, (180, 225, 255), 12, 200)
        self.float_text("SLIDE JUMP", (p.cx, p.rect.y - 28), (180, 225, 255))
        return True

    def v7_slide_tackle(self):
        self.v6_ensure()
        p = self.player
        if self.state != "play" or p.hp <= 0 or self.chat.open \
                or self.console.open or _v5_now() >= self.v7_slide_until:
            return 0
        hits = 0
        for e in list(self.enemies):
            if e.hp <= 0 or id(e) in self.v7_slide_hits:
                continue
            if p.rect.colliderect(e.rect):
                self.v7_slide_hits.add(id(e))
                self.v6_hurt_enemy(e, 18, False, "slide")
                hits += 1
        return hits

    def v7_update(self, dt):
        self.v7_ensure()
        self.v7_live_update(dt)
        if self.v7_xhair_menu:
            return
        if self.v7_clip is not None:
            clip = self.v7_clip_director(self.v7_clip)
            if not clip["paused"]:
                clip["pos"] += max(0.0, float(dt)) * clip["rate"]
                clip["start"] = _v5_now() - clip["pos"]
            if clip["pos"] >= float(clip.get("total", 0.0)):
                self.v7_clip_end()
            return
        if self.v7_report_open:
            return
        self.v7_hack_update(dt)
        saved_speed = self.cfg.get("speed", 260.0)
        saved_noclip = self.cfg.get("noclip", False)
        fast_fall_landing = (self.state == "play" and
                             self.v7_fast_fall_active and
                             not self.player.on_ground and
                             self.player.vy >= 0)
        speed_mult = 1.08 if self.v7_perk == "speed" else 1.0
        if _v5_now() < self.v7_hack_speed_until:
            speed_mult *= V7_HACK_SPEED_MULT
        if speed_mult != 1.0:
            self.cfg["speed"] = saved_speed * speed_mult
        if _v5_now() < self.v7_hack_ghost_until:
            self.cfg["noclip"] = True
        self.v7_dash_buffer_update()
        self.v7_wall_slide_update()
        try:
            _v7_prev_update(self, dt)
        finally:
            self.cfg["speed"] = saved_speed
            self.cfg["noclip"] = saved_noclip
        self.v7_wall_slide_update()
        self.v7_wall_jump_buffer_update()
        self.v7_mantle_buffer_update()
        if self.state == "play" and self.v7_elite_wave:
            msg, until = self.v7_elite_msg
            if msg and _v5_now() < until:
                self.v5_banner = (msg, until)
        if self.state != "play":
            return
        p = self.player
        now = _v5_now()
        if self.v7_ffa_tick():
            return
        if now < self.v7_wall_jump_lock and p.hp > 0:
            p.vx = self.v7_wall_jump_vx
        if fast_fall_landing and p.on_ground and p.hp > 0:
            self.v7_hard_land()
        for smoke in self.v7_smoke:
            smoke[2] += max(0.0, float(dt))
        self.v7_smoke = [smoke for smoke in self.v7_smoke if smoke[2] < 0.55]
        if p.on_ground or p.vy < 0 or p.hp <= 0:
            self.v7_fast_fall_active = False
        if p.hp <= 0:
            self.v7_ping_menu = False
        self.v7_pings = [ping for ping in self.v7_pings
                         if now < ping.get("until", 0.0)]
        if getattr(self, "v7_clip_rec", True) and p.hp > 0 and not self.chat.open \
                and not self.console.open:
            self.v7_clip_acc += dt
            if self.v7_clip_acc >= 1.0 / 30.0:
                self.v7_clip_acc = 0.0
                self.v7_clip_frames.append(self.v7_clip_snapshot())
                if len(self.v7_clip_frames) > 48:
                    del self.v7_clip_frames[:-48]
        else:
            self.v7_clip_acc = 0.0
        if self.net.mode in ("host", "client"):
            self.v7_net_t += dt
            if self.v7_net_t >= 0.08:
                self.v7_net_t = 0.0
                self.v7_broadcast_state()
            self.v7_remotes = {k: v for k, v in self.v7_remotes.items()
                               if now - v.get("seen", 0.0) < 5.0}
        if p.hp > 0 and not self.chat.open and not self.console.open:
            if now >= self.v7_slide_cd and p.on_ground:
                try:
                    keys = pygame.key.get_pressed()
                    down = bool(keys[pygame.K_s] or keys[pygame.K_DOWN])
                except (IndexError, TypeError, AttributeError):
                    down = False
                if down and abs(p.vx) > 40:
                    self.v7_slide_until = now + 0.32
                    self.v7_slide_cd = now + 1.2
                    self.v7_slide_hits.clear()
                    p.vx *= 1.9
                    self.burst(p.rect.midbottom, (200, 220, 255), 8, 120)
                    self.float_text("SLIDE", (p.cx, p.rect.y - 22), (200, 220, 255))
            if now < self.v7_slide_until:
                self.v7_slide_tackle()
            for i, (px, py) in enumerate(self.v7_pads):
                if now < self.v7_pad_cd[i]:
                    continue
                if abs(p.cx - px) <= 34 and abs(p.rect.bottom - py) <= 12 and p.vy >= -60:
                    p.vy = -1250.0
                    p.on_ground = False
                    self.v7_wall_jump_lock = 0.0
                    self.v7_fast_fall_active = False
                    self.v7_pad_cd[i] = now + 0.6
                    self.burst((px, py), (120, 255, 220), 16, 260)
                    self.float_text("JUMP PAD", (p.cx, p.rect.y - 30), (120, 255, 220))
            self.v7_crate_t -= dt
            if self.v7_crate_t <= 0 and len(self.v7_crates) < 2:
                self.v7_crate_t = 30.0
                plats = [pl for pl in self.platforms if pl.w >= 200]
                if plats:
                    pl = random.choice(plats)
                    self.v7_crates.append([pl.centerx + random.randint(-40, 40), pl.top - 10])
            for c in list(self.v7_crates):
                if abs(p.cx - c[0]) <= 22 and abs(p.rect.centery - c[1]) <= 34:
                    self.v7_crates.remove(c)
                    p.reserve += 40
                    self.burst((c[0], c[1]), (255, 220, 120), 12, 180)
                    self.float_text("+40 AMMO", (p.cx, p.rect.y - 26), YELLOW)
        for c in list(self.v7_calts):
            c[2] -= dt
            c[3] -= dt
            if c[3] <= 0:
                c[3] = 0.5
                for e in list(self.enemies):
                    if e.hp <= 0:
                        continue
                    ex = max(e.rect.left, min(c[0], e.rect.right))
                    ey = max(e.rect.top, min(c[1], e.rect.bottom))
                    if math.hypot(ex - c[0], ey - c[1]) <= 42:
                        e.stun = max(float(getattr(e, "stun", 0.0)), 0.25)
                        self.v6_hurt_enemy(e, 12, False, "caltrops")
            if c[2] <= 0:
                self.v7_calts.remove(c)
        if self.v7_mode == "duel" and p.hp > 0 and not self.enemies:
            if self.v7_duel_wait <= 0:
                self.v7_duel_round += 1
                if self.v7_duel_round > 1:
                    p.hp = min(p.max_hp, p.hp + 30)
                    self.float_text("ROUND %d  +30 HP" % self.v7_duel_round,
                                    (p.cx, p.rect.y - 40), GREEN)
                self.v7_duel_wait = 1.2
            else:
                self.v7_duel_wait -= dt
                if self.v7_duel_wait <= 0:
                    self.v7_spawn_duel()

    # ----- events ---------------------------------------------------------- #
    def v7_event(self, ev):
        self.v7_ensure()
        if ev.type == pygame.QUIT:
            return _v7_prev_event(self, ev)
        if self.console.open or self.chat.open or (ev.type == pygame.KEYDOWN
                and ev.key in (pygame.K_BACKQUOTE, pygame.K_F1)):
            return _v7_prev_event(self, ev)
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 \
                and not self.console.open and not self.chat.open:
            if self.state == "menu":
                for keycode, rect in getattr(self, "v7_menu_buttons", []):
                    if rect.collidepoint(ev.pos):
                        self.v7_event(pygame.event.Event(
                            pygame.KEYDOWN, {"key": keycode, "mod": 0, "unicode": ""}))
                        return
            for rect, action in reversed(getattr(self, "v7_click_actions", [])):
                if rect.collidepoint(ev.pos):
                    action()
                    return
            if self.state == "accounts":
                self.v7_accounts_mouse(ev)
                return
        if self.state != "play":
            self.v7_report_open = False
        if self.v7_xhair_menu:
            self.v7_xhair_key(ev)
            return
        if self.v7_clip is not None and not self.console.open:
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_ESCAPE, pygame.K_RETURN):
                    self.v7_clip_end()
                    return
                if ev.key == pygame.K_SPACE:
                    self.v7_clip_pause()
                    return
                if ev.key == pygame.K_LEFT:
                    self.v7_clip_seek(-1)
                    return
                if ev.key == pygame.K_RIGHT:
                    self.v7_clip_seek(1)
                    return
                if ev.key == pygame.K_UP:
                    self.v7_clip_rate(1)
                    return
                if ev.key == pygame.K_DOWN:
                    self.v7_clip_rate(-1)
                    return
                if ev.key in (pygame.K_BACKQUOTE, pygame.K_F1):
                    return _v7_prev_event(self, ev)
            return
        if self.v7_report_open and not self.console.open and not self.chat.open \
                and ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.v7_mode == "ffa":
                    if self.net.mode == "client":
                        self.chat.sys("waiting for the host to restart the round")
                    else:
                        self.start_map(self.map_idx)
                else:
                    self.reset()
                return
            if ev.key == pygame.K_ESCAPE:
                self.v7_report_open = False
                self.open_menu()
                return
        if self.state == "play" and self.v7_mode == "ffa" \
                and not getattr(self, "v7_ffa_done", False) \
                and self.player.hp <= 0 and ev.type == pygame.KEYDOWN \
                and ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.v7_respawn()
            return
        if self.v7_ping_menu:
            if self.state == "play":
                self.v7_ping_key(ev)
            else:
                self.v7_ping_menu = False
            return
        if self.state == "patchnotes":
            if ev.type == pygame.KEYDOWN:
                self.v7_patch_key(ev)
            return
        if self.state == "accounts":
            self.v7_accounts_key(ev)
            return
        if self.state == "joinip":
            self.v7_join_key(ev)
            return
        if self.state == "gocontracts":
            self.v7_contracts_key(ev)
            return
        if self.state == "goskins":
            self.v7_skins_key(ev)
            return
        if self.state == "gomedals":
            self.v7_medals_key(ev)
            return
        if self.state == "gomatchdetail" and not self.console.open and not self.chat.open:
            self.v7_match_key(ev)
            return
        if self.state == "gocareer" and not self.console.open and not self.chat.open:
            self.v7_career_key(ev)
            return
        if self.state == "goleaderboard":
            self.v7_leaderboard_key(ev)
            return
        if self.state == "goachievements":
            self.v7_achievement_key(ev)
            return
        if self.state == "gomaps":
            self.v7_maps_key(ev)
            return
        if self.state == "goarsenal":
            self.v7_showcase_key(ev)
            return
        if self.state == "course":
            self.v7_course_key(ev)
            return
        if self.state == "gofinishes":
            self.v7_pshop_key(ev)
            return
        if self.state == "gocases":
            self.v7_cases_key(ev)
            return
        if self.state == "shop" and ev.type == pygame.KEYDOWN \
                and ev.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
            if self.v7_shop_deal_buy():
                return
        if ev.type == pygame.KEYUP and ev.key == pygame.K_x \
                and self.v7_frag_charge is not None:
            held = _v5_now() - self.v7_frag_charge
            self.v7_frag_charge = None
            before = len(self.v6_frags)
            self.v6_use_utility()
            if len(self.v6_frags) > before and held >= 0.4:
                fuse = max(0.25, 1.4 - held)
                self.v6_frags[-1][4] = fuse
                self.float_text("COOKED %.2fs" % fuse,
                                (self.player.cx, self.player.rect.y - 28), (255, 170, 90))
            return
        if ev.type == pygame.KEYDOWN and not self.chat.open and not self.console.open:
            if self.state == "menu":
                if ev.key == pygame.K_F12:
                    self.v7_toggle_session_kind()
                    return
                if ev.key == pygame.K_F3:
                    self.state = "accounts"
                    self.v7_acc_stage = "list"
                    self.v7_acc_input = ""
                    self.v7_acc_stats_refresh()
                    return
                if ev.key == pygame.K_F11:
                    self.v7_open_patchnotes()
                    return
                if ev.key in (pygame.K_F4, pygame.K_m):
                    self.v7_cycle_mode()
                    return
                if ev.key == pygame.K_F5:
                    self.v7_toggle_host()
                    return
                if ev.key == pygame.K_F6:
                    self.state = "joinip"
                    self.v7_acc_input = ""
                    return
                if ev.key == pygame.K_F7:
                    self.v7_open_leaderboard()
                    return
                if ev.key == pygame.K_a:
                    self.v7_open_achievements()
                    return
                if ev.key == pygame.K_d:
                    self.v7_claim_daily_streak()
                    return
                if ev.key == pygame.K_F9:
                    self.v7_cycle_perk()
                    return
                if ev.key == pygame.K_F10:
                    self.state = "goskins"
                    self.v7_skin_sel = 0
                    self.v7_skin_msg = ("", 0.0)
                    return
                if ev.key == pygame.K_F8:
                    self.state = "gocases"
                    self.v7_case_anim = None
                    return
                if ev.key == pygame.K_n:
                    self.state = "gomedals"
                    return
                if ev.key == pygame.K_c:
                    self.state = "gocareer"
                    self.v7_history_sel = 0
                    return
                if ev.key == pygame.K_b:
                    self.state = "gomaps"
                    self.v7_map_sel = max(0, min(len(MAPS) - 1,
                                                int(getattr(self, "map_idx", 0))))
                    return
                if ev.key == pygame.K_l:
                    self.state = "gocontracts"
                    self.v7_contracts_refresh()
                    return
                if ev.key == pygame.K_p:
                    self.state = "goarsenal"
                    self.v7_showcase_sel = 0
                    self.v7_showcase_spin = False
                    return
                if ev.key == pygame.K_x:
                    self.state = "course"
                    self.v7_course_reset()
                    return
                if ev.key == pygame.K_y:
                    self.state = "gofinishes"
                    self.v7_pshop_sel = 0
                    self.v7_pshop_msg = ("", 0.0)
                    return
            if self.state == "play":
                if self.v7_mode == "gun_game" and (
                        ev.key in (pygame.K_TAB, pygame.K_v, pygame.K_0)
                        or pygame.K_1 <= ev.key <= pygame.K_9):
                    self.s3_message = "GUN GAME: WEAPONS UPGRADE ON KILLS"
                    self.s3_message_until = _s3_time.time() + 2.5
                    return
                if ev.key == pygame.K_u:
                    if self.net.mode in ("host", "client") and self.player.hp > 0:
                        self.v7_ping_menu = True
                    else:
                        self.s3_message = "TACTICAL PINGS ARE LAN ONLY"
                        self.s3_message_until = _s3_time.time() + 2.5
                    return
                if ev.key == pygame.K_F7:
                    self.v7_scoreboard = not self.v7_scoreboard
                    return
                if ev.key == pygame.K_F4:
                    self.v7_cycle_mode()
                    return
                if ev.key == pygame.K_x and self.v6_utility_id() == "frag":
                    if self.v7_frag_charge is None:
                        self.v7_frag_charge = _v5_now()
                    return
                if ev.key == pygame.K_g:
                    if self.v7_dash() or self.v7_buffer_dash():
                        return
                if ev.key in (pygame.K_s, pygame.K_DOWN):
                    if self.v7_fast_fall():
                        return
                if ev.key in (pygame.K_SPACE, pygame.K_w, pygame.K_UP):
                    if self.v7_slide_jump():
                        return
                    if self.v7_mantle():
                        return
                    if self.v7_wall_jump():
                        return
                    if self.v7_buffer_wall_jump():
                        return
                    if self.v7_buffer_mantle():
                        return
                    if self.v7_dash_jump():
                        return
        return _v7_prev_event(self, ev)

    def v7_join_key(self, ev):
        if ev.type != pygame.KEYDOWN:
            return
        if ev.key == pygame.K_ESCAPE:
            self.state = "menu"
            return
        if ev.key == pygame.K_BACKSPACE:
            self.v7_acc_input = self.v7_acc_input[:-1]
            return
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            addr = self.v7_acc_input.strip()
            if addr:
                host, _, port = addr.partition(":")
                try:
                    self.v7_session_pref = V7_SESSION_MULTI
                    self.v7_tmd_check(force=True)
                    self.net.join(host, int(port) if port.isdigit() else DEFAULT_PORT)
                    self.chat.sys("connecting to %s ..." % addr)
                except (OSError, ValueError):
                    self.chat.sys("bad address: " + addr)
            self.state = "menu"
            return
        ch = getattr(ev, "unicode", "")
        if ch and (ch.isdigit() or ch in ".:") and len(self.v7_acc_input) < 21:
            self.v7_acc_input += ch

    def v7_toggle_host(self):
        if self.net.mode in ("host", "client", "connecting"):
            self.net.stop()
            self.chat.sys("lobby closed")
            self.s3_message = "LOBBY CLOSED"
        else:
            self.v7_session_pref = V7_SESSION_MULTI
            self.v7_tmd_check(force=True)
            try:
                self.v7_prepare_lan()
                self.net.host(DEFAULT_PORT)
                self.v7_host_ip = local_ip()
                self.chat.sys("LAN lobby on %s:%d" % (self.v7_host_ip, DEFAULT_PORT))
                self.s3_message = "HOSTING ON " + self.v7_host_ip
            except OSError as exc:
                self.s3_message = "HOST FAILED: %s" % exc
        self.s3_message_until = _s3_time.time() + 4

    # ----- map start / reset ---------------------------------------------- #
    def v7_start_map(self, idx):
        self.v7_clip = None
        self.v7_clip_frames = []
        self.v7_clip_acc = 0.0
        if not getattr(self, "v7_session", None):
            self.v7_ensure()
        if not getattr(self, "v7_session", None):
            self.state = "accounts"
            self.v7_acc_stage = "list"
            self.s3_message = "SIGN IN OR CREATE AN ACCOUNT TO PLAY"
            self.s3_message_until = _s3_time.time() + 4
            return
        if self.v7_session_kind() == V7_SESSION_MULTI \
                and self.net.mode not in ("host", "client"):
            self.s3_message = "MULTIPLAYER: F5 HOST OR F6 JOIN FIRST"
            self.s3_message_until = _s3_time.time() + 4
            return
        was = getattr(self, "state", None)
        best = int(getattr(self, "v6_streak_best", 0))
        _v7_prev_start(self, idx)
        self.v7_ensure()
        if was == "play" and best:
            self.v7_note_streak(best)
        self.v6_streak_best = 0
        self.v7_report_saved = False
        self.v7_record_result = None
        self.v7_match_t0 = _v5_now()
        self.v7_ffa_done = False
        self.v7_ffa_winner = ""
        self.v7_ffa_standings = []
        self.v7_ffa_until = (self.v7_match_t0 + V7_FFA_SECONDS
                             if self.v7_mode == "ffa" else 0.0)
        self.v7_ffa_scores = {}
        self.v7_match_id = ""
        if self.v7_mode == "ffa" and self.net.mode == "host":
            self.v7_match_id = "%x-%x" % (int(self.v7_match_t0 * 1000),
                                          random.getrandbits(32))
            self.net._v7_ffa_scores = {self.net.name: 0}
            self.net._v7_ffa_until = self.v7_ffa_until
            self.net._v7_ffa_done = False
            self.net._v7_ffa_winner = ""
            self.net._v7_ffa_standings = []
            self.net._v7_ffa_match_id = self.v7_match_id
            self.net._v7_ffa_map = int(idx)
            self.net._v7_ffa_last_sync = 0.0
            self.v7_ffa_scores = dict(self.net._v7_ffa_scores)
        self.s3_profile["last_map"] = int(idx)
        self.menu_sel = int(idx)
        self.s3_vote_index = int(idx)
        _s3_save_profile(self)
        self.v7_xp_log = {}
        self.v7_revenge = False
        self.v7_mk_msg = ("", 0.0)
        self.v7_medal_seen = set()
        self.v7_medal_msg = ("", 0.0)
        self.v7_showcase_sel = 0
        self.v7_showcase_spin = False
        self.v7_pshop_sel = 0
        self.v7_pshop_msg = ("", 0.0)
        self.v7_course_result = None
        self.v7_course_targets = []
        self.v7_course_msg = ("", 0.0)
        self.v7_reset_pings()
        self.v7_reset_tdm(broadcast=True)
        self.v7_reset_match_stats()
        if self.v7_mode == "ffa" and self.net.mode == "host":
            self.v7_ffa_host_sync(force=True)
        self.v7_map_sel = int(idx)
        self.v7_history_sel = 0
        self.v7_elite_wave = False
        self.v7_elite_due = False
        self.v7_elite_msg = ("", 0.0)
        self.v7_elite_clears = 0
        self.v7_match_kills = 0
        self.v7_head_kills = 0
        self.v7_slide_cd = 0.0
        self.v7_slide_until = 0.0
        self.v7_slide_hits.clear()
        self.v7_mantle_until = 0.0
        self.v7_mantle_buf = 0.0
        self.v7_dash_buf = 0.0
        self.v7_dash_buf_dir = (0, 0)
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_cd = 0.0
        self.v7_wall_jump_lock = 0.0
        self.v7_wall_jump_vx = 0.0
        self.v7_wall_slide_active = False
        self.v7_wall_slide_side = 0
        self.v7_wall_slide_lock = 0.0
        self.v7_fast_fall_until = 0.0
        self.v7_fast_fall_active = False
        self.v7_smoke.clear()
        self.v7_shield_until = 0.0
        self.v7_hack_reset()
        self.v7_crates = []
        self.v7_crate_t = 8.0
        self.v7_calts = []
        self.v7_frag_charge = None
        self.v7_reset_gun_game()
        self.v7_duel_wait = 0.0
        cands = [pl for pl in self.platforms if pl.w >= 220]
        random.Random(idx * 97 + 5).shuffle(cands)
        self.v7_pads = [(pl.centerx, pl.top) for pl in cands[:2]]
        self.v7_contracts_refresh()
        if self.v7_mode == "gun_game":
            self.v6_equip_gun(V7_GUN_LADDER[0], remember=False)
            self.s3_message = "GUN GAME: KILLS UPGRADE YOUR WEAPON"
            self.s3_message_until = _s3_time.time() + 4
        if self.v7_mode == "duel":
            self.v7_reset_duel()
        if self.v7_mode == "tdm" and self.net.mode not in ("host", "client"):
            self.s3_message = "TDM IS ONLINE - SOLO PLAYS FFA RULES"
            self.s3_message_until = _s3_time.time() + 4

    def v7_reset(self, preserve_ffa=False):
        preserve = {}
        if preserve_ffa:
            for key in ("kills", "score", "v7_match_stats", "v7_match_t0",
                        "v7_ffa_until", "v7_ffa_done", "v7_ffa_winner",
                        "v7_ffa_standings", "v7_ffa_scores", "v7_match_id",
                        "v7_match_kills", "v7_head_kills", "v7_xp_log"):
                preserve[key] = getattr(self, key, None)
            preserve["v7_match_stats"] = dict(preserve["v7_match_stats"] or {})
            preserve["v7_ffa_standings"] = [dict(row) for row in
                                            (preserve["v7_ffa_standings"] or [])]
            preserve["v7_ffa_scores"] = dict(preserve["v7_ffa_scores"] or {})
            preserve["v7_xp_log"] = dict(preserve["v7_xp_log"] or {})
        else:
            self.v7_ffa_until = 0.0
            self.v7_ffa_done = False
            self.v7_ffa_winner = ""
            self.v7_ffa_standings = []
            self.v7_ffa_scores = {}
            self.v7_match_id = ""
            if self.net.mode == "host":
                self.net._v7_ffa_scores = {}
                self.net._v7_ffa_until = 0.0
                self.net._v7_ffa_done = False
                self.net._v7_ffa_winner = ""
                self.net._v7_ffa_standings = []
                self.net._v7_ffa_match_id = ""
                self.net._v7_ffa_map = -1
                self.net._v7_ffa_last_sync = 0.0
        self.v7_clip = None
        self.v7_clip_frames = []
        self.v7_clip_acc = 0.0
        self.v7_reset_pings()
        self.v7_reset_match_stats()
        self.v7_elite_wave = False
        self.v7_elite_due = False
        self.v7_elite_msg = ("", 0.0)
        self.v7_elite_clears = 0
        result = _v7_prev_reset(self)
        self.v7_ensure()
        self.v6_dash_cd = 0.0
        self.v6_dash_until = 0.0
        self.v6_dash_ghosts = []
        best = int(getattr(self, "v6_streak_best", 0))
        if best and not preserve_ffa:
            self.v7_note_streak(best)
        self.v6_streak_best = 0
        self.v7_report_saved = False
        self.v7_record_result = None
        self.v7_reset_gun_game()
        self.v7_duel_wait = 0.0
        self.v7_slide_cd = 0.0
        self.v7_slide_until = 0.0
        self.v7_slide_hits.clear()
        self.v7_mantle_until = 0.0
        self.v7_mantle_buf = 0.0
        self.v7_dash_buf = 0.0
        self.v7_dash_buf_dir = (0, 0)
        self.v7_wall_jump_buf = 0.0
        self.v7_wall_jump_cd = 0.0
        self.v7_wall_jump_lock = 0.0
        self.v7_wall_jump_vx = 0.0
        self.v7_wall_slide_active = False
        self.v7_wall_slide_side = 0
        self.v7_wall_slide_lock = 0.0
        self.v7_fast_fall_until = 0.0
        self.v7_fast_fall_active = False
        self.v7_smoke.clear()
        self.v7_shield_until = 0.0
        self.v7_hack_reset()
        if self.v7_mode == "duel":
            self.v7_reset_duel()
        if preserve_ffa:
            for key, value in preserve.items():
                setattr(self, key, value)
        return result

    def v7_respawn(self):
        if self.v7_mode != "ffa" or getattr(self, "v7_ffa_done", False) \
                or self.player.hp > 0:
            return False
        self.v7_reset(preserve_ffa=True)
        self.state = "play"
        self.started = True
        pygame.mouse.set_visible(False)
        self.chat.sys("respawned - FFA timer and scores continue")
        return True

    # ----- drawing --------------------------------------------------------- #
    def v7_draw_fx(self, cx, cy):
        _v7_prev_fx(self, cx, cy)
        s = self.screen
        now = _v5_now()
        for enemy in self.enemies:
            kind = getattr(enemy, "elite", None)
            if not kind:
                continue
            r = enemy.rect.move(-cx, -cy)
            if r.right < -50 or r.left > W + 50 or r.bottom < -50 or r.top > H + 50:
                continue
            col = V7_ELITE_COLORS[kind]
            pulse = 2 + int(now * 4) % 2
            pygame.draw.circle(s, col, (r.centerx, r.centery), 34, pulse)
            label = self.font.render(kind, True, col)
            s.blit(label, (r.centerx - label.get_width() // 2, r.y - 54))
        for i, (px, py) in enumerate(self.v7_pads):
            sx, sy = int(px - cx), int(py - cy)
            if -60 < sx < W + 60 and -60 < sy < H + 60:
                glow = int(120 + 80 * (0.5 + 0.5 * math.sin(now * 5 + i)))
                pygame.draw.rect(s, (30, 90, 80), (sx - 26, sy - 5, 52, 8), border_radius=3)
                pygame.draw.rect(s, (120, 255, 220), (sx - 26, sy - 5, 52, 8), 1, border_radius=3)
                pygame.draw.line(s, (120, 255, glow % 256), (sx - 18, sy - 1), (sx + 18, sy - 1), 3)
        for c in self.v7_crates:
            sx, sy = int(c[0] - cx), int(c[1] - cy)
            if -30 < sx < W + 30 and -30 < sy < H + 30:
                pygame.draw.rect(s, (110, 84, 40), (sx - 12, sy - 10, 24, 20), border_radius=2)
                pygame.draw.rect(s, (230, 200, 120), (sx - 12, sy - 10, 24, 20), 1, border_radius=2)
                pygame.draw.rect(s, (240, 230, 190), (sx - 8, sy - 4, 16, 3))
                pygame.draw.rect(s, (240, 230, 190), (sx - 8, sy + 1, 16, 3))
        for c in self.v7_calts:
            sx, sy = int(c[0] - cx), int(c[1] - cy)
            if -40 < sx < W + 40 and -40 < sy < H + 40:
                for k in range(-2, 3):
                    pygame.draw.line(s, (190, 220, 120), (sx + k * 7 - 3, sy - 3),
                                     (sx + k * 7 + 3, sy + 3), 2)
        if self.state == "play" and self.player.hp > 0 and now < self.v7_shield_until:
            px, py = self.player.cx - cx, self.player.rect.centery - cy
            pulse = int(3 + 2 * (0.5 + 0.5 * math.sin(now * 14)))
            pygame.draw.circle(s, (120, 220, 255), (int(px), int(py)), 44, pulse)
        for x, y, age in self.v7_smoke:
            t = min(1.0, age / 0.55)
            sx, sy = int(x - cx), int(y - cy)
            alpha = int(120 * (1.0 - t))
            radius = int(12 + 38 * t)
            puff = pygame.Surface((radius * 2 + 8, radius * 2 + 8),
                                  pygame.SRCALPHA)
            pygame.draw.circle(puff, (190, 205, 225, alpha),
                               (radius + 4, radius + 4), radius, 2)
            s.blit(puff, (sx - radius - 4, sy - radius - 4))
        for name, info in self.v7_remotes.items():
            if now - info.get("seen", 0) > 3:
                continue
            sx, sy = int(info["x"] - cx), int(info["y"] - cy)
            if not (-60 < sx < W + 60 and -60 < sy < H + 60):
                continue
            col = (80, 150, 255) if info.get("team") == "blue" else (255, 90, 90)
            body = pygame.Rect(sx - 13, sy - 23, 26, 46)
            pygame.draw.rect(s, (24, 28, 40), body, border_radius=4)
            pygame.draw.rect(s, col, body, 2, border_radius=4)
            pygame.draw.circle(s, col, (sx, sy - 28), 7, 2)
            label = self.font.render(name, True, col)
            s.blit(label, (sx - label.get_width() // 2, sy - 52))
            hpw = max(0, min(1.0, float(info.get("hp", 100)) / 100.0))
            pygame.draw.rect(s, (40, 40, 46), (sx - 15, sy - 18, 30, 4))
            pygame.draw.rect(s, GREEN, (sx - 15, sy - 18, int(30 * hpw), 4))

    def v7_draw_achievements(self):
        self.v7_click_actions = []
        s = self.screen
        s.fill((3, 7, 14))
        rows = self.v7_achievement_rows()
        sel = self.v7_achievement_sel
        head = self.big.render("CAREER ACHIEVEMENTS", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 26))
        sub = self.font.render("Long-term milestones - each coin reward can be claimed once",
                               True, GREY)
        s.blit(sub, (W // 2 - sub.get_width() // 2, 72))
        panel = pygame.Rect(70, 142, W - 140, 430)
        pygame.draw.rect(s, (7, 15, 25), panel, border_radius=4)
        pygame.draw.rect(s, (40, 58, 74), panel, 1, border_radius=4)
        for x, label in ((92, "MILESTONE"), (300, "OBJECTIVE"),
                         (700, "PROGRESS"), (900, "REWARD")):
            s.blit(self.font.render(label, True, GREY), (x, 154))
        for i, row in enumerate(rows):
            rect = pygame.Rect(84, 180 + i * 38, W - 168, 33)
            if i == sel:
                pygame.draw.rect(s, (14, 34, 48), rect, border_radius=3)
                pygame.draw.rect(s, CYAN, rect, 1, border_radius=3)
            elif i % 2:
                pygame.draw.rect(s, (9, 19, 30), rect, border_radius=3)
            col = (130, 210, 160) if row["claimed"] else (
                YELLOW if row["complete"] else WHITE)
            s.blit(self.font.render(row["name"], True, col), (96, rect.y + 9))
            s.blit(self.font.render(row["desc"], True, (195, 205, 218)),
                   (300, rect.y + 9))
            frac = min(1.0, float(row["value"]) / max(1, row["goal"]))
            bar = pygame.Rect(700, rect.y + 20, 130, 5)
            pygame.draw.rect(s, (36, 48, 62), bar)
            pygame.draw.rect(s, GREEN if row["complete"] else (70, 155, 200),
                             (bar.x, bar.y, int(bar.w * frac), bar.h))
            progress = "%d / %d" % (min(row["value"], row["goal"]), row["goal"])
            s.blit(self.font.render(progress, True, col), (700, rect.y + 2))
            status = "CLAIMED" if row["claimed"] else (
                "READY +%d" % row["reward"] if row["complete"] else "+%d" % row["reward"])
            s.blit(self.font.render(status, True, col), (900, rect.y + 9))
            self.v7_click_actions.append((rect, lambda idx=i: setattr(
                self, "v7_achievement_sel", idx)))
        complete = sum(1 for row in rows if row["complete"])
        claimed = sum(1 for row in rows if row["claimed"])
        ready = sum(1 for row in rows if row["complete"] and not row["claimed"])
        summary = self.font.render("COMPLETE %d/%d   //   CLAIMED %d   //   READY %d" %
                                   (complete, len(rows), claimed, ready), True, YELLOW)
        s.blit(summary, (W // 2 - summary.get_width() // 2, 584))
        msg, until = getattr(self, "v7_achievement_msg", ("", 0.0))
        if msg and _v5_now() < until:
            img = self.font.render(msg, True, GREEN if "CLAIMED" in msg else YELLOW)
            s.blit(img, (W // 2 - img.get_width() // 2, 612))
        V7Features.v7_button(self, pygame.Rect(W // 2 - 170, 630, 150, 32),
                             pygame.K_RETURN, label="CLAIM [ENTER]")
        V7Features.v7_button(self, pygame.Rect(W // 2 + 20, 630, 150, 32),
                             pygame.K_a, label="BACK [A]")
        foot = "UP/DOWN or W/S select   MOUSE WHEEL   ENTER claim   ESC/A back"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, 674))

    def v7_draw_leaderboard(self):
        self.v7_click_actions = []
        s = self.screen
        s.fill((3, 7, 14))
        head = self.big.render("HALL OF FAME // LOCAL ACCOUNTS", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 28))
        sub = self.font.render("Saved on this device - PINs are never shown", True, GREY)
        s.blit(sub, (W // 2 - sub.get_width() // 2, 76))
        tx = W // 2 - 280
        for i, (key, label) in enumerate(V7_LEADERBOARD_SORTS):
            rect = pygame.Rect(tx + i * 190, 108, 170, 34)
            selected = getattr(self, "v7_leaderboard_sort", "elo") == key
            pygame.draw.rect(s, (16, 40, 56) if selected else (10, 18, 28),
                             rect, border_radius=3)
            pygame.draw.rect(s, CYAN if selected else (55, 70, 86),
                             rect, 1, border_radius=3)
            img = self.font.render("[%d] %s" % (i + 1, label), True,
                                   CYAN if selected else GREY)
            s.blit(img, img.get_rect(center=rect.center))
            self.v7_click_actions.append((
                rect, lambda sort=key: self.v7_leaderboard_set_sort(sort)))
        panel = pygame.Rect(70, 194, W - 140, 364)
        pygame.draw.rect(s, (7, 15, 25), panel, border_radius=4)
        pygame.draw.rect(s, (40, 58, 74), panel, 1, border_radius=4)
        columns = ((94, "RK"), (158, "OPERATOR"), (430, "RANK"),
                   (620, "ELO"), (770, "LEVEL"), (900, "KILLS"), (1030, "WINS"),
                   (1120, "ACC"))
        for x, label in columns:
            s.blit(self.font.render(label, True, GREY), (x, 204))
        rows = getattr(self, "v7_leaderboard_cache", [])
        sel = max(0, min(getattr(self, "v7_leaderboard_sel", 0), len(rows) - 1))
        if not rows:
            msg = self.med.render("NO ACCOUNT RECORDS YET", True, YELLOW)
            s.blit(msg, (W // 2 - msg.get_width() // 2, 330))
            hint = self.font.render("Create an account from the F3 account screen.", True, GREY)
            s.blit(hint, (W // 2 - hint.get_width() // 2, 372))
        for i, row in enumerate(rows):
            rect = pygame.Rect(84, 232 + i * 39, W - 168, 34)
            if i == sel:
                pygame.draw.rect(s, (14, 34, 48), rect, border_radius=3)
                pygame.draw.rect(s, CYAN, rect, 1, border_radius=3)
            elif i % 2:
                pygame.draw.rect(s, (9, 19, 30), rect, border_radius=3)
            name = row["name"][:14]
            if row["name"] == getattr(self, "v7_session", None):
                name += "  [YOU]"
            values = (str(row["place"]), name, row["rank"], str(row["elo"]),
                      str(row["level"]), str(row["kills"]), str(row["wins"]),
                      "%.1f%%" % row["accuracy"])
            for (x, _label), value in zip(columns, values):
                color = row.get("color", WHITE) if _label == "RANK" else WHITE
                if _label == "RK":
                    color = YELLOW if i < 3 else GREY
                s.blit(self.font.render(value, True, color), (x, rect.y + 9))
            self.v7_click_actions.append((rect, lambda idx=i: setattr(
                self, "v7_leaderboard_sel", idx)))
        sort_label = dict(V7_LEADERBOARD_SORTS).get(
            getattr(self, "v7_leaderboard_sort", "elo"), "ELO")
        summary = self.font.render("TOP 8 BY %s   //   %d ACCOUNTS" %
                                   (sort_label, getattr(
                                       self, "v7_leaderboard_total", len(rows))),
                                   True, YELLOW)
        s.blit(summary, (W // 2 - summary.get_width() // 2, 578))
        self.v7_button(pygame.Rect(W - 180, 614, 110, 34), pygame.K_F7,
                       label="BACK [F7]")
        foot = "LEFT/RIGHT or 1/2/3/4 sort   UP/DOWN select   MOUSE WHEEL   ESC back"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, 672))

    def v7_draw_accounts(self):
        self.v7_click_actions = []
        s = self.screen
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((3, 7, 14, 255))
        s.blit(dim, (0, 0))
        head = self.big.render("SNIPER//NET // SIGN IN", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 60))
        data = _v7_accounts_read()
        names = sorted(data.get("accounts", {}).keys())
        entries = names
        if entries:
            self.v7_acc_sel = max(0, min(self.v7_acc_sel, len(entries) - 1))
        stats = getattr(self, "v7_acc_stats", {})
        x = W // 2 - 300
        y = 160
        if not entries:
            s.blit(self.med.render("NO ACCOUNTS YET", True, YELLOW), (x, y + 10))
            s.blit(self.font.render("press ENTER or N to create one - all stats start at zero",
                                    True, GREY), (x, y + 44))
        for i, name in enumerate(entries[:10]):
            sel = i == self.v7_acc_sel
            r = pygame.Rect(x, y + i * 34, 600, 30)
            if sel:
                pygame.draw.rect(s, (16, 40, 56), r, border_radius=3)
                pygame.draw.rect(s, CYAN, r, 1, border_radius=3)
            tag = "ACTIVE" if name == getattr(self, "v7_session", None) else "PIN"
            label = self.font.render(("> " if sel else "  ") + name, True,
                                     WHITE if sel else (200, 210, 220))
            s.blit(label, (r.x + 10, r.y + 6))
            t2 = self.font.render(tag, True, YELLOW if tag == "ACTIVE" else GREY)
            s.blit(t2, (r.x + 24 + label.get_width(), r.y + 6))
            st = stats.get(name) or {}
            if st:
                line = "LVL %d   %s %d" % (st.get("level", 1),
                                           st.get("rank", "?"), st.get("elo", 0))
                img = self.font.render(line, True, _v7_rank_color(st.get("elo", 0)))
                s.blit(img, (r.right - 10 - img.get_width(), r.y + 6))
        stage = self.v7_acc_stage
        if stage == "list":
            self.v7_acc_create_rect = pygame.Rect(x, y + 10 * 34 + 16, 600, 34)
            pygame.draw.rect(s, (16, 40, 56), self.v7_acc_create_rect, border_radius=3)
            pygame.draw.rect(s, CYAN, self.v7_acc_create_rect, 1, border_radius=3)
            label = self.font.render("CREATE ACCOUNT  [N]", True, CYAN)
            s.blit(label, (self.v7_acc_create_rect.x + 10,
                           self.v7_acc_create_rect.y + 8))
        if stage != "list":
            title = {"pin": "PIN FOR %s" % self.v7_acc_pending,
                     "name": "NEW ACCOUNT NAME",
                     "newpin": "CHOOSE A PIN (4+ CHARS)"}[stage]
            s.blit(self.med.render(title, True, YELLOW), (x, y + 10 * 34 + 12))
            shown = ("*" * len(self.v7_acc_input)) if stage in ("pin", "newpin") else self.v7_acc_input
            s.blit(self.big.render(shown + "_", True, WHITE), (x, y + 10 * 34 + 44))
        msg, until = self.v7_acc_msg
        if msg and _v5_now() < until and (entries or stage != "list"):
            s.blit(self.font.render(msg, True, GREEN), (W // 2 - 200, H - 140))
        if stage != "list":
            self.v7_button(pygame.Rect(x, 550, 280, 38),
                           pygame.K_RETURN, label="CONTINUE")
            self.v7_button(pygame.Rect(x + 300, 550, 280, 38), pygame.K_ESCAPE)
        else:
            self.v7_button(pygame.Rect(W - 116, H - 48, 100, 30), pygame.K_ESCAPE)
        foot = "CLICK / UP DOWN choose   ENTER sign in/create   N new account   ` console   ESC menu"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, H - 90))

    def v7_draw_join(self):
        self.v7_click_actions = []
        s = self.screen
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((3, 7, 14, 225))
        s.blit(dim, (0, 0))
        head = self.big.render("JOIN LAN LOBBY", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 180))
        s.blit(self.big.render(self.v7_acc_input + "_", True, WHITE), (W // 2 - 220, 260))
        foot = "TYPE HOST IP (e.g. 192.168.1.20 or 192.168.1.20:5555)   CLICK connect   ESC back"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, 360))
        self.v7_button(pygame.Rect(W // 2 - 220, 300, 200, 40),
                       pygame.K_RETURN, label="CONNECT")
        self.v7_button(pygame.Rect(W // 2 + 20, 300, 200, 40), pygame.K_ESCAPE)

    def v7_draw_skins(self):
        self.v7_click_actions = []
        s = self.screen
        s.fill((3, 7, 14))
        head = self.big.render("SKINS // GUNS 150   MELEE 250", True, CYAN)
        s.blit(head, (W // 2 - head.get_width() // 2, 30))
        coins = int(self.s3_profile.get("coins", 0))
        s.blit(self.font.render("COINS %d" % coins, True, YELLOW), (W // 2 - 300, 76))
        skins = self.s3_profile.get("gun_skins", {})
        x, y = W // 2 - 300, 100
        sel = getattr(self, "v7_skin_sel", 0)
        camo_hint = self.font.render("CAMO LADDER: 50 HEADSHOTS = GREEN   100 = GOLD   200 = DIAMOND",
                                     True, (140, 210, 130))
        s.blit(camo_hint, (W // 2 - camo_hint.get_width() // 2, 618))
        for i, w in enumerate(S3_WEAPONS[:10]):
            cur = int(skins.get(str(i), 0) or 0)
            selb = i == sel
            r = pygame.Rect(x, y + i * 30, 600, 26)
            def gun_skin_click(pick=i):
                self.v7_skin_sel = pick
                self.v7_press(pygame.K_RETURN)
            self.v7_click_actions.append((r, gun_skin_click))
            if selb:
                pygame.draw.rect(s, (16, 40, 56), r, border_radius=3)
                pygame.draw.rect(s, CYAN, r, 1, border_radius=3)
            skin_name = self.v7_gun_skin_name(i, cur)
            text = ("%d %-18s  %s" % (i + 1, w["name"], skin_name)
                    if i != 9 else "0 %-18s  %s" % (w["name"], skin_name))
            s.blit(self.font.render(("> " if selb else "  ") + text, True,
                                    WHITE if selb else (200, 210, 220)), (r.x + 10, r.y + 4))
        my = y + 10 * 30 + 8
        s.blit(self.font.render("MELEE SKINS (%d coins each, skins show on your weapon)"
                                % V7_MELEE_SKIN_COST, True, (255, 190, 120)),
               (x, my))
        melee = self.s3_profile.get("melee_skins", {})
        for n, mid in enumerate(V7_MELEE_SKIN_ORDER):
            col_i = n // 3
            row = n % 3
            rx = x + col_i * 300
            ry = my + 24 + row * 24
            selb = (len(S3_WEAPONS) + n) == sel
            r = pygame.Rect(rx, ry, 286, 21)
            def melee_skin_click(pick=n):
                self.v7_skin_sel = len(S3_WEAPONS) + pick
                self.v7_press(pygame.K_RETURN)
            self.v7_click_actions.append((r, melee_skin_click))
            if selb:
                pygame.draw.rect(s, (16, 40, 56), r, border_radius=3)
                pygame.draw.rect(s, (255, 190, 120), r, 1, border_radius=3)
            cur = int(melee.get(mid, 0) or 0)
            text = "%-10s %s" % (V6_MELEE[mid]["name"].upper(),
                                 V7_SKIN_NAMES[cur] if 0 <= cur < len(V7_SKIN_NAMES) else "Standard")
            s.blit(self.font.render(("> " if selb else "  ") + text, True,
                                    WHITE if selb else (200, 210, 220)), (rx + 8, ry + 2))
        msg, until = getattr(self, "v7_skin_msg", ("", 0.0))
        if msg and _v5_now() < until:
            s.blit(self.font.render(msg, True, GREEN), (x, my + 24 + 3 * 24 + 8))
        self.v7_button(pygame.Rect(W - 104, 10, 92, 32), pygame.K_ESCAPE)
        foot = "CLICK buy/cycle skin   UP/DOWN + ENTER also work   ESC back"
        img = self.font.render(foot, True, GREY)
        s.blit(img, (W // 2 - img.get_width() // 2, H - 70))

    def v7_session_kind(self):
        if self.net.mode in ("host", "client", "connecting"):
            return V7_SESSION_MULTI
        return getattr(self, "v7_session_pref", V7_SESSION_SOLO)

    def v7_set_session_kind(self, kind):
        if kind not in (V7_SESSION_SOLO, V7_SESSION_MULTI, V7_SESSION_DISABLE):
            kind = V7_SESSION_SOLO
        self.v7_session_pref = kind
        if kind != V7_SESSION_MULTI and self.net.mode in ("host", "client", "connecting"):
            self.net.stop()
        label = V7_SESSION_THEMES[kind]["label"]
        self.s3_message = "SESSION: " + label
        self.s3_message_until = _s3_time.time() + 3
        return kind

    def v7_toggle_session_kind(self):
        cur = self.v7_session_kind()
        if cur == V7_SESSION_SOLO:
            nxt = V7_SESSION_MULTI
        elif cur == V7_SESSION_MULTI:
            nxt = V7_SESSION_DISABLE
        else:
            nxt = V7_SESSION_SOLO
        return self.v7_set_session_kind(nxt)

    def v7_session_overlay(self, menu):
        kind = self.v7_session_kind()
        key = (kind, bool(menu))
        cache = getattr(self, "v7_session_overlays", None)
        if cache is None:
            cache = self.v7_session_overlays = {}
        if key in cache:
            return cache[key]
        theme = V7_SESSION_THEMES[kind]
        accent = theme["accent"]
        secondary = theme["secondary"]
        surface = pygame.Surface((W, H), pygame.SRCALPHA)
        surface.fill((*accent, 18 if menu else 8))
        if kind == V7_SESSION_SOLO:
            for x in range(0, W, 80):
                pygame.draw.line(surface, (*accent, 12), (x, 0), (x, H), 1)
            for y in range(0, H, 60):
                pygame.draw.line(surface, (*secondary, 14), (0, y), (W, y), 1)
        elif kind == V7_SESSION_MULTI:
            for x in range(-H, W + H, 140):
                pygame.draw.line(surface, (*accent, 14), (x, 0), (x + H, H), 2)
            for y in range(50, H, 120):
                for x in range(40, W, 140):
                    pygame.draw.circle(surface, (*accent, 26), (x, y), 3)
                    pygame.draw.line(surface, (*secondary, 20),
                                     (x, y), (x + 70, y + 35), 1)
        # DISABLE: plain backdrop, no decorative theme overlay
        pygame.draw.line(surface, (*accent, 90), (18, 18), (90, 18), 3)
        pygame.draw.line(surface, (*accent, 90), (18, 18), (18, 90), 3)
        pygame.draw.line(surface, (*accent, 90), (W - 18, H - 18),
                         (W - 90, H - 18), 3)
        pygame.draw.line(surface, (*accent, 90), (W - 18, H - 18),
                         (W - 18, H - 90), 3)
        cache[key] = surface
        return surface

    def v7_draw_session_backdrop(self, surf, menu=False):
        surf.blit(self.v7_session_overlay(menu), (0, 0))
        if menu:
            theme = V7_SESSION_THEMES[self.v7_session_kind()]
            img = self.font.render(theme["label"], True, theme["accent"])
            surf.blit(img, (W - img.get_width() - 18, H - 28))

    def v7_draw_menu(self):
        if self.state == "accounts":
            self.screen.fill((3, 7, 14))
        else:
            _v7_prev_menu(self, flip=False)
            self.v7_draw_session_backdrop(self.screen, menu=True)
        s = self.screen
        prof = getattr(self, "s3_profile", {})
        contracts = prof.get("contracts", [])
        session_kind = self.v7_session_kind()
        session_theme = V7_SESSION_THEMES[session_kind]
        lines = [
            ("ACCOUNT  %s   [F3]" % getattr(self, "v7_account", "GUEST"), CYAN),
            ("SESSION  %s   [F12]" % session_theme["label"], session_theme["accent"]),
            ("MODE     %s   [F4]" % V7_MODE_NAMES.get(getattr(self, "v7_mode", "ffa"), "FFA"),
             YELLOW),
            ("PERK     %s   [F9]" % dict(V7_PERKS).get(getattr(self, "v7_perk", "none"), "-"),
             (160, 200, 255)),
            ("CASES    %d unopened   [F8]" % self.v7_cases_owned(), (255, 220, 150)),
            ("FINISH   %s   [Y]" % self.v7_finish_name(), (255, 220, 150)),
            ("ARSENAL  P inspect weapons", (150, 220, 255)),
            ("TRAINING X timed target course", (150, 255, 210)),
            ("CAREER   C lifetime records", (180, 210, 255)),
            ("GOALS    A career achievements", (255, 220, 150)),
            ("LEGENDS  local Hall of Fame   [F7]", (180, 210, 255)),
            ("MAPS     B mastery medals", (255, 210, 120)),
        ]
        if getattr(self, "v7_season_msg", ("", 0.0))[1] > _v5_now():
            lines.append((self.v7_season_msg[0], (200, 180, 120)))
        if getattr(self, "v7_live_msg", ("", 0.0))[1] > _v5_now():
            lines.append((self.v7_live_msg[0], GREEN))
        elif getattr(self, "v7_update_url", ""):
            lines.append(("UPDATES  %s   [update status]" %
                          ("AUTO" if getattr(self, "v7_update_on", True)
                           else "OFF"), (150, 200, 170)))
        tmd = getattr(self, "v7_tmd_status", {})
        tmd_state = tmd.get("state", "not_configured")
        tmd_color = GREEN if tmd_state in ("online", "helper_active") \
            else YELLOW if tmd_state in ("offline", "error") else GREY
        lines.append(("TMD      %s" % tmd.get("label", "TMD NOT CONFIGURED"),
                      tmd_color))
        net = getattr(self, "net", None)
        if net is not None and net.mode == "host":
            lines.append(("LAN      HOST %s:%d  [F5 close]" % (getattr(self, "v7_host_ip", "setup"),
                                                              DEFAULT_PORT), GREEN))
        elif net is not None and net.mode == "client":
            lines.append(("LAN      CLIENT (F5 to leave)", GREEN))
        elif session_kind == V7_SESSION_MULTI:
            lines.append(("LAN      MULTIPLAYER - F5 host   F6 join",
                          session_theme["accent"]))
        else:
            lines.append(("LAN      F5 host   F6 join", GREY))
        if contracts:
            done = sum(1 for c in contracts if c.get("paid"))
            lines.append(("CONTRACTS %d/%d daily set   [L]" % (done, len(contracts)),
                          (190, 220, 150)))
        daily = self.v7_daily_streak_status()
        lines.append(("DAILY    day %d   %s   [D]" % (
            daily["streak"], "READY +%d" % daily["reward"] if daily["available"]
            else "CLAIMED"), (255, 220, 150) if daily["available"] else GREY))
        daily_msg, daily_until = getattr(self, "v7_daily_msg", ("", 0.0))
        if daily_msg and _v5_now() < daily_until:
            lines.append((daily_msg, GREEN))
        top = prof.get("streak_top", [])
        if top:
            lines.append(("STREAKS  " + "  ".join(str(x) for x in top[:3]), (255, 190, 120)))
        career = prof.get("career", {})
        if isinstance(career, dict) and int(career.get("matches", 0) or 0):
            lines.append(("FORM %s   WIN STREAK x%d   BEST x%d" % (
                self.v7_recent_form(), int(career.get("win_streak", 0) or 0),
                int(career.get("best_win_streak", 0) or 0)), (150, 255, 190)))
        lines.append(("PATCHES  release notes and recent builds   [F11]", CYAN))
        menu_keys = {"ACCOUNT": pygame.K_F3, "SESSION": pygame.K_F12,
                     "MODE": pygame.K_F4,
                     "PERK": pygame.K_F9, "CASES": pygame.K_F8,
                     "FINISH": pygame.K_y, "ARSENAL": pygame.K_p,
                     "TRAINING": pygame.K_x, "CAREER": pygame.K_c,
                     "GOALS": pygame.K_a,
                     "DAILY": pygame.K_d,
                     "LEGENDS": pygame.K_F7, "MAPS": pygame.K_b,
                     "CONTRACTS": pygame.K_l, "PATCHES": pygame.K_F11}
        rendered = [(self.font.render(text, True, col), i) for i, (text, col) in enumerate(lines)]
        pw = max(img.get_width() for img, _ in rendered) + 20
        back = pygame.Surface((pw, 14 + len(lines) * 19 + 4), pygame.SRCALPHA)
        back.fill((3, 7, 14, 200))
        s.blit(back, (6, 6))
        self.v7_menu_buttons = []
        for img, i in rendered:
            s.blit(img, (16, 14 + i * 19))
            text = lines[i][0]
            keycode = menu_keys.get(text.split()[0])
            if text.startswith("LAN") and ("HOST" in text or "CLIENT" in text):
                keycode = pygame.K_F5
            if keycode is not None:
                self.v7_menu_buttons.append(
                    (keycode, pygame.Rect(6, 6 + i * 19, pw, 19)))
        st = self.state
        if st == "patchnotes":
            self.v7_draw_patchnotes()
        elif st == "accounts":
            self.v7_draw_accounts()
        elif st == "joinip":
            self.v7_draw_join()
        elif st == "goskins":
            self.v7_draw_skins()
        elif st == "gomedals":
            self.v7_draw_medals()
        elif st == "gocareer":
            self.v7_draw_career()
        elif st == "goleaderboard":
            self.v7_draw_leaderboard()
        elif st == "goachievements":
            self.v7_draw_achievements()
        elif st == "gomatchdetail":
            self.v7_draw_match_detail()
        elif st == "gomaps":
            self.v7_draw_maps()
        elif st == "gocontracts":
            self.v7_draw_contracts()
        elif st == "goarsenal":
            self.v7_draw_showcase()
        elif st == "course":
            self.v7_draw_course()
        elif st == "gofinishes":
            self.v7_draw_pshop()
        elif st == "gocases":
            self.v7_draw_cases()
        pygame.display.flip()

    def v7_draw_hud(self):
        self.v7_draw_session_backdrop(self.screen, menu=False)
        _v7_prev_hud(self)
        if self.v7_xhair_menu:
            self.v7_draw_xhair_menu()
            return
        if self.state != "play":
            return
        s = self.screen
        now = _v5_now()
        p = self.player
        live_accuracy = self.v7_live_accuracy()
        if live_accuracy is not None:
            accuracy_img = self.font.render(live_accuracy["text"], True,
                                            (150, 200, 255))
            s.blit(accuracy_img,
                   (W - accuracy_img.get_width() - 20, 46))
        if p.hp > 0 and not self.chat.open and not self.console.open:
            dash_status = self.v7_dash_status()
            dash_img = self.font.render(dash_status["text"], True,
                                        dash_status["color"])
            s.blit(dash_img, (W - dash_img.get_width() - 20, 64))
        reload_status = self.v7_reload_status()
        if reload_status is not None:
            reload_img = self.font.render(reload_status["text"], True, CYAN)
            s.blit(reload_img, (20, 120))
        if self.v7_wall_slide_active:
            slide_img = self.font.render("WALL SLIDE", True, (190, 225, 255))
            s.blit(slide_img, (20, 100))
        if p.hp > 0 and now < self.v7_wall_jump_buf:
            wall_buf_img = self.font.render("WALL JUMP BUFFER", True,
                                            (220, 240, 255))
            s.blit(wall_buf_img, (20, 140))
        if p.hp > 0 and now < self.v7_mantle_buf:
            mantle_buf_img = self.font.render("MANTLE BUFFER", True,
                                              (170, 225, 255))
            s.blit(mantle_buf_img, (20, 158))
        if p.hp > 0 and now < self.v7_dash_buf:
            dash_buf_img = self.font.render("DASH BUFFER", True,
                                            (120, 220, 255))
            s.blit(dash_buf_img, (20, 176))
        ammo_status = self.v7_ammo_status()
        if ammo_status is not None:
            ammo_img = self.font.render(ammo_status["text"], True,
                                        ammo_status["color"])
            ammo_box = pygame.Surface((ammo_img.get_width() + 16, 24),
                                      pygame.SRCALPHA)
            ammo_box.fill((8, 12, 20, 220))
            s.blit(ammo_box, (20, 158))
            s.blit(ammo_img, (28, 162))
        mode = V7_MODE_NAMES.get(self.v7_mode, "FFA")
        tag = "MODE %s" % mode
        tag += ("   MULTIPLAYER" if self.v7_session_kind() == V7_SESSION_MULTI
                else "   SOLO BOTS")
        if self.v7_mode == "ffa":
            ffa = self.v7_ffa_status()
            clock = ("FINISHED" if ffa["done"] else
                     "%02d:%02d" % divmod(ffa["remaining"], 60))
            leader = ffa["leader"] or {"name": "-", "kills": 0}
            tag += "   %s   YOU %d   LEADER %s %d" % (
                clock, int(self.kills), leader["name"], leader["kills"])
        if self.net.mode == "host":
            tag += "   HOST %s:%d" % (getattr(self, "v7_host_ip", "setup"), DEFAULT_PORT)
        elif self.net.mode == "client":
            tag += "   CLIENT"
        if self.v7_mode in ("gun_game", "duel") and self.net.mode in ("host", "client"):
            tag += "   LOCAL BOTS"
        s.blit(self.font.render(tag, True, (150, 200, 255)), (20, 268))
        by = 288
        if self.v7_mode == "gun_game":
            total = len(V7_GUN_LADDER)
            if self.v7_gg_done:
                ladder = "GUN GAME CHAMPION   //   LADDER COMPLETE"
                col = YELLOW
            else:
                rung = min(total - 1, int(self.v7_gg_idx))
                weapon = S3_WEAPONS[V7_GUN_LADDER[rung]]["name"]
                ladder = "GUN GAME %d/%d   //   %s" % (rung + 1, total, weapon)
                col = CYAN
            s.blit(self.font.render(ladder, True, col), (20, by))
            by += 20
            if not self.v7_gg_done:
                s.blit(self.font.render("KILLS UPGRADE   //   MANUAL SWITCH LOCKED",
                                        True, GREY), (20, by))
                by += 20
        if self.v7_mode == "tdm" and self.net.mode in ("host", "client"):
            blue = int(self.v7_team_scores.get("blue", 0))
            red = int(self.v7_team_scores.get("red", 0))
            s.blit(self.font.render("BLUE %d  -  %d RED   FIRST TO %d   YOU: %s"
                                    % (blue, red, V7_TDM_TARGET, self.v7_team.upper()),
                                    True, WHITE), (20, by))
            by += 20
            if self.v7_tdm_winner:
                s.blit(self.font.render("%s TEAM WINS" % self.v7_tdm_winner.upper(),
                                        True, V7_TDM_COLORS[self.v7_tdm_winner]), (20, by))
                by += 20
            tmsg, tuntil = self.v7_tdm_msg
            if tmsg and now < tuntil:
                s.blit(self.font.render(tmsg, True, YELLOW), (20, by))
                by += 20
        elites = [e for e in self.enemies if getattr(e, "elite", None)]
        if elites:
            kinds = [getattr(e, "elite", None) for e in elites]
            label = " + ".join(kind for kind in V7_ELITE_TYPES if kind in kinds)
            s.blit(self.font.render("ELITE ACTIVE  %d  -  %s" %
                                    (len(elites), label),
                                    True, (255, 180, 100)), (20, by))
            by += 20
        emsg, euntil = self.v7_elite_msg
        if emsg and now < euntil:
            s.blit(self.font.render(emsg, True, (255, 210, 100)), (20, by))
            by += 20
        if p.hp > 0 and int(getattr(self, "v6_streak", 0)) >= V7_BOUNTY_STREAK:
            col = (255, 190, 70) if int(now * 4) % 2 == 0 else (255, 232, 150)
            s.blit(self.font.render("BOUNTY ACTIVE x%d  +%d COINS/KILL"
                                    % (int(self.v6_streak), V7_BOUNTY_COINS),
                                    True, col), (20, by))
            by += 20
        bmsg, buntil = getattr(self, "v7_bounty_msg", ("", 0.0))
        if bmsg and now < buntil:
            s.blit(self.font.render(bmsg, True, (255, 210, 90)), (20, by))
            by += 20
        mmsg, muntil = getattr(self, "v7_mastery_msg", ("", 0.0))
        if mmsg and now < muntil:
            s.blit(self.font.render(mmsg, True, (150, 220, 255)), (20, by))
            by += 20
        kmsg, kuntil = getattr(self, "v7_mk_msg", ("", 0.0))
        if kmsg and now < kuntil:
            s.blit(self.font.render(kmsg, True, (255, 120, 220)), (20, by))
            by += 20
        dmsg, duntil = getattr(self, "v7_medal_msg", ("", 0.0))
        if dmsg and now < duntil:
            s.blit(self.font.render(dmsg, True, (255, 220, 120)), (20, by))
            by += 20
        lmsg, luntil = getattr(self, "v7_lan_msg", ("", 0.0))
        if lmsg and now < luntil:
            col = (140, 255, 190) if "WIN" in lmsg else (255, 140, 140)
            s.blit(self.font.render(lmsg, True, col), (20, by))
            by += 20
        pmsg, puntil = getattr(self, "v7_ping_msg", ("", 0.0))
        if pmsg and now < puntil:
            s.blit(self.font.render(pmsg, True, (150, 220, 255)), (20, by))
            by += 20
        if self.net.mode in ("host", "client"):
            elo = int(self.s3_profile.get("elo", V7_ELO_START) or V7_ELO_START)
            s.blit(self.font.render(
                "RANKED LAN %s   %s %d   %d PEER(S)" % (
                    self.net.mode.upper(), _v7_rank_name(elo), elo,
                    len(self.v7_net_elos)),
                True, (200, 160, 255)), (20, by))
            matches = int(self.s3_profile.get("ranked_matches", 0) or 0)
            if matches < V7_PLACEMENTS:
                s.blit(self.font.render(
                    "PLACEMENT %d/%d  -  DOUBLE ELO" % (matches + 1, V7_PLACEMENTS),
                    True, (255, 220, 120)), (20, by + 20))
            s.blit(self.font.render("U  TACTICAL PING", True, (130, 200, 255)),
                   (20, by + 44))
        self.v7_draw_pings()
        if p.hp > 0 and p.hp <= 0.3 * p.max_hp:
            vig = self.v7_vig
            vig.fill((0, 0, 0, 0))
            pulse = 0.5 + 0.5 * math.sin(now * 6.0)
            a = int(26 + 50 * pulse)
            for off, scale in ((0, 1.0), (10, 0.55), (20, 0.3)):
                col = (255, 30, 30, max(1, int(a * scale)))
                pygame.draw.rect(vig, col, (off, off, W - 2 * off, H - 2 * off), 12)
            s.blit(vig, (0, 0))
        if self.v7_scoreboard:
            if self.v7_mode == "ffa" and self.net.mode in ("host", "client"):
                rows = [(row["name"], "", row["kills"], row["score"])
                        for row in self.v7_ffa_rows()]
            else:
                rows = [("YOU", self.v7_team, int(self.kills), int(self.score))]
                for name, info in sorted(self.v7_remotes.items()):
                    rows.append((name, info.get("team", "red"), info.get("kills", 0),
                                 info.get("score", 0)))
            team_head = 24 if self.v7_mode == "tdm" else 0
            panel = pygame.Rect(W - 330, 290, 310, 40 + team_head + 22 * len(rows))
            box = pygame.Surface(panel.size, pygame.SRCALPHA)
            box.fill((8, 12, 22, 225))
            s.blit(box, panel.topleft)
            pygame.draw.rect(s, (60, 150, 190), panel, 1)
            s.blit(self.font.render("SCOREBOARD  [F7]", True, CYAN), (panel.x + 10, panel.y + 8))
            if team_head:
                s.blit(self.font.render("TEAMS  BLUE %d  -  %d RED"
                                        % (self.v7_team_scores.get("blue", 0),
                                           self.v7_team_scores.get("red", 0)),
                                        True, WHITE), (panel.x + 12, panel.y + 30))
            for i, (name, team, kills, score) in enumerate(rows):
                col = V7_TDM_COLORS.get(team, WHITE)
                txt = "%-12s %-4s K%3d  %5d" % (name[:12], team[:4].upper(), kills, score)
                s.blit(self.font.render(txt, True, col),
                       (panel.x + 12, panel.y + 32 + team_head + i * 22))
        ffa_waiting = (self.v7_mode == "ffa" and p.hp <= 0
                       and not getattr(self, "v7_ffa_done", False))
        if self.v7_report_open or (p.hp <= 0 and not ffa_waiting):
            self.v7_draw_report()
        elif ffa_waiting:
            self.v7_draw_ffa_respawn()
        if self.v7_clip is not None:
            self.v7_draw_clip()
        if self.v7_ping_menu:
            self.v7_draw_ping_menu()

    def v7_draw_ffa_respawn(self):
        self.v7_click_actions = []
        s = self.screen
        status = self.v7_ffa_status()
        panel = pygame.Rect(W // 2 - 260, H // 2 - 110, 520, 220)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 238))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        title = self.med.render("FFA RESPAWN", True, CYAN)
        s.blit(title, title.get_rect(center=(panel.centerx, panel.y + 30)))
        clock = "%02d:%02d" % divmod(status["remaining"], 60)
        leader = status["leader"] or {"name": "-", "kills": 0}
        lines = [
            "TIME LEFT  %s" % clock,
            "YOUR KILLS  %d" % int(self.kills),
            "LEADER  %s  %d KILLS" % (leader["name"], leader["kills"]),
        ]
        for i, text in enumerate(lines):
            img = self.font.render(text, True, WHITE if i != 2 else YELLOW)
            s.blit(img, img.get_rect(center=(panel.centerx,
                                             panel.y + 76 + i * 30)))
        foot = self.font.render("The round continues until the timer ends.", True, GREY)
        s.blit(foot, foot.get_rect(center=(panel.centerx, panel.y + 170)))
        self.v7_button(pygame.Rect(panel.centerx - 90, panel.bottom - 42, 180, 28),
                       pygame.K_RETURN, label="RESPAWN")

    def v7_draw_report(self):
        self.v7_click_actions = []
        p = self.player
        s = self.screen
        self.v7_report_open = True
        if not self.v7_report_saved:
            self.v7_report_saved = True
            self.v7_note_streak(int(getattr(self, "v6_streak_best", 0)))
            self.v7_record_match()
            self.v7_ranked_finish()
            self.v7_xp_report = dict(getattr(self, "v7_xp_log", None) or {})
        panel = pygame.Rect(W // 2 - 300, H // 2 - 250, 600, 500)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        box.fill((6, 10, 20, 238))
        s.blit(box, panel.topleft)
        pygame.draw.rect(s, (60, 150, 190), panel, 2)
        title = self.med.render("MATCH REPORT", True, CYAN)
        s.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 12))
        secs = int(_v5_now() - getattr(self, "v7_match_t0", _v5_now()))
        elo = int(self.s3_profile.get("elo", V7_ELO_START))
        delta = int(getattr(self, "v7_elo_delta", 0))
        rank = _v7_rank_name(elo)
        kills = int(self.kills)
        wave = int(getattr(self, "wave", 1))
        streak = int(getattr(self, "v6_streak_best", 0))
        won = self.v7_match_won()
        rating = self.v7_match_rating()
        self.v7_mvp_last = rating
        badges = self.s3_profile.get("season_badges", [])
        badge = badges[-1]["rank"] if badges else "-"
        xpb = getattr(self, "v7_xp_report", None) or {}
        xp_tot = sum(xpb.values())
        xp_kill = sum(v for k, v in xpb.items() if "kill" in k or k == "molotov")
        rows = [
            ("MODE", V7_MODE_NAMES.get(self.v7_mode, "FFA"), WHITE),
            ("MAP", MAPS[self.map_idx]["name"], WHITE),
            ("KILLS", str(kills), WHITE),
            ("BEST STREAK", "x%d" % streak, WHITE),
            ("WAVE", str(wave), WHITE),
            ("SCORE", str(int(self.score)), WHITE),
            ("TIME", "%d:%02d" % divmod(max(0, secs), 60), WHITE),
            ("XP GAIN", "+%d   KILLS %d   ELSE %d" % (xp_tot, xp_kill,
                                                       xp_tot - xp_kill),
             (150, 220, 255)),
            ("LEVEL", "LVL %d" % _v7_level(self.s3_profile.get("xp", 0)), WHITE),
            ("SEASON", "%s   BADGE %s" % (V7_SEASON, badge), GREY),
            ("RANK", rank, _v7_rank_color(elo)),
            ("ELO", "%+d  ->  %d" % (delta, elo), _v7_rank_color(elo)),
        ]
        if self.v7_mode == "ffa":
            winner = str(getattr(self, "v7_ffa_winner", "") or "DRAW")
            rows.append(("FFA WINNER", winner,
                         (150, 255, 190) if won else (255, 210, 90)))
            standings = getattr(self, "v7_ffa_standings", []) or []
            if standings:
                rows.append(("TOP KILLS", "%s %d" % (
                    standings[0]["name"], standings[0]["kills"]), WHITE))
        if won:
            rows.append(("MVP", "RATING %s   TOP FIRE" % rating,
                         (255, 210, 90)))
        if self.net.mode in ("host", "client"):
            rows.append(("LAN", "%d players" % (1 + len(self.v7_remotes)), WHITE))
        y = panel.y + 48
        for label, val, col in rows:
            s.blit(self.font.render(label, True, GREY), (panel.x + 30, y))
            img = self.font.render(val, True, col)
            s.blit(img, (panel.right - 30 - img.get_width(), y))
            y += 22
        promo = getattr(self, "v7_rankup", None)
        if promo:
            s.blit(self.med.render("PROMOTED %s -> %s   +%d COINS  +1 CASE"
                                   % promo, True, (255, 210, 90)),
                   (panel.x + 30, y + 6))
            y += 30
        career = self.s3_profile.get("career", {})
        record = getattr(self, "v7_record_result", None) or {}
        form_text = "FORM %s   //   WIN x%d   BEST x%d" % (
            self.v7_recent_form(), int(career.get("win_streak", 0) or 0),
            int(career.get("best_win_streak", 0) or 0))
        if record.get("new_win_best"):
            form_text += "   NEW BEST"
        s.blit(self.font.render(form_text, True, (150, 255, 190)),
               (panel.x + 30, y + 4))
        top = self.s3_profile.get("streak_top", [])
        if top:
            s.blit(self.font.render("KILL STREAKS  " + "  ".join(str(x) for x in top[:3]),
                                    True, (255, 190, 120)), (panel.x + 30, y + 26))
        bests = (getattr(self, "v7_record_result", None) or {}).get("bests") or []
        if bests:
            band_y = panel.y + 440
            heading = self.font.render("NEW PERSONAL BESTS", True, (255, 210, 90))
            s.blit(heading, (panel.x + 30, band_y))
            gap = 8
            card_w = (panel.width - 60 - gap * (len(bests) - 1)) // len(bests)
            for i, (label, value) in enumerate(bests):
                card = pygame.Rect(panel.x + 30 + i * (card_w + gap),
                                   band_y + 24, card_w, 28)
                pygame.draw.rect(s, (18, 26, 38), card)
                pygame.draw.rect(s, (235, 190, 85), card, 1)
                img = self.font.render("%s  %s" % (label, value), True,
                                       (255, 220, 130))
                s.blit(img, (card.centerx - img.get_width() // 2,
                             card.centery - img.get_height() // 2))
        self.v7_button(pygame.Rect(panel.centerx - 210, panel.bottom - 30, 200, 24),
                       pygame.K_RETURN,
                       label="WAITING FOR HOST" if self.net.mode == "client" else "RESTART")
        self.v7_button(pygame.Rect(panel.centerx + 10, panel.bottom - 30, 200, 24),
                       pygame.K_ESCAPE, label="MAP CHOOSER")


for _v7_name, _v7_fn in list(vars(V7Features).items()):
    if callable(_v7_fn) and _v7_name.startswith("v7_"):
        setattr(Game, _v7_name, _v7_fn)

Game.handle_event = V7Features.v7_event
Game.update = V7Features.v7_update
Game.draw_hud = V7Features.v7_draw_hud
Game.draw_menu = V7Features.v7_draw_menu
Game.start_map = V7Features.v7_start_map
Game.reset = V7Features.v7_reset
Game.damage_player = V7Features.v7_damage_player
Game.shoot = V7Features.v7_shoot
Game.v6_register_kill = V7Features.v7_register_kill
Game.v6_draw_fx = V7Features.v7_draw_fx
Game.poll_net = V7Features.v7_poll_net
Game.reload = V7Features.v7_reload
Game.v6_dash = V7Features.v7_dash
Game.v5_current_gun = V7Features.v7_current_gun
Game.v5_draw_crosshair = V7Features.v7_draw_crosshair
Game.cast = V7Features.v7_cast
Game.cmd_clip = V7Features.cmd_clip
Game.cmd_crosshair = V7Features.cmd_crosshair
Game.cmd_case = V7Features.cmd_case
Game.cmd_rank = V7Features.cmd_rank
Game.cmd_host = V7Features.v7_cmd_host
Game.cmd_join = V7Features.v7_cmd_join
Game.cmd_prestige = V7Features.cmd_prestige
Game.v6_loadout_key = V7Features.v7_loadout_key
Game.v6_draw_loadout = V7Features.v7_draw_loadout
Game.cmd_season = V7Features.cmd_season
Game.cmd_reset = V7Features.cmd_reset
Game.cmd_update = V7Features.cmd_update
Game.cmd_tmd = V7Features.cmd_tmd
for _v7_hack_cmd in ("adrenaline", "regen", "aegis", "dashreset",
                     "utilityreset", "blink", "launch", "vacuum", "repel",
                     "blast", "freeze", "shock", "execute", "timeskip", "ghost"):
    setattr(Game, "cmd_" + _v7_hack_cmd,
            getattr(V7Features, "cmd_" + _v7_hack_cmd))
Game.v5_draw_hitmarker = V7Features.v7_draw_hitmarker
Game.v6_hurt_enemy = V7Features.v7_hurt_enemy
Game.v6_melee_surface = V7Features.v7_melee_surface
Game.spawn_wave = V7Features.v7_spawn_wave
Net._host_handle = _v7_net_host_handle
Net.v7_score_pvpko = _v7_net_score_pvpko


def _v7_extra_draw(self):
    _v7_prev_shopdraw(self)
    if self.state == "shop":
        self.v7_draw_daily_deals()
    elif self.state == "weapons":
        self.v7_draw_mastery()


_s3_draw_extra = _v7_extra_draw


# ============================================================================
# SNIPER//NET V7 BQ - local game API bridge for external 3D clients.
# Read-only snapshots; career saves and account credentials are never written.
# ============================================================================
def _v7_api_snapshot(self):
    net = getattr(self, "net", None)
    player = getattr(self, "player", None)
    profile = getattr(self, "s3_profile", {}) or {}
    if not isinstance(profile, dict):
        profile = {}
    loadout = profile.get("loadout")
    if not isinstance(loadout, dict):
        loadout = {}
    try:
        map_idx = int(getattr(self, "map_idx", 0) or 0)
    except (TypeError, ValueError):
        map_idx = 0
    map_row = MAPS[map_idx] if 0 <= map_idx < len(MAPS) else {}
    players = []
    if net is not None and hasattr(net, "players"):
        try:
            players = list(net.players())
        except Exception:
            players = []
    session_kind = ""
    if hasattr(self, "v7_session_kind"):
        try:
            session_kind = self.v7_session_kind()
        except Exception:
            session_kind = ""
    ffa = getattr(net, "_v7_ffa_scores", {}) if net is not None else {}
    teams = getattr(self, "_v7_team_scores", {})
    weapon_idx = int(getattr(self, "s3_weapon", 0) or 0)
    weapon_row = S3_WEAPONS[weapon_idx] if 0 <= weapon_idx < len(S3_WEAPONS) else {}
    return {
        "available": True,
        "time": _s3_time.time(),
        "build": V7_BUILD,
        "state": getattr(self, "state", ""),
        "session": getattr(self, "v7_session", ""),
        "session_kind": session_kind,
        "mode": getattr(self, "v7_mode", getattr(self, "mode", "")),
        "map": {"index": map_idx, "name": map_row.get("name", "")},
        "player": {
            "name": getattr(net, "name", ""),
            "x": getattr(player, "x", None),
            "y": getattr(player, "y", None),
            "hp": getattr(player, "hp", None),
            "weapon": weapon_idx,
            "weapon_name": weapon_row.get("name", ""),
            "loadout": loadout,
        },
        "net": {"mode": getattr(net, "mode", None), "players": players,
                "player_count": len(players)},
        "scores": {"ffa": dict(ffa or {}), "teams": dict(teams or {})},
        "wave": getattr(self, "wave", None),
    }


def _v7_cmd_api(self, args):
    """api on|off|status|token [port] [bind] - local JSON/SSE bridge for 3D clients"""
    action = args[0].lower() if args else "status"
    server = getattr(self, "_v7_api_server", None)
    root = os.path.dirname(os.path.abspath(__file__))
    if action == "off":
        if server is not None:
            server.stop()
            self._v7_api_server = None
            self.console.say("game API stopped")
        else:
            self.console.say("game API is not running")
        return
    if action == "status":
        if server is not None:
            host, port = server.address
            self.console.say("game API on http://%s:%d" % (host, port))
            self.console.say("token file: %s" % os.path.join(root, "api_token.txt"))
        else:
            self.console.say("game API off - use: api on [port] [bind]")
        return
    if action == "token":
        try:
            import importlib.util
            path = os.path.join(root, "sniper_net_api.py")
            spec = importlib.util.spec_from_file_location("sniper_net_api_bridge", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if len(args) > 1 and args[1].lower() == "new":
                token = module.rotate_token(root)
                if server is not None:
                    server.token = token
                self.console.say("new 3D client token: " + token, YELLOW)
            else:
                self.console.say("3D client token: " + module.ensure_token(root), YELLOW)
        except Exception as exc:
            self.console.say("could not read API token: %s" % exc, RED)
        return
    if action != "on":
        self.console.say("usage: api on|off|status|token [port] [bind]", RED)
        return
    port = 8765
    if len(args) > 1:
        try:
            port = int(args[1])
        except ValueError:
            self.console.say("invalid API port", RED)
            return
    bind = args[2] if len(args) > 2 else "127.0.0.1"
    if server is not None:
        server.stop()
        self._v7_api_server = None
    try:
        import importlib.util
        path = os.path.join(root, "sniper_net_api.py")
        spec = importlib.util.spec_from_file_location("sniper_net_api_bridge", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        server = module.ApiServer(root, live_provider=self.v7_api_snapshot,
                                  game_module=sys.modules[__name__],
                                  bind=bind, port=port)
        host, actual = server.start()
    except Exception as exc:
        self.console.say("could not start game API: %s" % exc, RED)
        return
    self._v7_api_server = server
    self.console.say("game API on http://%s:%d" % (host, actual), CYAN)
    self.console.say("3D client token file: api_token.txt", YELLOW)


Game.v7_api_snapshot = _v7_api_snapshot
Game.cmd_api = _v7_cmd_api


if __name__ == "__main__":
    Game().run()
 
