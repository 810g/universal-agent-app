import json
import os
import shutil
import secrets
from pathlib import Path
from routing import auto_route

from PyQt5.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal


FINAL_LINE = "[[FINAL]]"


def final_body(text):
    stripped = text.lstrip()
    if stripped.startswith(FINAL_LINE):
        rest = stripped[len(FINAL_LINE):]
        if not rest or rest[0].isspace():
            return rest.lstrip()
    return text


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
    progress = pyqtSignal(str)
    message = pyqtSignal(str, str)
    permission = pyqtSignal(str, str, dict)
    cancel_permission = pyqtSignal(str)
    session = pyqtSignal(str)
    status = pyqtSignal(str)
    done = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.candidates = []
        self.preview_text = ""
        self.project_channel = "pending"
        self.handoff = None
        self.marker = ""
        self.check_prefix = False
        self.usage_label = ""
        self.active = False
        self.succeeded = False
        self.process = self.new_process()

    def new_process(self):
        process = QProcess(self)
        process.readyReadStandardOutput.connect(self.read_events)
        process.readyReadStandardError.connect(self.read_errors)
        process.finished.connect(self.finished)
        process.errorOccurred.connect(self.process_error)
        return process

    def start(self, folder, prompt, session_id, options=None, *, route=None, project_prompt=None):
        options = options or {}
        if options.get("mode") == "auto":
            route = route or auto_route(prompt if isinstance(prompt, str) else "")
            self.usage_label = "自动 · 项目工具" if route == "project" else "自动 · 轻量问答"
            if route == "decide":
                self.marker = "[[PROJECT_" + secrets.token_hex(6) + "]]"
                self.handoff = (folder, project_prompt if project_prompt is not None else prompt, session_id, options)
            if route != "project":
                options = {**options, "mode":"quick"}
                session_id = None
        self.launch(folder, prompt, session_id, options)

    def launch(self, folder, prompt, session_id, options):
        self.prefix_buffer = ""
        self.check_prefix = bool(self.marker)
        self.requested_tools = False
        self.active = True
        self.succeeded = False
        self.buffer = b""
        self.errors = b""
        self.stopped = self.result_seen = False
        self.last_text = ""
        self.candidates.clear()
        self.preview_text = ""
        self.project_channel = "pending"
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
            instruction = "直接回答用户，简单问题用简短自然的回复。根据需要使用图片和对话节选。代码用带语言的 Markdown 代码块。"
            if self.marker:
                instruction += ("当前是自动模式。能根据问题、图片和节选直接回答就给出最终回答。"
                                "若需要查看或改动本地项目、运行命令、查询实时外部信息，或需要未给出的项目上下文来继续任务，"
                                "请只输出 " + self.marker + "，客户端将接手。不要猜测文件内容或宣称已执行操作。")
            args.extend(["--bare", "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                         "--system-prompt", instruction,
                         "--no-session-persistence", "--effort", "low"])
        else:
            args.extend(["--append-system-prompt", "能直接回答就回答。需要操作时先使用工具，同一轮复用已有结果。开始最终回复时，第一行单独写 [[FINAL]]，客户端会隐藏该行。过程说明不用这个标记。最终回复先给结果；改了文件就说明关键改动和实际验证情况，遇到阻碍就说明原因。省略逐步运行日志。代码用带语言的 Markdown 代码块。提到修改的文件时可用项目相对链接，例如 [文件](src/main.py#L12)。"])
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

    def stream_text(self, text):
        # Buffer only the possible private marker. A normal answer streams as soon as it differs.
        if self.check_prefix:
            self.prefix_buffer += text
            if self.marker.startswith(self.prefix_buffer.strip()):
                return
            text, self.prefix_buffer = self.prefix_buffer, ""
            self.check_prefix = False
        if self.quick:
            self.delta.emit(text)
        else:
            self.preview_text += text
            if self.project_channel == "pending":
                prefix = self.preview_text.lstrip()
                if prefix.startswith(FINAL_LINE) and prefix[len(FINAL_LINE):][:1].isspace():
                    self.project_channel = "final"
                    text = final_body(prefix)
                elif FINAL_LINE.startswith(prefix.strip()):
                    return
                else:
                    self.project_channel = "progress"
                    text = self.preview_text
            if text:
                signal = self.delta if self.project_channel == "final" else self.progress
                signal.emit(text)

    def flush_activity(self):
        text = "\n\n".join(self.candidates) or self.preview_text
        if text and self.project_channel != "final":
            self.message.emit("activity", final_body(text))
        self.project_channel = "pending"
        self.candidates.clear()
        self.preview_text = ""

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
                self.stream_text(delta.get("text", ""))
        elif kind == "assistant":
            if event.get("message", {}).get("id"):
                self.response_ids.add(event["message"]["id"])
            for part in event.get("message", {}).get("content", []):
                if part.get("type") == "text" and part.get("text"):
                    self.last_text = part["text"]
                    if not self.quick:
                        self.candidates.append(final_body(self.last_text))
                    elif not self.marker or self.last_text.strip() != self.marker:
                        self.message.emit("assistant", self.last_text)
                elif part.get("type") == "tool_use":
                    self.flush_activity()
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
                if not self.quick or result != self.last_text or not self.last_text:
                    self.message.emit("notice", result or "Claude Code 未能完成这次请求。")
            else:
                self.requested_tools = bool(self.marker and (result or self.last_text).strip() == self.marker)
                if not self.quick:
                    text = result or "\n\n".join(self.candidates) or self.preview_text
                    if text:
                        self.message.emit("assistant", final_body(text))
                elif result and result != self.last_text and not self.requested_tools:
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
                self.message.emit("usage", (self.usage_label + "   " if self.usage_label else "") + summary)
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
        if not self.quick and not self.result_seen:
            self.flush_activity()
        if self.stopped:
            self.message.emit("notice", "本轮已停止。")
        elif not self.result_seen:
            info = self.errors.decode(errors="replace").strip()
            self.message.emit("notice", info or f"Claude Code 提前退出（{code}）。")
        if self.succeeded and self.requested_tools and self.handoff:
            stage, self.handoff = self.handoff, None
            self.marker = ""
            self.usage_label = "自动 · 项目工具"
            self.status.emit("正在加载项目工具…")
            self.process.deleteLater()
            self.process = self.new_process()
            self.launch(*stage)
            return
        self.done.emit()
