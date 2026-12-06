import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
DEFAULT_WORKSPACE = HERE.parent
CONFIG_PATH = HERE / "updater_config.json"
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_METADATA_BYTES = 256 * 1024
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def default_server():
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(cfg.get("server") or "").strip()


def validate_server(value):
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("server must be an http or https URL")
    if parsed.username or parsed.password:
        raise ValueError("server URL must not contain credentials")
    return value.rstrip("/")


def fetch_json(server, route):
    url = urllib.parse.urljoin(server + "/", route)
    with urllib.request.urlopen(url, timeout=10) as response:
        data = response.read(MAX_METADATA_BYTES + 1)
    if len(data) > MAX_METADATA_BYTES:
        raise ValueError("release metadata too large")
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("release metadata must be a JSON object")
    return payload


def load_release(server):
    try:
        release = fetch_json(server, "/api/release")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        release = fetch_json(server, "/version.json")
        release["files"] = [{"path": "sniper_net-5.py", "url": "/game.py",
                             "sha256": release.get("sha256"),
                             "size": release.get("size")}]
    if not isinstance(release, dict) or not release.get("version"):
        raise ValueError("release metadata is missing a version")
    files = release.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("release manifest contains no files")
    release["files"] = files
    return release


def safe_relative_path(value):
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError("unsafe file path in manifest")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("unsafe file path in manifest")
    return path


def validate_file(row, server):
    if not isinstance(row, dict):
        raise ValueError("invalid file entry in manifest")
    rel = safe_relative_path(row.get("path"))
    expected_sha = str(row.get("sha256") or "").lower()
    if not SHA256_RE.fullmatch(expected_sha):
        raise ValueError("invalid SHA-256 for " + rel.as_posix())
    try:
        expected_size = int(row.get("size"))
    except (TypeError, ValueError):
        raise ValueError("invalid size for " + rel.as_posix())
    if expected_size < 0 or expected_size > MAX_FILE_BYTES:
        raise ValueError("invalid size for " + rel.as_posix())
    url = urllib.parse.urljoin(server + "/", str(row.get("url") or ""))
    parsed = urllib.parse.urlsplit(url)
    base = urllib.parse.urlsplit(server)
    if (parsed.scheme, parsed.netloc) != (base.scheme, base.netloc):
        raise ValueError("file URL leaves the release server: " + rel.as_posix())
    if not parsed.path.startswith("/files/") and parsed.path != "/game.py":
        raise ValueError("unsupported file URL: " + rel.as_posix())
    return {"path": rel, "sha256": expected_sha, "size": expected_size, "url": url}


def workspace_target(workspace, rel):
    target = workspace.joinpath(*rel.parts)
    resolved = target.resolve()
    if resolved != workspace and workspace not in resolved.parents:
        raise ValueError("file path leaves the workspace: " + rel.as_posix())
    return target


def download_file(item):
    with urllib.request.urlopen(item["url"], timeout=30) as response:
        data = response.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("download too large: " + item["path"].as_posix())
    if len(data) != item["size"]:
        raise ValueError("size mismatch: " + item["path"].as_posix())
    if sha256_bytes(data) != item["sha256"]:
        raise ValueError("checksum mismatch: " + item["path"].as_posix())
    return data


def local_state(workspace, files):
    changes = []
    for item in files:
        target = workspace_target(workspace, item["path"])
        if not target.is_file():
            changes.append((item, target, "missing"))
        elif target.stat().st_size != item["size"]:
            changes.append((item, target, "different"))
        elif sha256_file(target) != item["sha256"]:
            changes.append((item, target, "different"))
    return changes


def _atomic_copy_file(source_path, target_path):
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(
        prefix="." + target_path.name + ".", suffix=".tmp",
        dir=str(target_path.parent))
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


def _stage_file(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(
        prefix="." + target.name + ".", suffix=".vscode-download",
        dir=str(target.parent))
    temp = Path(temp)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if target.is_file():
            os.chmod(temp, target.stat().st_mode & 0o777)
        else:
            os.chmod(temp, 0o644)
        return temp
    except Exception:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def install_release(workspace, release, files):
    payloads = [(item, workspace_target(workspace, item["path"]),
                 download_file(item)) for item in files]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = workspace / "backups" / ("vscode-update-" + stamp)
    suffix = 1
    while backup_dir.exists():
        backup_dir = workspace / "backups" / ("vscode-update-%s-%d" % (stamp, suffix))
        suffix += 1
    backup_dir.mkdir(parents=True, exist_ok=False)
    replaced = []
    staged = []
    try:
        for item, target, data in payloads:
            if target.is_file():
                backup = backup_dir.joinpath(*item["path"].parts)
                _atomic_copy_file(target, backup)
            staged.append((item, target, _stage_file(target, data)))
        for item, target, temp in staged:
            os.replace(temp, target)
            replaced.append((item, target))
    except Exception as error:
        rollback_errors = []
        for item, target in reversed(replaced):
            backup = backup_dir.joinpath(*item["path"].parts)
            try:
                if backup.is_file():
                    _atomic_copy_file(backup, target)
                elif target.exists():
                    target.unlink()
            except OSError as rollback_error:
                rollback_errors.append("%s: %s" % (item["path"].as_posix(),
                                                   rollback_error))
        if rollback_errors:
            raise OSError("install rollback failed: " + "; ".join(rollback_errors)) from error
        raise
    finally:
        for _, _, temp in staged:
            try:
                temp.unlink()
            except OSError:
                pass
    print("installed v%s" % release["version"])
    print("backup: %s" % backup_dir)
    for item, _, _ in payloads:
        print("  verified %s (%d bytes)" % (item["path"].as_posix(), item["size"]))


def main():
    parser = argparse.ArgumentParser(description="SNIPER//NET verified VS Code updater")
    parser.add_argument("--server", default=default_server(),
                        help="publisher URL, e.g. http://192.168.1.20:8080")
    parser.add_argument("--workspace", default=str(DEFAULT_WORKSPACE))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--install", action="store_true")
    args = parser.parse_args()

    try:
        server = validate_server(args.server)
        workspace = Path(args.workspace).resolve()
        if not workspace.is_dir():
            raise ValueError("workspace directory not found")
        release = load_release(server)
        files = [validate_file(row, server) for row in release["files"]]
        changes = local_state(workspace, files)
        if args.check:
            if not changes:
                print("SNIPER//NET workspace is up to date (v%s)" % release["version"])
                return 0
            print("UPDATE AVAILABLE // v%s" % release["version"])
            if release.get("notes"):
                print(release["notes"])
            for _, target, state in changes:
                print("  %s %s" % (state, target.relative_to(workspace)))
            return 1
        if not changes:
            print("SNIPER//NET workspace is up to date (v%s)" % release["version"])
            return 0
        install_release(workspace, release, files)
        return 0
    except (OSError, ValueError, urllib.error.URLError) as error:
        print("UPDATE FAILED: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
