"""Folder -> GitHub account rules. No GUI code here.

Command line:  python core.py token <folder>
prints the token for the account that folder is scoped to (nothing if unscoped).
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
HOST = "github.com"
BEGIN = "# >>> gh-accounts >>>"
END = "# <<< gh-accounts <<<"
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


def home():
    return Path(os.environ.get("HOME") or Path.home())


def config_dir():
    if os.environ.get("GH_ACCOUNTS_DIR"):
        return Path(os.environ["GH_ACCOUNTS_DIR"])
    if WINDOWS:
        return Path(os.environ["APPDATA"]) / "gh-accounts"
    return home() / ".config" / "gh-accounts"


def gitconfig_path():
    return Path(os.environ.get("GIT_CONFIG_GLOBAL") or home() / ".gitconfig")


def gh_path():
    found = shutil.which("gh")
    if not found and WINDOWS:
        guess = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "GitHub CLI" / "gh.exe"
        found = str(guess) if guess.exists() else None
    if not found:
        raise RuntimeError("GitHub CLI (gh) is not installed.")
    return found


def run_gh(*args, token=None):
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    if token:
        env["GH_TOKEN"] = token
    r = subprocess.run([gh_path(), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, **NO_WINDOW)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"gh {args[0]} failed")
    return r.stdout


# ---------- accounts ----------

def accounts():
    """[(login, is_default)] from gh's own config. gh 2.40+ keeps a list per host."""
    base = os.environ.get("GH_CONFIG_DIR")
    if not base:
        if os.environ.get("XDG_CONFIG_HOME"):
            base = os.path.join(os.environ["XDG_CONFIG_HOME"], "gh")
        elif WINDOWS:
            base = os.path.join(os.environ["APPDATA"], "GitHub CLI")
        else:
            base = str(home() / ".config" / "gh")
    try:
        text = Path(base, "hosts.yml").read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return parse_hosts(text)


def parse_hosts(text):
    users, active, host, section, user_indent = [], None, None, None, None
    for line in text.splitlines():
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        key, _, value = line.strip().partition(":")
        value = value.strip().strip("\"'")
        if indent == 0:
            host, section = key, None
        elif host != HOST:
            continue
        elif key == "users" and not value:
            section, section_indent, user_indent = "users", indent, None
        elif section == "users" and indent > section_indent:
            if user_indent is None:
                user_indent = indent
            if indent == user_indent:
                users.append(key)
        else:
            section = None
            if key == "user":
                active = value
    if active and active not in users:
        users.append(active)
    return [(u, u == active) for u in users]


def token_for_user(user):
    return run_gh("auth", "token", "--hostname", HOST, "--user", user).strip()


def identity_for(user):
    """(name, email) suggestion, using GitHub's private noreply address."""
    data = json.loads(run_gh("api", "user", token=token_for_user(user)))
    email = f"{data['id']}+{data['login']}@users.noreply.github.com"
    return data.get("name") or data["login"], email


# ---------- rules ----------

