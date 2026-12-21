#!/bin/sh
# Installs GitHub Accounts into the application menu (KDE and other desktops).
set -eu
src=$(cd "$(dirname "$0")" && pwd)
dest="$HOME/.local/share/gh-accounts"
apps="$HOME/.local/share/applications"

command -v gh >/dev/null || { echo "Install GitHub CLI first: sudo apt install gh"; exit 1; }
python3 -c 'import PySide6' 2>/dev/null || python3 -c 'import PyQt6' 2>/dev/null ||
    { echo "Install Qt for Python first: sudo apt install python3-pyqt6"; exit 1; }

mkdir -p "$dest" "$apps"
cp "$src/app.py" "$src/core.py" "$dest/"
cat > "$apps/gh-accounts.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=GitHub Accounts
Comment=Manage gh accounts and which folders use them
Exec=$(command -v python3) "$dest/app.py"
Icon=system-users
Categories=Development;
Keywords=git;gh;github;credentials;
EOF
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
echo "Installed. Look for 'GitHub Accounts' in your application menu."
