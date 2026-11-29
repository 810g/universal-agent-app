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
        self.response_ids = set()
        self.quick = options.get("mode") == "quick"
        args = ["-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--include-partial-messages", "--permission-mode",
                permission_mode(options),
                "--permission-prompt-tool", "stdio", "--setting-sources", "user"]
        if options.get("model"):
            args.extend(["--model", options["model"]])
        if options.get("mode") == "auto":
            args.extend(["--tools", "Read,Glob,Grep,Edit,Write,Bash,AskUserQuestion,WebFetch,WebSearch",
                         "--strict-mcp-config", "--disable-slash-commands"])
        if self.quick:
            args.extend(["--bare", "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                         "--system-prompt", "回答用户的问题，默认简洁。根据需要使用用户附上的图片或对话节选。",
                         "--no-session-persistence", "--effort", "low"])
        else:
            args.extend(["--append-system-prompt", "对于可直接回答的问题直接回复。仅在任务需要时使用工具；同一轮内复用已有结果。"])
        if not self.quick and options.get("effort") in ("low", "high", "max"):
            args.extend(["--effort", options["effort"]])
        if session_id and not self.quick:
            args.extend(["--resume", session_id])
        self.process.setWorkingDirectory(folder)
        env = QProcessEnvironment.systemEnvironment()
        if self.quick:
            # Bare mode reads API credentials from the environment. Keep the key bound to its configured endpoint.
            from provider import connection, settings_path
            try:
                base, key = connection()
                if key:
                    env.insert("ANTHROPIC_BASE_URL", base)
                    env.remove("ANTHROPIC_AUTH_TOKEN")
                    env.insert("ANTHROPIC_API_KEY", key)
                    config = json.loads(settings_path().read_bytes()).get("env", {})
                    if config.get("ANTHROPIC_MODEL"):
                        env.insert("ANTHROPIC_MODEL", config["ANTHROPIC_MODEL"])
            except (ValueError, OSError):
                pass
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
        if event.get("parent_tool_use_id") and kind in ("assistant", "stream_event", "user"):
            if kind == "assistant":
                message = event.get("message", {})
                if message.get("id"):
                    self.response_ids.add(message["id"])
                for part in message.get("content", []):
                    if part.get("type") == "tool_use":
                        self.message.emit("tool", str(part.get("name") or "工具") + "  （子任务）")
            return
        if kind == "stream_event":
            delta = event.get("event", {}).get("delta") or {}
            if delta.get("type") == "text_delta":
                self.delta.emit(delta.get("text", ""))
        elif kind == "assistant":
            if event.get("message", {}).get("id"):
                self.response_ids.add(event["message"]["id"])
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

            if not self.quick and event.get("session_id") and not event.get("error"):
                self.session.emit(event["session_id"])
        elif kind == "user":
            parts = event.get("message", {}).get("content", [])
            for part in parts if isinstance(parts, list) else []:
                if isinstance(part, dict) and part.get("type") == "tool_result" and part.get("is_error"):
                    reason = part.get("content", "")
                    if isinstance(reason, list):
                        reason = " ".join(x.get("text", "") for x in reason if isinstance(x, dict))
                    self.message.emit("tool_error", "工具返回失败：" + str(reason)[:600])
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
                if result and result != self.last_text:
                    self.message.emit("assistant", result)
                if not self.quick and event.get("session_id"):
                    self.session.emit(event["session_id"])
            usage = event.get("usage") or {}
            fields = [f"{label} {usage[key]:,}" for key, label in (
                ("input_tokens","输入"), ("output_tokens","输出"), ("cache_read_input_tokens","缓存读取"),
                ("cache_creation_input_tokens","缓存写入")) if isinstance(usage.get(key), int)]
            if fields:
                summary = " · ".join(fields) + " token"
                if self.response_ids:
                    summary += f"（观察到 {len(self.response_ids)} 个模型响应）"
                self.message.emit("usage", summary)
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
