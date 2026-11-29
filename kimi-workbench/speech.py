import os
import re
from pathlib import Path
from PyQt5.QtCore import QObject, QProcess, pyqtSignal


class Speaker(QObject):
    ended = pyqtSignal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self.client = self.process = None
        self.text = ""
        self.generation = 0
        self.ended.connect(self.finished)

    def toggle(self, text):
        same = text == self.text
        self.stop()
        if same:
            return
        self.text = text
        token = self.generation
        if os.name == "nt":
            proc = self.process = QProcess(self)
            proc.finished.connect(lambda *_: self.finished(token))
            path = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            script = ("[Console]::InputEncoding=[Text.UTF8Encoding]::new($false); "
                      "Add-Type -AssemblyName System.Speech; "
                      "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                      "$s.Speak([Console]::In.ReadToEnd())")
            proc.start(str(path), ["-NoProfile", "-NonInteractive", "-Command", script])
            proc.write(text.encode("utf-8"))
            proc.closeWriteChannel()
        else:
            try:
                import speechd
                self.client = speechd.SSIPClient("universal-agent-app")
                self.client.set_language("zh" if re.search(r"[\u4e00-\u9fff]", text) else "en")
                self.client.speak(text, callback=lambda *_a, **_k: self.ended.emit(token),
                                  event_types=[speechd.CallbackType.END, speechd.CallbackType.CANCEL])
            except Exception as exc:
                self.stop()
                raise RuntimeError("请检查系统朗读服务和已安装的语音：" + str(exc)) from exc

    def finished(self, token):
        if token == self.generation:
            self.stop()

    def stop(self):
        self.generation += 1
        self.text = ""
        if self.client:
            try:
                self.client.cancel()
                self.client.close()
            except OSError:
                pass
            self.client = None
        if self.process:
            if self.process.state() != QProcess.NotRunning:
                self.process.kill()
                self.process.waitForFinished(500)
            self.process.deleteLater()
            self.process = None
