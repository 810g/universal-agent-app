#!/usr/bin/python3
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QLockFile, QProcess, QSettings, QStandardPaths, QTimer, QUrl
from PyQt5.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPalette
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (QApplication, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
                             QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QSizePolicy,
                             QStackedWidget, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from icons import icon as glyph, icon_button
from speech import Speaker
from schedules import Schedules, due_messages
from worktrees import Worktrees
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
        self.nav_history = []
        self.nav_index = -1
        self.project_filter = None
        self.speaker = Speaker(self)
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
        rail = QFrame(objectName="rail")
        rail.setFixedWidth(49)
        rail_box = QVBoxLayout(rail)
        rail_box.setContentsMargins(5, 9, 5, 10)
        rail_box.setSpacing(10)
        for name, title, slot in (("home", "全部对话", self.home), ("search", "搜索对话", self.search_chats),
                                  ("clock", "定时消息", self.schedules), ("archive", "归档", self.archives), ("git-branch", "Git 工作树", self.worktrees),
                                  ("terminal-2", "项目终端", self.toggle_terminal)):
            rail_box.addWidget(icon_button(name, title, slot, 21))
        rail_box.addStretch()
        rail_box.addWidget(icon_button("command", "命令菜单", self.palette))
        rail_box.addWidget(icon_button("key", "更换 API Key", self.change_key))
        row.addWidget(rail)
        self.side = QFrame(objectName="side")
        self.side.setFixedWidth(224)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(10, 13, 10, 12)
        side.setSpacing(7)
        brand = QHBoxLayout()
        brand.addWidget(QLabel("通用 Agent", objectName="brand"), 1)
        brand.addWidget(icon_button("search", "搜索对话 · Ctrl+K", self.search_chats, 17))
        side.addLayout(brand)
        new = button("  新聊天", self.new_chat, "newChat")
        new.setIcon(glyph("edit", size=18))
        side.addWidget(new)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("搜索标题、正文或项目")
        self.search.setAccessibleName("按标题、内容或项目搜索")
        self.search.textChanged.connect(self.refresh_list)
        side.addWidget(self.search)
        self.search.hide()
        self.archive = QPushButton("查看全部对话")
        self.archive.setCheckable(True)
        self.archive.toggled.connect(self.refresh_list)
        self.archive.clicked.connect(self.home)
        side.addWidget(self.archive)
        self.archive.hide()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(0)
        self.tree.setRootIsDecorated(False)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setTextElideMode(Qt.ElideRight)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.chat_menu)
        self.tree.itemClicked.connect(self.clicked)
        self.tree.itemActivated.connect(self.clicked)
        self.tree.itemCollapsed.connect(lambda i: self.collapsed.add(i.data(0, Qt.UserRole)))
        self.tree.itemExpanded.connect(lambda i: self.collapsed.discard(i.data(0, Qt.UserRole)))
        side.addWidget(self.tree, 1)
        open_project = button("  打开项目", self.choose_folder, "newChat")
        open_project.setIcon(glyph("folder-plus", size=17))
        side.addWidget(open_project)
        row.addWidget(self.side)

        surface = QFrame(objectName="chatSurface")
        content = QVBoxLayout(surface)
        content.setContentsMargins(1, 1, 1, 1)
        content.setSpacing(0)
        row.addWidget(surface, 1)
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(15, 9, 13, 9)
        toolbar.setSpacing(4)
        navigation = QWidget()
        nav = QHBoxLayout(navigation)
        nav.setContentsMargins(6, 0, 8, 0)
        nav.setSpacing(4)
        nav.addWidget(icon_button("layout-sidebar", "显示或隐藏侧栏 · Ctrl+B", self.toggle_sidebar))
        self.back = icon_button("arrow-left", "后退 · Alt+Left", lambda: self.navigate(-1), 16)
        self.forward = icon_button("arrow-right", "前进 · Alt+Right", lambda: self.navigate(1), 16)
        nav.addWidget(self.back)
        nav.addWidget(self.forward)
        self.menuBar().setCornerWidget(navigation, Qt.TopLeftCorner)
        toolbar.addWidget(icon_button("folder", "打开当前项目文件夹", self.open_folder, 18))
        self.title = QLabel(objectName="chatTitle")
        self.title.setTextFormat(Qt.PlainText)
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        toolbar.addSpacing(5)
        toolbar.addWidget(self.title, 1)
        self.model_btn = ModelButton(self)
        self.model_btn.selected.connect(self.select_model)
        self.key_btn = icon_button("key", "更换 API Key", self.change_key)
        self.diff_btn = icon_button("layout-sidebar-right", "文件与改动 · Ctrl+Shift+D", self.toggle_changes)
        self.term_btn = icon_button("terminal-2", "项目终端", self.toggle_terminal)
        self.diff_btn.setCheckable(True)
        self.term_btn.setCheckable(os.name != "nt")
        self.more = icon_button("dots", "对话操作")
        self.more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.more)
        menu.addAction("在文件管理器中打开项目", self.open_folder)
        menu.addAction("复制最近回复", self.copy_reply)
        menu.addAction("重命名对话", self.rename_active)
        menu.addAction("查看额度详情", self.show_quota)
        menu.addAction("查找对话正文", lambda: self.current().open_find())
        self.more.setMenu(menu)
        for widget in (self.more, icon_button("upload", "导出对话为 Markdown", self.export_chat),
                       self.key_btn, self.diff_btn):
            toolbar.addWidget(widget)
        content.addLayout(toolbar)
        self.quota = QuotaPanel(self)
        side.addWidget(self.quota)
        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)

        self.changes = Changes()
        self.changes.quoted.connect(self.quote_diff)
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

        self.commands = [
            ("文件", "新聊天", "Ctrl+N", self.new_chat), ("文件", "打开项目", "Ctrl+O", self.choose_folder),
            ("文件", "Git 工作树", "", self.worktrees), ("文件", "定时消息", "", self.schedules),
            ("编辑", "插入 Claude Code 技能", "", self.skills), ("文件", "导出对话", "", self.export_chat),
            ("编辑", "搜索所有对话", "Ctrl+K", self.search_chats),
            ("编辑", "在对话中查找", "Ctrl+F", lambda: self.current().open_find()),
            ("编辑", "重命名对话", "", self.rename_active), ("编辑", "更换 API Key", "", self.change_key),
            ("视图", "显示或隐藏侧栏", "Ctrl+B", self.toggle_sidebar), ("视图", "项目终端", "Ctrl+`", self.toggle_terminal),
            ("视图", "文件与改动", "Ctrl+Shift+D", self.toggle_changes), ("视图", "归档", "", self.archives),
            ("视图", "后退", "Alt+Left", lambda: self.navigate(-1)), ("视图", "前进", "Alt+Right", lambda: self.navigate(1)),
            ("视图", "放大正文", "Ctrl++", lambda: self.zoom(1)), ("视图", "缩小正文", "Ctrl+-", lambda: self.zoom(-1)),
            ("视图", "还原字号", "Ctrl+0", lambda: self.zoom(0)), ("视图", "命令菜单", "Ctrl+Shift+P", self.palette), ("帮助", "快捷键", "", self.shortcuts)]
        menus = {}
        for section, title, hotkey, handler in self.commands:
            if section not in menus:
                menus[section] = self.menuBar().addMenu(section)
            act = menus[section].addAction(title, handler)
            if hotkey:
                act.setShortcut(QKeySequence(hotkey))
        saved = self.settings.value("geometry")
        if saved:
            self.restoreGeometry(saved)
        size = self.settings.value("textSize", 16, type=int)
        self.setStyleSheet(f"QTextBrowser#assistant, QTextBrowser#user {{ font-size: {size}px; }}")
        self.refresh_list()
        recent = self.history.chats()
        last_id = str(self.settings.value("chat", ""))
        chosen = next((r for r in recent if str(r["id"]) == last_id), None)
        if chosen is None and recent and last_id != "draft":
            chosen = max(recent, key=lambda r: (r["touched"], r["id"]))
        if chosen is not None:
            self.open_chat(dict(chosen))
        else:
            self.new_chat(folder=self.settings.value("folder", self.default_folder))

        self.schedule_since = int(time.time())
        self.schedule_timer = QTimer(self, interval=5000)
        self.schedule_timer.timeout.connect(self.check_schedules)
        self.schedule_timer.start()

    def schedules(self):
        Schedules(self.history, self.current(), self).exec_()

    def check_schedules(self):
        if self.closing:
            return
        now = int(time.time())
        chats = due_messages(self.history, self.schedule_since, now)
        self.schedule_since = now
        for cid, paused in chats.items():
            row = self.history.chat(cid)
            pane = self.panes.get(cid)
            if not pane:
                pane = self.make_pane(cid, row["folder"], row)
            pane.refresh_queue()
            if not paused and not pane.run:
                pane.start_next()

    def skills(self):
        pane = self.current()
        skills = {}
        for root in (Path.home() / ".claude/skills", Path(pane.folder) / ".claude/skills"):
            for path in sorted(root.glob("*/SKILL.md")):
                skills[path.parent.name] = path
        if not skills:
            QMessageBox.information(self, "Claude Code 技能", "可以将技能放入项目的 .claude/skills/名称/SKILL.md，或用户目录下的 .claude/skills。")
            return
        name, ok = QInputDialog.getItem(self, "插入 Claude Code 技能", "选择后切换到完整编程模式，并在草稿中插入技能命令。", list(skills), 0, False)
        if ok:
            pane.options["mode"] = "manual"
            self.history.save_options(pane.draft_key(), pane.options)
            pane.update_access_button()
            if not pane.run:
                pane.show_ready()
            if skills[name].is_relative_to(Path(pane.folder) / ".claude/skills"):
                pane.attach_files([str(skills[name])])
                pane.input.setPlainText("请按附件中的 " + name + " 技能处理：" + pane.input.toPlainText())
            else:
                pane.input.setPlainText("/" + name + " " + pane.input.toPlainText())
            pane.input.moveCursor(pane.input.textCursor().End)
            pane.input.setFocus()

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
        self.side.show()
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
        self.search.show()
        self.search.setFocus()
        self.search.selectAll()

    def toggle_sidebar(self):
        self.side.setVisible(not self.side.isVisible())

    def refresh_list(self, *_):
        current = self.current()
        self.tree.blockSignals(True)
        self.tree.clear()
        def section(label):
            item = QTreeWidgetItem(self.tree, [label])
            item.setFlags(Qt.ItemIsEnabled)
            item.setForeground(0, QColor("#727781"))
            from PyQt5.QtCore import QSize
            item.setSizeHint(0, QSize(0, 35))
            return item

        search = self.search.text().strip()
        archived = self.archive.isChecked()
        rows = [dict(r) for r in self.history.chats(search, archived)]
        if self.project_filter and not search and not archived:
            rows = [r for r in rows if r["folder"] == self.project_filter]
        def entry(chat):
            pane = self.panes.get(chat["id"])
            suffix = "  ·  待确认" if pane and pane.requests else ("  ·  运行中" if pane and pane.run else "")
            i = QTreeWidgetItem(self.tree, [chat["title"] + suffix])
            i.setToolTip(0, chat["title"] + "\n" + chat["folder"])
            i.setData(0, Qt.UserRole, chat)
            if current and current.chat_id == chat["id"]:
                self.tree.setCurrentItem(i)
        if not search and not archived:
            pinned = [r for r in rows if r["pinned"]]
            if pinned:
                section("置顶")
                for chat in pinned:
                    entry(chat)
            section("项目")
            for folder in self.history.projects():
                i = QTreeWidgetItem(self.tree, [Path(folder).name or folder])
                i.setIcon(0, glyph("folder", size=16))
                i.setData(0, Qt.UserRole, ("project", folder))
                i.setToolTip(0, folder)
        section("已归档" if archived else ("搜索结果" if search else
                (Path(self.project_filter).name + " 的对话" if self.project_filter else "最近")))
        for chat in rows:
            if archived or search or not chat["pinned"]:
                entry(chat)
        if current and not current.chat_id and not search and not archived:
            i = QTreeWidgetItem(self.tree, ["新聊天"])
            i.setData(0, Qt.UserRole, ("draft", current.folder))
            self.tree.setCurrentItem(i)
        if current:
            self.title.setText(current.heading.text())
            self.title.setToolTip(current.heading.text() + "\n" + current.folder)
        self.tree.blockSignals(False)

    def clicked(self, item, _column=0):
        data = item.data(0, Qt.UserRole)
        if isinstance(data, dict):
            self.open_chat(data)
        elif isinstance(data, tuple):
            if data[0] == "project":
                self.project_filter = data[1]
            self.new_chat(folder=data[1])

    def new_chat(self, _checked=False, folder=None):
        folder = str(folder or (self.current().folder if self.current() else self.default_folder))
        self.history.remember_project(folder)
        self.search.clear()
        self.archive.hide()
        self.archive.setChecked(False)
        self.open_pane(("draft", folder), folder)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "打开项目", self.current().folder)
        if folder:
            self.new_chat(folder=folder)

    def open_chat(self, chat):
        self.open_pane(chat["id"], chat["folder"], chat)

    def make_pane(self, key, folder, chat):
        p = ChatPane(self.history, folder, chat)
        p.transcript.forked.connect(lambda mid: self.fork_chat(p, mid))
        p.transcript.speak.connect(self.read_aloud)
        p.transcript.project_link.connect(self.preview_link)
        self.panes[key] = p
        self.stack.addWidget(p)
        p.created.connect(lambda cid: self.created(p, cid))
        p.changed.connect(self.refresh_list)
        p.turn_finished.connect(lambda: self.finished(p))
        return p

    def open_pane(self, key, folder, chat=None):
        p = self.panes.get(key) or self.make_pane(key, folder, chat)
        if self.nav_index < 0 or self.nav_history[self.nav_index] is not p:
            del self.nav_history[self.nav_index + 1:]
            self.nav_history.append(p)
            self.nav_index += 1
        self.back.setEnabled(self.nav_index > 0)
        self.forward.setEnabled(self.nav_index + 1 < len(self.nav_history))
        self.stack.setCurrentWidget(p)
        p.model_layout.addWidget(self.model_btn)
        self.model_btn.show()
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
        if data is None:
            return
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

    def home(self):
        self.project_filter = None
        self.archive.setChecked(False)
        self.archive.hide()
        self.search.clear()
        self.search.hide()
        self.side.show()
        self.refresh_list()

    def archives(self):
        self.project_filter = None
        self.search.clear()
        self.side.show()
        self.archive.show()
        self.archive.setChecked(True)

    def navigate(self, step):
        index = self.nav_index + step
        if 0 <= index < len(self.nav_history):
            self.nav_index = index
            p = self.nav_history[index]
            self.open_pane(p.chat_id or ("draft", p.folder), p.folder)

    def fork_chat(self, pane, message):
        cid = self.history.fork(pane.chat_id, message)
        self.history.save_options(f"chat:{cid}", {k:v for k,v in pane.options.items() if k != "access"})
        self.open_chat(dict(next(r for r in self.history.chats() if r["id"] == cid)))

    def palette(self):
        from PyQt5.QtWidgets import QCompleter
        dialog = QInputDialog(self)
        dialog.setWindowTitle("命令菜单")
        dialog.setLabelText("查找命令或跳转到对话")
        commands = {title: fn for _,title,_,fn in self.commands if title != "命令菜单"}
        for row in self.history.chats():
            commands["对话 · " + row["title"] + f'  (#{row["id"]})'] = lambda chat=dict(row): self.open_chat(chat)
        dialog.setComboBoxItems(list(commands))
        dialog.setComboBoxEditable(True)
        from PyQt5.QtWidgets import QComboBox
        combo = dialog.findChild(QComboBox)
        combo.completer().setFilterMode(Qt.MatchContains)
        combo.completer().setCompletionMode(QCompleter.PopupCompletion)
        combo.lineEdit().selectAll()
        if dialog.exec_() and dialog.textValue() in commands:
            commands[dialog.textValue()]()

    def zoom(self, step):
        old = self.settings.value("textSize", 16, type=int)
        size = max(12, min(26, old + step)) if step else 16
        self.settings.setValue("textSize", size)
        self.setStyleSheet(f"QTextBrowser#assistant, QTextBrowser#user {{ font-size: {size}px; }}")

    def shortcuts(self):
        QMessageBox.information(self, "快捷键", "\n".join(f"{key}　{title}" for _,title,key,_ in self.commands if key)
                                + "\nEnter　发送或加入队列\nShift+Enter　换行")

    def worktrees(self):
        dialog = Worktrees(self.current().folder, self)
        dialog.opened.connect(lambda folder: self.new_chat(folder=folder))
        dialog.exec_()
        dialog.deleteLater()

    def export_chat(self):
        pane = self.current()
        if not pane.chat_id:
            self.statusBar().showMessage("发送第一条消息后可以导出对话。", 3000)
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出聊天正文", str(Path(pane.folder) / "对话.md"), "Markdown (*.md)")
        if path:
            rows = self.history.visible_messages(pane.chat_id)
            text = ["# " + pane.heading.text()]
            for role, body in rows:
                text.extend(["## " + ("你" if role == "user" else "助手"), body])
            try:
                Path(path).write_text("\n\n".join(text) + "\n", encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, "导出失败", str(exc))

    def read_aloud(self, body):
        try:
            self.speaker.toggle(body)
        except RuntimeError as exc:
            self.statusBar().showMessage(str(exc), 8000)

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.current().folder))

    def copy_reply(self):
        row = self.history.db.execute("SELECT body FROM messages WHERE chat=? AND role='assistant' ORDER BY id DESC LIMIT 1",
                                      (self.current().chat_id,)).fetchone()
        if row:
            QApplication.clipboard().setText(row["body"])

    def quote_diff(self, patch):
        pane = self.current()
        cursor = pane.input.textCursor()
        cursor.movePosition(cursor.End)
        cursor.insertText(("\n\n" if pane.input.toPlainText() else "") + patch + "\n")
        pane.input.setTextCursor(cursor)
        pane.input.setFocus()

    def preview_link(self, url):
        folder = Path(self.current().folder).resolve()
        raw = url.toLocalFile() if url.isLocalFile() else url.path()
        try:
            path = (folder / raw).resolve()
            if not path.is_relative_to(folder) or not path.is_file():
                self.statusBar().showMessage("当前项目中找不到这个文件。", 3500)
                return
        except (ValueError, OSError, RuntimeError):
            self.statusBar().showMessage("无法打开此文件路径。", 3500)
            return
        self.changes_dock.show()
        self.project_tabs.setCurrentWidget(self.project_files)
        self.project_files.set_folder(str(folder))
        line = url.fragment().removeprefix("L")
        self.project_files.select_file(path, int(line) if line.isascii() and line.isdigit() and len(line) <= 8 else 1)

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
        self.speaker.stop()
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


def apply_theme(app):
    palette = app.palette()
    for role, color in [(QPalette.Window, "#ffffff"), (QPalette.Base, "#ffffff"),
                        (QPalette.Text, "#24272c"), (QPalette.WindowText, "#24272c"),
                        (QPalette.ButtonText, "#24272c"), (QPalette.Button, "#f5f6f7"),
                        (QPalette.Highlight, "#3768b6"), (QPalette.Link, "#245eb1")]:
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(Path(__file__).with_name("style.qss").read_text(encoding="utf-8"))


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
    apply_theme(app)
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
