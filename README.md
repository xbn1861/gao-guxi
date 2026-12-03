# A股高股息价值白马监测网站

基于「攒股收息」策略的 A 股**价值白马股**每日监测看板：先立标准（六要素）、再定分（要素权重打分）、再筛选——从全市场 5000+ 只中筛出真正「分得久、钱是真的、价格没透支」的标的（硬门槛达标约 80 只，最终入表随行情与门禁浮动，如 37 只），每个交易日收盘后由本地自动增量更新并发布。

## 项目特性

- **两段式漏斗**：全市场 → 行情宽松筛（PB/换手/主板，约 375 只）→ 价值白马硬门槛（连续分红≥10年、可持续股息率≥4%、覆盖约束），硬门槛达标约 **80 只**，最终入表随行情与门禁浮动（如 **37 只**）；分数截断上限 80 只（`truncate_cap`，超过按综合分取前 N 并标记，不足不凑数）。
- **五要素打分**：不为打分而打分——按「分得久、钱是真的、白马之马、收益锚、价格没透支」五要素设计权重（总分为加分合计减扣分，加分上限 bonus_max=103），剔除 PE、换手等伪要素。
- **连续分红不依赖单一数据源**：本地分红计算 ∨ 盈慢网映射（`scrape_cont_div_web.py`）互为备份，量级缺口另有 12 年回填脚本（`refresh_dividend_12y.py`）。
- **拉数与计算分离**：本地境内网络直连拉数打分（美国机器曾被境内源限流，拉数 4h+），push 触发 GitHub Actions 只做前端构建＋Pages 部署。
- **全自动**：本机 cron 每交易日 18:30 拉数打分并推送，Actions 自动部署，数据无变化幂等跳过，零运维。
- **纯静态**：无后端服务，数据落成 `data.json` ＋静态托管。
- **统一校验**：多源数据逐份复核（完整性＋准确度＋跨源一致性＋脏值门禁），不合格不落缓存。
- **数据写入规范**：所有缓存写入过写入门禁（`app/sanitize.py`）——布尔占位/百分号字符串/中文单位/空占位在落盘前统一规范化，从源头杜绝脏值（详见 `docs/数据写入规范.md`）。
- **限流规避规范**：向限流源（东财 push2/同花顺/腾讯 ifzq）发请求必须走 Session 复用＋抖动节流，失败即停不重试探测，能缓存就缓存（规则与实测背书详见 `docs/限流规避规范.md`，机械门禁在 `tests/test_rate_limit_hygiene.py`）。
- **回归测试**：132 例单元测试覆盖脏值清洗、行序缺陷、陈旧数据门禁、打分豁免、限流规避门禁、双源取min、80只三口径、多年化扣非、扣分互斥、分组排名、银保na标记、近似出池分类等真实事故与阶段1~6口径（`backend/tests/`）。**推送前必须 pytest 全绿（`.git/hooks/pre-push` 门禁，失败不推送；钩子源码 `scripts/pre-push`）。新环境需安装钩子：`cp scripts/pre-push .git/hooks/pre-push && chmod +x .git/hooks/pre-push`，否则推送门禁失效（钩子不随仓库提交）。**
- **入表复盘（回测闭环，阶段5）**：`review_history.py` 从 data.json 提交历史重建首次入攒股池日期（样本**含曾入表后出池**的股票，幸存者偏差修复），出池日期/原因**近似重算**（行级 `exit_reason_basis="approx_recalc"`、`gate_ver` 口径版本标记，非历史真实原因）；收益为近似总回报（分红按**股权登记日**截取加回（拍板 2026-12-03、实施 commit `0804f04`；边界测试三例已覆盖：入表前报告期+入表后登记日计入 / 入表前已除权排除 / 登记日缺失回退），不复利＋双边成本参数）；基准为全样本等权内部对照（`benchmark_basis="equal_weight_fallback"`，**非沪深300/中证红利**，指数基准挂账外源）。**回测框架落地验证，不构成前瞻性结论；有效结论需 ≥6 个月快照积累**（当前快照仅覆盖 1 个交易日）。
- **bonus_max 分组化（已实施）**：`bonus_max_grouped=true`（拍板 2026-12-03、实施 commit `0804f04`），行级 `bonus_max_group` 字段按**逐股分母** `bonus_max(params, m)` 生成（**FCF 移除评分后分母只由净现比缺失与否决定：净现比可得 103 / 缺失 78**，银保/非银保无实际差异，保留为框架）。`is_bank` 按行业名判定（含"银行/保险/货币金融服务"），live 行业字段空 → 全为非银保 103 分母；**净现比缺失 78 分支由 preview `--inject-bank-sample` 覆盖**。方案详见 `docs/阶段6-bonus_max分组化方案.md`。
- **容错降级**：单源失败自动切换备用源，拉取失败回退过期缓存兜底，全部失败时保留既有 `data.json`，页面永不空白；限流兜底触发时停更告警退出（静默停更不可见 = 事故）。
- **数据可溯源**：`data.json` 每行带 `data_date`（五类缓存中最旧刷新日期），页脚直接显示「数据截至」。

