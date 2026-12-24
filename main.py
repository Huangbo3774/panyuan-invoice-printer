# -*- coding: utf-8 -*-
"""磐远发票批量打印助手入口。
默认启动图形界面；--cli <文件夹> 无界面跑完整流水线（扫描/识别/命名/台账）。"""
from __future__ import annotations

import argparse
import os
import sys


def run_cli(scan_dir: str, out_dir: str | None, gap: int) -> int:
    from app.config import APP_NAME, Config
    from app.core import ledger, pipeline, renamer, trip_grouper

    # 管道/GBK 控制台下保证中文与 ¥ 正常输出
    for s in (sys.stdout, sys.stderr):
        if s and hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    cfg = Config()
    cfg.set("trip_gap_days", gap)
    out = out_dir or os.path.join(os.path.dirname(os.path.abspath(scan_dir)), "报销整理输出")
    print(f"[{APP_NAME} CLI] 输出目录：{out}")
    items, errors, _stats = pipeline.process_folder(
        scan_dir, out, cfg,
        progress=lambda i, n, m: print(f"  [{i + 1}/{n}] {m}", flush=True),
        log=lambda m: print(f"  · {m}", flush=True))
    trip_grouper.group_trips(items, gap)
    sstats = renamer.rename_sources(items, cfg.get("name_template"))
    rename_msg = f"源文件改名 {sstats['renamed']} 张"
    if sstats["locked"]:
        rename_msg += f"（被占用 {len(sstats['locked'])} 张：" + "、".join(sstats["locked"][:3]) + "）"
    rstats = renamer.apply_renames(items, out, cfg.get("name_template"))
    xlsx = ledger.generate_ledger(items, out, cfg.get("subject_map"))

    print("\n========== 识别结果 ==========")
    for label, members in trip_grouper.build_trip_tree(items):
        print(f"\n◆ {label}（{len(members)} 张）")
        for it in members:
            mark = "" if not it.convert_error else f"  ⚠{it.convert_error}"
            amt = f"{it.amount:g}" if it.amount is not None else "?"
            d = it.date.strftime("%Y-%m-%d") if it.date else "无日期"
            print(f"  {d}  {it.category:<4} ¥{amt:<9} {it.content} | {it.seller[:20]}{mark}")
    if errors:
        print("\n⚠ 处理失败：")
        for e in errors:
            print("  -", e)
    total = sum(it.amount or 0 for it in ledger.dedupe_pairs(items))
    print(f"\n合计 {len(items)} 张，入账金额合计 ¥{total:,.2f}")
    print(f"{rename_msg}；输出归档 {rstats['ok']} 张，失败 {rstats['fail']} 张")
    print(f"台账：{xlsx}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="磐远发票批量打印助手")
    ap.add_argument("--cli", metavar="FOLDER", help="无界面模式：扫描指定文件夹")
    ap.add_argument("--out", metavar="DIR", help="输出目录（配合 --cli）")
    ap.add_argument("--gap", type=int, default=3, help="差旅切分间隔天数（默认 3）")
    args = ap.parse_args()

    if args.cli:
        sys.exit(run_cli(args.cli, args.out, args.gap))

    from app.ui.main_window import main
    sys.exit(main())


if __name__ == "__main__":
    main()
