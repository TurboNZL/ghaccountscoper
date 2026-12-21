#!/bin/sh
# Installs GitHub Accounts into the application menu (KDE and other desktops).
set -eu
dest="$HOME/.local/share/gh-accounts"
apps="$HOME/.local/share/applications"

have_qt() {
    python3 -c 'import PySide6' 2>/dev/null || python3 -c 'import PyQt6' 2>/dev/null
}

# Package names for whichever package manager this system has.
if command -v apt-get >/dev/null; then
    install="apt-get install -y"; gh=gh; python=python3; qt=python3-pyqt6
elif command -v dnf >/dev/null; then
    install="dnf install -y"; gh=gh; python=python3; qt=python3-pyqt6
elif command -v pacman >/dev/null; then
    install="pacman -S --needed --noconfirm"; gh=github-cli; python=python; qt=python-pyqt6
elif command -v zypper >/dev/null; then
    install="zypper install -y"; gh=gh; python=python3; qt=python3-PyQt6
else
    install=; gh=gh; python=python3; qt=PyQt6
fi

missing=
command -v git >/dev/null || missing="$missing git"
command -v gh >/dev/null || missing="$missing $gh"
command -v python3 >/dev/null || missing="$missing $python"
have_qt || missing="$missing $qt"

if [ -n "$missing" ]; then
    echo "Missing dependencies:$missing"
    # Ask on the terminal: when piped from curl, stdin is this script.
    if [ -z "$install" ] || ! (: </dev/tty) 2>/dev/null; then
        echo "Install them, then run this again."
        exit 1
    fi
    printf 'Install them now with sudo? [y/N] '
    read -r answer </dev/tty
    case "$answer" in
        [Yy]*) sudo $install $missing </dev/null ;;
        *) echo "Nothing installed. Install them, then run this again."; exit 1 ;;
    esac
fi

# Run from a download of the repo, copy its files. Piped from curl, fetch them.
src=
case "$0" in
    *install.sh) src=$(cd "$(dirname "$0")" && pwd) ;;
esac
if [ -z "$src" ] || [ ! -f "$src/core.py" ]; then
    src=$(mktemp -d)
    trap 'rm -rf "$src"' EXIT
    for f in app.py core.py; do
        curl -fsSL "https://raw.githubusercontent.com/TurboNZL/ghaccountscoper/main/$f" -o "$src/$f"
    done
fi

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
