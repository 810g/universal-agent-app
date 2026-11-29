"""Exercise the installed UI/storage and replay the CLI protocol without contacting a provider."""
import json
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

from PyQt5.QtCore import QUrl
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QFileDialog
from app import Window, apply_theme
from claude import ClaudeRun
from conversation import Activity
from history import History
from schedules import due_messages


def verify(root):
    history = History(root)
    cid = history.create(str(root), "项目讨论")
    history.add(cid, "user", "请查看文件。")
    with patch("quota.QuotaPanel.refresh"), patch("options.ModelButton.refresh"), patch.object(Path, "home", return_value=root):
        window = Window(history, root)
        window.resize(800, 570)
        window.show()
        pane = window.current()
        cli = ClaudeRun(pane)
        cli.response_ids = set()
        cli.quick = False
        cli.last_text = ""
        cli.message.connect(pane.record)
        cli.delta.connect(pane.transcript.stream)
        cli.progress.connect(pane.transcript.progress)
        def assistant(mid, block):
            cli.handle({"type":"assistant", "message":{"id":mid,"content":[block]}})
        cli.stream_text("准备核对文件")
        assert not pane.transcript.partial and pane.transcript.group.details.isHidden()
        assistant("a", {"type":"text","text":"准备核对文件"})
        assert [r.toPlainText() for r in pane.transcript.readers] == ["请查看文件。"]
        assistant("a", {"type":"tool_use","name":"Read","input":{"file_path": "test.txt"}})
        cli.handle({"type":"assistant","parent_tool_use_id":"child","message":{"content":[{"type":"text","text":"子任务内部输出"}]}})
        assistant("b", {"type":"tool_use","name":"Bash","input":{"command":"git status"}})
        cli.handle({"type":"user","message":{"content":[{"type":"tool_result","is_error":True,"content":"fixture error"}]}})
        for chunk in ("[[FI", "NAL]]\n", "最后的结果"):
            cli.handle({"type":"stream_event","event":{"delta":{"type":"text_delta","text":chunk}}})
        assert pane.transcript.partial == "最后的结果"
        assistant("c", {"type":"text","text":"[[FINAL]]\n最后的结果"})
        cli.handle({"type":"result","result":"[[FINAL]]\n最后的结果","usage":{"input_tokens":125,"output_tokens":12,"cache_read_input_tokens":20}})
        pane.transcript.finish_turn()
        app.processEvents()
        group = pane.transcript.group
        assert group and len(pane.transcript.findChildren(Activity)) == 1
        assert group.count == 2 and group.failures == 1 and not group.details.isVisible()
        assert [r.toPlainText() for r in pane.transcript.readers] == ["请查看文件。", "最后的结果"]
        group.toggle.click()
        assert "git status" in group.details.toPlainText() and "输入 125" in group.details.toPlainText()
        assert "子任务内部输出" not in group.details.toPlainText()
        group.toggle.click()
        pane.open_find()
        pane.find_box.setText("结果")
        assert pane.find_result.text() == "1/1"
        visible = list(history.visible_messages(cid))
        assert visible == [("user","请查看文件。"),("assistant","最后的结果")]
        mid = next(row["id"] for row in history.messages(cid) if row["body"] == "最后的结果")
        pane.transcript.rated.emit(mid,1)
        assert any(r["id"] == mid and r["rating"] == 1 for r in history.messages(cid))
        path = root/"导出.md"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path),"")):
            window.export_chat()
        assert "最后的结果" in path.read_text(encoding="utf-8") and "git status" not in path.read_text(encoding="utf-8")
        pane.transcript.forked.emit(mid)
        branch = window.current()
        assert branch.chat_id != cid and branch.session is None
        assert "最后的结果" in history.fork_prompt(branch.chat_id,"继续")[0]["text"]
        assert "git status" not in history.fork_prompt(branch.chat_id,"继续")[0]["text"]
        window.navigate(-1)
        assert window.current() is pane and window.forward.isEnabled()
        window.navigate(1)
        assert window.current() is branch
        window.new_chat(folder=str(root))
        assert window.current().options["mode"] == "auto"
        history.enqueue(cid,"一")
        history.enqueue(cid,"二")
        second = list(history.pending(cid))[1]["id"]
        history.move_pending(cid,second,-1)
        history.edit_pending(cid,second,"修改后")
        assert [r["body"] for r in history.pending(cid)] == ["修改后","一"]
        assert history.begin_next(cid,second,"修改后",quick=True)
        history.add(cid,"assistant","简答")
        assert "简答" in history.fork_prompt(cid,"继续编程")[0]["text"]
        history.set_session(cid,"test")
        assert history.fork_prompt(cid,"继续编程") == "继续编程"
        now = int(time.time())
        with history.db:
            history.db.execute("INSERT INTO schedules(chat,body,due,days) VALUES(?,?,?,1)",(cid,"定时消息",now))
        assert due_messages(history,now-1,now) == {cid: True}
        assert not due_messages(history,now-1,now)
        assert list(history.pending(cid))[-1]["body"] == "定时消息"
        # Replay persisted tool rows without opening details or introducing new requests.
        from chat import ChatPane
        pane2 = ChatPane(history,str(root),history.chat(cid))
        groups = pane2.transcript.findChildren(Activity)
        assert len(groups) == 1 and groups[0].count == 2 and groups[0].details.isHidden()
        # Code copy and project links work in the rendered message window.
        target = root / "demo.py"
        target.write_text("one\ntwo\nthree\n", encoding="utf-8")
        answer = window.current().transcript
        answer.add("assistant", "[源码](demo.py#L2)\n\n```python\na = 2\n```", 12345)
        rendered = answer.readers[-1]
        assert len(rendered.code_buttons) == 1
        rendered.code_buttons[0][1].click()
        assert QApplication.clipboard().text().rstrip("\n") == "a = 2"
        rendered.anchorClicked.emit(QUrl("demo.py#L2"))
        assert window.project_files.path is not None, window.statusBar().currentMessage()
        assert window.project_files.path.samefile(target), (window.project_files.path, target)
        assert window.project_files.text.textCursor().blockNumber() == 1
        answer.show_usage("单轮用量")
        answer.finish_turn()
        assert answer.group is None
        assert answer.usage_btn.menu().actions()[0].text() == "单轮用量"
        window.close()
        history.db.close()


