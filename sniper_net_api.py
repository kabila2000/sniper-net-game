#!/usr/bin/env python3
"""Local SNIPER//NET game API for external clients, including a 3D version.

Standalone (catalog + real accounts/save data, no live match bridge):
    python3 sniper_net_api.py --port 8765

Inside the running 2D game, open the console and run:
    api on          # starts the live bridge on 127.0.0.1:8765
    api status
    api off

Private endpoints require the token stored in api_token.txt:
    Authorization: Bearer <token>

Public endpoints:
    GET /api/v1/health
    GET /api/v1/catalog
    GET /api/v1/weapons/<id>
    GET /api/v1/maps/<index-or-name>
    GET /api/v1/patch-notes
    GET /api/v1/release
    GET /api/v1/tmd
    GET /api/v1/tmd?probe=1  (private; real two-server probe, never fabricated)

Private endpoints:
    GET /api/v1/accounts
    GET /api/v1/profile?name=ACCOUNT
    GET /api/v1/save
    GET /api/v1/live
    GET /api/v1/events       (Server-Sent Events live snapshots)
"""
import argparse
import hmac
import importlib.util
import json
import os
import secrets
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

API_VERSION = 1
DEFAULT_PORT = 8765
TOKEN_NAME = "api_token.txt"
GAME_NAME = "sniper_net-5.py"


