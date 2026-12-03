# A股高股息价值白马监测网站

基于「攒股收息」策略的 A 股**价值白马股**每日监测看板：先立标准（六要素）、再定分（要素权重打分）、再筛选——从全市场 5000+ 只中筛出 80 只真正「分得久、钱是真的、价格没透支」的标的，每个交易日收盘后由本地自动增量更新并发布。

## 项目特性

- **两段式漏斗**：全市场 → 行情宽松筛（PB/换手/主板，约 375 只）→ 价值白马硬门槛（连续分红≥10年、股息率≥4%、分红率30~70%），终筛 **80 只**。
- **五要素打分**：不为打分而打分——按「分得久、钱是真的、白马之马、收益锚、价格没透支」五要素设计权重（基础分 100），剔除 PE、换手等伪要素。
- **连续分红不依赖单一数据源**：本地分红计算 ∨ 盈慢网映射（`scrape_cont_div_web.py`）互为备份，量级缺口另有 12 年回填脚本（`refresh_dividend_12y.py`）。
- **拉数与计算分离**：本地境内网络直连拉数打分（美国机器曾被境内源限流，拉数 4h+），push 触发 GitHub Actions 只做前端构建＋Pages 部署。
- **全自动**：本机 cron 每交易日 18:30 拉数打分并推送，Actions 自动部署，数据无变化幂等跳过，零运维。
- **纯静态**：无后端服务，数据落成 `data.json` ＋静态托管。
- **统一校验**：多源数据逐份复核（完整性＋准确度＋跨源一致性），不合格不落缓存。
- **容错降级**：单源失败自动切换备用源，拉取失败回退过期缓存兜底，全部失败时保留既有 `data.json`，页面永不空白。
- **数据可溯源**：`data.json` 每行带 `data_date`（五类缓存中最旧刷新日期），页脚直接显示「数据截至」。

## 筛选体系（两段式漏斗）

```
全市场 A 股（~5300 只）
   ▼ 第一段：行情宽松筛
     PB≤1.3 · PE>0（只做亏损排除）· 换手≤1.5% · 沪深主板 · 剔ST/夕阳行业黑名单
   ▼ ~375 只
第二段：价值白马硬门槛（不达标直接出局）
     连续分红≥10年 · 股息率≥4% · 分红率 30~70%
   ▼ 80 只入表打分
```

> 连续分红年数取「本地计算 ∨ 盈慢网映射」较大值：本地分红缓存窗口不足时由网页映射补齐（107+ 只实测），baostock 12 年回填完成后本地自动为主。

## 五要素打分体系（基础分 ≈100）

| 要素 | 检验指标 | 满分 |
|---|---|---|
| **分红持续性** | 连续分红年限（≥20年→12 / ≥15→10 / ≥12→6 / ≥10→4） | 12 |
| **分红成长** | 分红同比（≥30%→12 / ≥15%→9 / ≥5%→6 / >0→3） | 12 |
| **分红有边界** | 分红率 30~70%→6（≥90% 吃家底只给 2） | 6 |
| **盈利真实性** | 净现比（≥1.2→13 / ≥1.0→10 / ≥0.8→7） | 13 |
| **现金流覆盖** | FCF/分红（≥1.5→12 / ≥1.2→9 / ≥1.0→6） | 12 |
| **白马之马·能力** | ROE 三年（≥15→10 / ≥12→8 / ≥10→6） | 10 |
| **白马之马·成长** | 净利同比（≥30%→10 / ≥10%→8 / ≥0→5） | 10 |
| **收益锚** | 股息率（≥6%→12 / ≥5%→9 / ≥4%→6） | 12 |
| **估值边际** | PB（≤0.5→8 / ≤0.7→6 / ≤1.0→4） | 8 |
| **生意属性（校准）** | 弱周期行业→3 · 央企国企→2 | 5 |

额外加分：PB 处于近 5 年最低 10% 分位 +5；买点位置≤30% +3。

扣分项：分红断档 −10（区间互斥防双扣）｜零增长 −6（−30~0）｜减息 −6（<−30）｜区域银行 −8｜杠杆>75% −4（银行豁免）｜盈降 −4。

> **设计逻辑**：「分得久 + 钱是真的」占 50 分（一半），是攒股收息的命根子；PE 与换手不参与打分（PE 只做亏损排除——周期顶的低 PE 是价值陷阱，换手是交易热度不是质地）。

## 三池分类

- **攒股池**：四大门槛全中（PB≤1 · PE≤15 · 换手≤1% · 股息率≥5%），位置≤40% 从容分批、90%+ 等回调。
- **差一点·等达标**：四大门槛只差一项。
- **未入池**：其余（数据仍入表展示）。

## 架构与每日流程

```
数据源：AkShare(腾讯/东财) ── 腾讯ifzq日K ── baostock ── 盈慢网(连续分红年数)
   ▼
本地定时任务（每交易日 18:30，境内网络直连）
   ├── 环境清洗 local_update.sh  去串包 PYTHONPATH / 豁免系统代理（境内源直连）
   ├── 缓存层 cache.py     慢变数据 TTL 5 天 / 日K 只补缺失日 / 缺口负缓存 5 天
   ├── 校验层 validator.py 完整性 + 准确度 + 跨源一致性，不合格不落缓存
   ├── 计算引擎 snapshot.py 预筛收缩（连续分红映射∪昨日入表）→ 硬门槛 → 打标 / 五要素打分 / 三池分类
   ▼
frontend/public/data.json ──► git push ──► GitHub Actions 构建前端 ──► Pages 自动部署
```

1. 拉取全市场快照（1 次调用），第一段预筛后用「盈慢网连续分红映射 ∪ 昨日入表名单」收缩逐股拉取范围（~80 只——映射外的股票注定过不了白马硬门槛，不白拉）。
2. 逐只候选增量更新：财务/分红/现金流/PB历史命中缓存零请求，日K 只补缺失日；10Y 国债收益率全程 1 次。
3. 价值白马硬门槛过滤 → 五要素打分 → 三池分类，生成 `data.json` 自动提交推送。
4. GitHub Actions 检测到 push，自动构建前端并部署 Pages。

## 目录结构

```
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
│   ├── cache.py                   # ⭐ 带日期的本地缓存层（慢变数据增量更新+失败回退）
│   ├── validator.py               # 🛡 数据统一校验层
│   └── snapshot.py                # 每日一表主流程（两段式筛选+打分）
├── backend/cache/                 # 数据缓存（仅入表 80 只，随仓库提交）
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
4. **幂等部署**：数据（除生成时间戳）与前端均无变化时跳过 gh-pages 推送。

> 💡 本地跑失败时的兜底：仓库 Actions → 每日数据更新 → Run workflow 手动触发（workflow_dispatch 保留拉数逻辑，仅兜底用）。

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

# 4) 启动前端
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
- [baostock](http://www.baostock.com) — 行业映射、估值历史、日K与财务数据源
- [盈慢网](https://www.yingman.com/fenhong) — 连续分红年数映射数据源

## 免责声明

**数据仅供参考，不构成投资建议。**
