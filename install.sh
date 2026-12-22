#!/bin/bash
# Build a local app that Lumo starts on demand. No login service is installed.
umask 077
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd -P)"
PY="$DIR/.venv/bin/python"
LABEL="io.github.revelcode.lumo-reminders-mcp"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
if [ "$(uname -s)" != Darwin ]; then echo "Apple Reminders requires macOS." >&2; exit 1; fi
case "${1:-}" in
    --check) CHECK=1 ;;
    --login) CHECK=0; echo "Login startup is retired. Lumo starts the helper automatically." ;;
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
    "$PY" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
fi
"$PY" -m pip --disable-pip-version-check --no-cache-dir check
"$PY" - <<'PY'
import asyncio, local_transport, reminders_mcp, bridge_stdio
assert {t.name for t in asyncio.run(reminders_mcp.mcp.list_tools())} == local_transport.TOOLS
print(f"OK: {len(local_transport.TOOLS)} Reminders tools.")
PY

APP="Reminders Helper.app"
RES="$APP/Contents/Resources"
sources=(compact_results.py reminders_mcp.py due_dates.py local_transport.py organization.py planning.py helper_session.py)
fingerprint() {
    "$PY" -I -B -c 'import sys; print(sys.version, sys.base_prefix)' | /usr/bin/shasum -a 256
    /usr/bin/shasum -a 256 helper_main.m helper_info.plist.in requirements.txt "${sources[@]}"
}
is_current() {
    test -f "$RES/source.sha256" && fingerprint | cmp -s - "$RES/source.sha256" &&
        "$PY" -E -s -B -c 'import bridge_stdio; bridge_stdio.verify()'
}
build() {
    if [[ -L "$APP" || (-e "$APP" && ! -f "$APP/Contents/MacOS/RemindersHelper") ]]; then
        echo "Unexpected helper at the installation path. Preserved it for review." >&2
        exit 1
    fi
    tmp="$(mktemp -d "$DIR/.build-XXXXXXXX")"
    trap 'rm -rf "$tmp"' EXIT
    app="$tmp/$APP"
    mkdir -p "$app/Contents/"{MacOS,Resources}
    cp helper_info.plist.in "$app/Contents/Info.plist"
    /usr/bin/plutil -lint "$app/Contents/Info.plist"
    cp "${sources[@]}" "$app/Contents/Resources/"
    fingerprint > "$app/Contents/Resources/source.sha256"
    headers="$("$PY" -I -B -c 'import sysconfig; print(sysconfig.get_path("include"))')"
    pylib="$("$PY" -I -B -c 'import sys, pathlib; print(pathlib.Path(sys.base_prefix)/"Python")')"
    [[ -f "$pylib" && -f "$headers/Python.h" ]] || { echo "Install Python 3.12 with its macOS framework." >&2; exit 1; }
    /usr/bin/xcrun clang -fobjc-arc -Os -I"$headers" helper_main.m -framework Foundation "$pylib" -o "$app/Contents/MacOS/RemindersHelper"
    /usr/bin/codesign --force --sign - "$app"
    /usr/bin/codesign --verify --strict "$app"
    if [[ -d "$APP" ]]; then
        /usr/bin/codesign --verify --strict "$APP" || { echo "Preserved a modified helper. Move it aside and rerun." >&2; exit 1; }
        if [[ "$(/usr/bin/plutil -extract CFBundleIdentifier raw -o - "$APP/Contents/Info.plist")" != io.github.revelcode.lumo-reminders.helper ]]; then
            echo "Preserved an unrelated app. Move it aside and rerun." >&2
            exit 1
        fi
        mv "$APP" "$tmp/previous.app"
    fi
    if ! mv "$app" "$APP" || ! is_current; then
        if [[ -d "$APP" ]]; then mv "$APP" "$tmp/failed.app"; fi
        if [[ -d "$tmp/previous.app" ]]; then mv "$tmp/previous.app" "$APP"; fi
        exit 1
    fi
}
if ! is_current; then
    if [[ "$CHECK" == 1 ]]; then echo "Helper missing or out of date. Run bash install.sh." >&2; exit 1; fi
    build
fi
echo "OK: Reminders Helper verified."
if [[ "$CHECK" == 1 ]]; then exit 0; fi

# Retire only an exact match for the login item installed by the previous release.
if [[ -e "$AGENT" || -L "$AGENT" ]]; then
    "$PY" -I -B - "$AGENT" "$DIR/start.command" "$LABEL" <<'PY'
import os, plistlib, subprocess, sys
from pathlib import Path
agent = Path(sys.argv[1])
old = {"Label": sys.argv[3], "ProgramArguments": ["/usr/bin/open", "-a", "Terminal", sys.argv[2]], "RunAtLoad": True}
if agent.is_symlink() or not agent.is_file() or agent.stat().st_uid != os.getuid() or plistlib.loads(agent.read_bytes()) != old:
    print("Preserved a different login item. Review it if Terminal still opens at login.")
else:
    subprocess.run(["/bin/launchctl", "bootout", "gui/" + str(os.getuid()), str(agent)], capture_output=True, timeout=10)
    if not agent.is_symlink() and plistlib.loads(agent.read_bytes()) == old:
        agent.unlink()
        print("Retired the old Terminal login item. You can close its previous window.")
PY
fi
printf '\nLumo Desktop · Local (command)\nCommand    %s\nArgument   %s\n\n' "$PY" "$DIR/bridge_stdio.py"
echo "Reconnect in Lumo. Allow Reminders Helper when asked. You can close Terminal."
