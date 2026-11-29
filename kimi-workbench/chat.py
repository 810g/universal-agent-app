import json
from pathlib import Path
from PIL import Image
from conversation import Transcript
from icons import icon, icon_button
from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QApplication, QGraphicsDropShadowEffect, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                             QPlainTextEdit, QInputDialog, QPushButton, QStackedWidget, QVBoxLayout, QWidget)
from attachments import IMAGE_TYPES, dropped_paths, pasted_image, prepare_content, transcript_text
from routing import auto_route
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
        main.setContentsMargins(10, 0, 10, 15)
        main.setSpacing(8)
        self.heading = QLabel(objectName="heading")
        self.heading.setTextFormat(Qt.PlainText)
        self.heading.setParent(self)
        self.heading.hide()
        self.access_btn = QPushButton()
        self.access_btn.setAccessibleName("当前对话的访问权限")
        self.access_menu = QMenu(self.access_btn)
        self.access_btn.setMenu(self.access_menu)
        for value, (label, description) in ACCESS_MODES.items():
            action = self.access_menu.addAction(f"{label}　{description}")
            action.setData(value)
            action.setCheckable(True)
        self.access_menu.triggered.connect(self.select_access)
        self.access_btn.setObjectName("access")
        self.find_bar = QWidget()
        find = QHBoxLayout(self.find_bar)
        find.setContentsMargins(6, 0, 6, 0)
        self.find_box = QLineEdit()
        self.find_box.setPlaceholderText("在此对话中查找")
        self.find_result = QLabel(objectName="muted")
        self.find_box.textChanged.connect(lambda _: self.find_in_chat())
        self.find_box.returnPressed.connect(self.find_in_chat)
        find.addWidget(self.find_box, 1)
        find.addWidget(self.find_result)
        find.addWidget(icon_button("arrow-up", "上一处", lambda: self.find_in_chat(True)))
        find.addWidget(icon_button("arrow-down", "下一处", self.find_in_chat))
        find.addWidget(icon_button("x", "关闭查找", self.find_bar.hide))
        main.addWidget(self.find_bar)
        self.find_bar.hide()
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
        self.transcript.rated.connect(history.rate)
        self.views.addWidget(self.transcript)
        main.addWidget(self.views, 1)

        composer = QFrame(objectName="composer")
        composer.setMaximumWidth(802)
        shadow = QGraphicsDropShadowEffect(composer)
        shadow.setColor(QColor(36, 44, 56, 24))
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 3)
        composer.setGraphicsEffect(shadow)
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
        queue_header.addWidget(icon_button("pencil", "编辑排队消息", self.edit_pending, 15))
        queue_header.addWidget(icon_button("arrow-up", "提前发送", lambda: self.move_pending(-1), 15))
        queue_header.addWidget(icon_button("arrow-down", "延后发送", lambda: self.move_pending(1), 15))
        queue_header.addWidget(icon_button("x", "移除选中", self.withdraw, 15))
        queue_layout.addLayout(queue_header)
        self.queued = QListWidget()
        self.queued.setAccessibleName("按发送顺序排列的待发送消息")
        self.queued.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        queue_layout.addWidget(self.queued)
        compose.addWidget(self.queue_box)
        self.input = MessageInput()
        self.input.setFixedHeight(62)
        self.input.setPlaceholderText("输入消息，或将文件拖到这里…")
        self.input.setAccessibleName("消息输入框")
        self.input.setTabChangesFocus(True)
        self.input.submitted.connect(self.send)
        compose.addWidget(self.input)
        self.file_row = QHBoxLayout()
        compose.insertLayout(1, self.file_row)
        controls = QHBoxLayout()
        self.attach_btn = icon_button("plus", "添加附件", self.choose_files)
        self.attach_btn.setAccessibleName("添加附件")
        self.attach_btn.setToolTip("添加文件或图片，也可拖入输入框或粘贴截图")
        self.attach_btn.setFixedWidth(38)
        controls.addWidget(self.attach_btn)
        self.options = history.options(self.draft_key())
        self.options.setdefault("mode", "manual" if chat else "auto")
        self.update_access_button()
        self.mode_btn = QPushButton()
        self.mode_btn.setAccessibleName("选择调用模式与思考强度")
        self.mode_menu = QMenu(self.mode_btn)
        self.mode_btn.setMenu(self.mode_menu)
        self.mode_menu.aboutToShow.connect(self.populate_modes)
        self.mode_btn.setToolTip("选择思考强度和对话模式")
        controls.addWidget(self.access_btn)
        self.input.files_dropped.connect(self.attach_files)
        self.input.image_pasted.connect(self.attach_image)
        self.approval_btn = button("查看确认", self.show_request)
        self.approval_btn.hide()
        controls.addWidget(self.approval_btn)
        self.status = QLabel(objectName="muted")
        self.status.setWordWrap(True)
        compose.insertWidget(0, self.status)
        controls.addStretch()
        self.model_layout = QHBoxLayout()
        self.model_layout.setContentsMargins(0, 0, 0, 0)
        controls.addLayout(self.model_layout)
        controls.addWidget(self.mode_btn)
        self.stop_btn = icon_button("square", "停止", self.stop_current, 15)
        self.stop_btn.setToolTip("停止本轮并暂停队列")
        self.stop_btn.hide()
        controls.addWidget(self.stop_btn)
        self.send_btn = icon_button("arrow-up", "发送", self.send, 20)
        self.send_btn.setObjectName("send")
        self.send_btn.setIcon(icon("arrow-up", "#ffffff", 20))
        self.send_btn.setFixedSize(34, 34)
        self.send_btn.setToolTip("Enter 发送，Shift+Enter 换行")
        controls.addWidget(self.send_btn)
        compose.addLayout(controls)
        cradle = QHBoxLayout()
        cradle.setContentsMargins(10, 0, 10, 0)
        cradle.addWidget(composer)
        main.addLayout(cradle)

        self.heading.setText(chat["title"] if chat else "新对话")

        if chat:
            for message in history.messages(self.chat_id):
                self.transcript.add(message["role"], message["body"], message["id"], message["rating"])
            self.transcript.finish_turn()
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

    def update_mode_label(self):
        mode = {"auto": "自动", "plan": "计划", "quick": "轻量问答"}.get(self.options.get("mode"), "编程")
        effort = {"high":"高", "max":"最高", "low":"低"}.get(self.options.get("effort"))
        self.mode_btn.setText(mode + (" · " + effort if effort and mode != "轻量问答" else ""))

    def show_ready(self):
        self.update_mode_label()
        self.status.clear()
        self.status.hide()

    def set_status(self, message):
        self.status.setText(message)
        self.status.setVisible(bool(message))

    def open_find(self):
        self.find_bar.show()
        self.find_box.setFocus()
        self.find_box.selectAll()

    def find_in_chat(self, previous=False):
        self.find_result.setText(self.transcript.find_text(self.find_box.text(), previous))

    def populate_modes(self):
        self.mode_menu.clear()
        for value, label in (("auto","自动 · 闲聊轻量回答，按需加载工具"), ("quick","轻量问答 · 无工具，低思考"),
                             ("manual","编程 · 完整工具集"), ("plan","计划 · 先制定方案")):
            action = self.mode_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.options.get("mode", "manual") == value)
            action.triggered.connect(lambda _, v=value: self.set_mode(v))
        self.mode_menu.addSeparator()
        self.mode_menu.addAction("设置思考强度…", self.edit_options)

    def set_mode(self, value):
        self.options["mode"] = value
        self.history.save_options(self.draft_key(), self.options)
        self.update_access_button()
        self.update_mode_label()

    def edit_options(self):
        dialog = ChatOptions(self.options, self)
        if dialog.exec_() == QDialog.Accepted:
            self.options.update(dialog.values())
            self.history.save_options(self.draft_key(), self.options)
            self.update_mode_label()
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
        plan = self.options.get("mode") in ("plan", "quick")
        label = ("无工具" if self.options.get("mode") == "quick" else "计划模式") if plan else ACCESS_MODES.get(access, ACCESS_MODES["manual"])[0]
        self.access_btn.setText(label)
        self.access_btn.setAccessibleName("访问权限 · " + label)
        self.access_btn.setEnabled(not plan)
        self.access_btn.setToolTip("轻量问答不使用工具。" if self.options.get("mode") == "quick" else
                                   "计划模式使用 Claude Code 的计划权限。" if plan else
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
        self.send_btn.setAccessibleName("加入队列" if self.run or count else "发送")

    def edit_pending(self):
        item = self.queued.currentItem()
        if not item:
            return
        row = next((r for r in self.history.pending(self.chat_id) if r["id"] == item.data(Qt.UserRole)), None)
        if row:
            text, ok = QInputDialog.getMultiLineText(self, "编辑排队消息", "消息", row["body"])
            if ok and (text.strip() or json.loads(row["files"])):
                self.history.edit_pending(self.chat_id, row["id"], text.strip())
                self.refresh_queue()

    def move_pending(self, step):
        item = self.queued.currentItem()
        if item:
            self.history.move_pending(self.chat_id, item.data(Qt.UserRole), step)
            self.refresh_queue()

    def withdraw(self):
        item = self.queued.currentItem()
        if item:
            self.history.withdraw(self.chat_id, item.data(Qt.UserRole))
            self.refresh_queue()

    def stop_current(self):
        if self.run:
            self.set_status("正在停止…")
            self.stop_btn.setEnabled(False)
            self.run.stop()

    def send(self):
        prompt = self.input.toPlainText().strip()
        if self.closing or not (prompt or self.files):
            return
        if not Path(self.folder).is_dir():
            QMessageBox.warning(self, "项目不可用", "项目文件夹已移动或删除。请重新选择项目。")
            return
        if self.options.get("mode") == "quick" and any(Path(f).is_dir() or Path(f).suffix.lower() not in IMAGE_TYPES for f in self.files):
            self.set_status("轻量问答可读图片。请切换到编程模式来读取本地文件或文件夹。")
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
            self.set_status("项目文件夹不可用，队列已暂停。")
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
            self.set_status("附件读取失败，队列已暂停：" + str(exc))
            return
        run_options = json.loads(row["options"])
        mode = run_options.get("mode")
        route = None
        project_prompt = None
        if mode == "auto":
            route = auto_route(row["body"], files, self.history.last_turn_used_tools(self.chat_id))
            if route == "decide":
                # Capture the project context before the current message is claimed, so a handoff sends it once.
                project_prompt = self.history.fork_prompt(self.chat_id, prompt)
        quick = mode == "quick" or route in ("greeting", "decide")
        if quick and route != "greeting":
            prompt = self.history.quick_prompt(self.chat_id, prompt)
        elif not quick:
            prompt = self.history.fork_prompt(self.chat_id, prompt)
        if not self.history.begin_next(self.chat_id, row["id"], display, quick):
            return
        self.views.setCurrentIndex(1)
        self.transcript.add("user", display)
        self.run = ClaudeRun(self)
        self.run.progress.connect(self.transcript.progress)
        self.run.progress.connect(lambda _: self.set_status("") if not self.requests else None)
        self.run.delta.connect(self.transcript.stream)
        self.run.delta.connect(lambda _: self.set_status("") if not self.requests else None)
        self.run.message.connect(self.record)
        self.run.status.connect(self.set_status)
        self.run.session.connect(self.remember_session)
        self.run.permission.connect(self.ask)
        self.run.cancel_permission.connect(self.cancel_request)
        self.run.done.connect(self.completed)
        self.stop_btn.setEnabled(True)
        self.stop_btn.show()
        self.refresh_queue()
        self.set_status("正在等待回复…")
        self.changed.emit()
        run_options["access"] = self.options.get("access", "manual")
        if mode == "auto":
            self.run.start(self.folder, prompt, self.session, run_options, route=route, project_prompt=project_prompt)
        else:
            self.run.start(self.folder, prompt, None if quick else self.session, run_options)

    def remember_session(self, session):
        self.history.set_session(self.chat_id, session)
        self.session = session

    def record(self, role, text):
        if role != "assistant" and self.transcript.partial:
            self.record("assistant", self.transcript.partial)
        mid = self.history.add(self.chat_id, role, text)
        self.transcript.add(role, text, mid, live=self.run is not None)
        if role == "tool" and not self.requests:
            self.set_status("")

    def ask(self, request_id, name, inputs):
        dialog = Approval(name, inputs, self)
        dialog.setWindowTitle(Path(self.folder).name + " · " + self.heading.text() + " · 操作确认")
        self.requests[request_id] = dialog

        def resolve(result):
            if self.requests.pop(request_id, None) is not None and self.run:
                approved = result == QDialog.Accepted
                self.run.answer(request_id, approved, dialog.decision())
                self.set_status("正在等待回复…")
                self.record("tool", ("已允许  " if approved else "已拒绝  ") + name)
            self.approval_btn.setVisible(bool(self.requests))
            self.changed.emit()
            dialog.deleteLater()
        dialog.finished.connect(resolve)
        self.set_status("等待你确认 " + name)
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
        self.transcript.finish_turn()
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
                self.set_status("队列已暂停")
