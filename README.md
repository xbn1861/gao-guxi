# A股高股息监测网站

基于"攒股收息"策略的 A 股高股息每日监测看板：每个交易日收盘后自动拉取行情、财务与分红数据，按四大门槛筛选、打标、打分并分类展示。

## 项目特性

- **全自动**：GitHub Actions 每交易日 18:00 自动运行，数据更新即部署，零运维。
- **纯静态**：无后端服务、无数据库、无消息推送，数据落成 `data.json` ＋静态托管。
- **增量更新**：带日期缓存（`backend/cache/` 随仓库持久化），慢变数据 5 天一刷、日K 只补缺失日——单日网络请求量约为全量方案的 1/10。
- **统一校验**：多源数据逐份复核（完整性＋准确度＋跨源一致性），不合格不落缓存。
- **容错降级**：单源失败自动切换备用源，拉取失败回退过期缓存兜底（旧数据继续展示，不丢行），全部失败时保留仓库既有 `data.json`，页面不崩溃。
- **数据可溯源**：`data.json` 每行带 `data_date`（五类缓存中最旧刷新日期），页面页脚直接显示「数据截至」与「更新时间」，数据新不新鲜一眼可见。

## 架构与每日流程

```
数据源：AkShare(腾讯/东财/新浪/同花顺) ── 腾讯ifzq日K ── baostock ── Tushare(预留)
   │ 全市场快照 1 次 → 预筛出候选池
   ▼
GitHub Actions(每交易日 18:00)
   ├── 缓存层 cache.py     慢变数据 TTL 5 天 / 日K 只补缺失日
   ├── 校验层 validator.py 完整性 + 准确度 + 跨源一致性，不合格不落缓存
   ├── 计算引擎 snapshot.py 打标 / 打分 / 分类
   ▼
frontend/public/data.json ──► 推送 gh-pages 分支 ──► GitHub Pages 自动部署
```

每个交易日 18:00 的执行流程：

1. 拉取全市场快照（1 次调用），按四大门槛放宽版预筛出候选池（约 700 只）。
2. 逐只候选做**增量更新**：财务/分红/现金流/PB历史命中缓存零请求，日K 只补缺失的 1~2 行；10Y 国债收益率全程 1 次。
3. 全部数据经校验层复核后打标、打分、分类，生成 `data.json` 自动提交推送。
4. 托管平台检测到 push，自动重新部署——无需任何人工操作。

> 候选名单每天现算：新达标股票自动全量拉取并纳入监测，掉出者缓存保留（再达标时自动刷新），整条链路自愈。

## 文档导航

| 文档 | 内容 |
|---|---|
| [docs/01-系统架构设计.md](docs/01-系统架构设计.md) | 总体架构、模块职责、口径与性能策略 |
| [docs/02-数据库设计.md](docs/02-数据库设计.md) | 历史表 DDL、ER 关系（现仅回测用） |
| [docs/03-前端UI设计规范.md](docs/03-前端UI设计规范.md) | 页面模块、色彩规范、Vue3 组件结构 |
| [docs/04-数据库重构与回测设计.md](docs/04-数据库重构与回测设计.md) | 数据库重构与回测设计 |

## 核心规则速览

- **四大门槛**（攒股池，缺一不可）：PB≤1 · PE≤15 · 换手≤1% · 预期年化股息率≥5%；夕阳行业黑名单一票否决。
- **三池**：攒股池（按分数排序，位置≤40%从容分批、90%+等回调）/ 差一点·等达标 / 优质公司·等好价。
- **防陷阱**：分红断档 / 现金流恶化 / 近一年无分红 / 异常高息 / PB 历史分位。
- **分数**：105 分制加分 + 扣分项，全部档位见 `backend/app/strategy_params.json`（由 `backend/app/params.py` 求值）。

## 目录结构

```
├── build_static.py                # ⭐ 一键静态化主脚本（增量拉取→校验→打分→data.json）
├── populate_cache.py              # 缓存预填充脚本（本机手动运行，不进 Actions）
├── preview_cache.py               # 纯缓存预览脚本（零逐股网络请求，写 frontend/dist/data.json）
├── gap_fill.py                    # 缓存缺口针对性补齐脚本（绕开预筛直补五类缺口）
├── refresh_financial_eps.py       # 财务缓存 EPS 回填脚本（分片并行，argv=分片号/总分片数）
├── .github/workflows/
│   └── daily_update.yml           # ⭐ 每交易日 18:00 自动更新 data.json
├── backend/app/                   # 计算引擎（fetcher/cleaner/scoring/classifier）
│   ├── strategy_params.json       # 全部策略参数：门槛/权重/黑名单/防陷阱因子/缓存TTL
│   ├── cache.py                   # ⭐ 带日期的本地缓存层（慢变数据增量更新+失败回退）
│   ├── validator.py               # 🛡 数据统一校验层（完整性+准确度+跨源一致性）
│   └── snapshot.py                # 每日一表主流程（被 build_static 调用）
├── backend/cache/                 # 数据缓存（随仓库提交，Actions 跨运行持久）
├── frontend/                      # Vue3 + Vite + TailwindCSS 纯静态前端
│   ├── public/data.json           # ⭐ 每日自动生成的数据（构建时打进 dist）
│   └── src/                       # 组件/数据层（fetch('/data.json')）
├── data_static/*.csv              # 央企国企/区域银行静态名单
└── docs/                          # 设计文档
```

