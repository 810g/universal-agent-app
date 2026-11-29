"""Conversation rendering. Agent activity is grouped by user turn, including on replay."""
import math

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QTextCursor, QTextDocument
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QScrollArea, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget)
from icons import icon, icon_button


class MessageText(QTextBrowser):
    def __init__(self, role):
        super().__init__()
        self.setObjectName(role)
        self.setFrameShape(QFrame.NoFrame)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setOpenLinks(False)
        self.anchorClicked.connect(lambda url: QDesktopServices.openUrl(url) if url.scheme() in ("http", "https") else None)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(1)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName({"assistant":"助手回复", "user":"你的消息", "notice":"运行提示"}.get(role, role))

    def loadResource(self, kind, url):
        return None

    def fit_height(self, *_):
        self.setFixedHeight(max(24, math.ceil(self.document().size().height()) + 4))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.document().setTextWidth(max(1, self.viewport().width()))
        self.fit_height()

    def markdown(self, body):
        self.document().setMarkdown(body, QTextDocument.MarkdownFeatures(
            QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML))
        self.fit_height()


class Activity(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("activity")
        self.entries = []
        self.count = self.failures = 0
        self.verb = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.toggle = QPushButton(objectName="activityToggle")
        self.toggle.setCheckable(True)
        self.toggle.setToolTip("展开或收起本轮工具和运行记录")
        self.toggle.toggled.connect(self.refresh)
        layout.addWidget(self.toggle, 0, Qt.AlignLeft)
        self.details = MessageText("activityDetails")
        self.details.hide()
        layout.addWidget(self.details)

    def append(self, role, body, live=False):
        self.entries.append(body)
        if role == "tool" and not body.startswith(("已允许 ", "已拒绝 ")):
            self.count += 1
            name = body.split(None, 1)[0] if body.strip() else ""
            self.verb = {"Read":"读取文件", "Bash":"执行命令", "Edit":"编辑文件", "Write":"写入文件",
                         "Grep":"搜索内容", "Glob":"查找文件"}.get(name, "调用工具")
        if role == "tool_error":
            self.failures += 1
        self.refresh(live=live)

    def refresh(self, _checked=False, live=False):
        expanded = self.toggle.isChecked()
        label = ("正在" + self.verb) if live and self.verb else "运行记录"
        if self.count:
            label += f"  ·  {self.count} 次工具调用"
        if self.failures:
            label += f"  ·  {self.failures} 次失败"
        self.toggle.setIcon(icon("chevron-down" if expanded else "chevron-right", "#777b82", 14))
        self.toggle.setText(label)
        if expanded:
            self.details.setPlainText("\n\n".join(self.entries))
        self.details.setVisible(expanded)


class Transcript(QScrollArea):
    rated = pyqtSignal(int, int)
    forked = pyqtSignal(int)
    speak = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("transcript")
        self.setAccessibleName("对话记录")
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget(objectName="paper")
        shell = QHBoxLayout(host)
        shell.setContentsMargins(12, 0, 12, 0)
        self.page = QWidget(objectName="paper")
        self.page.setMaximumWidth(850)
        shell.addWidget(self.page)
        self.rows = QVBoxLayout(self.page)
        self.rows.setAlignment(Qt.AlignTop)
        self.rows.setContentsMargins(6, 14, 6, 12)
        self.rows.setSpacing(14)
        self.setWidget(host)
        self.partial = ""
        self.live = self.group = None
        self.trailing = []
        self.readers = []
        self.follow_tail = True
        self.verticalScrollBar().valueChanged.connect(self.scrolled)
        self.verticalScrollBar().rangeChanged.connect(self.follow)
        self.find_query = ""
        self.find_index = -1

    def scrolled(self, value):
        self.follow_tail = value >= self.verticalScrollBar().maximum() - 36

    def follow(self, _, high):
        if self.follow_tail:
            self.verticalScrollBar().setValue(high)

    def make_row(self, role):
        row = QWidget()
        box = QVBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        outer = QHBoxLayout()
        box.addLayout(outer)
        reader = MessageText(role)
        if role == "user":
            outer.addStretch(1)
            bubble = QFrame(objectName="bubble")
            inner = QVBoxLayout(bubble)
            inner.setContentsMargins(13, 7, 13, 7)
            inner.addWidget(reader)
            outer.addWidget(bubble, 0)
        else:
            outer.addWidget(reader)
        self.rows.addWidget(row)
        self.readers.append(reader)
        return row, reader, box

    def stream(self, text):
        if not text:
            return
        if self.live is None:
            self.live = self.make_row("assistant")
        cursor = self.live[1].textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        self.partial += text

    def add(self, role, body, message_id=None, rating=0, live=False):
        if role == "user":
            self.finish_turn()
            self.group = None
        if role in ("tool", "tool_error", "activity"):
            if self.group is None:
                self.group = Activity()
                self.rows.addWidget(self.group)
            for widget, reader, text in self.trailing:
                self.readers.remove(reader)
                self.rows.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
                self.group.append("activity", text)
            self.trailing.clear()
            self.group.append(role, body, live)
            return
        if role == "usage":
            self.show_usage(body)
            return
        if role == "assistant" and self.live:
            widget, reader, box = self.live
            self.live = None
            self.partial = ""
        else:
            widget, reader, box = self.make_row(role)
        if role == "assistant":
            reader.markdown(body)
            self.trailing.append((widget, reader, body))
            if message_id:
                self.actions(box, body, message_id, rating)
        else:
            reader.setPlainText(body)
            if role == "user":
                width = reader.fontMetrics().horizontalAdvance(max(body.splitlines() or [""], key=len))
                reader.setProperty("preferredWidth", min(600, max(32, width + 12)))
                self.fit_user(reader)
        if self.group:
            self.group.refresh()

    def fit_user(self, reader):
        reader.setFixedWidth(min(max(65, self.viewport().width() - 80), reader.property("preferredWidth")))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for reader in getattr(self, "readers", []):
            if reader.property("preferredWidth"):
                self.fit_user(reader)

    def actions(self, box, body, message_id, rating):
        bar = QHBoxLayout()
        bar.setSpacing(2)
        box.addLayout(bar)
        copy = icon_button("copy", "复制回复", size=15)
        def copied():
            QApplication.clipboard().setText(body)
            copy.setIcon(icon("check", "#357458", 15))

        copy.clicked.connect(copied)
        bar.addWidget(copy)
        votes = {}
        def vote(value):
            rating = value if votes[value].isChecked() else 0
            for num, btn in votes.items():
                btn.setChecked(num == rating)
            self.rated.emit(message_id, rating)
        for value, symbol, title in [(1,"thumb-up","有帮助"), (-1,"thumb-down","没有帮助")]:
            btn = icon_button(symbol, title, size=15)
            votes[value] = btn
            btn.setCheckable(True)
            btn.setChecked(value == rating)
            btn.clicked.connect(lambda _, num=value: vote(num))
            bar.addWidget(btn)
        bar.addWidget(icon_button("volume", "朗读或停止朗读回复", lambda: self.speak.emit(body), 15))
        more = icon_button("dots", "更多回复操作", size=15)
        menu = QMenu(more)
        menu.addAction("从这条回复创建对话分支", lambda: self.forked.emit(message_id))
        more.setMenu(menu)
        more.setPopupMode(more.InstantPopup)
        bar.addWidget(more)
        bar.addStretch()

    def show_usage(self, body):
        if self.group is None:
            self.group = Activity()
            index = self.rows.indexOf(self.trailing[0][0]) if self.trailing else self.rows.count()
            self.rows.insertWidget(index, self.group)
        self.group.append("usage", body)
        self.group.toggle.setToolTip(body + "\n点击查看本轮明细")
        if not self.group.count:
            self.group.toggle.setAccessibleName("本轮用量与运行记录")

    def finish_turn(self):
        if self.group:
            self.group.refresh()
        self.trailing.clear()

    def find_text(self, query, previous=False):
        hits = []
        if query:
            for reader in self.readers:
                cursor = QTextCursor(reader.document())
                while True:
                    cursor = reader.document().find(query, cursor)
                    if cursor.isNull():
                        break
                    hits.append((reader, cursor))
        if not hits:
            self.find_query = ""
            return "未找到" if query else ""
        if self.find_query != query:
            self.find_index = len(hits)-1 if previous else 0
        else:
            self.find_index = (self.find_index + (-1 if previous else 1)) % len(hits)
        self.find_query = query
        reader, cursor = hits[self.find_index]
        reader.setTextCursor(cursor)
        self.ensureWidgetVisible(reader, 8, 20)
        self.ensureVisible(0, reader.mapTo(self.widget(), reader.cursorRect(cursor).center()).y(), 4, 32)
        return f"{self.find_index+1}/{len(hits)}"
