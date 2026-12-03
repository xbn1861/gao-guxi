# -*- coding: utf-8 -*-
"""阶段3参数敏感性测试（构造样本，离线零网络）：关键阈值±10%扰动的
Top20% 重叠率、排名 Spearman 相关与入表数变化。

结论仅供定性参考（当前 final_list 仅 37 只、Top20% 约 7 只，统计效力弱），
不作为调参依据；重叠率低于 sensitivity_warn（默认 0.7）的参数标"高敏感"，
列入待裁决清单，不擅自调默认值。

用法：python sensitivity_test.py   → 生成 docs/阶段3-参数敏感性报告.md
"""
import copy
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

OUT_MD = ROOT / "docs" / "阶段3-参数敏感性报告.md"


def synth_pool(n=60, seed=42):
    """构造样本池（固定种子可复现）：覆盖门槛边界附近，便于观察敏感性。"""
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append(__import__("app.scoring", fromlist=["Metrics"]).Metrics(
            symbol=f"{600000 + i:06d}", name=f"样本{i}", industry="电力", close=10.0,
            pb=round(rng.uniform(0.5, 1.3), 2), pe=round(rng.uniform(3, 25), 1),
            turnover=0.5, dividend_yield=round(rng.uniform(3, 8), 2),
            roe_3y=round(rng.uniform(5, 18), 1),
            div_yoy=round(rng.uniform(-40, 30), 1),
            sustainable_yield=round(rng.uniform(2.5, 7), 2),
            cont_div_years=rng.randint(8, 20),
            coverage_ocf=round(rng.uniform(0.5, 2.0), 2),
            coverage_fcf=round(rng.uniform(0.5, 2.0), 2),
            payout_ratio=round(rng.uniform(20, 80), 1),
            pb_percentile=round(rng.uniform(0.02, 0.6), 2),
            ocf_to_np=round(rng.uniform(0.5, 1.8), 2),
        ))
    return rows


def gate_pass(m, params):
    """简化硬门槛语义（与 snapshot._value_gate_pass 同构）+ PE 上限。"""
    vg = params.get("value_gate", {})
    pf = params.get("prefilter", {})
    if (m.cont_div_years or 0) < int(vg.get("cont_div_min", 10)):
        return False
    y = m.sustainable_yield
    if y is None or y < float(vg.get("sustainable_yield_min", 4.0)):
        return False
    cov_min = float(vg.get("coverage_min", 1.0))
    covs = [c for c in (m.coverage_ocf, m.coverage_fcf) if c is not None]
    if covs and max(covs) < cov_min and not m.is_bank:
        return False
    if m.pe is not None and m.pe > float(pf.get("pe_max", 20.0)):
        return False
    return True


def ranked(rows, params):
    from app.scoring import total_score
    scored = [(r.symbol, total_score(r, params)["total"])
              for r in rows if gate_pass(r, params)]
    scored.sort(key=lambda x: -x[1])
    return scored


def top20_overlap(base, pert):
    k = max(1, int(len(base) * 0.2))
    a = {s for s, _ in base[:k]}
    b = {s for s, _ in pert[:k]}
    return len(a & b) / len(a) if a else 1.0


def spearman(base, pert):
    rb = {s: i for i, (s, _) in enumerate(base)}
    rp = {s: i for i, (s, _) in enumerate(pert)}
    common = [s for s in rb if s in rp]
    n = len(common)
    if n < 2:
        return 1.0
    xs = [rb[s] for s in common]
    ys = [rp[s] for s in common]
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return round(num / den, 3) if den else 1.0


def main():
    from app.params import load_params
    from app.scoring import total_score  # noqa: F401 — 确认可用
    params = load_params(refresh=True)
    warn = float(params.get("sensitivity_warn", 0.7))
    rows = synth_pool()
    base = ranked(rows, params)

    # 扰动定义：参数路径 | 基准值 | ±10% 方向
    vg_base = float(params.get("value_gate", {}).get("sustainable_yield_min", 4.0))
    perturbs = [
        ("连续分红年限阈值", "value_gate.cont_div_min",
         params.get("value_gate", {}).get("cont_div_min", 10), "int"),
        ("可持续股息率门槛", "value_gate.sustainable_yield_min", vg_base, "float"),
        ("PE上限(非银)", "prefilter.pe_max",
         params.get("prefilter", {}).get("pe_max", 20.0), "float"),
        ("覆盖约束", "value_gate.coverage_min",
         params.get("value_gate", {}).get("coverage_min", 1.0), "float"),
    ]
    lines = [
        "# 阶段3参数敏感性报告（构造样本，离线）",
        "",
        "- **结论仅供定性参考，不作为调参依据**：当前 final_list 仅 37 只、"
        "Top20% 约 7 只，重叠率统计效力弱；高敏感参数只列待裁决清单，不擅自调默认值。",
        "- 样本：60 只固定种子构造样本（门槛边界附近），硬门槛语义与"
        " snapshot._value_gate_pass 同构。",
        "",
        f"基准入表数：{len(base)} 只（Top20% = {max(1, int(len(base) * 0.2))} 只）",
        "",
        "| 参数 | 基准值 | 扰动 | 入表数 | Top20%重叠率 | Spearman | 高敏感(阈值0.7) |",
        "|---|---|---|---|---|---|---|",
    ]
    sensitive = []
    for name, path, base_v, kind in perturbs:
        for direction in (-0.1, 0.1):
            if kind == "int":
                new_v = int(round(base_v * (1 + direction)))
                if new_v == base_v:
                    lines.append(f"| {name} | {base_v} | {direction:+.0%}（取整无变化）"
                                 f" | {len(base)} | 1.0 | 1.0 | 否 |")
                    continue
            else:
                new_v = round(base_v * (1 + direction), 4)
            p = copy.deepcopy(params)
            sec, key = path.split(".")
            p[sec][key] = new_v
            pert = ranked(rows, p)
            ov = top20_overlap(base, pert)
            sp = spearman(base, pert)
            flag = "⚠️ 高敏感" if ov < warn else "否"
            if ov < warn:
                sensitive.append(f"{name} {direction:+.0%}（{base_v}→{new_v}）")
            lines.append(f"| {name} | {base_v} | {direction:+.0%}（→{new_v}） "
                         f"| {len(pert)} | {ov:.2f} | {sp} | {flag} |")

    lines += [
        "",
        "## 高敏感参数清单（待裁决，不擅自调参）",
        "",
    ] + ([f"- {s}" for s in sensitive] if sensitive else ["-（无：全部扰动下 Top20% 重叠率 ≥ 阈值）"])

    lines += [
        "",
        "## 口径说明",
        "",
        "- 多年化年限（growth_years=3）为整数参数，±10% 取整无变化，不参与扰动。",
        "- 净现比/FCF 无独立打分权重项（现金流质量扣分默认 0），无权重可扰动。",
        "- PE 上限扰动仅影响非银分组（pe_max），银保分组阈值（pe_max_fi）单独看："
        "构造样本非银为主，银保影响待 live 行业字段恢复后验证。",
        "- 构造样本非真实分布，重叠率绝对值仅供参考，不作调参依据。",
    ]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"✅ 已生成 {OUT_MD}")
    print(f"高敏感参数 {len(sensitive)} 条")


if __name__ == "__main__":
    main()
