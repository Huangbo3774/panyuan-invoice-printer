# -*- coding: utf-8 -*-
"""构建绿色免安装包：PyInstaller onedir + zip 压缩"""
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "磐远发票批量打印助手"
DIST = os.path.join(ROOT, "dist", NAME)


EXCLUDES = [
    # easyofd 连带引入、运行时用不到的科学计算/IDE 库
    "llvmlite", "numba", "pyarrow", "pandas", "matplotlib", "jedi",
    "scipy", "pyphen", "IPython", "pytest", "setuptools", "tkinter",
    # 用不到的 Qt 模块（只留 Widgets/Core/Gui/PrintSupport/Network）
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel",
    "PySide6.QtWebEngineQuick", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtQuick3D",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtSql", "PySide6.QtTest",
    "PySide6.QtDesigner", "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning",
    "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtWebSockets", "PySide6.QtRemoteObjects",
    "PySide6.QtTextToSpeech", "PySide6.QtScxml", "PySide6.QtStateMachine", "PySide6.QtHelp",
    "PySide6.QtUiTools", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtAxContainer", "PySide6.QtDBus", "PySide6.QtClucene",
]


def build():
    os.chdir(ROOT)
    cmd = [sys.executable, "-m", "PyInstaller",
           "--noconfirm", "--clean",
           "--onedir", "--windowed",
           "--name", NAME,
           "--icon", os.path.join("assets", "app_icon.ico"),
           "--collect-all", "easyofd",
           "--collect-all", "rapidocr_onnxruntime",
           "--hidden-import", "pywin32_system32",
           "main.py"]
    for m in EXCLUDES:
        cmd += ["--exclude-module", m]
    subprocess.check_call(cmd)
    # 附带使用说明（md + 自动生成的用户版 PDF）+ 内置解压组件（UnRAR.dll）
    from app.config import APP_VERSION
    from app.docgen import generate_user_manual
    generate_user_manual(os.path.join(DIST, "使用说明.pdf"), APP_VERSION)
    for f in ("使用说明.md",):
        src = os.path.join(ROOT, f)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(DIST, f))
    assets_src = os.path.join(ROOT, "assets")
    if os.path.isdir(assets_src):
        shutil.copytree(assets_src, os.path.join(DIST, "assets"), dirs_exist_ok=True)
    tools_src = os.path.join(ROOT, "tools")
    if os.path.isdir(tools_src):
        shutil.copytree(tools_src, os.path.join(DIST, "tools"), dirs_exist_ok=True)
        with open(os.path.join(DIST, "tools", "组件说明.txt"), "w", encoding="utf-8") as f:
            f.write("UnRAR.dll — RAR 解压组件，版权归 Alexander Roshal (RARLAB) 所有。\n"
                    "依据 UnRAR 免费许可随本软件原样分发（仅用于解压用途）。\n"
                    "来源：Double Commander 发行包内附的官方 UnRAR.dll。\n")
    # 打 zip
    zip_path = os.path.join(ROOT, "dist", f"{NAME}_绿色版.zip")
    if os.path.isfile(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(DIST):
            for fn in files:
                full = os.path.join(root, fn)
                zf.write(full, os.path.relpath(full, DIST))
    # 生成自动更新元数据 latest.json（随 Release 一起上传：
    # gh release create vX dist/panjuan-vX-windows.zip dist/latest.json）
    import hashlib
    import json

    def _sha256(pth):
        h = hashlib.sha256()
        with open(pth, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    meta = {
        "version": APP_VERSION,
        "url": ("https://github.com/Huangbo3774/panyuan-invoice-printer"
                f"/releases/download/v{APP_VERSION}/panjuan-v{APP_VERSION}-windows.zip"),
        "sha256": _sha256(zip_path),
        "size": os.path.getsize(zip_path),
        "notes": f"v{APP_VERSION}",
    }
    latest_path = os.path.join(ROOT, "dist", "latest.json")
    with open(latest_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    print("打包完成：", DIST)
    print("压缩包：", zip_path)
    print("更新元数据：", latest_path)


if __name__ == "__main__":
    build()
