# GitHub Accounts

Choose which `gh` account each folder uses.

## Install

- **Linux (KDE):** `./install.sh`
- **Windows 11:** copy this folder over and double-click `install.bat`.
  Accounts and folder rules are per computer, so add them again there.

## Use

1. **Accounts** tab: add each GitHub account. The default account is used anywhere without a rule.
2. **Folders** tab: *Add folder*, pick the account, save. Put your repos inside that folder.
3. Tick the `gh` checkbox if you want `gh pr create` and friends to follow the folders as well.

## What it changes

- Adds a marked block at the end of `~/.gitconfig` (original kept as `.gitconfig.before-gh-accounts`).
- Stores rules in `~/.config/gh-accounts` (Windows: `%APPDATA%\gh-accounts`).
- With the checkbox ticked, adds a `gh` function to your shell startup file or PowerShell profile.
- Tokens stay in gh's own storage.

## Limits

- A repo's own `.git/config` settings still override a folder rule.
- In scoped folders, `git@github.com:` remotes are sent over HTTPS so the right token is used.
- The `gh` hook works in terminals you type in, not in scripts or editor buttons.

## Uninstall

Remove all folder rules and untick the checkbox, then delete the app folder
(`~/.local/share/gh-accounts` and `~/.local/share/applications/gh-accounts.desktop`;
on Windows `%LOCALAPPDATA%\gh-accounts` and the Start menu shortcut).

## Test

`python3 test_core.py`
