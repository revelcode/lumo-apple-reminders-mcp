#!/bin/bash
# Install in this directory. Only --login enables automatic startup.
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd -P)"
PY="$DIR/.venv/bin/python"
LABEL="io.github.revelcode.lumo-reminders-mcp"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
if [ "$(uname -s)" != Darwin ]; then echo "Apple Reminders requires macOS." >&2; exit 1; fi
LOGIN=0
case "${1:-}" in
    --check) CHECK=1 ;;
    --login) CHECK=0; LOGIN=1 ;;
    "") CHECK=0 ;;
    *) echo "Usage: bash install.sh [--check|--login]" >&2; exit 2 ;;
esac

if [ ! -x "$PY" ]; then
    if [ "$CHECK" = 1 ] || [ -e .venv ]; then
        echo "Missing or broken .venv. Preserve any existing environment and check Homebrew Python 3.12." >&2
        exit 1
    fi
    BASE="${PYTHON_BIN:-$(command -v python3.12 || true)}"
    if [ -z "$BASE" ]; then
        for candidate in /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12; do
            if [ -x "$candidate" ]; then BASE="$candidate"; break; fi
        done
    fi
    if [ ! -x "$BASE" ]; then
        echo "Install Python 3.12 or provide PYTHON_BIN=/path/to/python3.12." >&2
        exit 1
    fi
    "$BASE" -m venv .venv
fi

"$PY" -c 'import sys; assert sys.prefix != sys.base_prefix and sys.version_info >= (3,11), "Use a Python 3.11+ virtual environment"'
versions_ok() {
    "$PY" - <<'PY'
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
for line in Path("requirements.txt").read_text().splitlines():
    name, expected = line.split("==")
    try:
        if version(name) != expected:
            raise SystemExit(1)
    except PackageNotFoundError:
        raise SystemExit(1)
PY
}
if ! versions_ok; then
    if [ "$CHECK" = 1 ]; then echo "Dependency mismatch. Check requirements.txt." >&2; exit 1; fi
    "$PY" -m pip install --disable-pip-version-check -r requirements.txt
fi
"$PY" -m pip --disable-pip-version-check --no-cache-dir check
"$PY" - <<'PY'
import asyncio, local_transport, reminders_mcp, bridge_stdio, serve_http
assert {t.name for t in asyncio.run(reminders_mcp.mcp.list_tools())} == local_transport.TOOLS
print(f"OK: server, bridge and {len(local_transport.TOOLS)} tools loaded.")
PY
if [ "$CHECK" = 1 ]; then
    test -x start.command
    if [ -e "$AGENT" ]; then /usr/bin/plutil -lint "$AGENT"; fi
    exit 0
fi
chmod +x start.command
printf '\nLumo Desktop · Local (stdio)\nCommand    %s\nArgument   %s\n\n' "$PY" "$DIR/bridge_stdio.py"
if [ "$LOGIN" = 0 ]; then
    echo "To start now, run bash start.command and leave Terminal open."
    echo "For optional login startup, run bash install.sh --login instead."
    exit 0
fi
mkdir -p "$(dirname "$AGENT")"
"$PY" - "$AGENT" "$DIR/start.command" "$LABEL" <<'PY'
import plistlib, sys
from pathlib import Path
dest = Path(sys.argv[1])
cfg = {"Label":sys.argv[3], "ProgramArguments":["/usr/bin/open", "-a", "Terminal", sys.argv[2]], "RunAtLoad":True}
if dest.exists():
    if plistlib.loads(dest.read_bytes()) != cfg:
        raise SystemExit(f"Different startup configuration at {dest}. Preserved it for review.")
else:
    with dest.open("xb") as file:
        plistlib.dump(cfg, file)
PY
/usr/bin/plutil -lint "$AGENT"
if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    if ! "$PY" bridge_stdio.py --check >/dev/null 2>&1; then
        launchctl kickstart "$DOMAIN/$LABEL"
    fi
else
    # RunAtLoad starts the Terminal command once. Do not also call open.
    launchctl bootstrap "$DOMAIN" "$AGENT"
fi
for attempt in {1..30}; do
    if [ -f .reminders-token ] && "$PY" bridge_stdio.py --check 2>/dev/null; then exit 0; fi
    sleep 0.5
done
echo "Check Terminal for startup errors." >&2
"$PY" bridge_stdio.py --check
