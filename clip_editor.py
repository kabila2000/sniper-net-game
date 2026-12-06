#!/usr/bin/env python3
"""SNIPER//NET clip editor.

The game saves every kill-cam clip into ./clips as a small JSON recording
plus a thumbnail PNG.  This app plays those recordings back with the game's
own kill-cam renderer and lets you edit them:

  * in / out trim points
  * playback speed 0.5x / 1x / 2x
  * a custom title line
  * export to clips/exports/<clip>-edit-<stamp>/
        frames/frame_0001.png ...   (full-resolution PNG sequence)
        clip.avi                    (MJPEG AVI, plays in VLC)
        edit.json                   (the edit settings)

Run:  python3 clip_editor.py

Controls (keyboard only)
  UP / DOWN ........ select a clip      SPACE ............ play / pause
  LEFT / RIGHT ..... step one frame     SHIFT + arrows ... seek 0.25s
  HOME / END ....... jump to start/end  I / O ............ set in / out
  R ................ reset trim         1 / 2 / 3 ........ speed 0.5x / 1x / 2x
  T ................ edit title         E ................ export
  F ................ open export folder ESC .............. quit
"""
import importlib.util
import io
import json
import os
import struct
import subprocess
import sys
from datetime import datetime

import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
GAME_PATH = os.path.join(HERE, "sniper_net-5.py")
CLIP_DIR = os.path.join(HERE, "clips")
EXPORT_DIR = os.path.join(CLIP_DIR, "exports")
FPS = 30

BG = (6, 9, 16)
PANEL = (10, 14, 24)
EDGE = (60, 150, 190)
TEXT = (210, 220, 235)
DIM = (140, 160, 180)
ACC = (110, 225, 255)
GOLD = (255, 210, 90)
GREEN = (130, 255, 150)
RED = (255, 110, 110)
AMBER = (255, 200, 120)


def load_game():
    spec = importlib.util.spec_from_file_location("sniper_net_game", GAME_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sniper_net_game"] = mod
    spec.loader.exec_module(mod)
    return mod


class ClipView:
    """Runs the game's own kill-cam renderer on a saved clip."""

    def __init__(self, game_mod):
        m = game_mod
        self.m = m
        self.screen = pygame.Surface((m.W, m.H))
        self.big = pygame.font.SysFont(m.FONT_NAMES, 44, bold=True)
        self.med = pygame.font.SysFont(m.FONT_NAMES, 24, bold=True)
        self.font = pygame.font.SysFont(m.FONT_NAMES, 18)
        self.v7_clip_scan = pygame.Surface((m.W, m.H), pygame.SRCALPHA)
        for y in range(0, m.H, 4):
            self.v7_clip_scan.fill((0, 0, 0, 26), (0, y, m.W, 1))
        self.v7_clip = None
        self.draw = m.V7Features.v7_draw_clip
        self.thumb_dir = CLIP_DIR
        self.thumbs = {}

    def v7_clip_end(self):
        self.v7_clip = None

    def _thumb(self, base):
        if base in self.thumbs:
            return self.thumbs[base]
        img = pygame.Surface((self.m.W, self.m.H))
        img.fill((5, 8, 14))
        try:
            png = pygame.image.load(os.path.join(self.thumb_dir, base + ".png"))
            img.blit(pygame.transform.smoothscale(png, (self.m.W, self.m.H)), (0, 0))
        except (pygame.error, OSError):
            pass
        self.thumbs[base] = img
        return img

    def frame(self, data, base, t):
        total = float(data.get("total", 2.9))
        t = max(0.0, min(total - 0.001, float(t)))
        clip = dict(data)
        clip["hit"] = tuple(clip.get("hit", (0, 0)))
        clip["freeze"] = self._thumb(base)
        clip["start"] = self.m._v5_now() - t
        self.v7_clip = clip
        self.draw(self)
        out = self.screen.copy()
        self.v7_clip = None
        return out


def draw_title(surf, text, font):
    if not text:
        return
    txt = font.render(text, True, (240, 245, 250))
    box = pygame.Surface((txt.get_width() + 20, txt.get_height() + 10), pygame.SRCALPHA)
    box.fill((0, 0, 0, 190))
    x, y = 28, surf.get_height() - 118
    surf.blit(box, (x, y))
    pygame.draw.rect(surf, (90, 200, 240), (x, y, box.get_width(), box.get_height()), 1)
    surf.blit(txt, (x + 10, y + 5))


def jpeg_bytes(surface):
    buf = io.BytesIO()
    pygame.image.save(surface, buf, "frame.jpg")
    return buf.getvalue()


def _chunk(tag, data):
    pad = b"\x00" if len(data) & 1 else b""
    return tag + struct.pack("<I", len(data)) + data + pad


def write_mjpeg_avi(path, jpegs, size, fps):
    """Minimal MJPEG AVI muxer (RIFF / avih / strl / movi / idx1)."""
    w, h = size
    frames = len(jpegs)
    max_size = max(len(j) for j in jpegs)
    avih = struct.pack("<IIIIIIIIII4I",
                       int(round(1000000.0 / fps)), max_size * fps, 0, 0x10,
                       frames, 0, 1, max_size, w, h, 0, 0, 0, 0)
    strh = struct.pack("<4s4sIHHIIIIIIII4h",
                       b"vids", b"MJPG", 0, 0, 0, 0, 1, fps, 0, frames,
                       max_size, 0xFFFFFFFF, 0, 0, 0, w, h)
    strf = struct.pack("<IiiHH4sIiiII", 40, w, h, 1, 24, b"MJPG",
                       w * h * 3, 0, 0, 0, 0)
    strl_data = b"strl" + _chunk(b"strh", strh) + _chunk(b"strf", strf)
    hdrl_data = b"hdrl" + _chunk(b"avih", avih) + \
        b"LIST" + struct.pack("<I", len(strl_data)) + strl_data
    movi_data = b"movi"
    index = []
    offset = 4
    for jpg in jpegs:
        body = _chunk(b"00dc", jpg)
        index.append(struct.pack("<4sIII", b"00dc", 0x10, offset, len(jpg)))
        movi_data += body
        offset += len(body)
    body = (b"AVI " +
            b"LIST" + struct.pack("<I", len(hdrl_data)) + hdrl_data +
            b"LIST" + struct.pack("<I", len(movi_data)) + movi_data +
            _chunk(b"idx1", b"".join(index)))
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)


