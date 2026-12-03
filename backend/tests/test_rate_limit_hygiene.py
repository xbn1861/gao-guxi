# -*- coding: utf-8 -*-
"""限流规避机械门禁：限流域名禁止无节流的裸直连。

规范：docs/限流规避规范.md。凡代码中向限流域名（东财 push2/push2his、
同花顺 10jqka、腾讯 ifzq.gtimg）发请求的函数，必须内置 time.sleep 节流
或走带节流的封装——谁绕过直连，本测试即红。

案例来源：2026-12-03 行业映射改造期间东财/同花顺双限流，反复探测把 IP
越测越死（被封期间继续请求会延长封禁）。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # 仓库根目录

# 限流域名（实测会封 IP/502/501/501 Not Implemented）
THROTTLED = ("push2.eastmoney.com", "push2his.eastmoney.com",
             "10jqka.com", "ifzq.gtimg.cn")

# 裸网络调用（不经 Session 封装的直连）
BARE_CALL = re.compile(
    r"urllib\.request\.urlopen\(|\brequests\.(get|post|head)\(")


def _py_files():
    yield from (ROOT / "backend" / "app").glob("*.py")
    yield from ROOT.glob("*.py")


def _chunks(src: str):
    """按 def 切函数块；末尾模块级代码并入最后一块（顶层循环也要过门禁）。"""
    lines = src.splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("def ")]
    if not starts:
        return
    for j, s in enumerate(starts):
        e = starts[j + 1] if j + 1 < len(starts) else len(lines)
        yield "\n".join(lines[s:e])


def test_throttled_domain_calls_have_pacing():
    offenders = []
    for f in _py_files():
        src = f.read_text(encoding="utf-8")
        for chunk in _chunks(src):
            if not any(d in chunk for d in THROTTLED):
                continue
            if not BARE_CALL.search(chunk):
                continue
            if "time.sleep" not in chunk:
                name = chunk.split("(")[0].replace("def ", "").strip()
                offenders.append(f"{f.name}:{name}")
    assert not offenders, (
        "限流域名直连缺少 time.sleep 节流（见 docs/限流规避规范.md）:\n"
        + "\n".join(offenders))


def test_industry_map_uses_session():
    """行业映射两源必须走 Session 复用连接（fetcher.py）。"""
    src = (ROOT / "backend" / "app" / "fetcher.py").read_text(encoding="utf-8")
    assert src.count("requests.Session()") >= 2, "行业映射应走 Session 复用连接"


def test_eastmoney_fetch_no_retry():
    """东财限流源（push2/F10）必须失败即停：_retry n=1，不重试探测。

    被封期间继续请求会延长封禁（2026-12-03 行业映射改造实测），
    非东财源（新浪/同花顺/乐咕/腾讯）保留重试。
    """
    src = (ROOT / "backend" / "app" / "fetcher.py").read_text(encoding="utf-8")
    em_fns = ("_hist_east", "_div_east", "_cf_east", "_pb_hist_em")
    lines = src.splitlines()
    for fn in em_fns:
        start = next(i for i, ln in enumerate(lines) if ln.startswith(f"def {fn}"))
        end = next((i for i, ln in enumerate(lines[start + 1:], start + 1)
                    if ln.startswith("def ")), len(lines))
        body = "\n".join(lines[start:end])
        assert "_retry(" in body and "n=1" in body, (
            f"{fn} 应对东财限流源失败即停（_retry n=1），不得重试探测")