## 筛选体系（两段式漏斗）

```
全市场 A 股（~5300 只）
   ▼ 第一段：行情宽松筛
     PB≤1.3 · PE>0（只做亏损排除）· 换手≤1.5% · 沪深主板 · 剔ST/夕阳行业黑名单
   ▼ ~375 只
第二段：价值白马硬门槛（不达标直接出局）
     连续分红≥10年 · 可持续股息率≥4% · 覆盖约束（近3年OCF或FCF/分红中位数≥1.0，银保豁免）
   ▼ 硬门槛达标约 80 只（上限 truncate_cap=80，最终入表浮动如 37 只）
```

> 连续分红年数：双源可用取 **min（保守）**，仅单源标 `cont_div_single_source`（可选降权，`single_source_deduct` 默认 0 = 临时观察值，基于 2026-12-03 影响面出池 0 只，**待观察**）；映射覆盖率低于 95% 告警，映射外候选用 `scrape_cont_div_web.py --backfill` 抽样回捞（2026-12-03 影响面分析：取 min 出池 0 只）。
>
> **可持续股息率口径**：近3年现金分红中位数（不可得时近3年最低）÷ 当前总市值，门槛 ≥4%（`value_gate.sustainable_yield_min`）；原单年股息率保留展示（`yield_basis` 字段标注口径）。**未剔除特别分红**（数据不可得）：特别分红年份会抬高/压低中位数，疑似特别分红（单年分红率>100% 或 分红同比>100%）已打标 `div_anomaly` 展示，不作为硬门槛。
>
> **分红率 30~70% 已降为评分项**（不再硬卡）：硬门槛改覆盖约束——近3年经营现金流或自由现金流 ÷ 分红支出中位数 ≥1.0（`value_gate.coverage_min`，银行/保险豁免，阶段4专用门禁），`coverage_ocf`/`coverage_fcf` 字段展示。

## 五要素打分体系（总分 = 加分合计 − 扣分，加分上限 bonus_max=103）

| 要素 | 检验指标 | 满分 |
|---|---|---|
| **分红持续性** | 连续分红年限（≥20年→12 / ≥15→10 / ≥12→6 / ≥10→4） | 12 |
| **分红成长** | 近3年每股股利 CAGR（≥30%→12 / ≥15%→9 / ≥5%→6 / >0→3） | 12 |
| **分红覆盖稳定性** | 多年现金流覆盖达标（近3年经营现金流或FCF ÷ 分红支出 ≥ `coverage_min`→6；阶段3替换原"分红有边界"单年评分项） | 6 |
| **盈利真实性** | 近3年净现比中位数（≥1.2→25 / ≥1.0→19 / ≥0.8→13 / ≥0→6 / <0→0；None 剔除分母） | 25 |
| **白马之马·能力** | ROE 三年（≥15→10 / ≥12→8 / ≥10→6） | 10 |
| **白马之马·成长** | 近3年净利润 CAGR（≥30%→10 / ≥10%→8 / ≥0→5） | 10 |
| **收益锚** | 可持续股息率（≥6%→12 / ≥5%→9 / ≥4%→6） | 12 |
| **估值边际** | PB（≤0.5→8 / ≤0.7→6 / ≤1.0→4） | 8 |
| **生意属性（校准）** | 弱周期行业→3 · 央企国企→2 | 5 |

