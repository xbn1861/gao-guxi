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


def main() -> None:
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
