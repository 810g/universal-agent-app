import json
import sqlite3
from pathlib import Path

from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                             QMenu, QToolButton, QVBoxLayout)

from provider import ProviderNetwork, available_models, connection, kimi_request, save_verified_key


class ModelButton(QToolButton):
    selected = pyqtSignal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setAccessibleName("选择当前对话模型")
        self.setMaximumWidth(175)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setMenu(QMenu(self))
        self.menu().aboutToShow.connect(self.populate)
        self.network = ProviderNetwork(self)
        self.network.finished.connect(self.received)
        self.reply = None
        self.models = []
        self.error = ""
        self.choice = ""
        self.default = ""
        self.use_choice("")
        QTimer.singleShot(0, self.refresh)

    def use_choice(self, model):
        self.choice = model
        try:
            self.default = json.loads((Path.home() / ".claude/settings.json").read_bytes())["env"].get("ANTHROPIC_MODEL", "")
        except (OSError, KeyError, ValueError, AttributeError):
            self.default = ""
        self.setText(model or self.default or "模型")
        self.setToolTip("当前模型：" + (model or self.default or "跟随配置") + "。点击切换对话模型。")

    def populate(self):
        menu = self.menu()
        menu.clear()
        for name in ["", *self.models]:
            title = name or ("跟随 CC Switch" + (f"（{self.default}）" if self.default else ""))
            act = menu.addAction(title)
            act.setCheckable(True)
            act.setChecked(name == self.choice)
            act.triggered.connect(lambda _checked, value=name: self.selected.emit(value))
        if self.reply is not None or self.error:
            menu.addAction(self.error or "正在读取模型…").setEnabled(False)
        menu.addSeparator()
        menu.addAction("刷新模型列表", self.refresh).setEnabled(self.reply is None)

    def refresh(self):
        if self.reply is not None:
            return
        try:
            self.error = ""
            self.reply = self.network.get(kimi_request("models"))
        except ValueError as exc:
            self.error = str(exc)
            self.models = []

    def received(self, reply):
        if reply is self.reply:
            self.reply = None
            try:
                self.models = available_models(reply)
            except ValueError as exc:
                self.error = str(exc)
                self.models = []
            if self.menu().isVisible():
                self.populate()

    def use_verified_list(self, models):
        if self.reply is not None:
            old, self.reply = self.reply, None
            old.abort()
        self.models = models
        self.error = ""


class KeyDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("更换 Kimi API Key")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setAccessibleName("新的 Kimi API Key")
        self.key.setPlaceholderText("粘贴新的 Kimi API Key")
        layout.addWidget(self.key)
        self.note = QLabel("验证后同步到 Claude Code 和 CC Switch。随后启动的请求（含排队消息）将使用新密钥。")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox()
        self.save = buttons.addButton("验证并保存", QDialogButtonBox.AcceptRole)
        self.save.setDefault(True)
        buttons.addButton("取消", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.verify)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.network = ProviderNetwork(self)
        self.network.finished.connect(self.received)
        self.reply = None
        self.expected = None
        self.models = []
        self.save.setEnabled(False)
        self.key.textChanged.connect(lambda text: self.save.setEnabled(bool(text.strip()) and self.reply is None))

    def verify(self):
        if self.reply is not None:
            return
        try:
            self.expected = connection()
            req = kimi_request("models", base=self.expected[0], key=self.key.text().strip())
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        self.key.setReadOnly(True)
        self.save.setEnabled(False)
        self.note.setText("正在向 Kimi 验证…")
        self.reply = self.network.get(req)

    def received(self, reply):
        if reply is not self.reply:
            return
        self.reply = None
        try:
            models = available_models(reply)
            save_verified_key(self.key.text().strip(), self.expected)
            self.models = models
            self.key.clear()
            self.accept()
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
            self.note.setText(str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError)
                              else "保存失败，请检查 Claude Code 和 CC Switch 的当前配置后重试。")
            self.key.setReadOnly(False)
            self.save.setEnabled(True)
        finally:
            self.expected = None

    def reject(self):
        old, self.reply = self.reply, None
        if old is not None:
            old.abort()
        self.expected = None
        self.key.clear()
        super().reject()


class ChatOptions(QDialog):
    def __init__(self, current, parent):
        super().__init__(parent)
        self.setWindowTitle("对话设置")
        self.setMinimumWidth(360)
        layout = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.addItem("自动（闲聊轻量回答，文件与代码任务按需加载工具）", "auto")
        self.mode.addItem("编程（使用本对话的访问权限）", "manual")
        self.mode.addItem("轻量问答（简短上下文，无工具，低思考强度）", "quick")
        self.mode.addItem("计划（先分析并制定方案）", "plan")
        self.mode.setCurrentIndex(max(0, self.mode.findData(current.get("mode", "manual"))))
        layout.addRow("模式", self.mode)
        self.effort = QComboBox()
        for name, value in (("模型默认", ""), ("低", "low"), ("高", "high"), ("最高", "max")):
            self.effort.addItem(name, value)
        self.effort.setCurrentIndex(max(0, self.effort.findData(current.get("effort", ""))))
        layout.addRow("思考强度", self.effort)
        actions = QDialogButtonBox()
        actions.addButton("应用", QDialogButtonBox.AcceptRole)
        actions.addButton("取消", QDialogButtonBox.RejectRole)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addRow(actions)

    def values(self):
        return {"mode": self.mode.currentData(), "effort": self.effort.currentData()}