> 扣非口径：近3年扣非净利润齐全即用扣非（`np_growth_basis=deduct_non_recurring`），任一年缺失整段回退净利润并标记，禁止混口径插补。

> **FCF 覆盖已移除独立评分**（阶段6最终拍板）：`fcf_cover` 保留为展示字段（data.json 行级 + `fcf_cover_basis` 标记），不参与评分/分母。表内 10 项合计 100，+买点 3 = bonus_max 103。

> **bonus_max 自洽（两套构成，以 params 的 103 为准）**：
> - `bonus_max(params)` = **103** = params 内 11 项之和（含 payout_ratio 6）：股息12＋连续分红12＋分红成长12＋分红率6＋ROE三年10＋净现比25＋PB8＋央企国企2＋行业3＋买点3＋盈利成长10。**FCF覆盖已移除独立评分（阶段6最终拍板 2026-12-03）：含利息口径下 60% 股票 0 分、区分度差，12 分并入净现比（13→25，各档 25/19/13/6＝原 13/10/7/3 四档等比缩放，原第四档 [0,3]→[0,6] 一直在参数内，阈值不变）；fcf_cover 保留为展示字段+fcf_cover_basis 标记，不参与评分/分母。净现比=None 剔除 25 分分母（缺失≠0分）。评分体系已封板：权重/阈值/扣分/加分全部冻结，不再调整。**
> - replace 模式下 payout_ratio 不实际计分、**覆盖稳定性 6 计分**（params 外自定义项），二者**数值相等、构成互换**，实际可挣上限仍为 103；PB 低位 +5 亦为 params 外自定义项，突破上限不计入 103。
> - README 表内 10 项（含覆盖稳定性 6、不含 payout_ratio 6）合计 100，+买点 3 = 103，与 params 的 103 **数值相等但构成不同——以 params 的 103 为准，表内 100 是 replace 模式下的展示口径**。

> **demo/preview 银保样本分母**（FCF 移除评分后，2026-12-03）：FCF 不评分后银保/非银保分母无差异，分母只由净现比缺失与否决定——demo 工行/江苏银行 **103**（净现比可得）；假高息/无分红示范 **78**（净现比缺失剔25）；preview 78 分支由 `preview_cache.py --inject-bank-sample` 开关验证（注入行 净现比缺失 → 78）。bonus_max_grouped 保留为框架：**当前银保/非银保分母无实际差异，保留代码不删**。

> **行业映射恢复前银行股处理（缺失一律剔除分母）**：`is_bank` 按行业名判定，live 行业字段空 → 真银行曾按非银保处理（FCF=None 占分母给 0 分、静默压 12 分）。**阶段6拍板修正：FCF/净现比=None 不论 is_bank 一律从 bonus_max 剔除**（`_exempted` 缺失即豁免）；行级标记：is_bank=True → `na_bank_insurance`（语义豁免），非银保缺失 → `na_field_missing`（数据缺失）；data.json 顶层 `industry_unknown_count` 计数，行级 `industry_unknown`/`possible_bank_insurance` 仅提示。

> **FCF 可得性（已修，拍板 b）**：曾系统性缺失（57/57）——根因：东财主源现金流缓存中该科目字段名为 `ASSIGN_DIVIDEND_PORFIT`（"分配股利、利润或偿付利息支付的现金"），cleaner 按 tushare 口径找 `DIV_PAY` → 映射缺失，FCF/分红率全 None。**拍板 b 修正：DIV_PAY 缺失回退 ASSIGN_DIVIDEND_PORFIT（含利息，覆盖倍数偏保守），修后 preview 分母分布 103×25 / 91×32**；demo 分母分布（91/78 混合）**不代表 live 实际分布**。双缺失仍剔除分母（缺失≠0分）。**实测警示：25 只 FCF 可得者中覆盖分 0 分 15 只（60%）**——分母含利息使覆盖倍数虚低，这 15 只相对分 T/91→T/103 下降约 13%（南山铝业、中国建筑、兴业银行、首创环保等，公用事业/交运/建筑居多）；**最终拍板（2026-12-03）：FCF 覆盖移除独立评分，12 分并入净现比，fcf_cover 保留展示**——修后 preview 分母分布 103×57（净现比全可得），原 0 分 15 只按净现比分档回收（13 只相对分上升或持平）。