## 数据更新机制（全自动）

**启用方式：把项目 push 到 GitHub 即可，零配置。** `.github/workflows/daily_update.yml` 自动生效：

1. 每周一至周五北京时间 18:00（UTC 10:00），GitHub Actions 自动运行 `python build_static.py`。
2. **交易日过滤**：法定节假日（春节/国庆等）通过 AkShare 交易日历自动跳过，不产生空提交；
   日历接口失败或尚未覆盖当年时保守照常运行——宁可多跑，不漏跑。
3. **增量更新 + 复核**：按「架构与每日流程」执行，生成 `frontend/public/data.json` 并自动
   `git commit + push`（连同 `backend/cache/`，提交人显示为 github-actions[bot]）。
4. 托管平台检测到 push，自动重新部署页面。
5. **容错**：数据源失败时优先保留仓库既有 `data.json`（页面继续展示既有数据，最坏只是数据不新鲜）；
   仅当仓库无完好 `data.json` 时才写入 `status: "error"`，页面显示"今日数据拉取失败，请稍后再试"，不会崩溃。
6. **幂等部署**：数据（除生成时间戳）与前端均无变化时跳过 gh-pages 推送，不触发无意义的重复部署。

> ⚠️ GitHub Actions 定时任务可能有 15~30 分钟的调度延迟，属正常现象。
> 💡 想立即更新：仓库 **Actions → 每日数据更新 → Run workflow** 手动触发，无需等定时。

## 本地开发

```bash
# 1) 生成数据（二选一）
pip install -r backend/requirements.txt
python build_static.py --demo     # 内置演示数据（离线，秒出）
python populate_cache.py          # 首次建议先预填充缓存（实时拉取，约 1 小时）
python build_static.py            # 实时增量拉取并计算当日（缓存满后约 10 分钟）

# 2) 启动前端
cd frontend
pnpm install --registry https://registry.npmmirror.com
pnpm dev                          # http://localhost:5173
```

`backend/` 目录现在是纯计算引擎（打分/清洗/多源拉取），FastAPI/数据库/Redis
仅作回测用途保留，日常运行不需要。

## 部署（三选一，全免费）

### 方案 A：Vercel（备选，最简单）

1. 把整个项目 push 到 GitHub 仓库。
2. 打开 [vercel.com](https://vercel.com)，用 GitHub 账号登录，点 **Add New → Project**。
3. 选择你的仓库 **Import**，唯一要改的一项：**Root Directory** 填 `frontend`。
4. 点 **Deploy**，完成。以后每天 Actions 推送新 data.json 时会自动重新部署。

### 方案 B：Netlify

1. push 到 GitHub 后，打开 [netlify.com](https://netlify.com)，点 **Add new site → Import an existing project**。
2. 选择 GitHub 仓库，构建配置填三项：
   - **Build command**：`pnpm install && pnpm build`
   - **Publish directory**：`frontend/dist`
   - **Root directory（可选）**：留空即可
3. 点 **Deploy site**，完成。每天自动更新。

### 方案 C：GitHub Pages（已预配置，推荐）

1. 仓库 **Settings → Pages → Build and deployment → Source** 选 **Deploy from a branch: gh-pages / root**（只需做一次）。
2. 打开 **Actions → 每日数据更新 → Run workflow → 绿色 Run workflow 按钮**，手动跑一次。
3. 完成后访问 `https://<用户名>.github.io/<仓库名>/` 即可。
   以后每个交易日 18:00 数据更新完会自动重新部署页面。

> 💡 workflow 里的 `update-pages` job 已预配置好 `VITE_BASE: /gao-guxi/`（GitHub Pages 是子路径
> 部署 `用户名.github.io/仓库名/`，必须设置，否则页面白屏）：构建前端后强推 gh-pages 分支，
> GitHub 检测到 gh-pages push 自动重新部署。Vercel/Netlify 是根路径部署，不需要。

## 关于本项目

> 本项目从架构设计、策略引擎到前端页面的**全部代码均由 AI（DeepSeek）根据需求整理生成**。作者只负责提出需求与想法、做方案裁决和最终验收，不参与具体代码实现。

## 致谢

- [AkShare](https://github.com/akfamily/akshare) — 行情、财务与分红数据主源
- [baostock](http://www.baostock.com) — 行业映射、估值历史、日K与财务数据源
- [Tushare](https://github.com/waditu/tushare) — 数据兜底源

## 免责声明

**数据仅供参考，不构成投资建议。**
