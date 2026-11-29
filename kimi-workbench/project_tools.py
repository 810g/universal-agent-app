import os
import shutil
from pathlib import Path

from PyQt5.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFontDatabase, QImageReader, QPixmap, QSyntaxHighlighter, QTextCursor, QTextCharFormat
from PyQt5.QtWidgets import (QDialog, QInputDialog, QAbstractItemView, QApplication, QComboBox, QFileSystemModel, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QSplitter, QStackedWidget, QTreeView, QVBoxLayout, QWidget)


class ProjectFiles(QWidget):
    attach = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        split = QSplitter(Qt.Vertical)
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setDragDropMode(QAbstractItemView.DragOnly)
        self.tree.setDefaultDropAction(Qt.CopyAction)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setHeaderHidden(True)
        for column in (1, 2, 3):
            self.tree.hideColumn(column)
        self.tree.selectionModel().currentChanged.connect(self.preview)
        split.addWidget(self.tree)
        self.pages = QStackedWidget()
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.image = QLabel(alignment=Qt.AlignCenter)
        self.pages.addWidget(self.text)
        self.pages.addWidget(self.image)
        split.addWidget(self.pages)
        box.addWidget(split, 1)
        self.pick = QPushButton("加入当前对话")
        self.pick.clicked.connect(self.pick_file)
        box.addWidget(self.pick)
        self.folder = None
        self.path = None
        self.pick.setEnabled(False)

    def set_folder(self, folder):
        if self.folder != folder:
            self.folder = folder
            self.tree.setRootIndex(self.model.setRootPath(folder))
            self.path = None
            self.pick.setEnabled(False)
            self.pages.setCurrentWidget(self.text)
            self.text.setPlainText("选择文件以预览。")

    def preview(self, index, _previous):
        self.show_file(Path(self.model.filePath(index)))

    def show_file(self, path):
        self.path = path if path.is_file() else None
        self.pick.setEnabled(self.path is not None)
        self.pages.setCurrentWidget(self.text)
        if not self.path:
            self.text.clear()
            return
        reader = QImageReader(str(path))
        if reader.canRead() and reader.size().isValid():
            reader.setAutoTransform(True)
            reader.setScaledSize(reader.size().scaled(QSize(360, 260), Qt.KeepAspectRatio))
            preview = reader.read()
            if not preview.isNull():
                self.image.setPixmap(QPixmap.fromImage(preview))
                self.pages.setCurrentWidget(self.image)
                return
        try:
            with path.open("rb") as f:
                data = f.read(131073)
            if b"\x00" in data:
                self.text.setPlainText("二进制文件")
            else:
                self.text.setPlainText(data[:131072].decode("utf-8-sig", errors="replace") +
                                       ("\n… 仅显示前 128 KiB" if len(data) > 131072 else ""))
        except OSError as exc:
            self.text.setPlainText(str(exc))

    def select_file(self, path, line):
        index = self.model.index(str(path))
        if index.isValid():
            self.tree.setCurrentIndex(index)
            self.tree.scrollTo(index)
        if self.path != path:
            self.show_file(path)
        if self.pages.currentWidget() is self.text:
            block = self.text.document().findBlockByNumber(max(0, line - 1))
            if block.isValid():
                self.text.setTextCursor(QTextCursor(block))
                self.text.centerCursor()

    def pick_file(self):
        if self.path:
            self.attach.emit([str(self.path)])


class DiffColors(QSyntaxHighlighter):
    def highlightBlock(self, text):
        for prefix, color in (("@@", "#245a9b"), ("+", "#207447"), ("-", "#ac3836")):
            if text.startswith(prefix):
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(color))
                self.setFormat(0, len(text), fmt)
                return


