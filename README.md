# GitHub Accounts

Choose which `gh` account each folder uses.

## Install

<sub>Missing dependencies can optionally be installed automatically; the installer asks first.</sub>

**Linux (KDE)**

```sh
curl -fsSL https://raw.githubusercontent.com/TurboNZL/ghaccountscoper/main/install.sh | sh
```

**Windows 11** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/TurboNZL/ghaccountscoper/main/install.ps1 | iex
```

From a download of this repo, run `./install.sh` or double-click `install.bat` instead.
Accounts and folder rules are per computer. Run the same command again to update.

## Use

1. **Accounts** tab: add each GitHub account. For folders without a rule, tick **Default login**
   (who pushes and pulls) and **Commit identity** (whose name is on commits).
   **Add identity** saves a name and email that isn't a GitHub account.
2. **Folders** tab: *Add folder*, pick the account, save. Put your repos inside that folder.
3. Tick **gh command** on a folder if `gh pr create` and friends should follow it too (requires new terminal).

## What it changes

- Adds a marked block at the end of `~/.gitconfig` (original kept as `.gitconfig.before-gh-accounts`).
- Stores rules in `~/.config/gh-accounts` (Windows: `%APPDATA%\gh-accounts`).
- While any folder has **gh command** ticked, adds a `gh` function to your shell startup file or PowerShell profile.
- Tokens stay in gh's own storage.

## Limits

- A repo's own `.git/config` settings still override a folder rule.
- In scoped folders, `git@github.com:` remotes are sent over HTTPS so the right token is used.
- The `gh` hook works in terminals you type in, not in scripts or editor buttons.

## Uninstall

Remove all folder rules, then delete the app folder
(`~/.local/share/gh-accounts` and `~/.local/share/applications/gh-accounts.desktop`;
on Windows `%LOCALAPPDATA%\gh-accounts` and the Start menu shortcut).

## Test

`python3 test_core.py`

## License

[MIT](LICENSE)
