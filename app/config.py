# -*- coding: utf-8 -*-
"""磐远发票批量打印助手 - 应用配置"""
import json
import os
import sys
import tempfile

APP_NAME = "磐远发票批量打印助手"
APP_VERSION = "2.0.0"

# 分类体系（文件命名用短名）
CAT_FLIGHT = "飞机"
CAT_TRAIN = "火车"
CAT_HSR = "高铁"
CAT_RIDE = "网约车"
CAT_TAXI = "出租车"
CAT_TRANSIT = "公交地铁"
CAT_HOTEL = "住宿"
CAT_MEAL = "餐饮"
CAT_TOLL = "过路费"
CAT_OTHER = "其他"

ALL_CATEGORIES = [CAT_FLIGHT, CAT_TRAIN, CAT_HSR, CAT_RIDE, CAT_TAXI, CAT_TRANSIT,
                  CAT_HOTEL, CAT_MEAL, CAT_TOLL, CAT_OTHER]

# 台账「科目类型」默认映射（可在设置中修改）
DEFAULT_SUBJECT_MAP = {
    CAT_FLIGHT: "飞机", CAT_TRAIN: "火车", CAT_HSR: "火车", CAT_RIDE: "打车-网约车",
    CAT_TAXI: "打车-出租车", CAT_TRANSIT: "公交地铁", CAT_HOTEL: "住宿费",
    CAT_MEAL: "餐饮", CAT_TOLL: "其他", CAT_OTHER: "其他",
}

DEFAULT_CONFIG = {
    "output_dir": "",              # 空则默认 <扫描目录>/../报销整理输出
    "last_output_dir": "",         # 上次会话的输出目录（用于恢复会话）
    "trip_gap_days": 3,            # 相邻两张发票日期间隔超过该天数即切分新差旅
    "name_template": "{date}-{amount}元-{category}-{content}",
    "subject_map": dict(DEFAULT_SUBJECT_MAP),
    "use_ocr": True,               # 图片类发票启用本地 OCR
    "scan_auto_rename": True,      # 扫描完成后自动命名归档（关掉=只识别不写文件）
    "print_dpi_cap": 600,          # 打印渲染 DPI 上限
    "printer_name": "",            # 上次选中的打印机
    "history_scan_dirs": [],
    "auto_update": True,           # 启动时自动检查更新（仅此一处联网，可关闭）
    "last_update_check": 0.0,      # 上次检查更新时间戳
    "skipped_version": "",         # 用户选择跳过的版本
    # ---- 邮箱收取发票（IMAP 只读；授权码 DPAPI 加密后保存）----
    "mail_provider": "qq",         # qq / 163 / 126 / custom
    "mail_address": "",
    "mail_auth_enc": "",           # dpapi:<base64>，绝不存明文
    "mail_server": "",             # 自定义 IMAP 服务器（预设时留空）
    "mail_port": 993,
    "mail_folder": "INBOX",        # 只读这个文件夹（可指定「发票」文件夹）
    "mail_days": 90,               # 首次收取回溯天数
    "mail_download_dir": "",       # 空则默认 文档/磐远发票/邮箱收取
    "mail_auto_fetch": False,      # 每次启动自动收取（默认关）
}


def _config_paths():
    """配置文件位置：exe 同目录（绿色版优先），不可写则退回 %APPDATA%"""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    local = os.path.join(base, "config.json")
    roaming = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()),
                           APP_NAME, "config.json")
    return local, roaming


class Config:
    def __init__(self):
        self.local_path, self.roaming_path = _config_paths()
        self.data = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
        self.load()

    def load(self):
        path = self.local_path if os.path.isfile(self.local_path) else self.roaming_path
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                for k, v in saved.items():
                    if k in self.data:
                        self.data[k] = v
            except Exception:
                pass
        # 兼容：补全缺失的科目映射项
        for k, v in DEFAULT_SUBJECT_MAP.items():
            self.data["subject_map"].setdefault(k, v)

    def save(self):
        target = self.local_path
        try:
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except OSError:
            os.makedirs(os.path.dirname(self.roaming_path), exist_ok=True)
            with open(self.roaming_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
