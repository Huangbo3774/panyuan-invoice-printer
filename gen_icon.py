# -*- coding: utf-8 -*-
"""生成应用图标：打印机造型 + 蓝底，输出多尺寸 ICO（内嵌 PNG，Vista+ 格式）"""
import struct
import sys
import tempfile

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication


def render(size: int) -> bytes:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256.0
    # 圆角蓝底
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#3574f0"))
    p.drawRoundedRect(QRect(8 * s, 8 * s, 240 * s, 240 * s), 48 * s, 48 * s)
    # 打印机白影
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRect(48 * s, 96 * s, 160 * s, 88 * s), 12 * s, 12 * s)   # 机身
    p.drawRect(QRect(88 * s, 60 * s, 80 * s, 44 * s))                           # 进纸口
    # 出纸 + 票据线
    p.setBrush(QColor("#e8efff"))
    p.drawRoundedRect(QRect(68 * s, 128 * s, 120 * s, 84 * s), 8 * s, 8 * s)
    p.setPen(QColor("#3574f0"))
    p.setPen(Qt.PenStyle.SolidLine)
    pen = p.pen()
    pen.setWidthF(8 * s)
    pen.setColor(QColor("#7ba3f5"))
    p.setPen(pen)
    for y in (152, 180):
        p.drawLine(int(88 * s), int(y * s), int(168 * s), int(y * s))
    p.end()
    out = tempfile.mktemp(suffix=".png")
    pm.save(out)
    data = open(out, "rb").read()
    import os
    os.remove(out)
    return data


def pack_ico(sizes, path):
    imgs = [(sz, render(sz)) for sz in sizes]
    header = struct.pack("<HHH", 0, 1, len(imgs))
    entries = b""
    offset = 6 + 16 * len(imgs)
    blob = b""
    for sz, png in imgs:
        w = 0 if sz >= 256 else sz
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset)
        blob += png
        offset += len(png)
    with open(path, "wb") as f:
        f.write(header + entries + blob)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    pack_ico([256, 64, 48, 32, 16], "app.ico")
    print("app.ico 已生成")
