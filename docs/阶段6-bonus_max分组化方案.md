# 阶段6 bonus_max 分组化方案（待裁决，不改 live 默认口径）

> 状态：**待裁决**。本方案只含文档+单测+demo验证，live 默认口径未改
> （`bonus_max_grouped=false` 默认），由人拍板后实施。

## 一、分母裁决：78 的构成（实测代码）

`total_score` = 加分合计 − 扣分，**无基础分**（阶段4 的"基础分100、理论满分203"
为早期误算，以本报告 103 为准）。全局加分上限 `bonus_max(params) = 103`，逐项构成：

| 加分项 | 上限 | 备注 |
|---|---|---|
| 股息 dividend_yield | 12 | |
| 连续分红 cont_div_years | 12 | |
| 分红增长 div_growth | 12 | |
| 分红率 payout_ratio | 6 | replace 模式下已剔除（阶段3），由覆盖稳定性顶替 |
| ROE三年 roe_3y | 10 | |
| FCF覆盖 fcf_cover | 12 | **银保豁免项** |
| 净现比 ocf_to_np | 13 | **银保豁免项** |
| PB pb | 8 | |
| 央企国企 csoe | 2 | |
| 行业 industry | 3 | |
| 买点 buy_point | 3 | |
| 盈利成长 np_yoy | 10 | |
| 覆盖稳定性（replace模式，非 params 规则） | 6 | 阶段4收尾裁决：银保同口径计分 |

- 全局（含 payout 6，不含覆盖稳定性）：103 —— 与代码实测 `bonus_max(params)=103` 一致。
- replace 模式可达上限：94（剔 payout）+ 3（行业 set，bonus_max 计入）＝ 97，加覆盖稳定性 6 ＝ 103。
- **银保组剔除项 = FCF覆盖 12 + 净现比 13 = 25**（覆盖稳定性已撤豁免，不剔除）。
- **银保组 bonus_max = 103 − 25 = 78**（代码实测 `bonus_max(params, m=工行)=78`——
  `_exempted` 在 bonus_max 内已生效，分组化实现≈展示层传 m，改动极小）。

## 二、组内归一化分定义

- **组内归一化分 = 总分 / 组内 bonus_max**（分子分母同口径：均为"加分合计−扣分"体系）。
  - 银保组：分母 78；overall_fallback 组（非银保）：分母 103。
- 103 保留场景：全局榜展示（data.json 顶层 bonus_max）不变；
  78 仅用于**分组内归一化分/组内排名展示**（新增行级字段，如 `bonus_max_group=78`）。
- **工行构造样本**：撤豁免后总分 57，豁免窗口期 51。
  - 分组化后：57/78 ≈ **73.1%**（豁免窗口期 51/78 ≈ 65.4%）；
  - 分组化前（占分母给0分）：57/103 ≈ 55.3%。
  - 分组化修正了银保"少挣的分仍占分母"的结构性压分。

## 三、对现有排名的影响（构造样本）

- 组内相对分回升（工行 55.3% → 73.1%），组内排名（rank_in_group）只与同业比，
  不受全局 bonus_max 影响——分组排名框架（阶段3）已对齐。
- overall_fallback 组分母仍 103，行为不变。

## 四、前端兼容与回滚开关

- 前端展示：新增行级 `bonus_max_group` 可选字段，前端对缺失自然忽略（已检索确认无引用），
  data.json 向后兼容不破坏。
- 回滚开关：`strategy_params.json` 新增 `bonus_max_grouped: false`（默认，live 行为不变）；
  置 true 时展示层用 `bonus_max(params, m)` 计算组内分母。
- 依赖：`rank_basis` 字段已有（overall_fallback / group 标记），前端兼容无需改动。

## 五、验收

- 单测：103/78 实测断言（`tests/test_stage6_bonusmax.py`）。
- demo：`build_static.py --demo` 不崩、data.json 兼容。
