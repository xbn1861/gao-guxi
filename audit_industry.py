# -*- coding: utf-8 -*-
"""阶段2行业分布审计（只读，零网络）：行业分布统计 + 黑名单命中审计。

数据源（全本地）：
- frontend/public/data.json          入表池（硬门槛达标 ∩ 全部门槛，即 final_list）
- backend/cache/industry_map.json    候选行业映射（symbol → 行业，覆盖第一段候选）
- backend/cache/dividend/<code>.json 本地分红缓存（连续分红核对的证据面）

黑名单规则只审计和报告，不增删；疑似误杀列「待裁决清单」由人裁决。
用法：python audit_industry.py
"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_MD = ROOT / "docs" / "阶段2-行业分布报告.md"


def _load(path, default):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _dist(rows):
    return Counter(r.get("industry") or "未知" for r in rows)


def _fmt_dist(counter, total):
    lines = []
    for ind, n in counter.most_common():
        lines.append(f"- {ind}: {n}（{n / total * 100:.0f}%）" if total else f"- {ind}: {n}")
    return "\n".join(lines) or "-（空）"


def main():
    params = _load(ROOT / "backend" / "app" / "strategy_params.json", {})
    prev = _load(ROOT / "frontend" / "public" / "data.json", {})
    rows = prev.get("rows", []) if prev.get("status") == "ok" else []
    zangu = [r for r in rows if r.get("pool") == "攒股池"]
    industry_map = _load(ROOT / "backend" / "cache" / "industry_map.json", {})
    blacklist = params.get("vetoes", {}).get("industry_blacklist", [])

    # 本地分红缓存：连续分红≥10 的证据面（黑名单误杀核对用）
    div_dir = ROOT / "backend" / "cache" / "dividend"
    cont10 = set()
    if div_dir.exists():
        vg = params.get("value_gate", {})
        cont_min = int(vg.get("cont_div_min", 10))
        for f in div_dir.glob("*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                years = {str(d.get("报告期", d.get("date", "")))[:4]
                         for d in data if isinstance(d, dict)}
                if len(years) >= cont_min:
                    cont10.add(f.stem.zfill(6))
            except Exception:
                continue

    lines = [
        "# 阶段2行业分布报告",
        "",
        f"- 生成方式：只读本地缓存，零网络；黑名单规则只审计不改动。",
        f"- 口径说明：当前 live 链路中 build_snapshot 的入表行 = 硬门槛达标池"
        f"（`hard_gate_pass`），即下表入表池；阶段1澄清的「约 80 只」是网页映射池"
        f"连续分红口径，非本表数字。",
    ]
    # 行业补全率：入表池能从 industry_map 补全行业的比例（补不了标 unknown 回退全体排名）
    pool_syms = [str(r.get("symbol")).zfill(6) for r in rows]
    filled = [s for s in pool_syms if s in industry_map]
    lines += [
        f"- 行业补全率：{len(filled)}/{len(rows)}"
        + ("（industry_map 缓存键不覆盖入表池代码段，补全率 0%；"
           "补不了的标 industry=unknown，分组排名回退 overall_fallback）"
           if rows and not filled else ""),
    ]
    lines += [
        "",
        f"## 入表池行业分布（{len(rows)} 只）",
        "",
        _fmt_dist(_dist(rows), len(rows)),
        "",
        f"## 攒股池行业分布（{len(zangu)} 只，入表池的更严操作子集）",
        "",
        _fmt_dist(_dist(zangu), len(zangu)),
        "",
        "## 黑名单规则审计（只报告不改动）",
        "",
        f"黑名单共 {len(blacklist)} 条（vetoes.industry_blacklist）；"
        "命中数按候选行业映射（industry_map.json，覆盖第一段候选）与"
        "本地分红缓存（连续分红≥10 年）两个证据面统计：",
        "",
        "| 黑名单规则 | 候选映射命中 | 其中连续分红≥10年（疑似误杀证据） |",
        "|---|---|---|",
    ]
    verdicts = []
    for rule in blacklist:
        hits = {s for s, ind in industry_map.items() if rule in str(ind)}
        killed = sorted(hits & cont10)
        lines.append(f"| {rule} | {len(hits)} | {len(killed)}{'：' + '、'.join(killed) if killed else ''} |")
        if killed:
            verdicts.append(f"**{rule}**：{len(killed)} 只连续分红≥10 年"
                            f"（{'、'.join(killed)}），疑似误杀，建议人工裁决是否移出黑名单"
                            f"或改扣分不剔除")
    lines += [
        "",
        "## 待裁决清单（由人决定，本阶段不增删规则）",
        "",
    ] + [f"- {v}" for v in verdicts] + (["-（无疑似误杀证据，维持现状）"] if not verdicts else [])

    # 数据局限（诚实披露，不编造）：
    missing_ind = sum(1 for r in rows if not r.get("industry"))
    lines += [
        "",
        "## 数据局限与待验证（不编造，缺什么写什么）",
        "",
        f"- 入表池行业字段为空的行数：{missing_ind}/{len(rows)}"
        + ("——上次 live 批跑时行业映射被限流，行业分布暂以「未知」呈现，"
           "待下一交易日 live 批跑行业映射恢复后重跑本脚本补全。" if missing_ind else ""),
        f"- 黑名单命中证据面：industry_map.json 仅 {len(industry_map)} 条且未覆盖入表池，"
        "命中 0 不代表全市场无命中；全市场黑名单命中统计待 live 行业映射恢复后补。",
        "- 本脚本零网络（限流纪律）；全市场行业分布与黑名单误杀核对列入阶段1挂账"
        "同类待验证清单。",
    ]

    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"✅ 已生成 {OUT_MD}")
    print(f"入表池 {len(rows)} 只 / 攒股池 {len(zangu)} 只 / 黑名单 {len(blacklist)} 条"
          f" / 待裁决 {len(verdicts)} 条")


if __name__ == "__main__":
    main()
