#!/usr/bin/env bash
# Install tinytv-converter into a local venv and add an application-menu
# launcher. Run from anywhere; installs relative to this script's location.
#
# Usage:
#   ./install.sh             install CLI + GUI + menu entry
#   ./install.sh --desktop   also put a launcher icon on ~/Desktop
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

want_desktop_icon=false
[[ "${1:-}" == "--desktop" ]] && want_desktop_icon=true

command -v python3 >/dev/null || { echo "error: python3 not found" >&2; exit 1; }
command -v ffmpeg  >/dev/null || {
  echo "error: ffmpeg not found. Install it first, e.g.:" >&2
  echo "  sudo apt install ffmpeg        (Debian/Ubuntu/Mint)" >&2
  echo "  sudo dnf install ffmpeg        (Fedora)" >&2
  echo "  sudo pacman -S ffmpeg          (Arch)" >&2
  exit 1
}

echo "Creating virtualenv..."
python3 -m venv --system-site-packages .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -e .

# GUI needs PySide6; prefer the system package, fall back to pip.
if ! .venv/bin/python -c "import PySide6" 2>/dev/null; then
  echo "PySide6 not found system-wide, installing into the venv (this can take a minute)..."
  .venv/bin/pip install --quiet PySide6
fi

gui_bin="$PWD/.venv/bin/tinytv-converter-gui"

app_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$app_dir"
sed "s|@EXEC@|$gui_bin|" packaging/tinytv-converter.desktop.in \
  > "$app_dir/tinytv-converter.desktop"
chmod +x "$app_dir/tinytv-converter.desktop"
update-desktop-database "$app_dir" 2>/dev/null || true
echo "Installed menu entry: $app_dir/tinytv-converter.desktop"

if $want_desktop_icon && [[ -d "$HOME/Desktop" ]]; then
  cp "$app_dir/tinytv-converter.desktop" "$HOME/Desktop/tinytv-converter.desktop"
  chmod +x "$HOME/Desktop/tinytv-converter.desktop"
  # GNOME/Cinnamon require launchers to be marked trusted
  gio set "$HOME/Desktop/tinytv-converter.desktop" metadata::trusted true 2>/dev/null || true
  echo "Installed desktop icon: ~/Desktop/tinytv-converter.desktop"
fi

echo
echo "Done. Launch \"TinyTV Converter\" from your app menu, or use the CLI:"
echo "  $PWD/.venv/bin/tinytv-convert --help"
