"""Exercise the installed desktop client on a Windows runner using a disposable profile."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from unittest.mock import patch

from PyQt5.QtCore import QEventLoop, QMimeData, QPoint, Qt, QTimer, QUrl
from PyQt5.QtGui import QDragEnterEvent, QDropEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from app import Window
from claude import ClaudeRun, claude_executable
from history import History
from provider import connection, save_verified_key


def verify(home):
    project = home / "周报 project"
    project.mkdir()
    claude = home / ".claude"
    claude.mkdir()
    cc = home / ".cc-switch"
    cc.mkdir()
    base = "https://api.kimi.com/coding"
    config = json.dumps({"env": {"ANTHROPIC_BASE_URL": base, "ANTHROPIC_API_KEY": "fixture"}})
    (claude / "settings.json").write_text(config, encoding="utf-8")
    (cc / "settings.json").write_text('{"currentProviderClaude":"demo"}', encoding="utf-8")
    with closing(sqlite3.connect(cc / "cc-switch.db")) as db:
        db.execute("CREATE TABLE providers(id, app_type, is_current, settings_config, meta)")
        db.execute("INSERT INTO providers VALUES('demo','claude',1,?,'{}')", (config,))
        db.commit()
    save_verified_key("fixture-updated", connection())
    assert connection() == (base, "fixture-updated")
    with closing(sqlite3.connect(cc / "cc-switch.db")) as db:
        assert json.loads(db.execute("SELECT settings_config FROM providers").fetchone()[0])["env"]["ANTHROPIC_API_KEY"] == "fixture-updated"

    subprocess.run(["git", "init", "-q", str(project)], check=True)
    note = project / "清单.txt"
    note.write_text("fixture text", encoding="utf-8")
    history = History(home / "local")
    window = Window(history, project)
    window.show()
    window.toggle_changes()
    for _ in range(100):
        QTest.qWait(60)
        if "fixture text" in window.changes.view.toPlainText():
            break
    assert "fixture text" in window.changes.view.toPlainText(), window.changes.view.toPlainText()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(note))])
    pane = window.current()
    target = pane.input.viewport()
    for event_type in (QDragEnterEvent, QDropEvent):
        event = event_type(QPoint(2, 2), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(target, event)
        assert event.isAccepted()
    assert list(map(Path, pane.files)) == [note], pane.files
    with patch("app.subprocess.Popen") as shell:
        window.toggle_terminal()
        assert Path(shell.call_args.args[0][0]).name == "powershell.exe"
        assert shell.call_args.kwargs["cwd"] == str(project)
    # The fixture echoes the user's content as a CLI result over real Windows pipes.
    assert Path(claude_executable()).is_file()
    run = ClaudeRun()
    loop = QEventLoop()
    received = []
    run.message.connect(lambda role, body: received.append((role, body)))
    run.done.connect(loop.quit)
    QTimer.singleShot(10000, loop.quit)
    run.start(str(project), "队列输入", None)
    loop.exec_()
    assert run.succeeded and ("assistant", "队列输入") in received, received
    window.close()
    history.db.close()


if __name__ == "__main__":
    app = QApplication([])
    with tempfile.TemporaryDirectory() as folder:
        # Fake settings are never sent to an API. No provider credits are used.
        with patch.object(Path, "home", return_value=Path(folder)), patch("options.ModelButton.refresh"), patch("quota.QuotaPanel.refresh"):
            verify(Path(folder))
    print("Windows desktop smoke passed")
