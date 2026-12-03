# -*- coding: utf-8 -*-
"""入表复盘（回测闭环，2026-12-03 复盘落地）。

从 data.json 的 git 提交历史重建每只股票的「首次入攒股池日期」，
用本地 kline 缓存计算入表以来涨跌幅，对照验证打分体系的前瞻性
（高分组合应跑赢：入表即买的等权组合收益是否为正、跑赢大盘）。

跑法（仓库根目录，零网络）：/usr/local/bin/python3 review_history.py
每月跑一次即可；建议挂每月 1 日的 cron。
"""
import json
import subprocess
import sys
from collections import defaultdict

DATA_PATH = "frontend/public/data.json"


def git_history(limit: int = 250):
    """按时间正序返回 [(日期, {symbol: row})]，只保留 ok 状态的快照。"""
    out = subprocess.run(
        ["git", "log", "--format=%H %cI", "-n", str(limit), "--", DATA_PATH],
        capture_output=True, text=True, check=True).stdout.strip().splitlines()
    snaps = []
    for line in reversed(out):          # 旧 → 新
        if not line:
            continue
        h, dt = line.split()
        try:
            blob = subprocess.run(["git", "show", f"{h}:{DATA_PATH}"],
                                  capture_output=True, text=True, check=True).stdout
            d = json.loads(blob)
        except Exception:
            continue
        if d.get("status") != "ok":
            continue
        snaps.append((dt[:10], {str(r.get("symbol")).zfill(6): r for r in d.get("rows", [])}))
    return snaps


def close_on(symbol: str, day: str):
    """kline 缓存中 >= day 的首个收盘价（入表日非交易日取之后首个交易日）。"""
    try:
        d = json.load(open(f"backend/cache/kline/{symbol}.json"))
    except Exception:
        return None
    for row in sorted(d.get("rows", []), key=lambda r: r.get("日期", "")):
        if row.get("日期", "") >= day:
            try:
                return float(row["收盘"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def last_close(symbol: str):
    try:
        d = json.load(open(f"backend/cache/kline/{symbol}.json"))
        rows = sorted(d.get("rows", []), key=lambda r: r.get("日期", ""))
        return float(rows[-1]["收盘"]) if rows else None
    except Exception:
        return None


def main() -> int:
    snaps = git_history()
    if not snaps:
        print("data.json 提交历史为空")
        return 1
    # 首次入攒股池日期（倒序扫：最早一次出现在攒股池的日期）
    first_entry = {}
    for day, rows in snaps:
        for sym, r in rows.items():
            if r.get("pool") == "攒股池" and sym not in first_entry:
                first_entry[sym] = day
    if not first_entry:
        print("历史快照中尚无攒股池记录")
        return 0
    today_rows = snaps[-1][1]
    print(f"快照 {len(snaps)} 份（{snaps[0][0]} → {snaps[-1][0]}），"
          f"历史入攒股池 {len(first_entry)} 只\n")
    print(f"{'代码':<8}{'名称':<10}{'首入日期':<12}{'入表收盘':>8}{'现价':>8}{'涨跌幅':>9}")
    rets = []
    for sym, day in sorted(first_entry.items(), key=lambda x: x[1]):
        c0, c1 = close_on(sym, day), last_close(sym)
        name = (today_rows.get(sym) or {}).get("name", "--")
        if c0 and c1 and c0 > 0:
            r = (c1 - c0) / c0 * 100
            rets.append(r)
            print(f"{sym:<8}{str(name):<10}{day:<12}{c0:>8.2f}{c1:>8.2f}{r:>+8.2f}%")
        else:
            print(f"{sym:<8}{str(name):<10}{day:<12}{'--':>8}{'--':>8}{'--':>9}")
    if rets:
        pos = sum(1 for r in rets if r > 0)
        print(f"\n等权平均 {sum(rets)/len(rets):+.2f}% | 上涨 {pos}/{len(rets)}"
              f" | 区间 {min(rets):+.2f}% ~ {max(rets):+.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