def verify_auto(root):
    from chat import ChatPane
    from routing import auto_route

    assert auto_route("你好！") == "greeting"
    assert auto_route("你好，帮我处理一下附件", [root/"data.csv"]) == "project"
    assert auto_route("解释一下这张图", [root/"图.png"]) == "decide"
    assert auto_route("Python 怎么读取文件？") == "decide"
    assert auto_route("请把 demo.py 改成异步函数") == "project"
    assert auto_route("请把 note.txt 中的 initial content 改成 updated content") == "project"
    assert auto_route("继续", previous_tools=True) == "project"
    assert auto_route("继续", previous_tools=False) == "decide"

    history = History(root)
    cid = history.create(str(root),"自动模式测试")
    history.set_session(cid,"original-session")
    history.save_options(f"chat:{cid}", {"mode":"auto","access":"acceptEdits","model":"chosen"})
    pane = ChatPane(history, root, history.chat(cid))
    processes = []

    def new_process():
        process = Mock()
        process.readAllStandardOutput.return_value = b""
        process.readAllStandardError.return_value = b""
        processes.append(process)
        return process

    def args():
        return processes[-1].start.call_args.args[1]

    def sent():
        return json.loads(processes[-1].write.call_args.args[0])["message"]["content"]

    def send(text):
        pane.input.setPlainText(text)
        pane.send()

    def finish(text, error=False):
        run = pane.run
        run.handle({"type":"assistant","message":{"content":[{"type":"text","text":text}]}})
        run.handle({"type":"result","is_error":error,"result":text,"usage":{"input_tokens":7}})
        run.finished(0,0)

    with patch.object(ClaudeRun, "new_process", side_effect=new_process), patch.object(Path,"home",return_value=root):
        send("你好")
        assert args()[args().index("--tools")+1] == "" and "--resume" not in args()
        assert sent() == "你好"
        finish("你好！")
        assert pane.run is None and pane.session == "original-session"
        send("它现在还和刚才一样吗？")
        run = pane.run
        seen = []
        run.delta.connect(seen.append)
        marker = run.marker
        assert marker and "--bare" in args()
        send("读取 demo.py")
        run.stream_text(marker[:4])
        run.stream_text(marker[4:])
        assert not seen
        finish(marker)
        assert pane.run is run and not pane.run.succeeded
        assert args()[args().index("--resume")+1] == "original-session"
        assert args()[args().index("--permission-mode")+1] == "acceptEdits"
        assert args()[args().index("--model")+1] == "chosen"
        assert json.dumps(sent(),ensure_ascii=False).count("它现在还和刚才一样吗？") == 1
        assert pane.queued.count() == 1
        run.handle({"type":"result","result":"已检查","session_id":"original-session","usage":{"input_tokens":11}})
        run.finished(0,0)
        assert pane.run is not run and "--bare" not in args()
        assert sent() == "读取 demo.py" and pane.queued.count() == 0
        finish("读取成功")
        assert pane.run is None and pane.options["mode"] == "auto"
        data = list(history.messages(cid))
        assert not any(marker in r["body"] for r in data)
        assert sum(r["role"] == "user" for r in data) == 3

        send("简单解释一下")
        run = pane.run
        run.stream_text("简单")
        assert pane.transcript.partial == "简单"
        finish("简单解释。")
        assert pane.run is None
        send("它现在一样吗？")
        run = pane.run
        send("继续吧")
        count = len(processes)
        run.stop()
        finish(run.marker)
        assert pane.run is None and pane.queued.count() == 1 and len(processes) == count
    pane.close()
    history.db.close()


