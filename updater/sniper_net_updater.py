"""SNIPER//NET launcher/updater for other devices.

Copy this file together with tmd_client.py and tmd_config.json next to
sniper_net-5.py, then run:
    python sniper_net_updater.py
It checks the publisher's update server; if the build differs it offers
U = install new version, L = launch current, Q = quit.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

try:
    import tmd_client
except ImportError:
    tmd_client = None

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "updater_config.json")
TMD_CONFIG_PATH = os.path.join(HERE, "tmd_config.json")
DEFAULT_CONFIG = {"server": "", "game_file": "sniper_net-5.py", "launch_args": []}
MAX_GAME_BYTES = 64 * 1024 * 1024
MAX_METADATA_BYTES = 256 * 1024


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    changed = False
    for k, v in DEFAULT_CONFIG.items():
        if k not in cfg:
            cfg[k] = v
            changed = True
    if changed:
        save_config(cfg)
    return cfg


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


def save_config(cfg):
    _atomic_write_json(CONFIG_PATH, cfg, indent=2)


def http_json(url, timeout=6):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        data = r.read(MAX_METADATA_BYTES + 1)
    if len(data) > MAX_METADATA_BYTES:
        raise ValueError("release metadata too large")
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("release metadata must be a JSON object")
    return payload


def http_bytes(url, timeout=60, max_bytes=MAX_GAME_BYTES):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("download too large")
    return data


def tmd_status():
    if tmd_client is None:
        return {"state": "not_configured", "label": "TMD NOT CONFIGURED",
                "servers": [], "active": None, "helper_installed": False}
    cfg = tmd_client.load_config(TMD_CONFIG_PATH)
    return tmd_client.ensure_helper(cfg, HERE)


def print_tmd_status(status):
    print("TMD: %s" % status.get("label", "TMD NOT CONFIGURED"))
    for row in status.get("servers", []):
        print("  %s %s%s" % (
            row.get("name", "TMD"), "ONLINE" if row.get("online") else "OFFLINE",
            (" %dms" % row["latency_ms"]) if row.get("latency_ms") is not None else ""))


def game_path_from(cfg):
    path = cfg.get("game_file") or DEFAULT_CONFIG["game_file"]
    if not os.path.isabs(path):
        local = os.path.join(HERE, path)
        parent = os.path.join(os.path.dirname(HERE), path)
        path = parent if not os.path.isfile(local) and os.path.isfile(parent) else local
    return path


def launch(game_path, extra_args):
    print("launching %s" % os.path.basename(game_path))
    subprocess.Popen([sys.executable, game_path] + list(extra_args or []),
                     cwd=os.path.dirname(game_path))


def ask_choice():
    while True:
        try:
            key = input("  [U] update now   [L] launch anyway   [Q] quit  > ").strip().lower()
        except EOFError:
            return "l"
        if key in ("u", "l", "q"):
            return key


def _atomic_copy_file(source_path, target_path):
    target_path = os.path.abspath(target_path)
    directory = os.path.dirname(target_path)
    os.makedirs(directory, exist_ok=True)
    fd, temp = tempfile.mkstemp(
        prefix="." + os.path.basename(target_path) + ".", suffix=".tmp",
        dir=directory)
    os.close(fd)
    try:
        shutil.copy2(source_path, temp)
        with open(temp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(temp, target_path)
    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def validate_release(release):
    if not isinstance(release, dict):
        raise ValueError("release metadata must be a JSON object")
    raw_version = release.get("version")
    if not isinstance(raw_version, str) or not raw_version.strip():
        raise ValueError("release version is missing")
    version = raw_version.strip()
    expected = str(release.get("sha256") or "").lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("release checksum is invalid")
    raw_size = release.get("size")
    if isinstance(raw_size, bool):
        raise ValueError("boolean release size")
    try:
        expected_size = int(raw_size)
    except (TypeError, ValueError):
        raise ValueError("release size is invalid")
    if expected_size < 1 or expected_size > MAX_GAME_BYTES:
        raise ValueError("release size is out of range")
    return version, expected, expected_size


def install_update(game_path, release, server):
    try:
        version, expected, expected_size = validate_release(release)
    except ValueError as e:
        print("invalid release metadata (%s) - keeping current version" % e)
        return False
    url = server.rstrip("/") + "/game.py"
    print("downloading %s ..." % url)
    try:
        data = http_bytes(url)
    except (OSError, ValueError) as e:
        print("download failed: %s" % e)
        return False
    if len(data) != expected_size:
        print("size mismatch (got %d, expected %s) - keeping current version"
              % (len(data), expected_size))
        return False
    if hashlib.sha256(data).hexdigest() != expected:
        print("checksum mismatch - keeping current version")
        return False

    game_path = os.path.abspath(game_path)
    directory = os.path.dirname(game_path)
    os.makedirs(directory, exist_ok=True)
    temp = None
    try:
        fd, temp = tempfile.mkstemp(
            prefix="." + os.path.basename(game_path) + ".", suffix=".download",
            dir=directory)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if os.path.isfile(game_path):
            os.chmod(temp, os.stat(game_path).st_mode & 0o777)
            backup_dir = os.path.join(directory, "backups",
                                      "auto-update-" + time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(backup_dir, exist_ok=True)
            backup_path = os.path.join(backup_dir, os.path.basename(game_path))
            index = 1
            while os.path.exists(backup_path):
                backup_path = os.path.join(
                    backup_dir, os.path.basename(game_path) + "-%d" % index)
                index += 1
            _atomic_copy_file(game_path, backup_path)
            print("old version backed up to %s" % backup_dir)
        else:
            os.chmod(temp, 0o644)
        os.replace(temp, game_path)
        temp = None
        print("installed v%s" % version)
        return True
    except OSError as e:
        print("install failed: %s - keeping current version" % e)
        return False
    finally:
        if temp is not None:
            try:
                os.unlink(temp)
            except OSError:
                pass


def main():
    ap = argparse.ArgumentParser(description="SNIPER//NET launcher + updater")
    ap.add_argument("--server", help="publisher URL, e.g. http://192.168.1.20:8080")
    ap.add_argument("--game", help="path to the game .py (default: next to this file)")
    ap.add_argument("--yes", action="store_true", help="install any update without asking")
    ap.add_argument("--check", action="store_true", help="report status and exit")
    ap.add_argument("--no-launch", action="store_true")
    ap.add_argument("--tmd-status", action="store_true",
                    help="probe configured TMD servers and report helper state")
    ap.add_argument("--tmd-install-helper", action="store_true",
                    help="install the configured helper after SHA-256 verification")
    args = ap.parse_args()

    if args.tmd_status or args.tmd_install_helper:
        if tmd_client is None:
            print("TMD NOT CONFIGURED")
            return 1
        cfg = tmd_client.load_config(TMD_CONFIG_PATH)
        if args.tmd_install_helper:
            result = tmd_client.install_helper(cfg, HERE)
            print(result["label"])
            if not result["ok"] and result.get("error"):
                print(result["error"])
            return 0 if result["ok"] else 1
        status = tmd_client.ensure_helper(cfg, HERE)
        print_tmd_status(status)
        return 0 if status.get("state") in ("online", "helper_active") else 1

    cfg = load_config()
    if args.server:
        cfg["server"] = args.server
        save_config(cfg)
    if not cfg.get("server"):
        status = tmd_status()
        print_tmd_status(status)
        active_url = str((status.get("active") or {}).get("update_url") or "")
        if active_url:
            cfg["server"] = active_url.rstrip("/")
            save_config(cfg)
        if args.check and not cfg.get("server"):
            return 0 if status.get("state") in ("online", "helper_active") else 1
        if not cfg.get("server"):
            try:
                url = input("publisher URL (like http://192.168.1.20:8080): ").strip()
            except EOFError:
                url = ""
            if url:
                cfg["server"] = url
                save_config(cfg)
    server = str(cfg.get("server") or "").rstrip("/")
    game = args.game or game_path_from(cfg)
    if not os.path.isfile(game):
        print("game file not found: %s" % game)
        return 2

    if not server:
        print("no update server set - launching as-is")
        if not args.check and not args.no_launch:
            launch(game, cfg.get("launch_args"))
        return 0

    local_sha = sha256_file(game)
    try:
        rel = http_json(server + "/version.json")
        version, expected, _ = validate_release(rel)
    except (OSError, ValueError) as e:
        print("update server unavailable or invalid (%s) - launching current version" % e)
        print_tmd_status(tmd_status())
        if not args.check and not args.no_launch:
            launch(game, cfg.get("launch_args"))
        return 0

    if expected == local_sha:
        print("SNIPER//NET is up to date (v%s)" % version)
        if not args.check and not args.no_launch:
            launch(game, cfg.get("launch_args"))
        return 0

    print("=" * 64)
    print("  GAME HAS BEEN UPDATED")
    print("  new version: v%s" % version)
    if rel.get("notes"):
        print("  notes: %s" % rel["notes"])
    print("=" * 64)
    if args.check:
        return 1

    choice = "u" if args.yes else ask_choice()
    if choice == "q":
        return 0
    if choice == "u":
        if not install_update(game, rel, server):
            print("update not installed")
        elif not args.no_launch:
            launch(game, cfg.get("launch_args"))
        return 0
    if not args.no_launch:
        launch(game, cfg.get("launch_args"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
