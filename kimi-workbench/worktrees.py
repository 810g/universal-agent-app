import os
from pathlib import Path
from PyQt5.QtCore import QProcess, Qt, pyqtSignal
from PyQt5.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QPushButton, QVBoxLayout)


class Worktrees(QDialog):
    opened = pyqtSignal(str)

    def __init__(self, folder, parent):
        super().__init__(parent)
        self.setWindowTitle("Git 工作树")
        self.resize(555, 340)
        self.folder = Path(folder)
        self.dest = None
        self.separator = b"\0"
        box = QVBoxLayout(self)
        self.items = QListWidget()
        self.items.itemDoubleClicked.connect(lambda _: self.open_selected())
        box.addWidget(self.items)
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        row = QHBoxLayout()
        box.addLayout(row)
        self.add = QPushButton("从当前提交创建…")
        self.add.setToolTip("在选定的空目录检出当前提交，单独修改文件")
        self.add.clicked.connect(self.create)
        row.addWidget(self.add)
        row.addStretch()
        self.open = QPushButton("在此工作树开始对话")
        self.open.clicked.connect(self.open_selected)
        row.addWidget(self.open)
        self.proc = QProcess(self)
        self.proc.setWorkingDirectory(str(folder))
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.run(["worktree", "list", "--porcelain", "-z"])

    def run(self, args):
        self.add.setEnabled(False)
        self.open.setEnabled(False)
        self.proc.start("git", args)

    def error(self, code):
        if code == QProcess.FailedToStart:
            self.info.setText(self.proc.errorString())

    def finished(self, code, _):
        out = bytes(self.proc.readAllStandardOutput())
        err = bytes(self.proc.readAllStandardError()).decode(errors="replace")
        if code == 129 and self.separator == b"\0" and not self.dest:
            self.separator = b"\n"
            self.run(["-c", "core.quotepath=false", "worktree", "list", "--porcelain"])
            return
        if code:
            self.info.setText(err.strip())
            self.add.setEnabled(bool(self.items.count()))
            self.open.setEnabled(bool(self.items.count()))
            self.dest = None
            return
        if self.dest:
            folder, self.dest = self.dest, None
            self.opened.emit(folder)
            self.accept()
            return
        for record in out.split(self.separator * 2):
            fields = record.split(self.separator)
            if not fields[0].startswith(b"worktree ") or b"bare" in fields:
                continue
            folder = os.fsdecode(fields[0][9:])
            branch = next((os.fsdecode(f[7:]).removeprefix("refs/heads/") for f in fields if f.startswith(b"branch ")), "分离的 HEAD")
            item = QListWidgetItem(branch + "   ·   " + folder)
            item.setData(Qt.UserRole, folder)
            self.items.addItem(item)
        self.items.setCurrentRow(0)
        self.add.setEnabled(True)
        self.open.setEnabled(bool(self.items.count()))
        self.info.setText("选择已有工作树，或在一个空目录中创建工作树。")

    def create(self):
        folder = QFileDialog.getExistingDirectory(self, "选择空目录作为新工作树", str(self.folder.parent))
        if folder:
            self.dest = folder
            self.info.setText("正在检出当前提交…")
            self.run(["worktree", "add", "--detach", "--", folder, "HEAD"])

    def open_selected(self):
        if self.items.currentItem():
            self.opened.emit(self.items.currentItem().data(Qt.UserRole))
            self.accept()

    def reject(self):
        if self.proc.state() == QProcess.NotRunning:
            super().reject()
