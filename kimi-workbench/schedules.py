import json
from datetime import datetime, timedelta
from PyQt5.QtCore import QDateTime, Qt
from PyQt5.QtWidgets import (QComboBox, QDateTimeEdit, QDialog, QFormLayout, QHBoxLayout, QLabel,
                             QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout)


class Schedules(QDialog):
    def __init__(self, history, pane, parent):
        super().__init__(parent)
        self.history, self.pane = history, pane
        self.setWindowTitle("定时消息")
        self.resize(510, 410)
        root = QVBoxLayout(self)
        self.list = QListWidget()
        root.addWidget(self.list)
        remove = QPushButton("取消选中的安排")
        remove.clicked.connect(self.remove)
        root.addWidget(remove, 0, Qt.AlignRight)
        self.note = QLabel("窗口打开时，到点加入指定对话。退出期间错过的时间会跳过。")
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        form = QFormLayout()
        root.addLayout(form)
        self.time = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.time.setCalendarPopup(True)
        self.time.setDisplayFormat("yyyy-MM-dd HH:mm")
        form.addRow("本地时间", self.time)
        self.repeat = QComboBox()
        for label, days in [("仅一次", 0), ("每天", 1), ("每周", 7)]:
            self.repeat.addItem(label, days)
        form.addRow("重复", self.repeat)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("到时发送到当前对话的消息")
        form.addRow("消息", self.text)
        add = QPushButton("添加到当前对话")
        add.clicked.connect(self.add)
        add.setEnabled(bool(pane.chat_id))
        if not pane.chat_id:
            add.setToolTip("发送第一条消息建立对话后可以安排。")
        root.addWidget(add, 0, Qt.AlignRight)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for r in self.history.db.execute("""SELECT s.*,c.title FROM schedules s JOIN chats c ON s.chat=c.id
                                             ORDER BY due"""):
            when = datetime.fromtimestamp(r["due"]).strftime("%m-%d %H:%M")
            repeat = {1:"每天",7:"每周"}.get(r["days"], "一次")
            item = QListWidgetItem(f'{when} · {repeat} · {r["title"]}　{r["body"]}')
            item.setData(Qt.UserRole, r["id"])
            self.list.addItem(item)

    def add(self):
        text = self.text.toPlainText().strip()
        due = self.time.dateTime().toSecsSinceEpoch()
        if not text or due <= QDateTime.currentSecsSinceEpoch():
            self.note.setText("请填写消息，并选择未来的时间。")
            return
        with self.history.db:
            self.history.db.execute("INSERT INTO schedules(chat,body,due,days) VALUES(?,?,?,?)",
                (self.pane.chat_id, text, due, self.repeat.currentData()))
        self.text.clear()
        self.refresh()

    def remove(self):
        item = self.list.currentItem()
        if item:
            with self.history.db:
                self.history.db.execute("DELETE FROM schedules WHERE id=?", (item.data(Qt.UserRole),))
            self.refresh()


def due_messages(history, previous, now):
    """Advance each schedule and enqueue it in one transaction, avoiding duplicate sends."""
    chats = {}
    with history.db:
        for row in list(history.db.execute("SELECT * FROM schedules WHERE due<=?", (now,))):
            chat = row["chat"]
            if row["due"] > previous:
                if chat not in chats:
                    chats[chat] = history.pending(chat).fetchone() is not None
                options = history.options(f"chat:{chat}")
                history.db.execute("""INSERT INTO pending(chat,body,files,options,position)
                    SELECT ?,?,'[]',?,COALESCE(MAX(position),0)+1 FROM pending WHERE chat=?""",
                    (chat, row["body"], json.dumps(options), chat))
            if row["days"]:
                date = datetime.fromtimestamp(row["due"])
                delta = timedelta(days=row["days"])
                while date.timestamp() <= now:
                    date += delta
                history.db.execute("UPDATE schedules SET due=? WHERE id=?", (int(date.timestamp()),row["id"]))
            else:
                history.db.execute("DELETE FROM schedules WHERE id=?", (row["id"],))
    return chats
