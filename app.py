#!/usr/bin/env python3
"""GitHub Accounts: manage gh accounts and which folders use them."""
import os
import re
import sys

try:
    from PySide6.QtCore import QModelIndex, QProcess, QProcessEnvironment, Qt, QTimer, QUrl
    from PySide6.QtGui import QDesktopServices, QIcon
    from PySide6.QtWidgets import *
except ImportError:
    from PyQt6.QtCore import QModelIndex, QProcess, QProcessEnvironment, Qt, QTimer, QUrl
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


class Table(QTableWidget):
    """Single-row selection that a second click, or a click on empty space, clears."""

    def __init__(self, headers, stretch):
        super().__init__(0, len(headers))
        self.unselect = False
        self.setHorizontalHeaderLabels(headers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.verticalHeader().hide()
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)

    def mousePressEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        self.unselect = not index.isValid() or self.selectionModel().isRowSelected(index.row(), index.parent())
        super().mousePressEvent(event)  # still needed for double-click
        if self.unselect:
            self.deselect()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self.unselect:  # Qt selects the row again on release
            self.deselect()
            self.unselect = False

    def deselect(self):
        self.clearSelection()
        self.setCurrentIndex(QModelIndex())

    def selected_row(self):
        rows = self.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def check(self, row, column, on, action=None):
        """A centred checkbox. Without an action it is greyed out."""
        cell = QWidget()
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QCheckBox()
        box.setChecked(on)
        box.setEnabled(action is not None)
        if action:
            # Deferred: the action rebuilds the table, which destroys this box.
            box.clicked.connect(lambda state: QTimer.singleShot(0, lambda: action(state)))
        layout.addWidget(box)
        self.setCellWidget(row, column, cell)


class IdentityDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Add commit identity")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.name, self.email = QLineEdit(), QLineEdit()
        form.addRow("Commit name", self.name)
        form.addRow("Commit email", self.email)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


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
        self.table = Table(["Folder", "Account", "Commit name", "Commit email", "gh command"], 0)
        self.table.doubleClicked.connect(lambda index: self.rule_dialog(index.row()))
        v.addWidget(self.table)
        row = QHBoxLayout()
        button(row, "Add folder…", self.add_rule)
        button(row, "Edit…", self.edit_rule)
        button(row, "Remove", self.remove_rule)
        row.addStretch()
        button(row, "Check a folder…", self.check_folder)
        v.addLayout(row)
        note = QLabel("Tick “gh command” to make gh follow that folder too (requires new terminal).")
        note.setWordWrap(True)
        v.addWidget(note)
        tabs.addTab(folders, "Folders")

        accounts = QWidget()
        v = QVBoxLayout(accounts)
        help_text = QLabel("Default login: whose access is used to push and pull. "
                           "Commit identity: whose name is written on your commits. "
                           "Folder rules override both.")
        help_text.setWordWrap(True)
        v.addWidget(help_text)
        self.list = Table(["Account or identity", "Type", "Default login", "Commit identity"], 0)
        v.addWidget(self.list)
        self.identity = QLabel()
        self.identity.setTextFormat(Qt.TextFormat.PlainText)
        self.identity.setWordWrap(True)
        v.addWidget(self.identity)
        row = QHBoxLayout()
        button(row, "Add account…", self.add_account)
        button(row, "Add identity…", self.add_identity)
        self.sign_out_button = button(row, "Sign out", self.sign_out)
        self.remove_button = button(row, "Remove identity", self.remove_identity)
        row.addStretch()
        v.addLayout(row)
        tabs.addTab(accounts, "Accounts")
        self.list.itemSelectionChanged.connect(self.update_buttons)
        self.guard(core.remember_own_identity)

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
        current = core.global_identity()
        author = core.identity_account(current[1], [u for u, _ in self.accounts])
        self.identities = [(i["name"], i["email"]) for i in data["identities"]]
        self.list.deselect()
        self.list.setRowCount(len(self.accounts) + len(self.identities))
        for r, (user, active) in enumerate(self.accounts):
            self.list.setItem(r, 0, QTableWidgetItem(user))
            self.list.setItem(r, 1, QTableWidgetItem("GitHub account"))
            self.list.check(r, 2, active, lambda on, u=user: self.make_default(u))
            self.list.check(r, 3, user == author, lambda on, u=user: self.use_account(u))
        for r, (name, email) in enumerate(self.identities, len(self.accounts)):
            self.list.setItem(r, 0, QTableWidgetItem(f"{name} <{email}>"))
            self.list.setItem(r, 1, QTableWidgetItem("Manual identity"))
            self.list.check(r, 2, False)
            self.list.check(r, 3, (name, email) == current,
                            lambda on, n=name, e=email: self.use_identity(n, e))
        self.identity.setText(
            f"Commits outside folder rules are signed: {current[0]} <{current[1]}>" if any(current)
            else "No commit identity is set for folders without a rule.")
        self.update_buttons()
        known = {u for u, _ in self.accounts}
        self.table.setRowCount(len(data["scopes"]))
        for r, s in enumerate(data["scopes"]):
            account = s["user"] if s["user"] in known else f"{s['user']} (signed out)"
            for c, text in enumerate([s["folder"], account, s["name"], s["email"]]):
                self.table.setItem(r, c, QTableWidgetItem(text))
            self.table.check(r, 4, s["gh"], lambda on, i=r: self.set_gh(i, on))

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
        new["gh"] = old["gh"] if old else False
        kept = [s for i, s in enumerate(data["scopes"])
                if i != index and core.norm(s["folder"]) != core.norm(new["folder"])]
        data["scopes"] = sorted(kept + [new], key=lambda s: s["folder"].lower())
        self.save_rules(data)

    def add_rule(self):
        self.rule_dialog()

    def edit_rule(self):
        if self.table.selected_row() >= 0:
            self.rule_dialog(self.table.selected_row())

    def remove_rule(self):
        row = self.table.selected_row()
        if row < 0:
            return
        data = core.load()
        del data["scopes"][row]
        self.save_rules(data)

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

    def set_gh(self, index, on):
        data = core.load()
        data["scopes"][index]["gh"] = on
        self.save_rules(data)

    def save_rules(self, data):
        def action():
            core.save(data)
            return core.sync_shell_hook()

        warning = self.guard(action)
        if warning:
            QMessageBox.warning(self, "GitHub Accounts", warning)

    # accounts
    def selected_user(self):
        row = self.list.selected_row()
        return self.accounts[row][0] if 0 <= row < len(self.accounts) else None

    def selected_identity(self):
        row = self.list.selected_row() - len(self.accounts)
        return self.identities[row] if row >= 0 else None

    def update_buttons(self):
        self.sign_out_button.setEnabled(self.selected_user() is not None)
        self.remove_button.setEnabled(self.selected_identity() is not None)

    def add_identity(self):
        dialog = IdentityDialog(self)
        if dialog.exec():
            self.guard(lambda: core.add_identity(dialog.name.text(), dialog.email.text()))

    def remove_identity(self):
        chosen = self.selected_identity()
        if chosen:
            self.guard(lambda: core.remove_identity(*chosen))

    def add_account(self):
        self.guard(lambda: LoginDialog(self).exec())

    def make_default(self, user):
        # There is always one default, so unticking it just redraws the tick.
        self.guard(lambda: core.run_gh("auth", "switch", "--hostname", core.HOST, "--user", user))

    def use_account(self, user):
        self.guard(lambda: core.set_global_identity(*core.identity_for(user)))

    def use_identity(self, name, email):
        self.guard(lambda: core.set_global_identity(name, email))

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
