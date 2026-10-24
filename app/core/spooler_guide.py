# -*- coding: utf-8 -*-
"""打印服务（Print Spooler）启用指引：按用户实际系统（Win7/8/10/11）给出
方法一（系统界面逐步操作）与方法二（管理员命令行，可复制）两套方案。"""
from __future__ import annotations

import sys

CMD_LINES = "sc config Spooler start= auto\r\nsc start Spooler\r\nsc query Spooler"
PS_LINES = ("Set-Service Spooler -StartupType Automatic\r\n"
            "Start-Service Spooler\r\n"
            "Get-Service Spooler")

GUIDES: dict[str, dict] = {
    "win11": {
        "name": "Windows 11",
        "gui_steps": [
            "按键盘 Win 键，直接输入「服务」，回车打开「服务」窗口\n（也可以按 Win+R，输入 services.msc 后回车，效果相同）",
            "在服务列表里找到「Print Spooler」（先点一下列表，按 P 键可快速跳到 P 开头），双击它",
            "在弹出的属性窗口里：「启动类型」下拉框选「自动」→ 点「启动」按钮",
            "点「确定」关闭属性窗口，回到本软件点「刷新」",
        ],
        "admin_open": [
            "按 Win+X（或右键开始按钮）",
            "选「终端(管理员)」",
            "弹出「用户账户控制」时点「是」",
        ],
    },
    "win10": {
        "name": "Windows 10",
        "gui_steps": [
            "点任务栏搜索框（放大镜），输入「服务」，打开「服务」桌面应用\n（也可以按 Win+R，输入 services.msc 后回车，效果相同）",
            "在服务列表里找到「Print Spooler」（先点一下列表，按 P 键可快速跳到 P 开头），双击它",
            "在弹出的属性窗口里：「启动类型」下拉框选「自动」→ 点「启动」按钮",
            "点「确定」关闭属性窗口，回到本软件点「刷新」",
        ],
        "admin_open": [
            "按 Win+X（或右键开始按钮）",
            "选「Windows PowerShell(管理员)」；没有这一项就搜索 cmd，右键「以管理员身份运行」",
            "弹出「用户账户控制」时点「是」",
        ],
    },
    "win8": {
        "name": "Windows 8 / 8.1",
        "gui_steps": [
            "按 Win+X，选「计算机管理」→ 左侧「服务和应用程序」→「服务」\n（也可以按 Win+R，输入 services.msc 后回车，效果相同）",
            "在服务列表里找到「Print Spooler」，双击它",
            "在弹出的属性窗口里：「启动类型」下拉框选「自动」→ 点「启动」按钮",
            "点「确定」关闭属性窗口，回到本软件点「刷新」",
        ],
        "admin_open": [
            "按 Win+X（鼠标移到屏幕左下角右键也可以）",
            "选「命令提示符(管理员)」",
            "弹出「用户账户控制」时点「是」",
        ],
    },
    "win7": {
        "name": "Windows 7",
        "gui_steps": [
            "点「开始」→「控制面板」→「系统和安全」→「管理工具」→ 双击「服务」\n（也可以按 Win+R，输入 services.msc 后回车，效果相同）",
            "在服务列表里找到「Print Spooler」，右键 →「属性」",
            "在属性窗口：「启动类型」下拉框选「自动」→ 点「启动」按钮 → 点「确定」",
            "回到本软件点「刷新」",
        ],
        "admin_open": [
            "点「开始」→「所有程序」→「附件」",
            "右键「命令提示符」→ 选「以管理员身份运行」",
            "弹出「用户账户控制」时点「是」",
        ],
    },
}

CMD_NOTES = [
    "「sc config Spooler start= auto」中 start= 后面必须有一个空格，这是 sc 命令的固定格式",
    "执行「sc query Spooler」后看到 STATE : 4 RUNNING 即已成功",
    "若提示「拒绝访问 / Access Denied」，说明窗口不是管理员，请按上面的方法重新以管理员身份打开",
]


def detect_win() -> str:
    """识别当前系统：win7 / win8 / win10 / win11"""
    try:
        v = sys.getwindowsversion()
    except AttributeError:
        return "win10"
    b = v.build
    if b >= 22000:
        return "win11"
    if b >= 10240:
        return "win10"
    if (v.major, v.minor) in ((6, 2), (6, 3)):
        return "win8"
    if (v.major, v.minor) == (6, 1):
        return "win7"
    return "win11" if b > 22000 else "win10"


def guide_for(key: str | None = None) -> dict:
    """返回指定系统（默认当前系统）的指引数据"""
    k = key or detect_win()
    g = dict(GUIDES.get(k) or GUIDES["win10"])
    g["key"] = k
    g["cmd"] = CMD_LINES
    g["powershell"] = PS_LINES
    g["cmd_notes"] = CMD_NOTES
    return g
