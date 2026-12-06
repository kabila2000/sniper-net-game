"""Configurable two-server TMD status and verified helper installation."""
import argparse
import copy
import hashlib
import json
import os
import tempfile
import time
import urllib.request

DEFAULT_CONFIG = {
    "enabled": False,
    "servers": [
        {"name": "TMD-1", "status_url": ""},
        {"name": "TMD-2", "status_url": ""},
    ],
    "timeout_seconds": 3,
    "auto_install_helper": False,
    "helper": {
        "filename": "sniper_net_helper.py",
        "url": "",
        "sha256": "",
        "install_subdir": "helper",
    },
}
MAX_HELPER_BYTES = 32 * 1024 * 1024


def load_config(path):
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return cfg
    if not isinstance(data, dict):
        return cfg
    for key in ("enabled", "auto_install_helper"):
        if isinstance(data.get(key), bool):
            cfg[key] = data[key]
    if isinstance(data.get("timeout_seconds"), (int, float)):
        cfg["timeout_seconds"] = max(0.5, min(15.0, float(data["timeout_seconds"])))
    if isinstance(data.get("servers"), list):
        servers = []
        for index, item in enumerate(data["servers"][:2]):
            if not isinstance(item, dict):
                continue
            servers.append({
                "name": str(item.get("name") or ("TMD-%d" % (index + 1)))[:40],
                "status_url": str(item.get("status_url") or "").strip(),
            })
        cfg["servers"] = servers or cfg["servers"]
    if isinstance(data.get("helper"), dict):
        for key in ("filename", "url", "sha256", "install_subdir"):
            if key in data["helper"]:
                cfg["helper"][key] = str(data["helper"][key] or "").strip()
    return cfg


def helper_path(cfg, base_dir):
    helper = cfg.get("helper", {})
    subdir = helper.get("install_subdir") or "helper"
    filename = helper.get("filename") or "sniper_net_helper.py"
    base = os.path.realpath(base_dir)
    path = os.path.realpath(os.path.join(base, subdir, filename))
    if os.path.commonpath([base, path]) != base:
        raise ValueError("helper path leaves the updater directory")
    return path


def verify_helper(cfg, path):
    expected = str(cfg.get("helper", {}).get("sha256") or "").lower()
    if not path or not os.path.isfile(path):
        return False, ""
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        return False, "helper checksum is not configured"
    try:
        if os.path.getsize(path) > MAX_HELPER_BYTES:
            return False, "helper payload too large"
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        return False, str(exc)
    if digest.hexdigest() != expected:
        return False, "helper checksum mismatch"
    return True, ""


def _online_payload(payload):
    if not isinstance(payload, dict):
        return False
    if payload.get("ok") is True or payload.get("online") is True:
        return True
    return str(payload.get("status", "")).lower() == "online"


def probe(cfg, base_dir):
    try:
        path = helper_path(cfg, base_dir)
    except ValueError:
        path = ""
    helper_ok, helper_error = verify_helper(cfg, path) if path else (False, "")
    result = {
        "state": "not_configured",
        "label": "TMD NOT CONFIGURED",
        "servers": [],
        "active": None,
        "helper_installed": helper_ok,
        "helper_verified": helper_ok,
        "helper_error": helper_error,
        "helper_path": path,
    }
    configured = [item for item in cfg.get("servers", [])
                  if item.get("status_url")]
    if not cfg.get("enabled") or not configured:
        return result
    timeout = float(cfg.get("timeout_seconds", 3))
    for item in configured:
        row = {"name": item["name"], "url": item["status_url"],
               "online": False, "latency_ms": None, "error": ""}
        started = time.monotonic()
        try:
            with urllib.request.urlopen(item["status_url"], timeout=timeout) as response:
                payload = json.loads(response.read(256 * 1024).decode("utf-8"))
                row["online"] = _online_payload(payload)
                if not row["online"]:
                    row["error"] = "status payload is not online"
                else:
                    row["latency_ms"] = int((time.monotonic() - started) * 1000)
                    row["version"] = str(payload.get("version") or "")
                    row["update_url"] = str(payload.get("update_url") or "")
                    row["lobby_url"] = str(payload.get("lobby_url") or "")
        except (OSError, ValueError, TypeError) as exc:
            row["error"] = str(exc)
        result["servers"].append(row)
        if row["online"] and result["active"] is None:
            result["active"] = row
    if result["active"] is not None:
        result["state"] = "online"
        result["label"] = "TMD ONLINE // " + result["active"]["name"]
    else:
        result["state"] = "offline"
        result["label"] = ("USING HELPER" if result["helper_installed"]
                           else "TMD OFFLINE // HELPER REQUIRED")
    return result