class Editor:
    def __init__(self, game_mod, clip_dir=None, export_dir=None):
        self.m = game_mod
        self.clip_dir = clip_dir or CLIP_DIR
        self.export_dir = export_dir or EXPORT_DIR
        self.cv = ClipView(game_mod)
        self.cv.thumb_dir = self.clip_dir
        self.font = pygame.font.SysFont(game_mod.FONT_NAMES, 18)
        self.small = pygame.font.SysFont(game_mod.FONT_NAMES, 14)
        self.med = pygame.font.SysFont(game_mod.FONT_NAMES, 24, bold=True)
        self.title_font = pygame.font.SysFont(game_mod.FONT_NAMES, 22, bold=True)
        self.entries = []
        self.settings = {}
        self.sel = 0
        self.t = 0.0
        self.playing = False
        self.title_input = None
        self.msg = ("", 0.0)
        self.last_export = None
        self.screen = pygame.display.set_mode((game_mod.W, game_mod.H))
        pygame.display.set_caption("SNIPER//NET Clip Editor")
        self.scan()

    # ----- clip list -------------------------------------------------------- #
    def scan(self):
        try:
            names = [n for n in os.listdir(self.clip_dir)
                     if n.startswith("clip-") and n.endswith(".json")]
        except OSError:
            names = []
        entries = []
        for name in names:
            path = os.path.join(self.clip_dir, name)
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if (isinstance(data, dict) and isinstance(data.get("frames"), list)
                    and len(data["frames"]) >= 2):
                entries.append((path, data))
        entries.sort(key=lambda e: float(e[1].get("created", 0.0)), reverse=True)
        self.entries = entries
        self.sel = min(self.sel, max(0, len(entries) - 1))
        self._reset_cursor()

    def current(self):
        if 0 <= self.sel < len(self.entries):
            return self.entries[self.sel]
        return None

    def settings_for(self, path):
        if path not in self.settings:
            data = dict((p, d) for p, d in self.entries).get(path, {})
            total = float(data.get("total", 2.9))
            self.settings[path] = {"in": 0.0, "out": total, "rate": 1.0, "title": ""}
        return self.settings[path]

    def _reset_cursor(self):
        cur = self.current()
        self.playing = False
        if cur:
            self.t = self.settings_for(cur[0])["in"]
        else:
            self.t = 0.0

    def total(self):
        cur = self.current()
        return float(cur[1].get("total", 2.9)) if cur else 0.0

    def note(self, text, secs=4.0):
        self.msg = (text, self.m._v5_now() + secs)

    # ----- events ----------------------------------------------------------- #
    def _text_key(self, ev):
        if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            cur = self.current()
            if cur:
                self.settings_for(cur[0])["title"] = self.title_input.strip()[:40]
            self.title_input = None
            return
        if ev.key == pygame.K_ESCAPE:
            self.title_input = None
            return
        if ev.key == pygame.K_BACKSPACE:
            self.title_input = self.title_input[:-1]
            return
        ch = ev.unicode
        if ch and ch.isprintable() and ch != "`" and len(self.title_input) < 40:
            self.title_input += ch

    def handle_event(self, ev):
        if ev.type == pygame.QUIT:
            return "quit"
        if ev.type != pygame.KEYDOWN:
            return None
        if self.title_input is not None:
            self._text_key(ev)
            return None
        cur = self.current()
        k = ev.key
        if k == pygame.K_ESCAPE:
            return "quit"
        if k in (pygame.K_UP, pygame.K_DOWN) and self.entries:
            self.sel = max(0, min(len(self.entries) - 1,
                                  self.sel + (-1 if k == pygame.K_UP else 1)))
            self._reset_cursor()
            return None
        if cur is None:
            return None
        st = self.settings_for(cur[0])
        total = self.total()
        if k == pygame.K_SPACE:
            if self.t >= st["out"] - 0.01:
                self.t = st["in"]
            self.playing = not self.playing
        elif k in (pygame.K_LEFT, pygame.K_RIGHT):
            step = 0.25 if ev.mod & pygame.KMOD_SHIFT else 1.0 / FPS
            self.t = max(0.0, min(total, self.t + (-step if k == pygame.K_LEFT else step)))
            self.playing = False
        elif k == pygame.K_HOME:
            self.t = 0.0
            self.playing = False
        elif k == pygame.K_END:
            self.t = total
            self.playing = False
        elif k == pygame.K_i:
            st["in"] = min(self.t, max(0.0, st["out"] - 0.2))
            self.note("IN %.2fs" % st["in"])
        elif k == pygame.K_o:
            st["out"] = max(self.t, min(total, st["in"] + 0.2))
            self.note("OUT %.2fs" % st["out"])
        elif k == pygame.K_r:
            st["in"], st["out"] = 0.0, total
            self.note("trim reset")
        elif k in (pygame.K_1, pygame.K_2, pygame.K_3):
            st["rate"] = {pygame.K_1: 0.5, pygame.K_2: 1.0, pygame.K_3: 2.0}[k]
            self.note("speed %.1fx" % st["rate"])
        elif k == pygame.K_t:
            self.title_input = st["title"]
        elif k == pygame.K_e:
            self.export()
        elif k == pygame.K_f:
            self.open_export_folder()
        return None

    def update(self, dt):
        cur = self.current()
        if self.playing and cur:
            st = self.settings_for(cur[0])
            self.t += dt * st["rate"]
            if self.t >= st["out"]:
                self.t = st["out"]
                self.playing = False

    # ----- export ----------------------------------------------------------- #
    def export(self):
        cur = self.current()
        if cur is None:
            self.note("no clip selected")
            return None
        path, data = cur
        st = self.settings_for(path)
        base = os.path.splitext(os.path.basename(path))[0]
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        outdir = os.path.join(self.export_dir, base + "-edit-" + stamp)
        frames_dir = os.path.join(outdir, "frames")
        try:
            os.makedirs(frames_dir, exist_ok=True)
        except OSError as exc:
            self.note("export failed: %s" % exc, 6.0)
            return None
        span = max(0.05, st["out"] - st["in"])
        count = max(1, int(round(span / st["rate"] * FPS)))
        self.note("EXPORTING %d frames ..." % count, 30.0)
        self.draw()
        pygame.display.flip()
        pygame.event.pump()
        jpegs = []
        for k in range(count):
            t = st["in"] + (k / float(FPS)) * st["rate"]
            frame = self.cv.frame(data, base, t)
            draw_title(frame, st["title"], self.title_font)
            pygame.image.save(frame, os.path.join(frames_dir, "frame_%04d.png" % (k + 1)))
            jpegs.append(jpeg_bytes(frame))
            if k % 12 == 0:
                pygame.event.pump()
        avi_ok = True
        try:
            write_mjpeg_avi(os.path.join(outdir, "clip.avi"), jpegs,
                            (self.m.W, self.m.H), FPS)
        except (OSError, ValueError):
            avi_ok = False
        try:
            with open(os.path.join(outdir, "edit.json"), "w", encoding="utf-8") as f:
                json.dump({"source": os.path.basename(path), "fps": FPS,
                           "frames": count, "in": round(st["in"], 3),
                           "out": round(st["out"], 3), "rate": st["rate"],
                           "title": st["title"], "created": stamp}, f, indent=2)
        except OSError:
            pass
        self.last_export = outdir
        self.note("exported %d frames%s -> %s" % (
            count, " + clip.avi" if avi_ok else "", outdir), 8.0)
        return outdir

    def open_export_folder(self):
        target = self.last_export or self.export_dir
        if not os.path.isdir(target):
            self.note("nothing exported yet")
            return
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", target])
            elif os.name == "nt":
                os.startfile(target)
            else:
                subprocess.Popen(["xdg-open", target])
        except OSError:
            self.note("could not open " + target)

    # ----- drawing ---------------------------------------------------------- #
    def draw(self):
        s = self.screen
        m = self.m
        s.fill(BG)
        pygame.draw.rect(s, (8, 12, 20), (0, 0, m.W, 50))
        pygame.draw.line(s, EDGE, (0, 50), (m.W, 50))
        head = self.med.render("CLIP EDITOR", True, ACC)
        s.blit(head, (16, 10))
        sub = self.small.render("kill-cam recordings saved by the game in clips/", True, DIM)
        s.blit(sub, (16 + head.get_width() + 14, 20))
        cur = self.current()
        if cur:
            path, data = cur
            tag = "HEADSHOT" if data.get("head") else "TAKEDOWN"
            tc = GOLD if data.get("head") else RED
            tg = self.font.render(tag, True, tc)
            s.blit(tg, (m.W - tg.get_width() - 16, 14))
            info = self.small.render("%s   %s   %s" % (
                os.path.basename(path), data.get("map", ""), data.get("weapon", "")),
                True, TEXT)
            s.blit(info, (m.W - info.get_width() - 16, 36))
        self._draw_list(s)
        pr = pygame.Rect(330, 58, m.W - 330 - 12, m.H - 58 - 134)
        if cur:
            path, data = cur
            st = self.settings_for(path)
            base = os.path.splitext(os.path.basename(path))[0]
            frame = self.cv.frame(data, base, self.t)
            draw_title(frame, st["title"], self.title_font)
            s.blit(pygame.transform.smoothscale(frame, (pr.w, pr.h)), pr.topleft)
        else:
            pygame.draw.rect(s, (4, 6, 12), pr)
            for i, line in enumerate((
                    "NO CLIPS YET",
                    "play a match - every kill is recorded automatically",
                    "check: console command  clip list")):
                f = self.med if i == 0 else self.font
                t = f.render(line, True, DIM if i else ACC)
                s.blit(t, (pr.centerx - t.get_width() // 2,
                           pr.centery - 40 + i * 34))
        pygame.draw.rect(s, EDGE, pr, 1)
        self._draw_bar(s)

    def _draw_list(self, s):
        px, py, pw = 12, 58, 300
        ph = self.m.H - 58 - 134
        pygame.draw.rect(s, PANEL, (px, py, pw, ph))
        pygame.draw.rect(s, EDGE, (px, py, pw, ph), 1)
        title = self.font.render("CLIPS (%d)" % len(self.entries), True, ACC)
        s.blit(title, (px + 10, py + 6))
        if not self.entries:
            tip = self.small.render("nothing saved yet", True, DIM)
            s.blit(tip, (px + 10, py + 34))
            return
        rows = (ph - 34) // 36
        first = max(0, min(self.sel - rows // 2, len(self.entries) - rows))
        for row, idx in enumerate(range(first, min(len(self.entries), first + rows))):
            path, data = self.entries[idx]
            y = py + 32 + row * 36
            if idx == self.sel:
                pygame.draw.rect(s, (24, 46, 66), (px + 4, y, pw - 8, 34))
                pygame.draw.rect(s, ACC, (px + 4, y, pw - 8, 34), 1)
            tag = "HEADSHOT" if data.get("head") else "TAKEDOWN"
            col = GOLD if data.get("head") else RED
            num = self.font.render("#%02d" % int(data.get("num", idx + 1)), True, TEXT)
            s.blit(num, (px + 10, y + 2))
            tg = self.small.render(tag, True, col)
            s.blit(tg, (px + 58, y + 6))
            try:
                when = datetime.fromtimestamp(float(data.get("created", 0)))
                stamp = when.strftime("%m-%d %H:%M")
            except (ValueError, OSError):
                stamp = ""
            tm = self.small.render(stamp, True, DIM)
            s.blit(tm, (px + pw - tm.get_width() - 10, y + 6))
            mapn = str(data.get("map", ""))
            wpn = str(data.get("weapon", ""))
            line = (mapn + "  //  " + wpn).strip(" /")
            mp = self.small.render(line[:34], True, (150, 170, 190))
            s.blit(mp, (px + 10, y + 18))

    def _draw_bar(self, s):
        m = self.m
        x0, x1, y = 344, m.W - 20, 612
        cur = self.current()
        total = self.total() or 1.0
        pygame.draw.rect(s, (36, 40, 52), (x0, y, x1 - x0, 8), border_radius=2)
        st = self.settings_for(cur[0]) if cur else None
        data = cur[1] if cur else {}
        if st:
            a = x0 + int((x1 - x0) * max(0.0, min(1.0, st["in"] / total)))
            b = x0 + int((x1 - x0) * max(0.0, min(1.0, st["out"] / total)))
            pygame.draw.rect(s, (30, 90, 115), (a, y, max(2, b - a), 8))
            rw = float(data.get("rw", 0.7))
            rwpl = rw + float(data.get("pl", 1.4))
            for mark in (rw, rwpl):
                if mark < total:
                    mx = x0 + int((x1 - x0) * mark / total)
                    pygame.draw.line(s, (80, 95, 120), (mx, y - 3), (mx, y + 11), 1)
            pygame.draw.line(s, GOLD, (a, y - 6), (a, y + 14), 2)
            pygame.draw.line(s, RED, (b, y - 6), (b, y + 14), 2)
            cxp = x0 + int((x1 - x0) * max(0.0, min(1.0, self.t / total)))
            pygame.draw.polygon(s, (255, 255, 255),
                                [(cxp, y - 2), (cxp - 6, y - 10), (cxp + 6, y - 10)])
            pygame.draw.line(s, (255, 255, 255), (cxp, y), (cxp, y + 8), 2)
        left = self.small.render("t %.2fs" % self.t, True, TEXT)
        s.blit(left, (x0, y + 14))
        span = (st["out"] - st["in"]) / st["rate"] if st else 0.0
        frames = max(1, int(round(span * FPS))) if st else 0
        right = self.small.render("%.1fx   %.2fs out   %d frames   %s" % (
            st["rate"] if st else 1.0, span, frames,
            "PLAY" if self.playing else "PAUSE"), True, TEXT)
        s.blit(right, (x1 - right.get_width(), y + 14))
        y2 = 646
        if self.title_input is not None:
            line = "TITLE: %s_" % self.title_input
            col = AMBER
            keys = "ENTER apply   ESC cancel"
        else:
            line = "IN %.2f   OUT %.2f   SPEED %.1fx   TITLE: %s" % (
                st["in"] if st else 0.0, st["out"] if st else 0.0,
                st["rate"] if st else 1.0,
                (st["title"] if st and st["title"] else "(none)"))
            col = TEXT
            keys = ("SPACE play   arrows step/seek   I/O trim   R reset   "
                    "1/2/3 speed   T title   E export   F folder   ESC quit")
        s.blit(self.font.render(line[:92], True, col), (330, y2))
        s.blit(self.small.render(keys, True, DIM), (330, y2 + 24))
        msg, until = self.msg
        if msg and self.m._v5_now() < until:
            s.blit(self.font.render(msg, True, GREEN if "exported" in msg else AMBER),
                   (330, y2 + 48))

    # ----- loop ------------------------------------------------------------- #
    def run(self):
        clock = pygame.time.Clock()
        while True:
            dt = clock.tick(60) / 1000.0
            for ev in pygame.event.get():
                if self.handle_event(ev) == "quit":
                    return
            self.update(dt)
            self.draw()
            pygame.display.flip()


def main():
    pygame.init()
    game_mod = load_game()
    editor = Editor(game_mod)
    editor.run()
    pygame.quit()


if __name__ == "__main__":
    main()
