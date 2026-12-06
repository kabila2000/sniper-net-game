"""LAN update server for SNIPER//NET.

Publisher machine (this Mac):
    python3 update_server.py --publish "notes for this build"
    python3 update_server.py
Other devices run updater/sniper_net_updater.py next to their copy of the game.
"""
import argparse
import hashlib
import json
import os
import socket
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GAME_NAME = "sniper_net-5.py"
META_PATH = os.path.join(HERE, "version.json")
SITE_PATH = os.path.join(HERE, "release_site.html")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_meta():
    try:
        with open(META_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _atomic_write_json(path, data, indent=2):
    path = os.path.abspath(path)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, temp = tempfile.mkstemp(
        prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        if os.path.isfile(path):
            os.chmod(temp, os.stat(path).st_mode & 0o777)
        os.replace(temp, path)
    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def save_meta(meta):
    _atomic_write_json(META_PATH, meta, indent=2)


def publish(game_path, notes):
    meta = {"version": time.strftime("%Y.%m.%d-%H%M%S", time.localtime()),
            "sha256": sha256_file(game_path),
            "size": os.path.getsize(game_path),
            "published_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "notes": notes or ""}
    save_meta(meta)
    return meta


def build_release(game_path, release_paths=None):
    meta = load_meta()
    game_path = os.path.abspath(game_path)
    root = os.path.dirname(game_path)
    sha = sha256_file(game_path)
    version = meta.get("version", "")
    if meta.get("sha256") != sha or not version:
        version = time.strftime("%Y.%m.%d-%H%M%S",
                                time.localtime(os.path.getmtime(game_path)))
    paths = [game_path]
    for path in release_paths or []:
        path = os.path.abspath(path)
        if os.path.commonpath([root, path]) != root:
            continue
        if path not in paths and os.path.isfile(path):
            paths.append(path)
    files = []
    for path in paths:
        if not os.path.isfile(path):
            continue
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        files.append({"path": rel, "url": "/files/" + quote(rel, safe="/"),
                      "sha256": sha256_file(path), "size": os.path.getsize(path)})
    return {"name": GAME_NAME, "version": version, "sha256": sha,
            "size": os.path.getsize(game_path),
            "published_at": meta.get("published_at", ""),
            "notes": meta.get("notes", ""), "files": files}


def content_type(path):
    if path.endswith(".html"):
        return "text/html; charset=utf-8"
    if path.endswith(".json"):
        return "application/json; charset=utf-8"
    if path.endswith(".py"):
        return "text/x-python; charset=utf-8"
    return "application/octet-stream"


def make_handler(game_path, release_paths=None, site_path=None):
    game_path = os.path.abspath(game_path)
    release_paths = tuple(os.path.abspath(path) for path in (release_paths or []))
    site_path = os.path.abspath(site_path or SITE_PATH)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = unquote(urlsplit(self.path).path)
            try:
                if route in ("/", "/index.html"):
                    with open(site_path, "rb") as f:
                        self._send(f.read(), "text/html; charset=utf-8")
                elif route in ("/version.json", "/version", "/api/release",
                               "/manifest.json"):
                    release = build_release(game_path, release_paths)
                    self._send(json.dumps(release).encode("utf-8"),
                               "application/json; charset=utf-8")
                elif route in ("/game.py", "/download"):
                    with open(game_path, "rb") as f:
                        self._send(f.read(), content_type(game_path))
                elif route.startswith("/files/"):
                    rel = route[len("/files/"):]
                    release = build_release(game_path, release_paths)
                    item = next((row for row in release["files"]
                                 if row["path"] == rel), None)
                    if item is None:
                        self.send_error(404)
                        return
                    path = os.path.join(os.path.dirname(game_path), *rel.split("/"))
                    with open(path, "rb") as f:
                        self._send(f.read(), content_type(rel))
                else:
                    self.send_error(404)
            except OSError:
                self.send_error(500)

        def _send(self, body, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    return Handler


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="SNIPER//NET LAN update server")
    ap.add_argument("--game", default=os.path.join(ROOT, GAME_NAME))
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--publish", metavar="NOTES",
                    help="bump the published version and record release notes")
    args = ap.parse_args()
    if not os.path.isfile(args.game):
        sys.exit("game file not found: " + args.game)
    if args.publish is not None:
        meta = publish(args.game, args.publish)
        print("published v%s  sha256 %s..." % (meta["version"], meta["sha256"][:12]))
    rel = build_release(args.game)
    release_paths = [
        args.game,
        os.path.join(ROOT, "sniper_net_api.py"),
        os.path.join(ROOT, ".vscode", "tasks.json"),
        os.path.join(HERE, "release_site.html"),
        os.path.join(HERE, "vscode_update.py"),
        os.path.join(HERE, "update_server.py"),
        os.path.join(HERE, "sniper_net_updater.py"),
        os.path.join(HERE, "tmd_client.py"),
        os.path.join(HERE, "tmd_config.json"),
        os.path.join(HERE, "play_sniper_net.bat"),
        os.path.join(HERE, "start_update_server.command"),
    ]
    print("serving %s" % os.path.basename(args.game))
    print("version  v%s   %d bytes   sha256 %s..." % (
        rel["version"], rel["size"], rel["sha256"][:12]))
    print("dashboard: http://127.0.0.1:%d/" % args.port)
    print("other devices: http://%s:%d" % (lan_ip(), args.port))
    print("stop with Ctrl+C")
    server = ThreadingHTTPServer((args.bind, args.port),
                                 make_handler(args.game, release_paths))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nserver stopped")


if __name__ == "__main__":
    main()