class Changes(QWidget):
    quoted = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.folder = self.root = None
        self.process = None
        box = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.files = QComboBox()
        self.files.setMinimumWidth(120)
        self.files.setAccessibleName("选择已改动文件")
        self.files.currentIndexChanged.connect(self.show_diff)
        controls.addWidget(self.files, 1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(refresh)
        box.addLayout(controls)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.view.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.view.setAccessibleName("Git 差异")
        self.colors = DiffColors(self.view.document())
        box.addWidget(self.view)
        self.quote = QPushButton("将选中的差异加入消息")
        self.quote.setEnabled(False)
        self.view.copyAvailable.connect(self.quote.setEnabled)
        self.quote.clicked.connect(self.quote_selection)
        box.addWidget(self.quote)
        git_row = QHBoxLayout()
        self.stage = QPushButton("暂存文件")
        self.stage.clicked.connect(self.stage_selected)
        self.stage.setEnabled(False)
        self.commit = QPushButton("提交暂存区…")
        self.commit.clicked.connect(self.commit_staged)
        self.commit.setEnabled(False)
        git_row.addWidget(self.stage)
        git_row.addWidget(self.commit)
        box.addLayout(git_row)

    def stage_selected(self):
        selected = self.files.currentData()
        if not selected or not self.root:
            return
        state, name = selected
        args = ["reset", "--quiet", "--", name] if state == "已暂存" else ["add", "--", name]
        self.write_git(args, self.stage.text())

    def commit_staged(self):
        message, ok = QInputDialog.getMultiLineText(self, "提交整个暂存区", "提交说明（包含此仓库所有已暂存文件）")
        if ok and message.strip():
            self.write_git(["commit", "-m", message.strip()], "提交暂存区")

    def write_git(self, args, title):
        # Keep the read-only diff processes independently cancellable when the selection changes.
        class GitProgress(QDialog):
            def reject(self):
                if proc.state() == QProcess.NotRunning:
                    super().reject()
        dialog = GitProgress(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        status = QLabel("正在运行 Git…")
        status.setTextFormat(Qt.PlainText)
        status.setWordWrap(True)
        layout.addWidget(status)
        close = QPushButton("关闭")
        layout.addWidget(close)
        close.setEnabled(False)
        close.clicked.connect(dialog.accept)
        proc = QProcess(dialog)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.setWorkingDirectory(self.root)
        def complete(code):
            result = bytes(proc.readAllStandardOutput()).decode(errors="replace").strip()
            status.setText(result[-4000:] or ("已完成" if code == 0 else proc.errorString()))
            close.setEnabled(True)
            if code == 0:
                dialog.accept()
        proc.finished.connect(lambda code, _: complete(code))
        proc.errorOccurred.connect(lambda e: complete(-1) if e == QProcess.FailedToStart else None)
        proc.start(shutil.which("git") or "git", ["--literal-pathspecs", *args])
        proc.closeWriteChannel()
        dialog.exec_()
        dialog.deleteLater()
        self.refresh()

    def quote_selection(self):
        selected = self.files.currentData()
        text = self.view.textCursor().selectedText().replace("\u2029", "\n")
        if selected and text:
            self.quoted.emit(selected[1] + "\n```diff\n" + text + "\n```")

    def set_folder(self, folder):
        self.folder = folder
        self.refresh()

    def shutdown(self):
        self.process = None
        for proc in self.findChildren(QProcess):
            proc.blockSignals(True)
            if proc.state() != QProcess.NotRunning:
                proc.kill()
                proc.waitForFinished(1000)

    def git(self, cwd, args, callback, diff=False):
        if self.process:
            old = self.process
            self.process = None
            old.kill()
        proc = self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("GIT_OPTIONAL_LOCKS", "0")
        proc.setProcessEnvironment(env)
        proc.setWorkingDirectory(str(cwd))
        output = bytearray()
        def read():
            output.extend(bytes(proc.readAllStandardOutput()))
            if len(output) > 2_000_000:
                proc.kill()
        proc.readyReadStandardOutput.connect(read)
        def finish(code, _status):
            if self.process is proc:
                self.process = None
                read()
                if len(output) > 2_000_000:
                    self.view.setPlainText("输出超过 2 MB，请在项目终端中查看。")
                elif code == 0 or (diff and code == 1):
                    callback(bytes(output))
                else:
                    err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
                    self.view.setPlainText("此文件夹没有 Git 仓库。" if "rev-parse" in args else
                                           err or "无法读取项目改动。")
            proc.deleteLater()
        proc.finished.connect(finish)
        def error(err):
            if err == QProcess.FailedToStart and self.process is proc:
                self.process = None
                self.view.setPlainText("无法启动 Git，请检查项目路径和 Git 安装。")
                proc.deleteLater()
        proc.errorOccurred.connect(error)
        executable = shutil.which("git")
        if executable is None:
            error(QProcess.FailedToStart)
            return
        proc.start(executable, ["--no-pager", "--literal-pathspecs", *args])

    def refresh(self):
        if not self.folder:
            return
        self.stage.setEnabled(False)
        self.commit.setEnabled(False)
        self.previous_selection = self.files.currentData()
        self.files.clear()
        self.view.setPlainText("正在读取项目改动…")
        self.git(self.folder, ["rev-parse", "--show-toplevel"], self.read_status)

    def read_status(self, data):
        self.root = os.fsdecode(data.rstrip(b"\r\n"))
        self.git(self.folder, ["status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--", "."],
                 self.list_files)

    def list_files(self, data):
        self.files.blockSignals(True)
        chosen = 0
        for entry in data.split(b"\0"):
            if len(entry) < 4:
                continue
            status = entry[:2].decode("ascii")
            name = os.fsdecode(entry[3:])
            if status == "??":
                states = ["新文件"]
            else:
                states = []
                if status[0] != " ":
                    states.append("已暂存")
                if status[1] != " ":
                    states.append("工作区")
            for state in states:
                self.files.addItem(f"{state} · {name}", (state, name))
                if self.previous_selection == (state, name):
                    chosen = self.files.count() - 1
        self.commit.setEnabled(any(self.files.itemData(i)[0] == "已暂存" for i in range(self.files.count())))
        self.files.setCurrentIndex(chosen)
        self.files.blockSignals(False)
        if self.files.count():
            self.show_diff()
        else:
            self.view.setPlainText("项目没有待提交的改动。")

    def show_diff(self):
        selection = self.files.currentData()
        if not selection:
            return
        state, name = selection
        self.stage.setEnabled(True)
        self.stage.setText("取消暂存" if state == "已暂存" else "暂存文件")
        args = ["diff", "--no-ext-diff", "--no-textconv", "--no-color"]
        if state == "已暂存":
            args.append("--cached")
        if state == "新文件":
            args.extend(["--no-index", "--", "/dev/null", name])
        else:
            args.extend(["--", name])
        self.git(self.root, args, lambda b: self.view.setPlainText(
            b.decode(errors="replace") or "此文件没有可显示的文本差异。"), diff=(state == "新文件"))


class Terminal(QWidget):
    """An xterm in a native X11 child window, with its own real PTY."""
    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.process = QProcess(self)
        self.process.finished.connect(self.exited)
        self.process.errorOccurred.connect(self.start_error)
        self.display = None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.host = QWidget()
        self.host.setMinimumHeight(130)
        self.host.setAttribute(Qt.WA_NativeWindow)
        self.host.setFocusPolicy(Qt.StrongFocus)
        box.addWidget(self.host, 1)
        self.notice = QPushButton("启动终端")
        self.notice.clicked.connect(self.start)
        box.addWidget(self.notice)
        self.resize_timer = QTimer(self, interval=80, singleShot=True)
        self.resize_timer.timeout.connect(self.fit)
        self.retries = 0

    def start(self):
        if self.process.state() != QProcess.NotRunning:
            return
        exe = shutil.which("xterm") or str(Path(__file__).resolve().parent / "libexec/xterm")
        if not os.path.isfile(exe) or QApplication.platformName() != "xcb":
            self.notice.setText("在系统终端中打开")
            QProcess.startDetached("gnome-terminal", ["--working-directory", self.folder])
            return
        self.notice.hide()
        self.process.setWorkingDirectory(self.folder)
        self.process.start(exe, ["-into", str(int(self.host.winId())), "-u8", "-fa", "monospace", "-fs", "11",
                                 "-bg", "#171b20", "-fg", "#edf1f6", "-sl", "4000", "-sb",
                                 "-xrm", "XTerm*selectToClipboard: true", "-xrm", "XTerm*allowWindowOps: false",
                                 "-e", os.environ.get("SHELL", "/bin/bash"), "-i"])
        self.retries = 12
        self.resize_timer.start()

    def fit(self):
        if not self.process.processId() or not self.isVisible():
            return
        from Xlib import display, error
        try:
            if self.display is None:
                self.display = display.Display()
            parent = self.display.create_resource_object("window", int(self.host.winId()))
            for child in parent.query_tree().children:
                size = parent.get_geometry()
                child.configure(width=max(1, size.width), height=max(1, size.height))
                self.display.flush()
                return
        except error.XError:
            return
        if self.retries:
            self.retries -= 1
            self.resize_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.resize_timer.start()

    def start_error(self, err):
        if err == QProcess.FailedToStart:
            self.exited()

    def exited(self, *_args):
        self.notice.setText("重新打开终端")
        self.notice.show()

    def shutdown(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(800):
                self.process.kill()
                self.process.waitForFinished(400)
        if self.display:
            self.display.close()
            self.display = None
