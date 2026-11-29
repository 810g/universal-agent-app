#!/usr/bin/python3
import hashlib
import os
import subprocess
import sys
from pathlib import Path

from PyQt5.QtCore import Qt, QLockFile, QProcess, QSettings, QStandardPaths, QTimer, QUrl
from PyQt5.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPalette
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (QApplication, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
                             QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QShortcut,
                             QStackedWidget, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from chat import ChatPane, button
from history import History
from project_tools import Changes, ProjectFiles, Terminal
from options import KeyDialog, ModelButton
from quota import QuotaPanel


APP_TITLE = "通用 Agent App"


class Window(QMainWindow):
    def __init__(self, history, default_folder):
        super().__init__()
        self.history = history
        self.default_folder = str(default_folder)
        self.settings = QSettings(str(history.folder / "window.ini"), QSettings.IniFormat)
        self.panes = {}
        self.terminals = {}
        self.collapsed = set()
        self.closing = False
        self.confirming_close = False
        self.setWindowTitle(APP_TITLE)
        icon = Path(__file__).with_name("agent.png")
        if not icon.exists():
            icon = Path(__file__).resolve().parents[1] / "docs/images/agent.png"
        self.setWindowIcon(QIcon(str(icon)))
        self.setMinimumSize(760, 520)
        self.resize(1160, 760)
        root = QWidget()
        self.setCentralWidget(root)
        row = QHBoxLayout(root)
        row.setSpacing(0)
        row.setContentsMargins(0, 0, 0, 0)
        self.side = QFrame(objectName="side")
        self.side.setFixedWidth(232)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(14, 20, 14, 14)
        side.setSpacing(9)
        side.addWidget(QLabel(APP_TITLE, objectName="brand"))
        side.addWidget(button("＋   新对话", self.new_chat, "newChat"))
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("搜索对话   Ctrl+K")
        self.search.setAccessibleName("按标题、内容或项目搜索")
        self.search.textChanged.connect(self.refresh_list)
        side.addWidget(self.search)
        self.archive = QPushButton("已归档")
        self.archive.setCheckable(True)
        self.archive.toggled.connect(self.refresh_list)
        nav = QHBoxLayout()
        nav.addWidget(QLabel("项目与对话", objectName="muted"), 1)
        nav.addWidget(self.archive)
        side.addLayout(nav)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.chat_menu)
        self.tree.itemClicked.connect(self.clicked)
        self.tree.itemActivated.connect(self.clicked)
        self.tree.itemCollapsed.connect(lambda i: self.collapsed.add(i.data(0, Qt.UserRole)))
        self.tree.itemExpanded.connect(lambda i: self.collapsed.discard(i.data(0, Qt.UserRole)))
        side.addWidget(self.tree, 1)
        side.addWidget(button("打开项目…", self.choose_folder))
        row.addWidget(self.side)

        content = QVBoxLayout()
        content.setSpacing(0)
        row.addLayout(content, 1)
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(16, 10, 16, 0)
        toggle = button("侧栏", self.toggle_sidebar)
        toggle.setToolTip("显示或隐藏侧栏 · Ctrl+B")
        toolbar.addWidget(toggle)
        self.model_btn = ModelButton(self)
        self.model_btn.selected.connect(self.select_model)
        toolbar.addWidget(self.model_btn)
        self.key_btn = button("更换 API Key", self.change_key)
        toolbar.addWidget(self.key_btn)
        toolbar.addStretch()
        self.diff_btn = button("文件与改动", self.toggle_changes)
        self.term_btn = button("终端", self.toggle_terminal)
        for b in (self.diff_btn, self.term_btn):
            b.setCheckable(b is self.diff_btn or os.name != "nt")
            toolbar.addWidget(b)
        self.more = QToolButton()
        self.more.setText("···")
        self.more.setAccessibleName("项目与对话操作")
        self.more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.more)
        menu.addAction("在文件管理器中打开项目", self.open_folder)
        menu.addAction("复制最近回复", self.copy_reply)
        menu.addAction("重命名对话", self.rename_active)
        menu.addAction("查看额度详情", self.show_quota)
        self.more.setMenu(menu)
        toolbar.addWidget(self.more)
        content.addLayout(toolbar)
        self.quota = QuotaPanel(self)
        quota_row = QHBoxLayout()
        quota_row.setContentsMargins(16, 6, 16, 0)
        quota_row.addWidget(self.quota)
        content.addLayout(quota_row)
        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)

        self.changes = Changes()
        self.project_files = ProjectFiles()
        self.project_files.attach.connect(lambda paths: self.current().attach_files(paths))
        self.project_tabs = QTabWidget()
        self.project_tabs.addTab(self.changes, "改动")
        self.project_tabs.addTab(self.project_files, "文件")
        self.changes_dock = self.make_dock("项目", self.project_tabs, Qt.RightDockWidgetArea)
        self.project_tabs.currentChanged.connect(self.refresh_project)
        self.term_stack = QStackedWidget()
        self.term_stack.setMinimumHeight(140)
        self.term_dock = self.make_dock("项目终端", self.term_stack, Qt.BottomDockWidgetArea)
        self.changes_dock.visibilityChanged.connect(self.changes_visibility)
        self.term_dock.visibilityChanged.connect(self.terminal_visibility)

        for key, handler in (("Ctrl+N", self.new_chat), ("Ctrl+O", self.choose_folder),
                             ("Ctrl+K", self.search_chats), ("Ctrl+B", self.toggle_sidebar),
                             ("Ctrl+`", self.toggle_terminal), ("Ctrl+Shift+D", self.toggle_changes)):
            QShortcut(QKeySequence(key), self, activated=handler)
        saved = self.settings.value("geometry")
        if saved:
            self.restoreGeometry(saved)
        self.refresh_list()
        recent = self.history.chats()
        last_id = str(self.settings.value("chat", ""))
        chosen = next((r for r in recent if str(r["id"]) == last_id), None)
        if chosen is None and recent and last_id != "draft":
            chosen = recent[0]
        if chosen is not None:
            self.open_chat(dict(chosen))
        else:
            self.new_chat(folder=self.settings.value("folder", self.default_folder))

    def make_dock(self, title, widget, area):
        dock = QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        dock.hide()
        return dock

    def current(self):
        return self.stack.currentWidget()

    def show_quota(self):
        self.quota.details_btn.setChecked(True)

    def select_model(self, name):
        pane = self.current()
        pane.options["model"] = name
        self.history.save_options(pane.draft_key(), pane.options)
        self.model_btn.use_choice(name)
        if not pane.run:
            pane.show_ready()

    def change_key(self):
        dialog = KeyDialog(self)
        if dialog.exec_() == KeyDialog.Accepted:
            self.model_btn.use_verified_list(dialog.models)
            for pane in self.panes.values():
                if pane.options.get("model") and pane.options["model"] not in dialog.models:
                    pane.options["model"] = ""
                    self.history.save_options(pane.draft_key(), pane.options)
                if not pane.run:
                    pane.show_ready()
            self.model_btn.use_choice(self.current().options.get("model", ""))
            self.quota.reset_account()
            self.statusBar().showMessage("新密钥已验证并保存。", 5000)
        dialog.deleteLater()

    def search_chats(self):
        self.side.show()
        self.search.setFocus()
        self.search.selectAll()

    def toggle_sidebar(self):
        self.side.setVisible(not self.side.isVisible())

    def refresh_list(self, *_):
        current = self.current()
        self.tree.blockSignals(True)
        self.tree.clear()
        groups = {}
        def group(folder):
            if folder not in groups:
                i = QTreeWidgetItem(self.tree, [Path(folder).name or folder])
                i.setToolTip(0, folder)
                i.setData(0, Qt.UserRole, folder)
                i.setForeground(0, QColor("#b2c3d7"))
                groups[folder] = i
            return groups[folder]
        search = self.search.text().strip()
        for r in self.history.chats(search, self.archive.isChecked()):
            chat = dict(r)
            p = self.panes.get(chat["id"])
            state = "待确认" if p and p.requests else ("运行中" if p and p.run else "")
            text = ("★ " if chat["pinned"] else "") + chat["title"]
            if state:
                text = state + " · " + text
            i = QTreeWidgetItem(group(chat["folder"]), [text])
            i.setToolTip(0, chat["title"] + "\n" + chat["folder"])
            i.setData(0, Qt.UserRole, chat)
            if current and current.chat_id == chat["id"]:
                self.tree.setCurrentItem(i)
        if not search and not self.archive.isChecked():
            for p in self.panes.values():
                if p.chat_id is None:
                    i = QTreeWidgetItem(group(p.folder), ["新对话"])
                    i.setData(0, Qt.UserRole, ("draft", p.folder))
                    if p is current:
                        self.tree.setCurrentItem(i)
        for folder, node in groups.items():
            node.setExpanded(bool(search) or folder not in self.collapsed)
        self.tree.blockSignals(False)

    def clicked(self, item, _column=0):
        data = item.data(0, Qt.UserRole)
        if isinstance(data, dict):
            self.open_chat(data)
        elif isinstance(data, tuple):
            self.new_chat(folder=data[1])

    def new_chat(self, _checked=False, folder=None):
        folder = str(folder or (self.current().folder if self.current() else self.default_folder))
        self.search.clear()
        self.archive.setChecked(False)
        self.open_pane(("draft", folder), folder)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "打开项目", self.current().folder)
        if folder:
            self.new_chat(folder=folder)

    def open_chat(self, chat):
        self.open_pane(chat["id"], chat["folder"], chat)

    def open_pane(self, key, folder, chat=None):
        p = self.panes.get(key)
        if p is None:
            p = ChatPane(self.history, folder, chat)
            self.panes[key] = p
            self.stack.addWidget(p)
            p.created.connect(lambda cid, pane=p: self.created(pane, cid))
            p.changed.connect(self.refresh_list)
            p.turn_finished.connect(lambda pane=p: self.finished(pane))
        self.stack.setCurrentWidget(p)
        self.model_btn.use_choice(p.options.get("model", ""))
        self.refresh_list()
        self.settings.setValue("chat", p.chat_id or "draft")
        self.settings.setValue("folder", p.folder)
        if self.changes_dock.isVisible():
            self.refresh_project()
        if self.term_dock.isVisible():
            self.show_terminal_for(folder)
        p.input.setFocus()

    def created(self, p, cid):
        self.panes.pop(("draft", p.folder), None)
        self.panes[cid] = p
        if self.current() is p:
            self.settings.setValue("chat", cid)
        self.refresh_list()

    def finished(self, pane):
        if self.closing:
            if not any(p.run for p in self.panes.values()) and not self.confirming_close:
                QTimer.singleShot(0, self.close)
        elif (self.current() is pane and self.changes_dock.isVisible()
              and self.project_tabs.currentWidget() is self.changes):
            self.changes.refresh()

    def chat_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item:
            return
        data = item.data(0, Qt.UserRole)
        menu = QMenu(self)
        if not isinstance(data, dict):
            folder = data if isinstance(data, str) else data[1]
            menu.addAction("在此项目新建对话", lambda: self.new_chat(folder=folder))
        else:
            menu.addAction("重命名", lambda: self.rename(data["id"], data["title"]))
            menu.addAction("取消置顶" if data["pinned"] else "置顶", lambda: self.set_pref(data, "pinned"))
            a = menu.addAction("恢复对话" if data["archived"] else "归档", lambda: self.set_pref(data, "archived"))
            p = self.panes.get(data["id"])
            a.setEnabled(not (p and p.run))
        menu.exec_(self.tree.viewport().mapToGlobal(pos))

    def set_pref(self, data, field):
        data = dict(data)
        data[field] = not data[field]
        self.history.preferences(data["id"], data["pinned"], data["archived"])
        if field == "archived" and self.current().chat_id == data["id"]:
            self.new_chat(folder=data["folder"])
        self.refresh_list()

    def rename_active(self):
        p = self.current()
        if p.chat_id:
            self.rename(p.chat_id, p.heading.text())

    def rename(self, cid, title):
        new, ok = QInputDialog.getText(self, "重命名对话", "对话名称", text=title)
        if ok and new.strip():
            self.history.rename(cid, new.strip())
            if cid in self.panes:
                self.panes[cid].heading.setText(new.strip())
            self.refresh_list()

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.current().folder))

    def copy_reply(self):
        row = self.history.db.execute("SELECT body FROM messages WHERE chat=? AND role='assistant' ORDER BY id DESC LIMIT 1",
                                      (self.current().chat_id,)).fetchone()
        if row:
            QApplication.clipboard().setText(row["body"])

    def toggle_changes(self):
        self.changes_dock.setVisible(not self.changes_dock.isVisible())

    def changes_visibility(self, visible):
        self.diff_btn.setChecked(visible)
        if visible and self.current():
            self.refresh_project()

    def refresh_project(self, *_args):
        if self.current() and self.changes_dock.isVisible():
            self.project_tabs.currentWidget().set_folder(self.current().folder)

    def toggle_terminal(self):
        if os.name == "nt":
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            try:
                subprocess.Popen([str(shell), "-NoLogo"], cwd=self.current().folder,
                                 creationflags=subprocess.CREATE_NEW_CONSOLE)
            except OSError as exc:
                QMessageBox.warning(self, "无法打开项目终端", str(exc))
            return
        self.term_dock.setVisible(not self.term_dock.isVisible())
        if self.term_dock.isVisible():
            self.resizeDocks([self.term_dock], [max(180, self.height() // 3)], Qt.Vertical)

    def terminal_visibility(self, visible):
        self.term_btn.setChecked(visible)
        if visible and self.current():
            self.show_terminal_for(self.current().folder)

    def show_terminal_for(self, folder):
        t = self.terminals.get(folder)
        if t is None:
            t = Terminal(folder)
            self.terminals[folder] = t
            self.term_stack.addWidget(t)
            self.term_stack.setCurrentWidget(t)
            t.start()
        else:
            self.term_stack.setCurrentWidget(t)
        self.term_dock.setWindowTitle("项目终端 · " + (Path(folder).name or folder))

    def closeEvent(self, event):
        running = [p for p in self.panes.values() if p.run]
        terminals = [t for t in self.terminals.values() if t.process.state() != QProcess.NotRunning]
        if self.confirming_close:
            event.ignore()
            return
        if not self.closing and (running or terminals):
            self.confirming_close = self.closing = True
            previous = [(p, p.run) for p in running]
            for p in self.panes.values():
                p.closing = True
            details = []
            if running:
                details.append(f"{len(running)} 个运行中的对话")
            if terminals:
                details.append(f"{len(terminals)} 个项目终端")
            reply = QMessageBox.question(self, f"关闭{APP_TITLE}？",
                                         "关闭将停止" + "和".join(details) + "。草稿和待发送消息会保留。")
            self.confirming_close = False
            if reply != QMessageBox.Yes:
                self.closing = False
                for p in self.panes.values():
                    p.closing = False
                for p, run in previous:
                    if p.run is None and run.succeeded:
                        p.start_next()
                event.ignore()
                return
            for p, run in previous:
                if p.run is run:
                    run.stop()
        if any(p.run for p in self.panes.values()):
            event.ignore()
            return
        for p in self.panes.values():
            p.save_draft()
        for t in self.terminals.values():
            t.shutdown()
        self.changes.shutdown()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.sync()
        super().closeEvent(event)


def configure_linux_input_method():
    if not sys.platform.startswith("linux") or os.environ.get("QT_IM_MODULE"):
        return
    # Qt 5 picks its input context when QApplication is constructed. Desktop
    # launchers do not always inherit QT_IM_MODULE from the login session.
    hints = (os.environ.get("XMODIFIERS", "").removeprefix("@im="),
             os.environ.get("GTK_IM_MODULE", ""))
    for hint in hints:
        if hint in ("fcitx", "fcitx5"):
            os.environ["QT_IM_MODULE"] = "fcitx"
            return
        if hint and hint != "auto":
            return
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    from PyQt5.QtDBus import QDBusConnection, QDBusMessage
    request = QDBusMessage.createMethodCall("org.fcitx.Fcitx", "/inputmethod",
                                            "org.fcitx.Fcitx.InputMethod", "GetCurrentIM")
    request.setAutoStartService(False)
    reply = QDBusConnection.sessionBus().call(request, timeout=250)
    if reply.type() == QDBusMessage.ReplyMessage and reply.arguments() == ["sogoupinyin"]:
        os.environ["QT_IM_MODULE"] = "fcitx"


def main():
    configure_linux_input_method()
    os.umask(0o077)
    quota = "--quota" in sys.argv[1:]
    name = "kimi-workbench"
    app = QApplication([name, *sys.argv[1:]])
    app.setApplicationName(name)
    app.setApplicationDisplayName(APP_TITLE)
    app.setDesktopFileName(name)
    app.setStyle("Fusion")
    palette = app.palette()
    for role, color in [(QPalette.Window, "#171b20"), (QPalette.Base, "#171b20"),
                        (QPalette.Text, "#edf1f6"), (QPalette.WindowText, "#edf1f6"),
                        (QPalette.ButtonText, "#edf1f6"), (QPalette.Button, "#2b323b"),
                        (QPalette.Highlight, "#3b5372"), (QPalette.Link, "#a9ceff")]:
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(Path(__file__).with_name("style.qss").read_text(encoding="utf-8"))
    data = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(data / "window.lock"))
    if os.name == "nt":
        account = hashlib.sha256(str(data).casefold().encode()).hexdigest()[:16]
        socket_path = f"{name}-{account}-activate"
    else:
        socket_path = str(Path(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation)) /
                          (name + "-activate"))
    if not lock.tryLock(0):
        peer = QLocalSocket()
        peer.connectToServer(socket_path)
        if not peer.waitForConnected(800):
            QMessageBox.information(None, APP_TITLE, "应用已打开，可从任务栏切回。")
        return 0
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)) / ("Agent Projects" if os.name == "nt" else "Kimi")
    folder.mkdir(parents=True, exist_ok=True)
    window = Window(History(data), folder)
    if quota:
        window.show_quota()
    server = QLocalServer(window)
    QLocalServer.removeServer(socket_path)
    def activate():
        peer = server.nextPendingConnection()
        if peer:
            peer.deleteLater()
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()
    server.newConnection.connect(activate)
    server.listen(socket_path)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
