import json
import os
import shutil
from pathlib import Path

from PyQt5.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal


ACCESS_MODES = {
    "manual": ("按需询问", "按 Claude Code 的规则询问"),
    "acceptEdits": ("自动编辑", "自动接受文件编辑，其他工具按规则询问"),
    "bypassPermissions": ("完全访问", "允许读写文件和执行命令，跳过工具权限询问"),
}


def permission_mode(options):
    if options.get("mode") == "plan":
        return "plan"
    access = options.get("access", "manual")
    return access if access in ACCESS_MODES else "manual"


def claude_executable():
    name = "claude.exe" if os.name == "nt" else "claude"
    native = Path.home() / ".local" / "bin" / name
    if native.is_file():
        return str(native)
    # Resolve installed programs before setting the child working directory to the project.
    return shutil.which(name) or str(native)


class ClaudeRun(QObject):
    delta = pyqtSignal(str)
    message = pyqtSignal(str, str)
    permission = pyqtSignal(str, str, dict)
    cancel_permission = pyqtSignal(str)
    session = pyqtSignal(str)
    status = pyqtSignal(str)
    done = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.read_events)
        self.process.readyReadStandardError.connect(self.read_errors)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.active = False
        self.succeeded = False

    def start(self, folder, prompt, session_id, options=None):
        options = options or {}
        self.active = True
        self.buffer = b""
        self.errors = b""
        self.stopped = self.result_seen = False
        self.last_text = ""
        args = ["-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--include-partial-messages", "--permission-mode",
                permission_mode(options),
                "--permission-prompt-tool", "stdio", "--setting-sources", "user"]
        if options.get("model"):
            args.extend(["--model", options["model"]])
        if options.get("effort") in ("low", "high", "max"):
            args.extend(["--effort", options["effort"]])
        if session_id:
            args.extend(["--resume", session_id])
        self.process.setWorkingDirectory(folder)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")
        self.process.setProcessEnvironment(env)
        self.process.start(claude_executable(), args)
        self.write({"type": "user", "session_id": "", "parent_tool_use_id": None,
                    "message": {"role": "user", "content": prompt}})

    def write(self, obj):
        self.process.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())

    def answer(self, request_id, approved, inputs):
        decision = ({"behavior": "allow", "updatedInput": inputs} if approved else
                    {"behavior": "deny", "message": "用户拒绝了此次操作。"})
        self.write({"type": "control_response", "response": {
            "request_id": request_id, "subtype": "success", "response": decision}})

    def read_events(self):
        self.buffer += bytes(self.process.readAllStandardOutput())
        lines = self.buffer.split(b"\n")
        self.buffer = lines.pop()
        for line in lines:
            if line.strip():
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                self.handle(event)

    def handle(self, event):
        kind = event.get("type")
        if kind == "stream_event":
            delta = event.get("event", {}).get("delta") or {}
            if delta.get("type") == "text_delta":
                self.delta.emit(delta.get("text", ""))
        elif kind == "assistant":
            for part in event.get("message", {}).get("content", []):
                if part.get("type") == "text" and part.get("text"):
                    self.last_text = part["text"]
                    self.message.emit("assistant", self.last_text)
                elif part.get("type") == "tool_use":
                    name = part.get("name", "工具")
                    data = part.get("input") or {}
                    summary = next((data[k] for k in ("command", "file_path", "pattern", "description")
                                    if isinstance(data.get(k), str)), "")
                    self.message.emit("tool", (name + "  " + summary).strip())
                    self.status.emit("正在使用 " + name)
            if event.get("session_id") and not event.get("error"):
                self.session.emit(event["session_id"])
        elif kind == "control_request":
            req = event.get("request", {})
            if req.get("subtype") == "can_use_tool":
                self.permission.emit(event["request_id"], req.get("tool_name", "工具"),
                                     req.get("input", {}))
            else:
                self.write({"type": "control_response", "response": {"subtype": "error",
                            "request_id": event["request_id"], "error": "Unsupported request"}})
        elif kind == "control_cancel_request":
            self.cancel_permission.emit(event.get("request_id", ""))
        elif kind == "result":
            self.result_seen = True
            self.succeeded = not event.get("is_error", False)
            result = event.get("result") or "\n".join(event.get("errors", []))
            if event.get("is_error"):
                if result != self.last_text or not self.last_text:
                    self.message.emit("notice", result or "Claude Code 未能完成这次请求。")
            else:
                if not self.last_text and result:
                    self.message.emit("assistant", result)
                if event.get("session_id"):
                    self.session.emit(event["session_id"])
            self.process.closeWriteChannel()
        elif kind == "system" and event.get("subtype") == "api_retry":
            self.status.emit("连接中断，Claude Code 正在重试…")

    def read_errors(self):
        self.errors = (self.errors + bytes(self.process.readAllStandardError()))[-4096:]

    def stop(self):
        if self.active:
            self.stopped = True
            self.process.terminate()
            # This run object is never reused for another turn.
            QTimer.singleShot(1800, self.force_stop)

    def force_stop(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()

    def process_error(self, error):
        if error == QProcess.FailedToStart and self.active:
            self.active = False
            self.message.emit("notice", "无法启动 Claude Code，请先安装官方 CLI，再重新打开应用。" + self.process.errorString())
            self.done.emit()

    def finished(self, code, _status):
        if not self.active:
            return
        self.read_events()
        self.read_errors()
        self.active = False
        self.succeeded = self.succeeded and not self.stopped and code == 0
        if self.stopped:
            self.message.emit("notice", "本轮已停止。")
        elif not self.result_seen:
            info = self.errors.decode(errors="replace").strip()
            self.message.emit("notice", info or f"Claude Code 提前退出（{code}）。")
        self.done.emit()
