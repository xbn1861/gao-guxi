# -*- coding: utf-8 -*-
"""盈慢网连续分红年数抓取：为价值白马门槛补齐 12 年分红历史缺口。

背景：分红缓存仅约 6 年，连续分红≥10 年无法本地计算；baostock 节流。
方案：抓盈慢网单股页（免费、免登录）拿「连续分红 N 年」，存
backend/cache/cont_div_web.json（code → 连续分红年数），门槛取
本地计算与该映射的较大值。baostock 12 年回填完成后本地计算为主。
用法：python scrape_cont_div_web.py
"""
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "backend" / "cache" / "cont_div_web.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def candidates() -> list:
    """第一段门槛（PB/PE/换手/主板/黑名单）+ 股息率≥4% 的候选。"""
    data = json.load(open(ROOT / "frontend" / "public" / "data.json"))
    snap = data.get("snapshots") or data.get("rows")
    out = []
    for s in snap:
        try:
            pb = float(s.get("pb") or 9)
            pe = float(s.get("pe") or 0)
            y = float(s.get("dividend_yield") or 0)
        except (TypeError, ValueError):
            continue
        code = str(s.get("symbol", "")).zfill(6)
        if pb <= 1.3 and pe > 0 and y >= 4.0 and code.startswith(("60", "00")):
            out.append(code)
    return sorted(set(out))


def fetch_cont_year(code: str):
    """抓单股页，返回连续分红年数 int 或 None。"""
    req = urllib.request.Request(
        f"https://www.yingman.com/fenhong/{code}",
        headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
    m = re.search(r"连续分红\s*(\d+)\s*年", html)
    return int(m.group(1)) if m else None


def _local_cont_map() -> dict:
    """本地分红缓存的连续分红年数映射 {symbol: years}（零网络，纯 python）。"""
    out = {}
    for p in (ROOT / "backend" / "cache" / "dividend").glob("*.json"):
        if p.name.endswith(".miss.json"):
            continue
        try:
            raw = json.loads(p.read_text())
            per_fy = {}
            for r in raw.get("rows") or []:
                fy = int(str(r.get("报告期") or "")[:4] or 0)
                v = float(r.get("每股股利") or 0)
                if fy and v > 0:
                    per_fy[fy] = per_fy.get(fy, 0.0) + v
            if not per_fy:
                continue
            cont = 0
            fy = max(per_fy)
            while per_fy.get(fy, 0.0) > 0:
                cont += 1
                fy -= 1
            if cont:
                out[p.stem] = cont
        except Exception:
            continue
    return out


def _pick(all_missing: list, sample: int, ratio: float) -> list:
    """抽样数量 = min(sample, ceil(候选 × ratio))；ratio≥1 即全量（受 sample 上限）。

    ratio 默认 0.2（保守）：回捞只用于发现架构性漏选，不改变入表规则。
    """
    import math
    n = min(sample, math.ceil(len(all_missing) * ratio)) if all_missing else 0
    return all_missing[:n]


def backfill(sample: int = 20, ratio: float = 0.2) -> None:
    """抽样回捞：映射外但本地缓存显示连续分红≥N年的股票逐股拉取，防架构性漏选。

    收缩逻辑以映射∪昨日入表为准，映射外候选会被永久漏选（行情波动跌出
    第一段/股息率单年跌破阈值）；本地分红数据显示 cont≥10 的映射外股票
    是漏选高危名单，定期抽样拉取补齐映射。1秒/只节流，失败即停不重试。
    抽样数量 = min(sample, ceil(映射外候选 × ratio))，ratio 默认 0.2（保守）。
    """
    result = json.loads(OUT.read_text()) if OUT.exists() else {}
    cont_min = 10
    local = _local_cont_map()
    all_missing = sorted(s for s, y in local.items() if y >= cont_min
                         and s not in result)
    missing = _pick(all_missing, sample, ratio)
    print(f"本地 cont≥{cont_min} 且映射外 {len(all_missing)} 只"
          f"（按比例 {ratio:.0%} 抽样 {len(missing)} 只，上限 {sample}）", flush=True)
    ok = 0
    for code in missing:
        try:
            n = fetch_cont_year(code)
            if n is not None:
                result[code] = n
                ok += 1
                print(f"[回捞] {code}: 连续分红 {n} 年", flush=True)
            else:
                print(f"[无数据] {code}", flush=True)
        except Exception as e:
            print(f"[失败] {code}: {str(e)[:60]}（停止本轮，防续长冷却）", flush=True)
            break
        time.sleep(1.0)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"回捞完成：成功 {ok}，映射共 {len(result)} 条", flush=True)


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="盈慢网连续分红年数抓取")
    ap.add_argument("--backfill", action="store_true",
                    help="抽样回捞映射外但本地 cont≥10 的股票")
    ap.add_argument("--sample", type=int, default=20, help="回捞抽样上限（默认20只）")
    ap.add_argument("--ratio", type=float, default=0.2,
                    help="回捞抽样比例（默认0.2保守值，映射外候选×比例）")
    args = ap.parse_args()
    if args.backfill:
        backfill(sample=args.sample, ratio=args.ratio)
        return
    result = {}
    if OUT.exists():
        result = json.loads(OUT.read_text())
    codes = candidates()
    print(f"候选 {len(codes)} 只，已有映射 {len(result)} 条", flush=True)
    ok = 0
    for i, code in enumerate(codes, 1):
        try:
            n = fetch_cont_year(code)
            if n is not None:
                result[code] = n
                ok += 1
        except Exception as e:
            print(f"[失败] {code}: {str(e)[:60]}", flush=True)
        if i % 20 == 0:
            print(f"[{i}/{len(codes)}] 成功 {ok}", flush=True)
        time.sleep(1.0)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    over10 = sum(1 for v in result.values() if v >= 10)
    print(f"完成：成功 {ok}，映射共 {len(result)} 条，其中连续≥10年 {over10} 只",
          flush=True)


if __name__ == "__main__":
    main()