def install_helper(cfg, base_dir):
    helper = cfg.get("helper", {})
    url = helper.get("url", "")
    expected = helper.get("sha256", "").lower()
    if not url or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        return {"ok": False, "state": "helper_not_configured",
                "label": "HELPER NOT CONFIGURED", "path": ""}
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(MAX_HELPER_BYTES + 1)
    except OSError as exc:
        return {"ok": False, "state": "helper_download_failed",
                "label": "HELPER DOWNLOAD FAILED", "error": str(exc), "path": ""}
    if len(data) > MAX_HELPER_BYTES:
        return {"ok": False, "state": "helper_too_large",
                "label": "HELPER PAYLOAD TOO LARGE", "path": ""}
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        return {"ok": False, "state": "helper_checksum_failed",
                "label": "HELPER CHECKSUM MISMATCH", "path": ""}
    try:
        path = helper_path(cfg, base_dir)
    except ValueError as exc:
        return {"ok": False, "state": "helper_path_invalid",
                "label": "HELPER PATH INVALID", "error": str(exc), "path": ""}
    temporary = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix="." + os.path.basename(path) + ".", suffix=".download",
            dir=os.path.dirname(path))
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.isfile(path):
            os.chmod(temporary, os.stat(path).st_mode & 0o777)
        else:
            os.chmod(temporary, 0o644)
        os.replace(temporary, path)
        temporary = None
    except OSError as exc:
        return {"ok": False, "state": "helper_install_failed",
                "label": "HELPER INSTALL FAILED", "error": str(exc),
                "path": path}
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    return {"ok": True, "state": "helper_active", "label": "USING HELPER",
            "path": path, "sha256": actual, "size": len(data)}


def ensure_helper(cfg, base_dir, status=None):
    status = status or probe(cfg, base_dir)
    if status["state"] in ("online", "helper_active") or status["helper_installed"]:
        return status
    if not cfg.get("auto_install_helper"):
        if status["state"] == "offline":
            status["label"] = "TMD OFFLINE // HELPER REQUIRED"
        return status
    installed = install_helper(cfg, base_dir)
    if installed["ok"]:
        status["state"] = "helper_active"
        status["label"] = "USING HELPER"
        status["helper_installed"] = True
        status["helper_verified"] = True
        status["helper_error"] = ""
    else:
        status["label"] = installed["label"]
        status["helper_error"] = installed.get("error", "")
    return status


def main():
    parser = argparse.ArgumentParser(description="SNIPER//NET TMD status helper")
    parser.add_argument("command", nargs="?", default="status",
                        choices=("status", "install-helper"))
    parser.add_argument("--config", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "tmd_config.json"))
    args = parser.parse_args()
    cfg = load_config(args.config)
    base_dir = os.path.dirname(os.path.abspath(args.config))
    if args.command == "install-helper":
        result = install_helper(cfg, base_dir)
        print(result["label"])
        return 0 if result["ok"] else 1
    result = ensure_helper(cfg, base_dir)
    print(result["label"])
    for row in result["servers"]:
        print("  %s %s%s" % (
            row["name"], "ONLINE" if row["online"] else "OFFLINE",
            (" %dms" % row["latency_ms"]) if row["latency_ms"] is not None else ""))
    return 0 if result["state"] in ("online", "helper_active") else 1


if __name__ == "__main__":
    raise SystemExit(main())
