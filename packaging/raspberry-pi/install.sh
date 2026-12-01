#!/usr/bin/env bash
# Install dwarfAlp as a headless systemd service on Raspberry Pi OS (Trixie, 64-bit).
#
#   ./packaging/raspberry-pi/install.sh              install or update, then start
#   ./packaging/raspberry-pi/install.sh --no-start   install without starting
#   ./packaging/raspberry-pi/install.sh --uninstall  stop and remove the service
#
# Run it as your normal user from a checkout of the repository; it uses sudo for
# the system steps. The Windows GUI (PySide6) is not installed.
set -euo pipefail

SERVICE_NAME=dwarfalp
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
SERVICE_USER="$(id -un)"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/dwarfalp"
CONFIG="$CONFIG_DIR/settings.yaml"
UNIT_PATH="/etc/systemd/system/$SERVICE_NAME.service"
START=1

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

uninstall() {
    info "Stopping and removing the $SERVICE_NAME service"
    sudo systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
    sudo rm -f "$UNIT_PATH"
    sudo systemctl daemon-reload
    info "Removed. $REPO_DIR and $CONFIG_DIR were left in place; delete them by hand if wanted."
}

for arg in "$@"; do
    case "$arg" in
        --no-start) START=0 ;;
        --uninstall) uninstall; exit 0 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        *) die "unknown option: $arg" ;;
    esac
done

[ "$(id -u)" -ne 0 ] || die "run this as your normal user, not with sudo; it asks for sudo when needed"
[ -f "$REPO_DIR/pyproject.toml" ] && [ -f "$REPO_DIR/uv.lock" ] \
    || die "run this script from inside a dwarfAlp checkout"

# The paths go into the systemd unit through sed, which does not quote them.
case "$REPO_DIR$CONFIG" in
    *[[:space:]\|\&\\]*) die "the repository and settings paths must not contain spaces, |, & or \\" ;;
esac

arch="$(uname -m)"
[ "$arch" = "aarch64" ] || warn "expected a 64-bit Raspberry Pi OS (aarch64), found $arch"
if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    [ "${VERSION_CODENAME:-}" = "trixie" ] \
        || warn "tested target is Raspberry Pi OS Trixie; found ${PRETTY_NAME:-unknown}"
fi

command -v curl >/dev/null || die "curl is required: sudo apt-get install -y curl"

PYTHON=/usr/bin/python3
[ -x "$PYTHON" ] || die "$PYTHON not found"
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
    || die "Python 3.10 or newer is required"

# uv installs the exact dependency versions from uv.lock.
UV="$(command -v uv || true)"
[ -n "$UV" ] || { [ -x "$HOME/.local/bin/uv" ] && UV="$HOME/.local/bin/uv"; }
if [ -z "$UV" ]; then
    info "Installing uv (Python package manager) with pipx"
    sudo apt-get update
    sudo apt-get install -y pipx
    pipx install uv
    UV="$HOME/.local/bin/uv"
fi
[ -x "$UV" ] || die "uv was not found after installing it"

info "Installing dwarfAlp and its dependencies into $REPO_DIR/.venv"
cd "$REPO_DIR"
UV_PYTHON_DOWNLOADS=never "$UV" sync --locked --python "$PYTHON" \
    --no-install-package pyside6 \
    --no-install-package pyside6-essentials \
    --no-install-package pyside6-addons \
    --no-install-package shiboken6
"$REPO_DIR/.venv/bin/dwarf-alpaca" --version

mkdir -p "$CONFIG_DIR"
if [ -f "$CONFIG" ]; then
    info "Keeping existing settings: $CONFIG"
else
    cp "$SCRIPT_DIR/settings.example.yaml" "$CONFIG"
    info "Created settings: $CONFIG (edit the model, address and site)"
fi

# BLE provisioning goes through BlueZ, which requires the bluetooth group.
if getent group bluetooth >/dev/null \
    && ! id -nG "$SERVICE_USER" | tr ' ' '\n' | grep -qx bluetooth; then
    info "Adding $SERVICE_USER to the bluetooth group (log out and in to use BLE provisioning)"
    sudo usermod -aG bluetooth "$SERVICE_USER"
fi

info "Writing $UNIT_PATH"
sed -e "s|@USER@|$SERVICE_USER|g" \
    -e "s|@REPO_DIR@|$REPO_DIR|g" \
    -e "s|@CONFIG@|$CONFIG|g" \
    "$SCRIPT_DIR/dwarfalp.service.in" | sudo tee "$UNIT_PATH" >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME" >/dev/null

if [ "$START" -eq 1 ]; then
    sudo systemctl restart "$SERVICE_NAME"
    port="$(sed -n 's/^http_port:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$CONFIG" | tail -n 1)"
    port="${port:-11111}"
    url="http://127.0.0.1:$port/management/v1/configureddevices"
    info "Waiting for the Alpaca server to answer on port $port"
    answered=0
    for _ in $(seq 30); do
        if curl -fsS -o /dev/null "$url" 2>/dev/null; then
            answered=1
            break
        fi
        systemctl is-active --quiet "$SERVICE_NAME" || break
        sleep 1
    done
    if [ "$answered" -eq 1 ]; then
        info "dwarfAlp is running on port $port (Alpaca discovery on UDP 32227)"
    elif systemctl is-active --quiet "$SERVICE_NAME"; then
        warn "the service is running but $url did not answer within 30 s"
        warn "if http_host is not 0.0.0.0 or 127.0.0.1 this is expected; else see: journalctl -u $SERVICE_NAME -n 50"
    else
        warn "the service did not stay running; see: journalctl -u $SERVICE_NAME -n 50"
        exit 1
    fi
else
    info "Installed but not started. Start with: sudo systemctl start $SERVICE_NAME"
fi

cat <<NEXT

Next steps:
  1. Edit $CONFIG
  2. sudo systemctl restart $SERVICE_NAME
  3. In PINS / Touch 'N' Stars, scan for Alpaca devices, or add host 127.0.0.1 port 11111.
  Logs: journalctl -u $SERVICE_NAME -f
NEXT
