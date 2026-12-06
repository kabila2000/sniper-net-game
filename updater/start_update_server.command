#!/bin/bash
set -e
cd "$(dirname "$0")/.."
exec python3 "updater/update_server.py"