> **ASSIGN_DIVIDEND_PORFIT 口径确认（2026-12-03，按缓存字段事实）**：当前期可得（600036 2026Q3 累计 545 亿实测）✓；**含利息，不等于纯分红**——东财 316 字段中**无单独"分配股利"（不含利息）字段**（现金流量表标准科目即含利息）；利息字段不可靠（PAY_INTEREST=None，银行利息计在 PAY_INTEREST_COMMISSION 1086 亿）。**推荐 b：保守接受 ASSIGN_DIVIDEND_PORFIT**（README 注明"分母含利息，覆盖倍数偏保守"）——依据：①与 tushare 备用源 div_payref 同名同口径，一致性好；②偏保守方向与"求稳不追高"一致；③a) 减利息需按企业类型区分（银行利息为吸收存款利息且已豁免 FCF），复杂度高收益有限；④c) OCF 覆盖分母同问题。**已拍板修（commit 见最新 strategy-step6），修后重跑 preview：分母 103×25/91×32。**

额外加分：PB 处于近 5 年最低 10% 分位 +5（需 ROE≥10 ∩ 分红未降 ∩ 覆盖达标，`pb_bonus_blocked_reason` 标记阻断原因）；买点位置≤30% +3。

扣分项：历史分红断档 −10（`div_gap_count`，与硬门槛口径对齐）｜零增长 −6（−30~0）｜减息 −10（<−30，重于零增长）｜区域银行 −8｜杠杆>75% −4（银行豁免）｜盈降 −4；**扣分合计封顶 20**（`deduct_cap`，被封顶股票显式带"扣分上限"调整项）。

> **银保豁免（阶段6最终拍板）**：FCF 覆盖已移除评分，净现比=None 不论 is_bank 一律剔除 25 分分母（缺失≠0分，行级 `np_ocf_basis` = `na_bank_insurance`/`na_field_missing` 显式标记）；覆盖稳定性同口径计分（能算出的项不豁免）。bonus_max 分组化已实施（`bonus_max_grouped=true`，逐股分母，行级 `bonus_max_group`）——FCF 移除后银保/非银保分母无实际差异，保留为框架。

> **设计逻辑**：「分得久 + 钱是真的」合计 49 分（分红持续性12+分红成长12+净现比25，约加分上限的一半），是攒股收息的命根子；PE 与换手不参与打分（PE 只做亏损排除——周期顶的低 PE 是价值陷阱，换手是交易热度不是质地）。

## 三池分类

- **攒股池**：四大门槛全中（PB≤1 · PE≤15 · 换手≤1% · 股息率≥5%），位置≤40% 从容分批、90%+ 等回调。
- **差一点·等达标**：四大门槛只差一项。
- **未入池**：其余（数据仍入表展示）。

## 架构与每日流程

```
数据源：AkShare(腾讯/东财) ── 腾讯ifzq日K ── 东财估值历史 ── 盈慢网(连续分红年数)
   ▼
本地定时任务（每交易日 18:30，境内网络直连）
   ├── 环境清洗 local_update.sh  去串包 PYTHONPATH / 豁免系统代理（境内源直连）
   ├── 缓存层 cache.py     慢变数据 TTL 5 天 / 日K 只补缺失日 / 缺口负缓存 5 天
   ├── 写入门禁 sanitize.py 布尔/百分号/中文单位/空占位落盘前统一规范化
   ├── 校验层 validator.py 完整性 + 准确度 + 脏值门禁 + 陈旧报告期，不合格不落缓存
   ├── 计算引擎 snapshot.py 预筛收缩（连续分红映射∪昨日入表；映射失效用本地缓存兜底）→ 硬门槛 → 打标 / 五要素打分 / 三池分类
   ▼
frontend/public/data.json ──► git push ──► GitHub Actions 构建前端 ──► Pages 自动部署
```

