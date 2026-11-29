import json
from pathlib import Path
from PIL import Image
from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (QColor, QDesktopServices, QFont, QTextCharFormat, QTextCursor,
                         QTextDocument, QTextDocumentFragment)
from PyQt5.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                             QPlainTextEdit, QPushButton, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)
from attachments import dropped_paths, pasted_image, prepare_content, transcript_text
from claude import ACCESS_MODES, ClaudeRun
from options import ChatOptions


class MessageInput(QPlainTextEdit):
    submitted = pyqtSignal()
    files_dropped = pyqtSignal(list)
    image_pasted = pyqtSignal(object)

    def canInsertFromMimeData(self, source):
        return source.hasUrls() or source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        paths = [url.toLocalFile() for url in source.urls() if url.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
        elif source.hasImage():
            self.image_pasted.emit(source.imageData())
        else:
            super().insertFromMimeData(source)

    def __init__(self):
        super().__init__()
        self.composing = False

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        enter = event.key() in (Qt.Key_Return, Qt.Key_Enter)
        modifiers = event.modifiers() & ~Qt.KeypadModifier
        if enter and modifiers in (Qt.NoModifier, Qt.ControlModifier):
            if self.composing:
                QApplication.inputMethod().commit()
            elif not event.isAutoRepeat():
                self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Transcript(QTextBrowser):
    labels = {"user": ("你", "#b1c9fc"), "assistant": ("助手", "#ace4c1"),
              "tool": ("工具", "#b7c4d5"), "notice": ("运行提示", "#efc493")}

    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)
        self.anchorClicked.connect(self.open_link)
        self.document().setDocumentMargin(12)
        self.setAccessibleName("对话记录")
        self.live_start = None
        self.partial = ""

    def loadResource(self, kind, url):
        return None  # Messages can contain links. Loading media requires a separate action.

    def open_link(self, url):
        if url.scheme() in ("https", "http"):
            QDesktopServices.openUrl(url)

    def tail(self):
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.End)
        return cursor

    def at_bottom(self):
        bar = self.verticalScrollBar()
        return bar.value() >= bar.maximum() - 40

    def follow(self, enabled):
        if enabled:
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def header(self, role):
        cursor = self.tail()
        if not self.document().isEmpty():
            cursor.insertBlock()
            cursor.insertBlock()
        label, color = self.labels[role]
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        fmt.setFontWeight(QFont.DemiBold)
        cursor.insertText(label, fmt)
        cursor.insertBlock()
        cursor.setCharFormat(QTextCharFormat())
        return cursor

    def stream(self, text):
        follow = self.at_bottom()
        if self.live_start is None:
            cursor = self.header("assistant")
            self.live_start = cursor.position()
        else:
            cursor = self.tail()
        cursor.insertText(text, QTextCharFormat())
        self.partial += text
        self.follow(follow)

    def add(self, role, body):
        follow = self.at_bottom()
        if role == "assistant" and self.live_start is not None:
            cursor = self.tail()
            cursor.setPosition(self.live_start, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
            self.live_start = None
            self.partial = ""
        else:
            cursor = self.header(role)
        if role == "assistant":
            doc = QTextDocument()
            features = QTextDocument.MarkdownFeatures(
                QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML)
            doc.setMarkdown(body, features)
            cursor.insertFragment(QTextDocumentFragment(doc))
        else:
            cursor.insertText(body, QTextCharFormat())
        self.follow(follow)

    def reset(self):
        self.clear()
        self.partial = ""
        self.live_start = None


class Approval(QDialog):
    def __init__(self, name, inputs, parent):
        super().__init__(parent)
        self.setWindowTitle("Claude Code 请求确认")
        self.resize(595, 410)
        self.inputs = dict(inputs)
        self.answers = []
        layout = QVBoxLayout(self)
        heading = QLabel("允许这次 " + name + " 操作吗？")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        raw = QPlainTextEdit()
        raw.setReadOnly(True)
        raw.setPlainText(json.dumps(inputs, ensure_ascii=False, indent=2))
        raw.setAccessibleName("完整工具参数")
        layout.addWidget(raw, 1)
        if name == "AskUserQuestion":
            for question in inputs.get("questions", []):
                key = question.get("question", "")
                layout.addWidget(QLabel(key))
                answer = QLineEdit()
                answer.setPlaceholderText("填写你的回答")
                layout.addWidget(answer)
                self.answers.append((key, answer))
        buttons = QDialogButtonBox()
        allow = buttons.addButton("允许一次", QDialogButtonBox.AcceptRole)
        deny = buttons.addButton("拒绝", QDialogButtonBox.RejectRole)
        allow.setAutoDefault(False)
        deny.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def decision(self):
        if self.answers:
            self.inputs["answers"] = {q: field.text() for q, field in self.answers}
        return self.inputs


def button(text, callback, name=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.clicked.connect(callback)
    return b


class ChatPane(QWidget):
    created = pyqtSignal(int)
    changed = pyqtSignal()
    turn_finished = pyqtSignal()

    def __init__(self, history, folder, chat=None):
        super().__init__()
        self.history = history
        self.folder = str(folder)
        self.chat_id = chat["id"] if chat else None
        self.session = chat["session"] if chat else None
        self.run = None
        self.closing = False
        self.requests = {}
        main = QVBoxLayout(self)
        main.setContentsMargins(22, 14, 22, 16)
        main.setSpacing(8)
        self.heading = QLabel(objectName="heading")
        self.heading.setTextFormat(Qt.PlainText)
        self.heading.setWordWrap(True)
        title_row = QHBoxLayout()
        title_row.addWidget(self.heading, 1)
        self.access_btn = QPushButton()
        self.access_btn.setAccessibleName("当前对话的访问权限")
        self.access_menu = QMenu(self.access_btn)
        self.access_btn.setMenu(self.access_menu)
        for value, (label, description) in ACCESS_MODES.items():
            action = self.access_menu.addAction(f"{label}　{description}")
            action.setData(value)
            action.setCheckable(True)
        self.access_menu.triggered.connect(self.select_access)
        title_row.addWidget(self.access_btn)
        main.addLayout(title_row)
        self.path_label = QLabel(objectName="muted")
        self.path_label.setTextFormat(Qt.PlainText)
        self.path_label.setWordWrap(True)
        main.addWidget(self.path_label)
        line = QFrame(objectName="line")
        line.setFixedHeight(1)
        main.addWidget(line)
        self.views = QStackedWidget()
        empty = QWidget()
        center = QVBoxLayout(empty)
        center.addStretch()
        title = QLabel("你想在这个项目里做什么？", objectName="emptyTitle")
        title.setAlignment(Qt.AlignCenter)
        center.addWidget(title)
        center.addStretch()
        self.views.addWidget(empty)
        self.transcript = Transcript()
        self.views.addWidget(self.transcript)
        main.addWidget(self.views, 1)

        composer = QFrame(objectName="composer")
        self.composer = composer
        compose = QVBoxLayout(composer)
        compose.setContentsMargins(13, 10, 12, 10)
        self.queue_box = QWidget()
        queue_layout = QVBoxLayout(self.queue_box)
        queue_layout.setContentsMargins(0, 0, 0, 2)
        queue_header = QHBoxLayout()
        self.queue_label = QLabel(objectName="muted")
        queue_header.addWidget(self.queue_label, 1)
        self.resume_btn = button("继续队列", self.start_next)
        queue_header.addWidget(self.resume_btn)
        queue_header.addWidget(button("移除选中", self.withdraw))
        queue_layout.addLayout(queue_header)
        self.queued = QListWidget()
        self.queued.setAccessibleName("按发送顺序排列的待发送消息")
        self.queued.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        queue_layout.addWidget(self.queued)
        compose.addWidget(self.queue_box)
        self.input = MessageInput()
        self.input.setFixedHeight(74)
        self.input.setPlaceholderText("输入消息或拖入附件…  Enter 发送，Shift+Enter 换行")
        self.input.setAccessibleName("消息输入框")
        self.input.setTabChangesFocus(True)
        self.input.submitted.connect(self.send)
        compose.addWidget(self.input)
        self.file_row = QHBoxLayout()
        compose.insertLayout(1, self.file_row)
        controls = QHBoxLayout()
        self.attach_btn = button("＋", self.choose_files)
        self.attach_btn.setAccessibleName("添加附件")
        self.attach_btn.setToolTip("添加文件或图片，也可拖入输入框或粘贴截图")
        self.attach_btn.setFixedWidth(38)
        controls.addWidget(self.attach_btn)
        self.options = history.options(self.draft_key())
        self.update_access_button()
        self.mode_btn = button("", self.edit_options)
        self.mode_btn.setToolTip("选择思考强度和对话模式")
        controls.addWidget(self.mode_btn)
        self.input.files_dropped.connect(self.attach_files)
        self.input.image_pasted.connect(self.attach_image)
        self.approval_btn = button("查看确认", self.show_request)
        self.approval_btn.hide()
        controls.addWidget(self.approval_btn)
        self.status = QLabel(objectName="muted")
        controls.addWidget(self.status, 1)
        self.stop_btn = button("停止", self.stop_current)
        self.stop_btn.setToolTip("停止本轮并暂停队列")
        self.stop_btn.hide()
        controls.addWidget(self.stop_btn)
        self.send_btn = button("发送", self.send, "send")
        self.send_btn.setToolTip("Enter 发送，Shift+Enter 换行")
        controls.addWidget(self.send_btn)
        compose.addLayout(controls)
        main.addWidget(composer)

        self.heading.setText(chat["title"] if chat else "新对话")
        self.path_label.setText(self.folder)
        if chat:
            for role, body in history.messages(self.chat_id):
                self.transcript.add(role, body)
            self.views.setCurrentIndex(1)
        text, self.files = history.draft(self.draft_key())
        self.input.setPlainText(text)
        self.draft_timer = QTimer(self, interval=450, singleShot=True)
        self.draft_timer.timeout.connect(self.save_draft)
        self.input.textChanged.connect(self.draft_timer.start)
        self.show_files()
        self.show_ready()
        self.refresh_queue()
        for target in (self, self.input, self.input.viewport(), self.transcript, self.transcript.viewport()):
            target.setAcceptDrops(True)
            target.installEventFilter(self)

    def drop_hint(self, active):
        if self.composer.property("dragging") != active:
            self.composer.setProperty("dragging", active)
            self.composer.style().unpolish(self.composer)
            self.composer.style().polish(self.composer)
            self.composer.update()

    def eventFilter(self, target, event):
        kind = event.type()
        if kind == QEvent.DragLeave:
            self.drop_hint(False)
        if kind in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            mime = event.mimeData()
            paths = dropped_paths(mime)
            if (paths or mime.hasImage()) and event.possibleActions() & Qt.CopyAction:
                event.setDropAction(Qt.CopyAction)
                event.accept()
                self.drop_hint(kind != QEvent.Drop)
                if kind == QEvent.Drop:
                    if paths:
                        self.attach_files(paths)
                    else:
                        self.attach_image(mime.imageData())
                    self.input.setFocus()
                return True
        return super().eventFilter(target, event)

    def draft_key(self):
        return f"chat:{self.chat_id}" if self.chat_id else "project:" + self.folder

    def save_draft(self):
        self.draft_timer.stop()
        self.history.save_draft(self.draft_key(), self.input.toPlainText(), self.files)

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "添加文件或图片", self.folder)
        self.attach_files(files)

    def attach_files(self, paths):
        for path in paths:
            if (Path(path).is_file() or Path(path).is_dir()) and path not in self.files:
                self.files.append(path)
        self.show_files()
        self.save_draft()

    def attach_image(self, image):
        try:
            path = pasted_image(image, self.history.folder / "attachments")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "无法添加截图", str(exc))
            return
        self.attach_files([path])

    def show_files(self):
        while self.file_row.count():
            item = self.file_row.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        if self.files:
            summary = "、".join(Path(p).name for p in self.files)
            b = button(f"附件 ({len(self.files)})   {summary[:33]} ▾", self.manage_files)
            b.setToolTip("\n".join(self.files))
            self.file_row.addWidget(b)
            self.file_row.addStretch()

    def manage_files(self):
        menu = QMenu(self)
        for path in self.files:
            action = menu.addAction("移除 " + Path(path).name.replace("&","&&"))
            action.setToolTip(path)
            action.setData(path)
        b = self.file_row.itemAt(0).widget()
        action = menu.exec_(b.mapToGlobal(b.rect().bottomLeft()))
        if action:
            self.files.remove(action.data())
            self.show_files()
            self.save_draft()

    def show_request(self):
        if self.requests:
            dialog = next(iter(self.requests.values()))
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

    def hideEvent(self, event):
        for dialog in self.requests.values():
            dialog.hide()
        super().hideEvent(event)

    def show_ready(self):
        try:
            settings = json.loads((Path.home() / ".claude/settings.json").read_bytes())
            model = settings.get("env", {}).get("ANTHROPIC_MODEL") or "Claude Code"
        except (OSError, ValueError):
            model = "Claude Code"
        model = self.options.get("model") or model
        self.mode_btn.setText("计划 ▾" if self.options.get("mode") == "plan" else "编程 ▾")
        self.status.setText(model)

    def edit_options(self):
        dialog = ChatOptions(self.options, self)
        if dialog.exec_() == QDialog.Accepted:
            self.options.update(dialog.values())
            self.history.save_options(self.draft_key(), self.options)
            self.mode_btn.setText("计划 ▾" if self.options.get("mode") == "plan" else "编程 ▾")
            self.update_access_button()
            if not self.run:
                self.show_ready()
        dialog.deleteLater()

    def select_access(self, action):
        self.options["access"] = action.data()
        self.history.save_options(self.draft_key(), self.options)
        self.update_access_button()

    def update_access_button(self):
        access = self.options.get("access", "manual")
        for action in self.access_menu.actions():
            action.setChecked(action.data() == access)
        plan = self.options.get("mode") == "plan"
        label = "计划模式" if plan else ACCESS_MODES.get(access, ACCESS_MODES["manual"])[0]
        self.access_btn.setText("访问权限 · " + label)
        self.access_btn.setEnabled(not plan)
        self.access_btn.setToolTip("计划模式使用 Claude Code 的计划权限。" if plan else
                                   "只对当前对话生效。从下一轮开始使用，包括还在排队的消息。")

    def refresh_queue(self):
        selected = self.queued.currentItem()
        selected_id = selected.data(Qt.UserRole) if selected else None
        self.queued.clear()
        for row in self.history.pending(self.chat_id):
            display = transcript_text(row["body"], json.loads(row["files"]))
            item = QListWidgetItem(" ".join(display.split()))
            item.setData(Qt.UserRole, row["id"])
            item.setToolTip(display)
            self.queued.addItem(item)
            if row["id"] == selected_id:
                self.queued.setCurrentItem(item)
        count = self.queued.count()
        if count and self.queued.currentRow() < 0:
            self.queued.setCurrentRow(0)
        self.queued.setFixedHeight(min(count, 2) * max(26, self.queued.sizeHintForRow(0)) + 4)
        self.queue_label.setText(f"待发送 · {count} 条")
        self.queue_box.setVisible(count > 0)
        self.resume_btn.setVisible(self.run is None)
        self.send_btn.setText("加入队列" if self.run or count else "发送")

    def withdraw(self):
        item = self.queued.currentItem()
        if item:
            self.history.withdraw(self.chat_id, item.data(Qt.UserRole))
            self.refresh_queue()

    def stop_current(self):
        if self.run:
            self.status.setText("正在停止…")
            self.stop_btn.setEnabled(False)
            self.run.stop()

    def send(self):
        prompt = self.input.toPlainText().strip()
        if self.closing or not (prompt or self.files):
            return
        if not Path(self.folder).is_dir():
            QMessageBox.warning(self, "项目不可用", "项目文件夹已移动或删除。请重新选择项目。")
            return
        if self.chat_id is None:
            title = " ".join(prompt.split())[:38] or Path(self.files[0]).name
            self.history.save_draft(self.draft_key(), "", [])
            self.chat_id = self.history.create(self.folder, title)
            self.history.save_options(self.draft_key(), self.options)
            self.heading.setText(title)
            self.created.emit(self.chat_id)
        paused = self.run is None and self.queued.count() > 0
        self.history.enqueue(self.chat_id, prompt, self.files, self.options)
        self.files = []
        self.show_files()
        self.input.clear()
        self.save_draft()
        if self.run or paused:
            self.refresh_queue()
        else:
            self.start_next()
        self.input.setFocus()

    def start_next(self):
        if self.run or self.closing:
            return
        if not Path(self.folder).is_dir():
            self.status.setText("项目文件夹不可用，队列已暂停。")
            return
        row = self.history.pending(self.chat_id).fetchone()
        if row is None:
            return
        files = json.loads(row["files"])
        display = transcript_text(row["body"], files)
        try:
            prompt = prepare_content(row["body"], files)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            self.refresh_queue()
            self.status.setText("附件读取失败，队列已暂停：" + str(exc))
            return
        if not self.history.begin_next(self.chat_id, row["id"], display):
            return
        self.views.setCurrentIndex(1)
        self.transcript.add("user", display)
        self.run = ClaudeRun(self)
        self.run.delta.connect(self.transcript.stream)
        self.run.message.connect(self.record)
        self.run.status.connect(self.status.setText)
        self.run.session.connect(self.remember_session)
        self.run.permission.connect(self.ask)
        self.run.cancel_permission.connect(self.cancel_request)
        self.run.done.connect(self.completed)
        self.stop_btn.setEnabled(True)
        self.stop_btn.show()
        self.refresh_queue()
        self.status.setText("正在等待回复…")
        self.changed.emit()
        run_options = json.loads(row["options"])
        run_options["access"] = self.options.get("access", "manual")
        self.run.start(self.folder, prompt, self.session, run_options)

    def remember_session(self, session):
        if self.session != session:
            self.history.set_session(self.chat_id, session)
            self.session = session

    def record(self, role, text):
        if role != "assistant" and self.transcript.partial:
            self.record("assistant", self.transcript.partial)
        self.history.add(self.chat_id, role, text)
        self.transcript.add(role, text)

    def ask(self, request_id, name, inputs):
        dialog = Approval(name, inputs, self)
        dialog.setWindowTitle(Path(self.folder).name + " · " + self.heading.text() + " · 操作确认")
        self.requests[request_id] = dialog

        def resolve(result):
            if self.requests.pop(request_id, None) is not None and self.run:
                approved = result == QDialog.Accepted
                self.run.answer(request_id, approved, dialog.decision())
                self.status.setText("正在等待回复…")
                self.record("tool", ("已允许  " if approved else "已拒绝  ") + name)
            self.approval_btn.setVisible(bool(self.requests))
            self.changed.emit()
            dialog.deleteLater()
        dialog.finished.connect(resolve)
        self.status.setText("等待你确认 " + name)
        self.approval_btn.show()
        self.changed.emit()
        if self.isVisible():
            self.show_request()

    def cancel_request(self, request_id):
        dialog = self.requests.pop(request_id, None)
        if dialog:
            dialog.reject()

    def completed(self):
        if self.transcript.partial:
            self.record("assistant", self.transcript.partial)
        for request_id in list(self.requests):
            self.cancel_request(request_id)
        advance = self.run.succeeded
        self.run.deleteLater()
        self.run = None
        self.changed.emit()
        self.stop_btn.hide()
        self.show_ready()
        self.refresh_queue()
        self.turn_finished.emit()
        if self.queued.count():
            if advance and not self.closing:
                self.start_next()
            else:
                self.status.setText("队列已暂停")
