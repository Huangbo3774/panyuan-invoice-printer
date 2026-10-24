# -*- coding: utf-8 -*-
"""pytest 全局装置：环境隔离（配置/输出不污染真实目录）、样例数据、Qt 离屏"""
import os
import shutil
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TESTDATA = os.path.join(ROOT, "testdata")


def pytest_addoption(parser):
    parser.addoption("--run-frozen", action="store_true", default=False,
                     help="启用冻结包（dist exe）端到端测试")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-frozen"):
        return
    skip = pytest.mark.skip(reason="需 --run-frozen 启用")
    for item in items:
        if "frozen" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """每个测试用独立的 config.json，绝不写坏真实配置/会话"""
    import app.config as cfgmod
    local = tmp_path / "config.json"
    roaming = tmp_path / "roaming" / "config.json"
    monkeypatch.setattr(cfgmod, "_config_paths",
                        lambda: (str(local), str(roaming)))
    yield


@pytest.fixture
def cfg():
    from app.config import Config
    return Config()


@pytest.fixture
def sample_dir(tmp_path):
    """真实发票副本（34 张：PDF/OFD/报销单）"""
    d = tmp_path / "invoices"
    shutil.copytree(TESTDATA, d)
    for junk in d.rglob("*.xlsx"):
        junk.unlink()
    return str(d)


@pytest.fixture
def out_dir(tmp_path):
    return str(tmp_path / "out")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