def verify_git(root):
    from project_tools import Changes
    from worktrees import Worktrees
    project = root / "带空格 project"
    dest = root / "第二 工作树"
    project.mkdir()
    dest.mkdir()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(project), *args])
    def settle(test):
        for _ in range(120):
            if test():
                return
            QTest.qWait(25)
        raise AssertionError("Git UI did not finish")
    git("init", "-q")
    git("config","user.name","Desktop test")
    git("config","user.email","test@example.org")
    git("commit","--allow-empty","-qm","Initial")
    wt = Worktrees(str(project),None)
    settle(lambda: wt.items.count() > 0)
    assert Path(wt.items.currentItem().data(256)).resolve() == project.resolve()
    opened = []
    wt.opened.connect(opened.append)
    with patch.object(QFileDialog,"getExistingDirectory",return_value=str(dest)):
        wt.create()
    settle(lambda: bool(opened))
    assert Path(opened[0]) == dest and (dest/".git").is_file()
    (project/"测试.txt").write_text("hello",encoding="utf8")
    changes = Changes()
    changes.set_folder(str(project))
    settle(lambda: changes.stage.isEnabled())
    changes.stage_selected()
    settle(lambda: changes.commit.isEnabled())
    assert "测试.txt" in git("diff","--cached","--name-only","-z").decode("utf-8")
    changes.stage_selected()
    settle(lambda: changes.stage.isEnabled())
    assert not git("diff","--cached","--name-only","-z")
    changes.stage_selected()
    settle(lambda: changes.commit.isEnabled())
    with patch("project_tools.QInputDialog.getMultiLineText",return_value=("测试提交",True)):
        changes.commit_staged()
    settle(lambda: changes.process is None)
    assert git("log","-1","--format=%s").decode("utf-8").strip() == "测试提交"
    changes.shutdown()


if __name__ == "__main__":
    app = QApplication([])
    apply_theme(app)
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(directory))
        verify_auto(Path(directory) / "auto")
        verify_git(Path(directory))
