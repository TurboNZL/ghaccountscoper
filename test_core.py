"""Runs real git against a throwaway home. Never touches your own config."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import core

FAKE_GH = """#!/bin/sh
for last; do :; done
[ "$last" = gone ] && exit 1
echo "token-$last"
"""


@unittest.skipIf(core.WINDOWS, "uses a shell script as a fake gh")
class Scoping(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        gh = root / "bin dir" / "gh"  # space on purpose
        gh.parent.mkdir()
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.saved = dict(os.environ)
        os.environ.update(HOME=str(root), GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
                          GH_ACCOUNTS_DIR=str(root / "rules"),
                          PATH=f"{gh.parent}{os.pathsep}{os.environ['PATH']}")
        for k in ("GIT_CONFIG_GLOBAL", "XDG_CONFIG_HOME", "GH_TOKEN", "GITHUB_TOKEN"):
            os.environ.pop(k, None)
        (root / ".gitconfig").write_text(
            "[user]\n\tname = Default\n\temail = d@x\n"
            '[credential "https://github.com"]\n\thelper =\n'
            '\thelper = "!f() { echo username=default; echo password=default; }; f"\n')
        for d in ("work/a", "work/inner/b", "work [x]/c", "other/d"):
            subprocess.run(["git", "init", "-q", str(root / d)], check=True)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        self.tmp.cleanup()

    def rule(self, folder, user):
        return {"folder": str(self.root / folder), "user": user, "name": f'{user} "q"', "email": f"{user}@x"}

    def git(self, repo, *args, stdin=None):
        return subprocess.run(["git", "-C", str(self.root / repo), *args], input=stdin,
                              capture_output=True, text=True)

    def who(self, repo):
        out = self.git(repo, "credential", "fill", stdin="protocol=https\nhost=github.com\n\n").stdout
        return dict(l.split("=", 1) for l in out.splitlines() if "=" in l)

    def test_folders_pick_accounts(self):
        core.save({"scopes": [self.rule("work/inner", "inner"), self.rule("work", "work"),
                              self.rule("work [x]", "odd")]})
        for repo, user in [("work/a", "work"), ("work/inner/b", "inner"), ("work [x]/c", "odd")]:
            got = self.who(repo)
            self.assertEqual((got["username"], got["password"]), (user, f"token-{user}"), repo)
            self.assertEqual(self.git(repo, "config", "user.name").stdout.strip(), f'{user} "q"')
        self.assertEqual(self.who("other/d")["username"], "default")

    def test_signed_out_account_does_not_fall_back(self):
        core.save({"scopes": [self.rule("work", "gone")]})
        self.assertNotIn("password", self.who("work/a"))

    def test_removing_rules_restores_gitconfig(self):
        before = (self.root / ".gitconfig").read_text()
        core.save({"scopes": [self.rule("work", "work")]})
        core.save({"scopes": [self.rule("work", "work")]})
        self.assertEqual((self.root / ".gitconfig").read_text().count(core.BEGIN), 1)
        core.save({"scopes": []})
        self.assertEqual((self.root / ".gitconfig").read_text(), before)

    def test_shell_hook(self):
        core.save({"scopes": [self.rule("work", "work")]})
        core.set_shell_hook(True)
        fake = self.root / "bin dir" / "gh"
        fake.write_text('#!/bin/sh\nif [ "$1 $2" = "auth token" ]; then echo tok; else echo "GH_TOKEN=$GH_TOKEN"; fi\n')
        for folder, expected in [("work/a", "GH_TOKEN=tok"), ("other/d", "GH_TOKEN=")]:
            r = subprocess.run(["bash", "-c", '. "$HOME/.bashrc"; cd "$1"; gh pr list', "_",
                                str(self.root / folder)], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), expected, r.stderr)
        core.set_shell_hook(False)
        self.assertNotIn("gh()", (self.root / ".bashrc").read_text())

    def test_parse_hosts(self):
        text = ("github.com:\n    users:\n        One:\n        two:\n            oauth_token: z\n"
                "    git_protocol: https\n    user: two\nother.host:\n    user: nope\n")
        self.assertEqual(core.parse_hosts(text), [("One", False), ("two", True)])


if __name__ == "__main__":
    unittest.main()