1. 拉取全市场快照（1 次调用），第一段预筛后用「盈慢网连续分红映射 ∪ 昨日入表名单」收缩逐股拉取范围（~80 只——映射外的股票注定过不了白马硬门槛，不白拉）；映射失效时用本地分红缓存「连续分红≥10年」兜底收缩，不回退全量。

> **「80只」三口径**：`hard_gate_pass`（硬门槛达标数，入表打分池）· `truncate_cap`（分数截断上限 80，超过按综合分取前 N 并标 `truncated`，不足不凑数）· `final_list`（最终入表数，data.json 顶层 `hard_gate_pass_count`/`final_list_count` 字段）。**入表≠攒股池**：入表名单是硬门槛达标池，攒股池（`pool=攒股`）是其中更严的操作子集，高分股不在操作池属正常分层而非遗漏。
>
> **「位置」口径**：买点位置 = **价格历史分位**（`price_position`，`position.position_basis` 参数化）；PB 五年分位（`pb_percentile`）保留为防价值陷阱辅助加分。低分位不得单独视为安全边际：仅当基本面未恶化（ROE≥`roe_min` ∩ 分红未降 ∩ 覆盖达标，`position_require_fundamentals`）时 PB 低位加分才生效；位置数据缺失时降级为不参与分类，不报错、不当 0 分。
>
> **预筛收缩监控**：每次运行输出收缩覆盖率日志（候选数/映射命中/昨日入表补充/兜底命中/覆盖率），覆盖率低于 95%（`mapping_coverage_warn`）告警；映射外候选按比例抽样回捞 `scrape_cont_div_web.py --backfill --ratio 0.2`（保守值，结果写日志，不改变入表规则），逐只节流、失败即停。
>
> **分组排名框架**：行业可得时按 `rank_group_map`（银行/保险/其他）分组归一化排名，行级 `rank_in_group`/`rank_basis`；行业缺失（unknown）回退全体排名并标 `rank_basis=overall_fallback`。当前 live 行业字段全空（映射被限流），分组**未生效**，框架仅构造样本+单测验证。
>
> **行业分布现状（阶段6诚实标注）**：live 入表池行业补全率 **0/37 全空**（批跑时行业映射被限流），行业分布统计无法产出，**挂账到行业映射恢复后重跑 `audit_industry.py`**，不编造。
>
> **Top20% 稳定性（定性）**：当前 final_list 37 只，Top20% 约 7 只——**样本量小，统计效力弱**。阶段3敏感性报告（60只构造样本）显示 8 组 ±10% 扰动中 7 组 Top20% 重叠率 ≥0.8，高敏感 1 条（覆盖约束 -10%，重叠率 0.60）列待裁决未调参。仅为方向性观察。
>
> **成长指标多年化**：分红成长 = 近3年每股股利 CAGR（`growth_years=3`），净利成长 = 近3年 CAGR+波动率；净现比/FCF覆盖改近3年中位数口径（单年值保留展示）。**扣非口径**：阶段0曾误判"扣非不可得"，经缓存勘察确认 financial 缓存含扣非列——近3年扣非齐全即用扣非（`np_growth_basis=deduct_non_recurring`）；任一年扣非缺失整段回退净利润（`net_profit_fallback`，注明**未用扣非，受非经常性损益影响**，禁止混口径插补）；不足3年降级单年（`single_year_fallback`）。三种 basis 互斥，行级可见。
>
> **参数敏感性**：`sensitivity_test.py`（构造样本离线）对关键阈值 ±10% 扰动，输出 Top20% 重叠率/Spearman/入表数变化；重叠率低于 `sensitivity_warn=0.7` 的参数标"高敏感"列待裁决清单，**不作为调参依据**（当前样本量统计效力弱）。
>
> **银保资产质量风险声明（阶段4）**：本策略未覆盖银保资产质量风险——不良率、拨备覆盖率、核心一级资本充足率、偿付能力均不可得（需银行年报/监管披露，标准接口无），银保高分红标的的资产质量与信用风险**需人工复核**。豁免口径（阶段6最终拍板）：FCF 已移除独立评分，净现比=None 不论 is_bank 一律剔除 25 分分母（缺失≠0分，行级 `np_ocf_basis` = `na_bank_insurance`/`na_field_missing` 显式标记）；**覆盖稳定性对银保同口径计分**（能算出的项不豁免）。本看板仅为筛选参考，**不构成投资建议**。
>
> **人工复核清单**（因专用字段不可得而无法区分优劣的维度）：①不良贷款率（资产质量）②拨备覆盖率（风险抵补能力）③核心一级资本充足率（资本实力）④偿付能力充足率（保险）。
2. 逐只候选增量更新：财务/分红/现金流/PB历史命中缓存零请求，日K 只补缺失日；10Y 国债收益率全程 1 次。
3. 价值白马硬门槛过滤 → 五要素打分 → 三池分类，生成 `data.json` 自动提交推送。
4. GitHub Actions 检测到 push，自动构建前端并部署 Pages。