def load():
    try:
        data = json.loads((config_dir() / "scopes.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    data.setdefault("scopes", [])
    data.setdefault("identities", [])
    for s in data["scopes"]:  # older versions had one gh switch for all folders
        s.setdefault("gh", data.get("shell_hook", False))
    return data


def norm(folder):
    return os.path.normcase(os.path.realpath(os.path.expanduser(folder)))


def match(folder, scopes):
    """The most specific rule containing folder, or None."""
    target = norm(folder)
    best, best_len = None, -1
    for s in scopes:
        root = norm(s["folder"])
        if (target == root or target.startswith(root.rstrip(os.sep) + os.sep)) and len(root) > best_len:
            best, best_len = s, len(root)
    return best


def quote(value):
    if "\n" in value or "\r" in value:
        raise ValueError("Line breaks are not allowed.")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def scope_config(scope, gh):
    user = scope["user"]
    helper = (f'!f() {{ test "$1" = get || return 0; '
              f't=$({shlex.quote(gh)} auth token --hostname {HOST} --user {user}) '
              f'|| {{ echo quit=1; return 0; }}; '
              f'echo username={user}; echo "password=$t"; }}; f')
    out = [f"# {scope['folder']} -> {user}",
           "[user]",
           f"\tname = {quote(scope['name'])}",
           f"\temail = {quote(scope['email'])}"]
    for url in (f"https://{HOST}", f"https://gist.{HOST}"):
        out += [f"[credential {quote(url)}]",
                "\thelper =",  # drop the global helper so it cannot answer first
                f"\thelper = {quote(helper)}"]
    # SSH-style remotes would bypass the token, so send them over HTTPS here.
    out += [f'[url "https://{HOST}/"]',
            f"\tinsteadOf = git@{HOST}:",
            f"\tinsteadOf = ssh://git@{HOST}/"]
    return "\n".join(out) + "\n"


def gitdir_pattern(folder):
    path = os.path.abspath(os.path.expanduser(folder)).replace("\\", "/")
    path = re.sub(r"([*?\[\]])", r"\\\1", path).rstrip("/") + "/"
    return ("gitdir/i:" if WINDOWS else "gitdir:") + path


def write_text(path, text):
    path = Path(os.path.realpath(path))  # keep symlinked dotfiles as symlinks
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".gh-accounts-tmp")
    tmp.write_bytes(text.encode("utf-8", "surrogateescape"))
    if path.exists():
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def without_block(text):
    return re.sub(rf"{re.escape(BEGIN)}.*?{re.escape(END)}\r?\n?", "", text, flags=re.S)


def backup_once(path):
    copy = path.with_name(path.name + ".before-gh-accounts")
    if path.exists() and not copy.exists():
        shutil.copy2(path, copy)


def save(data):
    """Write scopes.json and regenerate the git config that enforces it."""
    scopes = data["scopes"]
    for s in scopes:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", s["user"]):
            raise ValueError(f"Bad account name: {s['user']}")
        if not s["name"].strip() or not s["email"].strip():
            raise ValueError("Commit name and email are required.")
    d = config_dir()
    d.mkdir(parents=True, exist_ok=True)
    gh = gh_path().replace("\\", "/") if scopes else ""
    index = []
    # Shallow folders first: git lets the later (deeper) rule win.
    ordered = sorted(scopes, key=lambda s: len(Path(norm(s["folder"])).parts))
    for n, s in enumerate(ordered):
        f = d / f"scope-{n}.gitconfig"
        write_text(f, scope_config(s, gh))
        index += [f"[includeIf {quote(gitdir_pattern(s['folder']))}]",
                  f"\tpath = {quote(f.as_posix())}"]
    write_text(d / "index.gitconfig", "\n".join(index) + "\n")
    for old in d.glob("scope-*.gitconfig"):
        if int(old.stem.split("-")[1]) >= len(ordered):
            old.unlink()
    write_text(d / "scopes.json", json.dumps(data, indent=2))

    gc = gitconfig_path()
    backup_once(gc)
    text = gc.read_bytes().decode("utf-8", "surrogateescape") if gc.exists() else ""
    text = without_block(text)
    if scopes:  # must come last so it overrides the global settings above it
        if text and not text.endswith("\n"):
            text += "\n"
        text += (f"{BEGIN}\n[include]\n\tpath = {quote((d / 'index.gitconfig').as_posix())}\n{END}\n")
    write_text(gc, text)


# ---------- global commit identity ----------

def git_global(*args):
    r = subprocess.run(["git", "config", "--global", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **NO_WINDOW)
    # 1: key not set. 5: nothing to unset.
    if r.returncode not in (0, 1, 5):
        raise RuntimeError(r.stderr.strip() or "git config failed")
    return r.stdout.rstrip("\n")


def global_identity():
    """(name, email) used by commits outside any folder rule."""
    return git_global("--get", "user.name"), git_global("--get", "user.email")


def identity_account(email, users):
    """Which signed-in account an email belongs to, judged by GitHub's noreply form."""
    m = re.fullmatch(r"(?:\d+\+)?([^@+]+)@users\.noreply\.github\.com", email, re.I)
    return next((u for u in users if m and u.lower() == m.group(1).lower()), None)


def set_global_identity(name, email):
    """Commit as this outside folder rules."""
    remember_own_identity()  # so the one being replaced can be ticked again
    backup_once(gitconfig_path())
    git_global("user.name", name)
    git_global("user.email", email)
    # git may have added [user] below our block, which would beat the folder rules.
    save(load())


def add_identity(name, email):
    """Save a commit identity that is not a gh account."""
    name, email = name.strip(), email.strip()
    if not name or "@" not in email:
        raise ValueError("Enter a name and an email address.")
    if identity_account(email, [u for u, _ in accounts()]):
        raise ValueError("That address belongs to an account already in the list.")
    data = load()
    entry = {"name": name, "email": email}
    if entry not in data["identities"]:
        data["identities"].append(entry)
        save(data)


def remove_identity(name, email):
    if (name, email) == global_identity():
        raise ValueError("Commits are using this identity. Tick another one first.")
    data = load()
    data["identities"] = [i for i in data["identities"] if (i["name"], i["email"]) != (name, email)]
    save(data)


def remember_own_identity():
    """List the identity already in your git config, so it is never lost."""
    found = [global_identity()]
    previous = load().get("previous_identity")  # written by an older version
    if previous:
        found.append(tuple(previous))
    users = [u for u, _ in accounts()]
    for name, email in found:
        if name and "@" in email and not identity_account(email, users):
            add_identity(name, email)
    if previous:
        data = load()
        data.pop("previous_identity", None)
        save(data)


# ---------- `gh` command integration ----------

def python_exe():
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    return str(exe)


def shell_snippet(kind):
    py, core = python_exe(), str(Path(__file__).resolve())
    if kind == "powershell":
        q = lambda s: "'" + s.replace("'", "''") + "'"
        return f"""function gh {{
  $exe = (Get-Command gh.exe -CommandType Application | Select-Object -First 1).Source
  if ($args[0] -ne 'auth' -and -not $env:GH_TOKEN -and -not $env:GITHUB_TOKEN) {{
    $t = & {q(py)} {q(core)} token (Get-Location).ProviderPath
    if ($LASTEXITCODE -ne 0) {{ return }}
    if ($t) {{
      $env:GH_TOKEN = $t
      try {{ & $exe @args }} finally {{ Remove-Item Env:GH_TOKEN }}
      return
    }}
  }}
  & $exe @args
}}"""
    cmd = f"{shlex.quote(py)} {shlex.quote(core)} token"
    if kind == "fish":
        return f"""function gh
    if test "$argv[1]" != auth; and test -z "$GH_TOKEN$GITHUB_TOKEN"
        set -l t ({cmd} $PWD); or return 1
        if test -n "$t"
            GH_TOKEN=$t command gh $argv
            return
        end
    end
    command gh $argv
end"""
    return f"""gh() {{
  if [ "$1" != auth ] && [ -z "$GH_TOKEN$GITHUB_TOKEN" ]; then
    local t
    t="$({cmd} "$PWD")" || return 1
    if [ -n "$t" ]; then GH_TOKEN="$t" command gh "$@"; return; fi
  fi
  command gh "$@"
}}"""


def powershells():
    return [p for p in (shutil.which("powershell"), shutil.which("pwsh")) if p]


def ask_powershell(exe, command):
    r = subprocess.run([exe, "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", **NO_WINDOW)
    return r.stdout.strip()


def shell_files():
    """[(rc file, shell kind)] that should get the gh function."""
    if WINDOWS:
        return [(Path(p), "powershell") for exe in powershells()
                if (p := ask_powershell(exe, "$PROFILE.CurrentUserAllHosts"))]
    files = [(home() / ".bashrc", "sh")]
    if (home() / ".zshrc").exists():
        files.append((home() / ".zshrc", "sh"))
    if (home() / ".config" / "fish").is_dir():
        files.append((home() / ".config" / "fish" / "conf.d" / "gh-accounts.fish", "fish"))
    return files


def sync_shell_hook():
    """Install the hook while any folder wants it. Returns a warning string."""
    data = load()
    wanted = any(s["gh"] for s in data["scopes"])
    return set_shell_hook(wanted) if wanted != data.get("shell_hook", False) else ""


def set_shell_hook(on):
    """Add or remove the hook. Returns a warning string (may be empty)."""
    for path, kind in shell_files():
        raw = path.read_bytes() if path.exists() else b""
        enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
        text = without_block(raw.decode(enc, "surrogateescape"))
        if on:
            if text and not text.endswith("\n"):
                text += "\n"
            text += f"{BEGIN}\n{shell_snippet(kind)}\n{END}\n"
        elif not raw:
            continue
        backup_once(path)
        # Windows PowerShell 5 needs a BOM to read non-ASCII paths correctly.
        if kind == "powershell" and enc == "utf-8" and not text.isascii() and not text.startswith("\ufeff"):
            text = "\ufeff" + text
        if enc == "utf-16":
            path.write_bytes(text.encode("utf-16"))
        else:
            write_text(path, text)
    data = load()
    data["shell_hook"] = on
    save(data)
    if on and WINDOWS:
        if any(ask_powershell(e, "Get-ExecutionPolicy") in ("Restricted", "AllSigned") for e in powershells()):
            return ("PowerShell is blocking profile scripts, so the hook will not load yet. "
                    "In PowerShell, run:\n\nSet-ExecutionPolicy -Scope CurrentUser RemoteSigned")
    return ""


def main(argv):
    if len(argv) == 3 and argv[1] == "token":
        rule = match(argv[2], load()["scopes"])
        if rule and rule["gh"]:
            try:
                print(token_for_user(rule["user"]))
            except RuntimeError as e:
                print(f"gh-accounts: this folder uses {rule['user']}, but: {e}", file=sys.stderr)
                return 1
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
