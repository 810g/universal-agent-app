"""Tabler outline icons, rendered with the bundled, MIT-licensed font subset."""
from pathlib import Path

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PyQt5.QtWidgets import QToolButton


GLYPHS = {
    "layout-sidebar": 0xEADA,
    "layout-sidebar-right": 0xEAD9,
    "arrow-left": 0xEA19,
    "arrow-right": 0xEA1F,
    "home": 0xEAC1,
    "search": 0xEB1C,
    "folder": 0xEAAD,
    "folder-plus": 0xEAAB,
    "edit": 0xEA98,
    "clock": 0xEA70,
    "history": 0xEBEA,
    "archive": 0xEA0B,
    "terminal-2": 0xEBEF,
    "git-branch": 0xEAB2,
    "dots": 0xEA95,
    "upload": 0xEB47,
    "plus": 0xEB0B,
    "arrow-up": 0xEA25,
    "square": 0xEB2C,
    "copy": 0xEA7A,
    "thumb-up": 0xEB3C,
    "thumb-down": 0xEB3B,
    "volume": 0xEB51,
    "player-stop": 0xED4A,
    "command": 0xEA78,
    "key": 0xEAC7,
    "chevron-down": 0xEA5F,
    "chevron-right": 0xEA61,
    "refresh": 0xEB13,
    "message-circle": 0xEAED,
    "pin": 0xEC9C,
    "list-details": 0xEF40,
    "pencil": 0xEB04,
    "arrows-split-2": 0xEDB4,
    "arrow-down": 0xEA16,
    "arrows-up-down": 0xEDB6,
    "file-export": 0xEDE9,
    "x": 0xEB55,
    "adjustments-horizontal": 0xEC38,
    "files": 0xEDEF,
    "settings": 0xEB20,
    "calendar-time": 0xEE21,
    "puzzle": 0xEB10,
    "text-size": 0xF2B1,
    "circle-check": 0xEA67,
    "bolt": 0xEA38,
    "check": 0xEA5E,
    "git-fork": 0xEB8F,
}

_family = None
_cache = {}


def icon(name, color="#50535b", size=20):
    global _family
    if _family is None:
        font_id = QFontDatabase.addApplicationFont(str(Path(__file__).parent / "assets/tabler-subset.ttf"))
        _family = QFontDatabase.applicationFontFamilies(font_id)[0]
    key = (name, color, size)
    if key not in _cache:
        pix = QPixmap(size * 2, size * 2)
        pix.fill(Qt.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.TextAntialiasing)
        font = QFont(_family)
        font.setPixelSize(size * 2)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(pix.rect(), Qt.AlignCenter, chr(GLYPHS[name]))
        painter.end()
        pix.setDevicePixelRatio(2)
        _cache[key] = QIcon(pix)
    return _cache[key]


def icon_button(name, title, slot=None, size=19):
    btn = QToolButton()
    btn.setIcon(icon(name, size=size))
    btn.setIconSize(QSize(size, size))
    btn.setAccessibleName(title)
    btn.setToolTip(title)
    btn.setCursor(Qt.PointingHandCursor)
    if slot:
        btn.clicked.connect(slot)
    return btn
