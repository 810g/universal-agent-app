import json
import math
from datetime import datetime
from zoneinfo import ZoneInfo

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from provider import kimi_request


SHANGHAI = ZoneInfo("Asia/Shanghai")


def reset_text(raw):
    if isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo:
                return dt.astimezone(SHANGHAI).strftime("%m月%d日 %H:%M 重置")
        except ValueError:
            pass
    return "重置时间未提供"


def parse_quota(payload):
    usages = payload.get("usages") if isinstance(payload, dict) else None
    if not isinstance(usages, dict):
        raise ValueError("本次查询没有返回额度数据。")
    def entry(name):
        data = usages.get(name)
        if not isinstance(data, dict):
            return None
        try:
            ratio = float(data["used_ratio"])
        except (KeyError, ValueError, TypeError):
            return None
        if not math.isfinite(ratio):
            return None
        return min(100.0, max(0.0, 100 * ratio)), reset_text(data.get("reset_time"))
    rows = []
    for key, label in (("limit_5h", "5 小时额度"), ("limit_7d", "每周额度"),
                       ("limit_month_total", "月度总额度")):
        item = entry(key)
        if item is None:
            continue
        used, reset = item
        breakdown = ""
        if key == "limit_month_total":
            code = entry("limit_month_code")
            if code:
                breakdown = f"Kimi Code 已用月总额的 {code[0]:.2f}%"
        rows.append((label, 100 - used, reset, breakdown))
    if not rows:
        raise ValueError("本次查询没有返回可显示的额度。")
    return rows


class QuotaPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("quotaCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.summary = QLabel("剩余额度 · 正在查询…")
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        row.addWidget(self.summary, 1)
        self.details_btn = QPushButton("详情")
        self.details_btn.setCheckable(True)
        self.details_btn.setToolTip("重置时间、用量明细与更新时间")
        row.addWidget(self.details_btn)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setToolTip("立即查询额度（每分钟自动更新）")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        layout.addLayout(row)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.PlainText)
        self.details.setObjectName("muted")
        self.details_btn.toggled.connect(self.details.setVisible)
        layout.addWidget(self.details)
        self.details.hide()
        self.network = QNetworkAccessManager(self)
        self.network.finished.connect(self.received)
        self.reply = None
        self.last_rows = []
        self.last_update = ""
        self.timer = QTimer(self, interval=60_000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def reset_account(self):
        if self.reply is not None:
            previous, self.reply = self.reply, None
            previous.abort()
        self.last_rows = []
        self.last_update = ""
        self.summary.setText("剩余额度 · 正在查询…")
        self.details.clear()
        self.refresh()

    def refresh(self):
        if self.reply is not None:
            return
        try:
            req = kimi_request("usages")
        except ValueError as exc:
            self.last_rows = []
            self.last_update = ""
            self.summary.setText(str(exc))
            self.details.clear()
            self.refresh_btn.setEnabled(True)
            return
        self.refresh_btn.setEnabled(False)
        self.reply = self.network.get(req)

    def render(self, error=""):
        parts = []
        details = []
        for title, value, reset, breakdown in self.last_rows:
            label = "月度总额" if title == "月度总额度" else title.removesuffix("额度")
            parts.append(f"{label} {value:.2f}%")
            details.append(f"{title}：{reset}" + (f" · {breakdown}" if breakdown else ""))
        summary = "   ·   ".join(parts) if parts else error
        if error and parts:
            summary += "   ·   上次读数"
        self.summary.setText("剩余额度   " + summary)
        if self.last_update:
            details.append(f"北京时间 {self.last_update} 更新 · 每分钟刷新")
        if error:
            details.append(error)
        self.details.setText("\n".join(details))
        self.summary.setToolTip(self.details.text())

    def received(self, reply):
        if reply is not self.reply:
            reply.deleteLater()
            return
        self.reply = None
        try:
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            if status in (401, 403):
                self.last_rows = []
                self.last_update = ""
                raise ValueError(f"验证失败（HTTP {status}），请检查 API Key。")
            if reply.error() != QNetworkReply.NoError or status != 200:
                raise ValueError(f"查询失败（HTTP {status}）" if status else "连接 Kimi 失败")
            self.last_rows = parse_quota(json.loads(bytes(reply.readAll())))
            self.last_update = datetime.now(SHANGHAI).strftime("%H:%M:%S")
            self.render()
        except (ValueError, UnicodeError) as exc:
            self.render("服务返回的数据无法读取" if isinstance(exc, (json.JSONDecodeError, UnicodeError)) else str(exc))
        finally:
            self.refresh_btn.setEnabled(True)
            reply.deleteLater()
