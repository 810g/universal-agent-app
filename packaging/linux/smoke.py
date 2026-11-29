"""Check the installed Linux client with common desktop launcher environments."""
import os
import sys
from unittest.mock import patch

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QInputMethodEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

sys.path.insert(0, "/usr/lib/universal-agent-app")
from app import configure_linux_input_method
from chat import MessageInput


def qt_module(environment):
    with patch.dict(os.environ, environment, clear=True):
        configure_linux_input_method()
        return os.environ.get("QT_IM_MODULE")


assert qt_module({"XMODIFIERS": "@im=fcitx"}) == "fcitx"
assert qt_module({"GTK_IM_MODULE": "fcitx"}) == "fcitx"
assert qt_module({"QT_IM_MODULE": "ibus", "GTK_IM_MODULE": "fcitx"}) == "ibus"
assert qt_module({"XMODIFIERS": "@im=ibus"}) is None
assert qt_module({}) is None

app = QApplication([])
editor = MessageInput()
sent = []
editor.submitted.connect(lambda: sent.append(editor.toPlainText()))
editor.show()
QApplication.sendEvent(editor, QInputMethodEvent("nihao", []))
QTest.keyClick(editor, Qt.Key_Return)
assert not sent
commit = QInputMethodEvent()
commit.setCommitString("你好")
QApplication.sendEvent(editor, commit)
QTest.keyClick(editor, Qt.Key_Return, Qt.ShiftModifier)
QTest.keyClick(editor, Qt.Key_Return)
assert sent == ["你好\n"], sent

# Choose through the actual menu, then start a turn queued before the change.
from pathlib import Path
from tempfile import TemporaryDirectory
from chat import ChatPane
from claude import ClaudeRun, permission_mode
from history import History

with TemporaryDirectory() as folder:
    history = History(Path(folder))
    chat_id = history.create(folder, "权限测试")
    history.enqueue(chat_id, "已排队", options={"access": "bypassPermissions", "model": "test-model"})
    row = dict(history.chats()[0])
    pane = ChatPane(history, folder, row)
    assert "按需询问" in pane.access_btn.text()
    for value in ("bypassPermissions", "acceptEdits"):
        action = next(action for action in pane.access_menu.actions() if action.data() == value)
        action.trigger()
        assert pane.options["access"] == value
        assert action.isChecked()
    reopened = ChatPane(history, folder, row)
    assert "自动编辑" in reopened.access_btn.text()
    with patch.object(ClaudeRun, "start", autospec=True) as start:
        reopened.start_next()
        options = start.call_args.args[-1]
        assert options["model"] == "test-model" and permission_mode(options) == "acceptEdits"
    assert permission_mode({"mode": "plan", "access": "bypassPermissions"}) == "plan"
    fresh = ChatPane(history, folder)
    fresh.access_menu.actions()[-1].trigger()
    assert fresh.options["access"] == "bypassPermissions"
    assert "access" not in history.options("project:" + folder)
    history.db.close()