def _json_bytes(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _read_json_object(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _color(value):
    if value is None:
        return None
    try:
        return [int(component) for component in value]
    except (TypeError, ValueError):
        return None


def _write_token(root, token):
    path = os.path.join(root, TOKEN_NAME)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def ensure_token(root):
    path = os.path.join(root, TOKEN_NAME)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            token = handle.read().strip()
        if token:
            return token
    except OSError:
        pass
    return _write_token(root, secrets.token_hex(32))


def rotate_token(root):
    return _write_token(root, secrets.token_hex(32))


def load_game_module(root):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame

    original_set_mode = pygame.display.set_mode
    pygame.display.set_mode = lambda size, flags=0, **kwargs: original_set_mode(
        size, flags & ~pygame.SCALED, **kwargs)
    path = os.path.join(root, GAME_NAME)
    spec = importlib.util.spec_from_file_location("sniper_net_api_catalog", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def build_catalog(module):
    weapons = []
    meta = getattr(module, "V6_GUN_META", {})
    for index, weapon in enumerate(getattr(module, "S3_WEAPONS", [])):
        info = meta.get(index, {})
        weapons.append({
            "index": index,
            "id": info.get("id", str(weapon.get("name", "")).lower().replace(" ", "_")),
            "name": weapon.get("name", ""),
            "category": info.get("cat", "primary"),
            "damage": weapon.get("damage"),
            "cooldown": weapon.get("cooldown"),
            "spread": weapon.get("spread"),
            "mag": weapon.get("mag"),
            "reserve": weapon.get("reserve"),
            "reload": weapon.get("reload"),
            "color": _color(weapon.get("color")),
            "ability": info.get("ability", ""),
        })
    melee = []
    melee_registry = getattr(module, "V6_MELEE", {})
    for key in getattr(module, "V6_MELEE_ORDER", list(melee_registry)):
        item = dict(melee_registry.get(key, {}))
        item["color"] = _color(item.get("color"))
        if isinstance(item.get("size"), (tuple, list)):
            item["size"] = list(item["size"])
        melee.append(item)
    utilities = []
    utility_registry = getattr(module, "V6_UTILS", {})
    for key in getattr(module, "V6_UTILITY_ORDER", list(utility_registry)):
        utilities.append(dict(utility_registry.get(key, {})))
    maps = []
    for index, item in enumerate(getattr(module, "MAPS", [])):
        maps.append({
            "index": index,
            "name": item.get("name", ""),
            "desc": item.get("desc", ""),
            "w": item.get("w"),
            "h": item.get("h"),
            "spawn": list(item.get("spawn", ())),
            "top": _color(item.get("top")),
            "bottom": _color(item.get("bottom")),
            "accent": _color(item.get("accent")),
            "buildings": [_color(row) for row in item.get("buildings", [])],
            "platforms": [list(row) for row in item.get("platforms", [])],
        })
    return {
        "api_version": API_VERSION,
        "build": getattr(module, "V7_BUILD", ""),
        "weapons": weapons,
        "melee": melee,
        "utilities": utilities,
        "maps": maps,
        "modes": [{"id": key, "name": label}
                  for key, label in getattr(module, "V7_MODES", [])],
        "perks": [{"id": key, "name": label}
                  for key, label in getattr(module, "V7_PERKS", [])],
        "ranks": [{"xp": xp, "name": name}
                  for xp, name in getattr(module, "S3_RANKS", [])],
        "loadout": {
            "slots": list(getattr(module, "V6_SLOT_NAMES", ())),
            "default": getattr(module, "V6_DEFAULT_LOADOUT", {}),
            "primary_order": getattr(module, "V6_PRIMARY_ORDER", []),
            "secondary_order": getattr(module, "V6_SECONDARY_ORDER", []),
            "melee_order": getattr(module, "V6_MELEE_ORDER", []),
            "utility_order": getattr(module, "V6_UTILITY_ORDER", []),
        },
    }


class ApiServer:
    def __init__(self, root, live_provider=None, game_module=None, token=None,
                 bind="127.0.0.1", port=DEFAULT_PORT):
        self.root = os.path.abspath(root)
        self.live_provider = live_provider
        self.module = game_module if game_module is not None else load_game_module(self.root)
        self.catalog = build_catalog(self.module)
        self.token = token or ensure_token(self.root)
        self.stop_event = threading.Event()
        self.server = ThreadingHTTPServer((bind, port), self._make_handler())
        self.server.daemon_threads = True
        self.server.block_on_close = False
        self.thread = None

    @property
    def address(self):
        return self.server.server_address

    def start(self):
        self.stop_event.clear()
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       name="sniper-net-api", daemon=True)
        self.thread.start()
        return self.address

    def stop(self):
        self.stop_event.set()
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.server.server_close()
        except Exception:
            pass
        if self.thread is not None:
            self.thread.join(timeout=2)
            self.thread = None

    def _accounts(self):
        path = os.path.join(self.root, "accounts.db")
        if not os.path.isfile(path):
            return [], ""
        uri = os.path.realpath(path).replace("\\", "/")
        if not uri.startswith("/"):
            uri = "/" + uri
        uri = "file:" + uri + "?mode=ro"
        try:
            connection = sqlite3.connect(uri, uri=True, timeout=5)
            try:
                rows = connection.execute(
                    "SELECT name, profile, created FROM accounts ORDER BY name").fetchall()
                last_row = connection.execute(
                    "SELECT value FROM meta WHERE key='last'").fetchone()
            finally:
                connection.close()
        except sqlite3.Error:
            return [], ""
        accounts = []
        for name, profile_json, created in rows:
            try:
                profile = json.loads(profile_json) if profile_json else {}
            except (TypeError, ValueError):
                profile = {}
            accounts.append({"name": name, "created": created,
                             "profile": profile if isinstance(profile, dict) else {}})
        return accounts, (last_row[0] if last_row else "")

    def _tmd_probe(self):
        updater_dir = os.path.join(self.root, "updater")
        path = os.path.join(updater_dir, "tmd_client.py")
        spec = importlib.util.spec_from_file_location("sniper_net_api_tmd", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cfg = module.load_config(os.path.join(updater_dir, "tmd_config.json"))
        return module.probe(cfg, updater_dir)

    def _live(self):
        if self.live_provider is None:
            return {"available": False, "reason": "game bridge is not running"}
        try:
            snapshot = self.live_provider()
        except Exception as exc:
            return {"available": False, "error": str(exc)}
        if not isinstance(snapshot, dict):
            return {"available": False, "error": "live provider returned a non-object"}
        return snapshot

    def _make_handler(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _cors(self):
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers",
                                 "Authorization, Content-Type, X-API-Token")
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")

            def _send_json(self, payload, status=200):
                body = _json_bytes(payload)
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self._cors()
                self.end_headers()
                self.wfile.write(body)

            def _authorized(self):
                header = self.headers.get("Authorization", "")
                token = ""
                if header.lower().startswith("bearer "):
                    token = header[7:].strip()
                if not token:
                    token = self.headers.get("X-API-Token", "").strip()
                return bool(token) and hmac.compare_digest(token, api.token)

            def _require_auth(self):
                if self._authorized():
                    return True
                self._send_json({"error": "unauthorized"}, 401)
                return False

            def do_OPTIONS(self):
                self.send_response(204)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                parts = urlsplit(self.path)
                route = unquote(parts.path)
                query = parse_qs(parts.query)
                try:
                    if route == "/":
                        self._send_json({
                            "name": "SNIPER//NET game API",
                            "api_version": API_VERSION,
                            "public": ["/api/v1/health", "/api/v1/catalog",
                                       "/api/v1/patch-notes", "/api/v1/release",
                                       "/api/v1/tmd"],
                            "private": ["/api/v1/accounts", "/api/v1/profile",
                                        "/api/v1/save", "/api/v1/live",
                                        "/api/v1/events"],
                        })
                    elif route == "/api/v1/health":
                        self._send_json({
                            "ok": True,
                            "api_version": API_VERSION,
                            "build": api.catalog.get("build", ""),
                            "time": time.time(),
                            "live": api.live_provider is not None,
                        })
                    elif route == "/api/v1/catalog":
                        self._send_json(api.catalog)
                    elif route.startswith("/api/v1/weapons/"):
                        weapon_id = route[len("/api/v1/weapons/"):]
                        row = next((w for w in api.catalog["weapons"]
                                    if w["id"] == weapon_id), None)
                        if row is None:
                            self._send_json({"error": "weapon not found"}, 404)
                        else:
                            self._send_json(row)
                    elif route.startswith("/api/v1/maps/"):
                        key = route[len("/api/v1/maps/"):]
                        row = next((m for m in api.catalog["maps"]
                                    if str(m["index"]) == key or m["name"] == key), None)
                        if row is None:
                            self._send_json({"error": "map not found"}, 404)
                        else:
                            self._send_json(row)
                    elif route == "/api/v1/patch-notes":
                        self._send_json({
                            "build": getattr(api.module, "V7_BUILD", ""),
                            "history": list(getattr(api.module, "V7_PATCH_HISTORY", ())),
                        })
                    elif route == "/api/v1/release":
                        meta = _read_json_object(os.path.join(
                            api.root, "updater", "version.json"))
                        self._send_json(meta or {})
                    elif route == "/api/v1/tmd":
                        config = _read_json_object(os.path.join(
                            api.root, "updater", "tmd_config.json"))
                        payload = {"configured": config is not None,
                                   "config": config or {},
                                   "probed": False}
                        if query.get("probe", [""])[0] == "1":
                            if not self._require_auth():
                                return
                            try:
                                status = api._tmd_probe()
                            except Exception as exc:
                                status = {"state": "probe_failed",
                                          "label": "TMD PROBE FAILED",
                                          "error": str(exc)}
                            payload["probed"] = True
                            payload["status"] = status
                        self._send_json(payload)
                    elif route == "/api/v1/accounts":
                        if not self._require_auth():
                            return
                        accounts, last = api._accounts()
                        self._send_json({"names": [row["name"] for row in accounts],
                                         "last": last})
                    elif route == "/api/v1/profile" or route.startswith("/api/v1/profile/"):
                        if not self._require_auth():
                            return
                        name = ""
                        if route.startswith("/api/v1/profile/"):
                            name = route[len("/api/v1/profile/"):]
                        elif query.get("name"):
                            name = query["name"][0]
                        accounts, last = api._accounts()
                        if not name:
                            name = last
                        row = next((item for item in accounts if item["name"] == name), None)
                        if row is None:
                            self._send_json({"error": "account not found"}, 404)
                            return
                        self._send_json({"name": row["name"], "created": row["created"],
                                         "profile": row["profile"]})
                    elif route == "/api/v1/save":
                        if not self._require_auth():
                            return
                        save = _read_json_object(os.path.join(api.root, "season3_save.json"))
                        if save is None:
                            self._send_json({"error": "save unavailable"}, 404)
                            return
                        self._send_json(save)
                    elif route == "/api/v1/live":
                        if not self._require_auth():
                            return
                        self._send_json(api._live())
                    elif route == "/api/v1/events":
                        if not self._require_auth():
                            return
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Connection", "keep-alive")
                        self._cors()
                        self.end_headers()
                        while not api.stop_event.is_set():
                            payload = _json_bytes(api._live())
                            self.wfile.write(b"data: " + payload + b"\n\n")
                            self.wfile.flush()
                            time.sleep(0.5)
                    else:
                        self._send_json({"error": "not found"}, 404)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except OSError:
                    try:
                        self._send_json({"error": "internal error"}, 500)
                    except OSError:
                        pass

            def log_message(self, fmt, *args):
                pass

        return Handler


def main():
    parser = argparse.ArgumentParser(description="SNIPER//NET local game API")
    parser.add_argument("--root", default=os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--token", help="override the api_token.txt value")
    args = parser.parse_args()
    server = ApiServer(args.root, token=args.token, bind=args.bind, port=args.port)
    host, port = server.start()
    print("SNIPER//NET API listening on http://%s:%d" % (host, port))
    print("token file: %s" % os.path.join(server.root, TOKEN_NAME))
    print("private endpoints require Authorization: Bearer <token>")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()
        print("API stopped")


if __name__ == "__main__":
    main()