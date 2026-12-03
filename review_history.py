# -*- coding: utf-8 -*-
"""入表复盘（回测闭环，2026-12-03 复盘落地；阶段5幸存者偏差修复）。

从 data.json 的 git 提交历史重建每只股票的「首次入攒股池日期」，样本含
**当前在榜 + 曾入表后出池**的股票（不只回测当前榜单）。出池日期/出池
原因按当期快照与参数**近似重算**（exit_reason_basis="approx_recalc"，
非历史真实出池原因）。用本地 kline 缓存计算入表以来涨跌幅。

跑法（仓库根目录，零网络）：/usr/local/bin/python3 review_history.py
每月跑一次即可；建议挂每月 1 日的 cron。
"""
import csv
import json
import subprocess
import sys

DATA_PATH = "frontend/public/data.json"
SAMPLE_TABLE = "docs/回测样本表.csv"


def _params(path: str = "backend/app/strategy_params.json") -> dict:
    try:
        return json.load(open(path))
    except Exception:
        return {}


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


def classify_exit_reason(latest_pool, in_latest_universe: bool) -> str:
    """近似出池原因（调用方标 exit_reason_basis="approx_recalc"）。

    按今日快照的池名近似，**不是历史真实出池原因**：
    - still_in_pool：仍在攒股池（未出池）
    - value_gate_near_miss：落入"差一点·等达标"（硬门槛未全过的近似）
    - screen_or_gate_fail：在 data.json 但未入池（行情筛/门槛失效的近似）
    - out_of_universe：已不在 data.json（行情筛/黑名单/停牌等的近似）
    """
    if latest_pool == "攒股池":
        return "still_in_pool"
    if latest_pool and "差一点" in str(latest_pool):
        return "value_gate_near_miss"
    if latest_pool:
        return "screen_or_gate_fail"
    if not in_latest_universe:
        return "out_of_universe"
    return "screen_or_gate_fail"


def track_exits(snaps):
    """出池追溯：返回 {symbol: {entry_date, exit_date, exit_reason, exit_reason_basis}}。

    exit_date = 首次入池后，最后一个出现在攒股池的快照日之后的下一份快照
    日（快照稀疏，日粒度近似）；仍在池 → exit_date=None。
    """
    first_entry, last_seen = {}, {}
    for day, rows in snaps:
        for sym, r in rows.items():
            if r.get("pool") == "攒股池":
                first_entry.setdefault(sym, day)
                last_seen[sym] = day
    exits = {}
    for sym, entry in first_entry.items():
        exit_date = None
        for day, rows in snaps:
            if day <= last_seen[sym]:
                continue
            if rows.get(sym, {}).get("pool") != "攒股池":
                exit_date = day
                break
        latest_row = snaps[-1][1].get(sym)
        reason = classify_exit_reason(
            (latest_row or {}).get("pool"), latest_row is not None)
        exits[sym] = {
            "entry_date": entry,
            "exit_date": exit_date,
            "exit_reason": reason,
            "exit_reason_basis": "in_pool" if reason == "still_in_pool" else "approx_recalc",
        }
    return exits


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


def write_sample_table(exits, today_rows, path: str = SAMPLE_TABLE):
    """回测样本表：入池/出池日期 + 近似出池原因（exit_reason_basis 显式标记）。"""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "name", "entry_date", "exit_date",
                    "exit_reason", "exit_reason_basis"])
        for sym, e in sorted(exits.items(), key=lambda x: (x[1]["entry_date"], x[0])):
            name = (today_rows.get(sym) or {}).get("name", "--")
            w.writerow([sym, name, e["entry_date"], e["exit_date"] or "",
                        e["exit_reason"], e["exit_reason_basis"]])


def main() -> int:
    snaps = git_history(limit=int(_params().get("review", {}).get("git_log_limit", 250)))
    if not snaps:
        print("data.json 提交历史为空")
        return 1
    today_rows = snaps[-1][1]
    exits = track_exits(snaps)
    if not exits:
        print("历史快照中尚无攒股池记录")
        return 0
    write_sample_table(exits, today_rows)
    n_exit = sum(1 for e in exits.values() if e["exit_date"])
    print(f"快照 {len(snaps)} 份（{snaps[0][0]} → {snaps[-1][0]}），"
          f"历史入攒股池 {len(exits)} 只，其中已出池 {n_exit} 只"
          f"（出池原因为近似重算，样本表见 {SAMPLE_TABLE}）\n")
    print(f"{'代码':<8}{'名称':<10}{'首入日期':<12}{'出池日期':<12}"
          f"{'入表收盘':>8}{'现价':>8}{'涨跌幅':>9}{'出池原因':>10}")
    rets = []
    for sym, e in sorted(exits.items(), key=lambda x: (x[1]["entry_date"], x[0])):
        c0, c1 = close_on(sym, e["entry_date"]), last_close(sym)
        name = (today_rows.get(sym) or {}).get("name", "--")
        if c0 and c1 and c0 > 0:
            r = (c1 - c0) / c0 * 100
            rets.append(r)
            print(f"{sym:<8}{str(name):<10}{e['entry_date']:<12}"
                  f"{e['exit_date'] or '--':<12}{c0:>8.2f}{c1:>8.2f}{r:>+8.2f}%"
                  f"{e['exit_reason']:>12}")
        else:
            print(f"{sym:<8}{str(name):<10}{e['entry_date']:<12}"
                  f"{e['exit_date'] or '--':<12}{'--':>8}{'--':>8}{'--':>9}"
                  f"{e['exit_reason']:>12}")
    if rets:
        pos = sum(1 for r in rets if r > 0)
        print(f"\n等权平均 {sum(rets)/len(rets):+.2f}% | 上涨 {pos}/{len(rets)}"
              f" | 区间 {min(rets):+.2f}% ~ {max(rets):+.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
