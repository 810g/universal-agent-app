"""Conversation rendering. Agent activity is grouped by user turn, including on replay."""
import math

from PyQt5.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import (QColor, QDesktopServices, QTextBlockFormat,
                         QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextFrameFormat, QTextLength)
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QScrollArea, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget)
from icons import icon, icon_button


class MessageText(QTextBrowser):
    project_link = pyqtSignal(QUrl)

    def __init__(self, role):
        super().__init__()
        self.code_buttons = []
        self.setObjectName(role)
        self.setFrameShape(QFrame.NoFrame)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setOpenLinks(False)
        self.anchorClicked.connect(self.open_link)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(1)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName({"assistant":"助手回复", "user":"你的消息", "notice":"运行提示"}.get(role, role))

    def open_link(self, url):
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        elif (url.isRelative() or url.isLocalFile()) and not url.host() and url.path():
            self.project_link.emit(url)

    def loadResource(self, kind, url):
        return None

    def fit_height(self, *_):
        self.setFixedHeight(max(24, math.ceil(self.document().size().height()) + 4))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.document().setTextWidth(max(1, self.viewport().width()))
        self.fit_height()

        self.position_code_buttons()

    def wheelEvent(self, event):
        event.ignore()  # Let the conversation scroll even when the pointer is over a message.

    def position_code_buttons(self):
        layout = self.document().documentLayout()
        for header, btn in self.code_buttons:
            if header.isValid():
                y = round(layout.blockBoundingRect(header).top())
                btn.move(max(0, self.viewport().width() - btn.width() - 10), y)

    def markdown(self, body, complete=True):
        for _, btn in self.code_buttons:
            btn.hide()
            btn.deleteLater()
        self.code_buttons.clear()
        doc = self.document()
        doc.setMarkdown(body, QTextDocument.MarkdownFeatures(
            QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML))
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        block = doc.begin()
        groups = []
        group = None
        while block.isValid():
            fmt = block.blockFormat()
            cursor = QTextCursor(block)
            if fmt.hasProperty(QTextFormat.BlockCodeFence):
                language = fmt.stringProperty(QTextFormat.BlockCodeLanguage)
                if group is None or group[1] != language:
                    group = (block.position(), language, [], [])
                    groups.append(group)
                group[2].append(block.text())
                group[3].append(block.position() + block.length() - 1)
                fmt.setLeftMargin(0)
                fmt.setRightMargin(0)
                fmt.setTopMargin(0)
                fmt.setBottomMargin(0)
                fmt.setLineHeight(124, QTextBlockFormat.ProportionalHeight)
                cursor.setPosition(block.position() + block.length() - 1, QTextCursor.KeepAnchor)
                chars = QTextCharFormat()
                chars.setFontFamilies(["Cascadia Mono", "DejaVu Sans Mono", "Consolas", "monospace"])
                chars.setFontFixedPitch(True)
                chars.setFontPointSize(10.5)
                chars.setForeground(QColor("#303744"))
                cursor.mergeCharFormat(chars)
            else:
                group = None
                fmt.setLineHeight(136, QTextBlockFormat.ProportionalHeight)
                if fmt.headingLevel():
                    fmt.setTopMargin(12 if block.previous().isValid() else 0)
                    fmt.setBottomMargin(4)
                elif cursor.currentList():
                    fmt.setTopMargin(2)
                    fmt.setBottomMargin(2)
                else:
                    fmt.setTopMargin(5 if block.previous().isValid() else 0)
                    fmt.setBottomMargin(6)
            QTextCursor(block).setBlockFormat(fmt)
            block = block.next()
        if complete:
            for position, language, lines, ends in reversed(groups):
                cursor = QTextCursor(doc)
                cursor.setPosition(position)
                cursor.setPosition(ends[-1], QTextCursor.KeepAnchor)
                panel = QTextFrameFormat()
                panel.setBackground(QColor("#f4f5f7"))
                panel.setPadding(10)
                panel.setWidth(QTextLength(QTextLength.PercentageLength, 100))
                frame = cursor.insertFrame(panel)
                cursor = frame.firstCursorPosition()
                cursor.insertBlock()
                header = cursor.block().previous()
                heading = QTextCursor(header)
                fmt = QTextBlockFormat()
                fmt.setLeftMargin(0)
                fmt.setRightMargin(28)
                fmt.setBottomMargin(4)
                fmt.setLineHeight(26, QTextBlockFormat.MinimumHeight)
                heading.setBlockFormat(fmt)
                chars = QTextCharFormat()
                chars.setForeground(QColor("#616872"))
                chars.setFontPointSize(9.5)
                heading.insertText(language or "代码", chars)
                code = "\n".join(lines)
                btn = icon_button("copy", "复制这段代码", lambda _, value=code: QApplication.clipboard().setText(value), 15)
                btn.setParent(self.viewport())
                btn.setFixedSize(26, 24)
                btn.show()
                self.code_buttons.append((header, btn))
                # QTextFrame inserts mandatory empty separator paragraphs around its contents.
                for pos in (frame.firstPosition()-1, frame.lastPosition(), frame.lastPosition()+1):
                    empty = doc.findBlock(pos)
                    if empty.isValid() and not empty.text():
                        compact = QTextBlockFormat()
                        compact.setLineHeight(3, QTextBlockFormat.FixedHeight)
                        QTextCursor(empty).setBlockFormat(compact)
        edit.endEditBlock()
        self.fit_height()
        self.position_code_buttons()