## 目录结构

```
├── review_history.py              # ⭐ 入表复盘（回测闭环：首入日期+涨跌幅对照，每月跑）
├── build_static.py                # ⭐ 一键静态化主脚本（增量拉取→校验→打分→data.json）
├── local_update.sh                # ⭐ 本地每日更新入口（环境清洗→拉代码→构建→推送）
├── populate_cache.py              # 缓存预填充脚本（本机手动运行）
├── preview_cache.py               # 纯缓存预览脚本（零逐股网络请求，写 frontend/dist/data.json）
├── gap_fill.py                    # 缓存缺口针对性补齐脚本
├── scrape_cont_div_web.py         # ⭐ 盈慢网连续分红年数抓取（每日刷新，1秒/只节流）
├── refresh_dividend_12y.py        # 分红缓存 12 年回填脚本（分片并行）
├── refresh_financial_eps.py       # 财务缓存 EPS 回填脚本
├── .github/workflows/
│   └── daily_update.yml           # ⭐ push 触发：构建前端＋部署 Pages（workflow_dispatch 手动兜底）
├── backend/app/                   # 计算引擎（fetcher/cleaner/scoring/classifier）
│   ├── strategy_params.json       # 全部策略参数：门槛/权重/扣分/黑名单/缓存TTL
│   ├── sanitize.py                # ⭐ 写入门禁（布尔/百分号/中文单位/空占位规范化）
│   ├── cache.py                   # ⭐ 带日期的本地缓存层（慢变数据增量更新+失败回退）
│   ├── validator.py               # 🛡 数据统一校验层（含脏值/陈旧报告期门禁）
│   └── snapshot.py                # 每日一表主流程（两段式筛选+打分）
├── backend/cache/                 # 数据缓存（仅入表股票，随仓库提交）
│   ├── cont_div_web.json          # 盈慢网连续分红年数映射（code → 年数）
│   └── {dividend,financial,cashflow,pb_hist,kline}/<symbol>.json
├── frontend/                      # Vue3 + Vite + TailwindCSS 纯静态前端
│   ├── public/data.json           # ⭐ 每日自动生成的数据（构建时打进 dist）
│   └── src/                       # 组件/数据层（fetch('/data.json')）
└── docs/                          # 设计文档
```

## 数据更新机制（本地拉数 + push 部署）

**方案一·拉数与计算分离**：境内数据源只在国内网络下稳定，GitHub Actions 的美国机器曾被境内源限流（拉数 4 小时+）。现为：

1. 本机 cron 每周一至五 18:30 运行 `local_update.sh`：环境清洗（去串包 PYTHONPATH、豁免系统代理）→ 拉最新代码 → 增量拉取＋复核＋打分 → 生成 `data.json`（**非 ok 状态绝不推送**）→ 连同 `backend/cache/` 提交推送。
2. GitHub Actions 检测到 push，自动构建前端并部署 Pages（**不再拉数**）。
3. **容错**：单源失败自动切备用源；拉取失败回退过期缓存兜底；数据缺口负缓存 5 天不重复白拉；socket 超时 120s 防连接挂起卡死；最坏情况保留既有 `data.json`，页面永不空白。
4. **停更告警**：生成时间非今日（限流兜底保留旧数据）时脚本告警退出——静默停更不可见就是事故。
5. **幂等部署**：数据（除生成时间戳）与前端均无变化时跳过 gh-pages 推送。

