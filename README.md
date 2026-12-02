# A股高股息监测网站

基于"攒股收息"策略的 A 股高股息每日监测看板：每个交易日收盘后自动拉取行情、财务与分红数据，按四大门槛筛选、打标、打分并分类展示。

**纯静态架构**：无后端服务、无数据库运维、无消息推送、无人工复核。
每天由 GitHub Actions 自动拉取数据并生成 `frontend/public/data.json`，托管平台自动重新部署。
数据带日期缓存增量更新（`backend/cache/` 随仓库持久化）：财务/分红/现金流/PB 历史 TTL 5 天，
日K 每天只补缺失日，全市场快照与 10Y 国债收益率每天各拉 1 次——单日网络请求量约为全量方案的 1/10。
所有缓存读写经统一校验层（`backend/app/validator.py`）复核：完整性（必备列/行数/日期新鲜度/无重复）、
准确度（价格为正、最高≥最低、收盘在高低区间内）、增量合并跨源一致性比对，
不合格数据不写缓存、已缓存数据复核失败自动重新拉取。

```
数据源(AkShare 东财/新浪/同花顺主链 → baostock → Tushare 预留) → GitHub Actions(每交易日 18:00) → data.json → Vercel / Netlify / GitHub Pages
```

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
├── build_static.py                # ⭐ 一键静态化主脚本（拉取→打分→data.json）
├── .github/workflows/
│   └── daily_update.yml           # ⭐ 每交易日 18:00 自动更新 data.json
├── backend/app/                   # 计算引擎（fetcher/cleaner/scoring/classifier）
│   ├── strategy_params.json       # 全部策略参数：门槛/权重/黑名单/防陷阱因子/缓存TTL
│   ├── cache.py                   # ⭐ 带日期的本地缓存层（慢变数据增量更新）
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
3. 脚本按缓存增量更新：快照与 10Y 国债各拉 1 次，慢变数据（财务/分红/现金流/PB历史）
   命中缓存零请求，日K 只补缺失日；全部读写经校验层复核，生成 `frontend/public/data.json`
   并自动 `git commit + push`（提交人显示为 github-actions[bot]）。
4. 托管平台检测到 push，自动重新部署——无需任何人工操作。
5. **容错**：数据源失败时 `data.json` 写入 `status: "error"`，页面显示"今日数据拉取失败，请稍后再试"，不会崩溃。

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

1. 仓库 **Settings → Pages → Build and deployment → Source** 选 **GitHub Actions**（只需做一次）。
2. 打开 **Actions → 每日数据更新 → Run workflow → 绿色 Run workflow 按钮**，手动跑一次。
3. 完成后访问 `https://<用户名>.github.io/<仓库名>/` 即可。
   以后每个交易日 18:00 数据更新完会自动重新部署页面。

> 💡 workflow 里的 `deploy-pages` job 已预配置好 `VITE_BASE: /gao-guxi/`（GitHub Pages 是子路径
> 部署 `用户名.github.io/仓库名/`，必须设置，否则页面白屏）。Vercel/Netlify 是根路径部署，不需要。

## 关于本项目

> 本项目从架构设计、策略引擎到前端页面的**全部代码均由 AI（DeepSeek）根据需求整理生成**。作者只负责提出需求与想法、做方案裁决和最终验收，不参与具体代码实现。

## 致谢

- [AkShare](https://github.com/akfamily/akshare) — 行情、财务与分红数据主源
- [baostock](http://www.baostock.com) — 行业映射、日K与财务备用数据源
- [Tushare](https://github.com/waditu/tushare) — 数据兜底源

## 免责声明

**数据仅供参考，不构成投资建议。**
