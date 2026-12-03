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


def track_exits(snaps, gate_ver_date: str = "2026-12-03"):
    """出池追溯：返回 {symbol: {entry_date, exit_date, exit_reason, exit_reason_basis, gate_ver}}。

    exit_date = 首次入池后，最后一个出现在攒股池的快照日之后的下一份快照
    日（快照稀疏，日粒度近似）；仍在池 → exit_date=None。
    gate_ver：快照口径版本（近似，按入表日期分界）——
    pre_stage1=阶段1门禁（PE上限/覆盖约束/流动性过滤）上线前；
    stage1_plus=上线后。**跨版本出池原因不可直接比较**。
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
            "gate_ver": "stage1_plus" if entry >= gate_ver_date else "pre_stage1",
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


def _div_total(rows, entry_date: str) -> float:
    """纯函数：入表以来每股现金分红合计。

    截取规则（阶段6拍板）：优先按**股权登记日** >= 入表日（近似除息时点，
    登记日持有即享受分红）；登记日缺失回退**报告期**。不重复计算
    （每笔分红唯一一条）。相对旧口径（报告期）不再漏"入表前报告期、
    入表后除权"的分红。
    """
    total = 0.0
    for row in rows:
        day = str(row.get("股权登记日") or "").strip()[:10] or str(row.get("报告期", ""))[:10]
        if day and day >= entry_date:
            try:
                total += float(row.get("现金分红-现金分红比例") or 0)
            except (TypeError, ValueError):
                pass
    return total


def div_sum(symbol: str, entry_date: str):
    """入表以来每股现金分红合计（阶段6拍板：按股权登记日截取，回退报告期）。

    返回 (合计, 缓存是否存在)。分红缓存仅覆盖攒股池 80 只；出池但不在
    80 只内的股票 → 缓存缺失，调用方计缺失比例。
    """
    try:
        d = json.load(open(f"backend/cache/dividend/{symbol}.json"))
    except Exception:
        return None, False
    return _div_total(d.get("rows", []), entry_date), True


def total_return(symbol: str, entry_date: str, p: dict):
    """近似总回报 = (现价 - 入表收盘 + Σ每股分红) / 入表收盘 - 双边成本。

    近似公式（非精确分红再投资）：分红按报告期一次性加回、不复利，
    相对真实再投资**低估**收益（持有期短则偏差小）；报告期为除息时点
    的近似。成本 = cost_buy_pct + cost_sell_pct（参数）。
    返回 (总回报%, 分红缓存是否存在)。
    """
    c0, c1 = close_on(symbol, entry_date), last_close(symbol)
    if not (c0 and c1 and c0 > 0):
        return None, True
    div, has_cache = div_sum(symbol, entry_date)
    div = div or 0.0
    cost = float(p.get("review", {}).get("cost_buy_pct", 0.0003)) + \
        float(p.get("review", {}).get("cost_sell_pct", 0.0008))
    return ((c1 - c0 + div) / c0 - cost) * 100, has_cache


def max_drawdown(exits, p: dict):
    """等权组合最大回撤（价格口径，未含分红复利；近似）。"""
    curves = {}
    for sym, e in exits.items():
        try:
            d = json.load(open(f"backend/cache/kline/{sym}.json"))
        except Exception:
            continue
        rows = sorted((r for r in d.get("rows", [])
                       if r.get("日期", "") >= e["entry_date"]),
                      key=lambda r: r.get("日期", ""))
        if not rows:
            continue
        base = rows[0].get("收盘")
        try:
            base = float(base)
        except (TypeError, ValueError):
            continue
        if base <= 0:
            continue
        for r in rows:
            try:
                curves.setdefault(r["日期"], {})[sym] = float(r["收盘"]) / base
            except (TypeError, ValueError):
                pass
    if not curves:
        return None
    mdd, peak = 0.0, 1.0
    for day in sorted(curves):
        vals = list(curves[day].values())
        level = sum(vals) / len(vals)
        peak = max(peak, level)
        mdd = max(mdd, (peak - level) / peak)
    return mdd * 100


def write_sample_table(exits, today_rows, path: str = SAMPLE_TABLE):
    """回测样本表：入池/出池日期 + 近似出池原因（exit_reason_basis 显式标记）+ 口径版本。"""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "name", "entry_date", "exit_date",
                    "exit_reason", "exit_reason_basis", "gate_ver"])
        for sym, e in sorted(exits.items(), key=lambda x: (x[1]["entry_date"], x[0])):
            name = (today_rows.get(sym) or {}).get("name", "--")
            w.writerow([sym, name, e["entry_date"], e["exit_date"] or "",
                        e["exit_reason"], e["exit_reason_basis"], e["gate_ver"]])


def main() -> int:
    snaps = git_history(limit=int(_params().get("review", {}).get("git_log_limit", 250)))
    if not snaps:
        print("data.json 提交历史为空")
        return 1
    today_rows = snaps[-1][1]
    rv = _params().get("review", {})
    exits = track_exits(snaps, gate_ver_date=rv.get("gate_ver_date", "2026-12-03"))
    if not exits:
        print("历史快照中尚无攒股池记录")
        return 0
    write_sample_table(exits, today_rows)
    params = rv
    n_exit = sum(1 for e in exits.values() if e["exit_date"])
    print(f"快照 {len(snaps)} 份（{snaps[0][0]} → {snaps[-1][0]}），"
          f"历史入攒股池 {len(exits)} 只，其中已出池 {n_exit} 只"
          f"（出池原因为近似重算，样本表见 {SAMPLE_TABLE}）\n")
    print(f"{'代码':<8}{'名称':<10}{'首入日期':<12}{'出池日期':<12}"
          f"{'入表收盘':>8}{'现价':>8}{'总回报':>9}{'出池原因':>10}")
    rets, div_missing = [], 0
    for sym, e in sorted(exits.items(), key=lambda x: (x[1]["entry_date"], x[0])):
        name = (today_rows.get(sym) or {}).get("name", "--")
        r, has_div = total_return(sym, e["entry_date"], params)
        if not has_div:
            div_missing += 1
        if r is not None:
            rets.append((sym, r, e))
            print(f"{sym:<8}{str(name):<10}{e['entry_date']:<12}"
                  f"{e['exit_date'] or '--':<12}{'--':>8}{'--':>8}{r:>+9.2f}%"
                  f"{e['exit_reason']:>12}")
        else:
            print(f"{sym:<8}{str(name):<10}{e['entry_date']:<12}"
                  f"{e['exit_date'] or '--':<12}{'--':>8}{'--':>8}{'--':>9}"
                  f"{e['exit_reason']:>12}")
    if rets:
        vals = [r for _, r, _ in rets]
        pos = sum(1 for r in vals if r > 0)
        # 基准降级：全样本等权内部对照（benchmark_basis="equal_weight_fallback"）
        benchmark_basis = "equal_weight_fallback"
        bench = sum(vals) / len(vals)
        in_pool = [r for _, r, e in rets if e["exit_reason"] == "still_in_pool"]
        exited = [r for _, r, e in rets if e["exit_reason"] != "still_in_pool"]
        miss_ratio = div_missing / len(exits)
        mdd = max_drawdown(exits, params)
        print(f"\n[基准={benchmark_basis}（非沪深300/中证红利，仅为内部对照，"
              f"指数基准挂账外源）]")
        print(f"全样本等权 {bench:+.2f}% | 攒股池(在池)等权 "
              f"{sum(in_pool)/len(in_pool):+.2f}%（{len(in_pool)}只）"
              f" | 出池等权 {sum(exited)/len(exited):+.2f}%（{len(exited)}只）"
              if in_pool and exited else "")
        print(f"超额收益（攒股池-全样本）"
              f" {sum(in_pool)/len(in_pool) - bench:+.2f}%（定性观察，非收益承诺）"
              if in_pool else "")
        print(f"上涨比例 {pos}/{len(vals)} | 区间 {min(vals):+.2f}% ~ {max(vals):+.2f}%"
              f" | 组合最大回撤（价格口径近似）{mdd:.2f}%" if mdd is not None else "")
        print(f"分红缓存缺失比例 {div_missing}/{len(exits)} = {miss_ratio:.0%}"
              + ("（超过 div_missing_warn 阈值，分红近似分段：统计效力不足）"
                 if miss_ratio > float(params.get("review", {}).get("div_missing_warn", 0.3))
                 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