> 💡 本地跑失败时的兜底：仓库 Actions → 每日数据更新 → Run workflow 手动触发（workflow_dispatch 保留拉数逻辑，仅兜底用）。

## 前端展示改造（2026-12-03，一次性，data.json 字段驱动）

- **股息率列**：主展示 `sustainable_yield`（`yield_basis` 标注口径：3年中位/3年最低），旧单年股息率副行小字；`div_anomaly=true` 加"疑似特别分红"角标。
- **na 降级展示**：净现比列 `np_ocf_basis=na_bank_insurance` → "不适用(银保)"、`na_field_missing` → "数据缺失"；分数字段缺失展示 "—" 不展示 0。
- **排名表头**：表头显示"排名"，`rank_basis` 口径写入悬浮提示（`overall_fallback` → 行业映射恢复前为全体排名）；分组生效时提示"组内排名"。
- **行内标签**：`truncated=true` → "分数截断"；`possible_bank_insurance=true` → "疑似银保(行业未知)"（仅提示，不改分数）。
- 仅改展示层（SnapshotTable/ScoreBadge/StockDrawer/Dashboard），后端与 data.json 结构零改动；`score_detail` 为 JSON 字符串，前端解析后打分明细气泡正常显示。

## 本地开发

```bash
# 0) 环境（python3.10 venv，境内源直连建议先 unset http_proxy/https_proxy）
python3.10 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt

# 1) 一键每日更新（cron 调的入口：环境清洗→拉代码→构建→推送）
./local_update.sh

# 2) 单独生成数据
backend/.venv/bin/python build_static.py --demo     # 内置演示数据（离线，秒出）
backend/.venv/bin/python populate_cache.py          # 首次先预填充缓存（实时拉取）
backend/.venv/bin/python build_static.py            # 实时增量拉取并计算当日

# 3) 刷新连续分红映射（盈慢网，每日一次）
backend/.venv/bin/python scrape_cont_div_web.py

# 4) 入表复盘（回测闭环，每月一次）
backend/.venv/bin/python review_history.py

# 月度复盘：**已挂载 launchd（com.gao-guxi.review，每月1日 08:30，2026-12-03 挂载），待首次运行验证**
#   首次运行 2027-01-01 08:30；日志 docs/复盘日志.log；失败非0退出码可见；
#   幂等：同日重跑覆盖 docs/回测样本表.csv 且结果一致；无快照返回 1、无攒股池记录返回 0，均不写缓存。

# 5) 回归测试（132 例：脏值清洗/行序/陈旧门禁/打分豁免/限流规避/阶段1~6口径）
backend/.venv/bin/python -m pytest tests/ -q

# 6) 启动前端
cd frontend
pnpm install --registry https://registry.npmmirror.com
pnpm dev                          # http://localhost:5173
```

## 部署

仓库 **Settings → Pages → Build and deployment → Source** 选 **Deploy from a branch: gh-pages / root**（已预配置）。

- workflow 里的 `update-pages` job 已内置 `VITE_BASE: /gao-guxi/`（GitHub Pages 子路径部署必须设置，否则白屏）。
- 手动部署：`cd frontend && VITE_BASE=/gao-guxi/ npm run build`，把 `dist/` 内容强推 gh-pages 分支。
- 访问 `https://<用户名>.github.io/<仓库名>/` 即可。

## 关于本项目

> 本项目从架构设计、策略引擎到前端页面的**全部代码均由 AI（Hermes Agent / GLM）根据需求整理生成**。作者只负责提出需求与想法、做方案裁决和最终验收，不参与具体代码实现。

## 致谢

- [AkShare](https://github.com/akfamily/akshare) — 行情、财务与分红数据主源
- [AkShare](https://akshare.akfamily.xyz) — 全部行情与基本面数据源（东财/腾讯/新浪/同花顺）
- [盈慢网](https://www.yingman.com/fenhong) — 连续分红年数映射数据源

## 免责声明

**数据仅供参考，不构成投资建议。**