class Activity(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("activity")
        self.entries = []
        self.usage = []
        self.actions = {}
        self.preview = ""
        self.working = False
        self.preview_timer = QTimer(self, interval=100, singleShot=True)
        self.preview_timer.timeout.connect(self.render_details)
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
        if role == "usage":
            self.usage.append(body)
        else:
            self.entries.append(body)
        self.preview = ""
        self.working = live
        if role == "tool" and not body.startswith(("已允许 ", "已拒绝 ")):
            self.count += 1
            name = body.split(None, 1)[0] if body.strip() else ""
            self.verb = {"Read":"读取文件", "Bash":"执行命令", "Edit":"编辑文件", "Write":"写入文件",
                         "Grep":"搜索内容", "Glob":"查找文件"}.get(name, "调用工具")
            self.actions[self.verb] = self.actions.get(self.verb, 0) + 1
        if role == "tool_error":
            self.failures += 1
        self.refresh()

    def stream(self, text):
        first = not self.preview
        self.preview += text
        self.working = True
        if first:
            self.refresh()
        elif self.toggle.isChecked() and not self.preview_timer.isActive():
            self.preview_timer.start()

    def render_details(self):
        if self.toggle.isChecked():
            self.details.setPlainText("\n\n".join(filter(None, [*self.entries, self.preview, *self.usage])))

    def refresh(self, _checked=False):
        expanded = self.toggle.isChecked()
        if self.working:
            label = "正在整理回复" if self.preview or not self.verb else "正在" + self.verb
            if self.count:
                label += f"  ·  {self.count} 次操作"
        else:
            label = "，".join(f"{verb} {n} 次" for verb, n in self.actions.items())
            label = label or ("运行记录" if self.entries else "本轮用量")
        if self.failures:
            label += f"  ·  {self.failures} 次失败"
        self.toggle.setIcon(icon("chevron-down" if expanded else "chevron-right", "#777b82", 14))
        self.toggle.setText(label)
        self.render_details()
        self.details.setVisible(expanded)


class Transcript(QScrollArea):
    project_link = pyqtSignal(QUrl)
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
        self.page.setMaximumWidth(802)
        shell.addWidget(self.page)
        self.rows = QVBoxLayout(self.page)
        self.rows.setAlignment(Qt.AlignTop)
        self.rows.setContentsMargins(6, 20, 6, 16)
        self.rows.setSpacing(15)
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
        self.usage_btn = None
        self.stream_timer = QTimer(self, interval=85, singleShot=True)
        self.stream_timer.timeout.connect(self.render_stream)
        self.jump = icon_button("arrow-down", "回到最新消息", self.jump_to_latest, 17)
        self.jump.setParent(self.viewport())
        self.jump.setObjectName("jumpLatest")
        self.jump.setFixedSize(32, 32)
        self.jump.hide()

    def scrolled(self, value):
        self.follow_tail = value >= self.verticalScrollBar().maximum() - 36
        if hasattr(self, "jump"):
            self.jump.setVisible(not self.follow_tail)
            self.jump.raise_()

    def jump_to_latest(self):
        self.follow_tail = True
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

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
        reader.project_link.connect(self.project_link)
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
        self.partial += text
        if not self.stream_timer.isActive():
            self.stream_timer.start(180 if len(self.partial) > 6000 else 85)

    def render_stream(self):
        if self.live and self.partial:
            self.live[1].markdown(self.partial, complete=False)

    def activity(self):
        if self.group is None:
            self.group = Activity()
            self.rows.addWidget(self.group)
        return self.group

    def progress(self, text):
        if text:
            self.activity().stream(text)

    def add(self, role, body, message_id=None, rating=0, live=False):
        if role == "user":
            self.finish_turn()
            self.group = None
            self.usage_btn = None
        if role in ("tool", "tool_error", "activity"):
            self.activity()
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
            self.stream_timer.stop()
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
            self.group.preview = ""
            self.group.working = False
            self.group.refresh()

    def fit_user(self, reader):
        reader.setFixedWidth(min(max(65, int(self.page.width() * 0.77) - 25), reader.property("preferredWidth")))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "jump"):
            self.jump.move((self.viewport().width()-self.jump.width()) // 2, max(0, self.viewport().height()-40))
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
        self.usage_btn = QPushButton("用量", objectName="replyUsage")
        self.usage_btn.setAccessibleName("查看本轮用量")
        self.usage_btn.hide()
        bar.addWidget(self.usage_btn)
        bar.addStretch()

    def show_usage(self, body):
        group = self.activity()
        group.append("usage", body)
        group.toggle.setToolTip("\n".join(group.usage) + "\n点击查看本轮明细")

    def finish_turn(self):
        if self.group:
            group = self.group
            group.preview = ""
            group.working = False
            if not group.entries and (self.usage_btn or not group.usage):
                if group.usage:
                    details = "\n".join(group.usage)
                    self.usage_btn.setToolTip(details)
                    menu = QMenu(self.usage_btn)
                    for line in group.usage:
                        menu.addAction(line).setEnabled(False)
                    self.usage_btn.setMenu(menu)
                    self.usage_btn.show()
                self.rows.removeWidget(group)
                group.hide()
                group.deleteLater()
                self.group = None
            else:
                group.refresh()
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
