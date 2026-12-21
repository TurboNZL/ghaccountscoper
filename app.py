#!/usr/bin/env python3
"""GitHub Accounts: manage gh accounts and which folders use them."""
import os
import re
import sys

try:
    from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
    from PySide6.QtGui import QDesktopServices, QIcon
    from PySide6.QtWidgets import *
except ImportError:
    from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
    from PyQt6.QtGui import QDesktopServices, QIcon
    from PyQt6.QtWidgets import *

import core


class RuleDialog(QDialog):
    def __init__(self, parent, users, rule=None):
        super().__init__(parent)
        self.setWindowTitle("Folder rule")
        self.setMinimumWidth(520)
        form = QFormLayout(self)

        self.folder = QLineEdit(rule["folder"] if rule else "")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addWidget(browse)
        form.addRow("Folder", row)

        self.user = QComboBox()
        self.user.addItems(users)
        if rule:
            if rule["user"] not in users:
                self.user.addItem(rule["user"])
            self.user.setCurrentText(rule["user"])
        form.addRow("Account", self.user)

        self.name = QLineEdit(rule["name"] if rule else "")
        self.email = QLineEdit(rule["email"] if rule else "")
        form.addRow("Commit name", self.name)
        form.addRow("Commit email", self.email)
        note = QLabel("Applies to this folder and every repository inside it. "
                      "The name and email are what appear on your commits.")
        note.setWordWrap(True)
        form.addRow(note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.user.currentTextChanged.connect(self.suggest)
        if not rule:
            self.suggest(self.user.currentText())

    def browse(self):
        start = self.folder.text() or str(core.home())
        chosen = QFileDialog.getExistingDirectory(self, "Choose folder", start)
        if chosen:
            self.folder.setText(os.path.normpath(chosen))

    def suggest(self, user):
        try:
            name, email = core.identity_for(user)
        except Exception:
            name, email = user, ""
        self.name.setText(name)
        self.email.setText(email)

    def accept(self):
        folder = os.path.expanduser(self.folder.text().strip())
        if not os.path.isabs(folder) or not os.path.isdir(folder):
            QMessageBox.warning(self, "Folder rule", "Choose a folder that exists.")
        elif not self.name.text().strip() or not self.email.text().strip():
            QMessageBox.warning(self, "Folder rule", "Enter a commit name and email.")
        else:
            super().accept()

    def rule(self):
        return {"folder": os.path.abspath(os.path.expanduser(self.folder.text().strip())),
                "user": self.user.currentText(),
                "name": self.name.text().strip(),
                "email": self.email.text().strip()}


class LoginDialog(QDialog):
    """Runs `gh auth login --web` and shows the one-time code."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Add GitHub account")
        self.setMinimumWidth(460)
        self.output, self.code, self.url = "", "", "https://github.com/login/device"
        layout = QVBoxLayout(self)
        self.label = QLabel("Asking GitHub for a sign-in code…")
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.label)
        self.open = QPushButton("Copy code and open GitHub")
        self.open.setEnabled(False)
        self.open.clicked.connect(self.open_browser)
        layout.addWidget(self.open)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)

        previous = [u for u, active in core.accounts() if active]
        self.previous = previous[0] if previous else None

        env = QProcessEnvironment.systemEnvironment()
        env.remove("GH_TOKEN")
        env.remove("GITHUB_TOKEN")
        env.insert("GH_BROWSER", "true" if not core.WINDOWS else "cmd /c rem")  # we open it ourselves
        self.proc = QProcess(self)
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyRead.connect(self.read)
        self.proc.finished.connect(self.done_login)
        self.proc.start(core.gh_path(), ["auth", "login", "--hostname", core.HOST,
                                         "--git-protocol", "https", "--web", "--scopes", "workflow"])

    def read(self):
        self.output += bytes(self.proc.readAll()).decode("utf-8", "replace")
        found = re.search(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b", self.output)
        if found and not self.code:
            self.code = found.group()
            self.label.setText(
                f"<p>Your one-time code:</p><h1>{self.code}</h1>"
                "<p>Your browser may already be signed in to a different account. "
                "To add another one, paste the address below into a private window.</p>"
                f"<p>{self.url}</p>")
            self.open.setEnabled(True)

    def open_browser(self):
        QApplication.clipboard().setText(self.code)
        QDesktopServices.openUrl(QUrl(self.url))

    def done_login(self, status, _=None):
        if self.proc.exitCode() == 0:
            # gh makes the new account the default; put the old one back.
            if self.previous:
                try:
                    core.run_gh("auth", "switch", "--hostname", core.HOST, "--user", self.previous)
                except RuntimeError:
                    pass
            self.accept()
        else:
            self.open.setEnabled(False)
            self.label.setTextFormat(Qt.TextFormat.PlainText)
            self.label.setText("Sign-in failed:\n" + self.output.strip())

    def reject(self):
        self.proc.finished.disconnect()
        self.proc.kill()
        self.proc.waitForFinished(2000)
        super().reject()


def button(layout, text, slot):
    b = QPushButton(text)
    b.clicked.connect(lambda: slot())
    layout.addWidget(b)
    return b


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GitHub Accounts")
        self.resize(820, 420)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        folders = QWidget()
        v = QVBoxLayout(folders)
        v.addWidget(QLabel("Repositories inside these folders use the chosen account. "
                           "Everywhere else uses the default account."))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Folder", "Account", "Commit name", "Commit email"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(lambda: self.edit_rule())
        v.addWidget(self.table)
        row = QHBoxLayout()
        button(row, "Add folder…", self.add_rule)
        button(row, "Edit…", self.edit_rule)
        button(row, "Remove", self.remove_rule)
        row.addStretch()
        button(row, "Check a folder…", self.check_folder)
        v.addLayout(row)
        self.hook = QCheckBox("Make the gh command follow these folders too (open a new terminal afterwards)")
        self.hook.clicked.connect(self.toggle_hook)
        v.addWidget(self.hook)
        tabs.addTab(folders, "Folders")

        accounts = QWidget()
        v = QVBoxLayout(accounts)
        self.list = QListWidget()
        v.addWidget(self.list)
        row = QHBoxLayout()
        button(row, "Add account…", self.add_account)
        button(row, "Make default", self.make_default)
        button(row, "Sign out", self.sign_out)
        row.addStretch()
        v.addLayout(row)
        tabs.addTab(accounts, "Accounts")
        self.refresh()

    def guard(self, action):
        try:
            return action()
        except Exception as e:
            QMessageBox.critical(self, "GitHub Accounts", str(e))
        finally:
            self.refresh()

    def refresh(self):
        data = core.load()
        self.accounts = core.accounts()
        self.list.clear()
        for user, active in self.accounts:
            item = QListWidgetItem(f"{user}   (default)" if active else user)
            item.setData(Qt.ItemDataRole.UserRole, user)
            self.list.addItem(item)
        known = {u for u, _ in self.accounts}
        self.table.setRowCount(len(data["scopes"]))
        for r, s in enumerate(data["scopes"]):
            account = s["user"] if s["user"] in known else f"{s['user']} (signed out)"
            for c, text in enumerate([s["folder"], account, s["name"], s["email"]]):
                self.table.setItem(r, c, QTableWidgetItem(text))
        self.hook.setChecked(data.get("shell_hook", False))

    # folder rules
    def rule_dialog(self, index=None):
        if not self.accounts:
            QMessageBox.information(self, "GitHub Accounts", "Add an account first (Accounts tab).")
            return
        data = core.load()
        old = None if index is None else data["scopes"][index]
        dialog = RuleDialog(self, [u for u, _ in self.accounts], old)
        if not dialog.exec():
            return
        new = dialog.rule()
        kept = [s for i, s in enumerate(data["scopes"])
                if i != index and core.norm(s["folder"]) != core.norm(new["folder"])]
        data["scopes"] = sorted(kept + [new], key=lambda s: s["folder"].lower())
        self.guard(lambda: core.save(data))

    def add_rule(self):
        self.rule_dialog()

    def edit_rule(self):
        if self.table.currentRow() >= 0:
            self.rule_dialog(self.table.currentRow())

    def remove_rule(self):
        row = self.table.currentRow()
        if row < 0:
            return
        data = core.load()
        del data["scopes"][row]
        self.guard(lambda: core.save(data))

    def check_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Which folder?", str(core.home()))
        if not folder:
            return
        rule = core.match(folder, core.load()["scopes"])
        if rule:
            text = f"{folder}\n\nuses {rule['user']}\nCommits as {rule['name']} <{rule['email']}>"
        else:
            default = next((u for u, a in self.accounts if a), "none")
            text = f"{folder}\n\nhas no rule, so it uses the default account: {default}"
        QMessageBox.information(self, "GitHub Accounts", text)

    def toggle_hook(self):
        warning = self.guard(lambda: core.set_shell_hook(self.hook.isChecked()))
        if warning:
            QMessageBox.warning(self, "GitHub Accounts", warning)

    # accounts
    def selected_user(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def add_account(self):
        self.guard(lambda: LoginDialog(self).exec())

    def make_default(self):
        user = self.selected_user()
        if user:
            self.guard(lambda: core.run_gh("auth", "switch", "--hostname", core.HOST, "--user", user))

    def sign_out(self):
        user = self.selected_user()
        if not user:
            return
        used = [s["folder"] for s in core.load()["scopes"] if s["user"] == user]
        text = f"Sign out {user} from gh on this computer?"
        if used:
            text += "\n\nThese folders will stop being able to push or pull:\n" + "\n".join(used)
        if QMessageBox.question(self, "Sign out", text) == QMessageBox.StandardButton.Yes:
            self.guard(lambda: core.run_gh("auth", "logout", "--hostname", core.HOST, "--user", user))


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("gh-accounts")
    app.setDesktopFileName("gh-accounts")
    app.setWindowIcon(QIcon.fromTheme("system-users"))
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
