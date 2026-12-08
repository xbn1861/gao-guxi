#!/bin/bash
# 本地数据更新（方案一：拉数与计算分离，2026-12-03 南哥定案）
# 本地境内网络拉数（akshare 多源）→ 打分 → 生成 data.json → push；
# GitHub Actions 只做 Pages 部署（push 触发 update-pages），不再拉数。
# 铁律：data.json 非 ok 状态绝不推送（与 Actions 同一口径）。
set -uo pipefail
cd "$(dirname "$0")"

PY=backend/.venv/bin/python
# 环境清洗：PYTHONPATH 可能指向其他 venv（Hermes 3.14），会串包导致 import 错乱
unset PYTHONPATH
# 代理豁免：clash 系统级代理（127.0.0.1:7897）会被 requests 自动读取（urllib getproxies），
# 境内源直连更快更稳；no_proxy=* 强制绕过（仅 unset 环境变量挡不住系统代理）
unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
export no_proxy="*" NO_PROXY="*"
# Tushare 预留备源 token：本体在 ~/.zshenv（私有），不硬编码进本公开仓库；
# 未配置时 tushare_source 返回 None，源链自动跳到下一备源，不影响主流程
[ -f "$HOME/.zshenv" ] && source "$HOME/.zshenv"
LOG() { echo "[$(date '+%H:%M:%S')] $*"; }

# 0. 拉最新代码
git pull --ff-only || { LOG "git pull 失败"; exit 1; }

# 1. 交易日判断（akshare 日历；本地境内网络可靠，日历失败保守照常运行）
result=$("$PY" - <<'PYEOF'
from datetime import date
try:
    import akshare as ak
    cal = ak.tool_trade_date_hist_sina()
    today = date.today().isoformat()
    dates = {str(d)[:10] for d in cal["trade_date"]}
    print("true" if today in dates else "false")
except Exception:
    print("true")
PYEOF
)
if [ "$result" != "true" ]; then
    LOG "非交易日，跳过"
    exit 0
fi

# 2. 拉数 + 打分 + 生成（拉取失败时脚本自带兜底：保留既有 data.json）
"$PY" build_static.py || { LOG "build_static.py 失败"; exit 1; }

# 3. 铁律门禁：data.json 非 ok 或空数据绝不推送
ok=$("$PY" -c "import json; d=json.load(open('frontend/public/data.json')); print('ok' if d.get('status')=='ok' and d.get('rows') else 'bad')")
if [ "$ok" != "ok" ]; then
    LOG "data.json 非正常状态，不推送"
    exit 1
fi

# 3.5 停更告警：生成时间不是今天 = build_static 限流兜底保留了旧数据（静默停更），
# 页面会一直停在旧数据上没人发现——告警退出，让 cron 失败可见
stale=$("$PY" -c "
import json, datetime
d = json.load(open('frontend/public/data.json'))
gen = str(d.get('generated_at', ''))[:10]
print('ok' if gen == datetime.date.today().isoformat() else 'stale')")
if [ "$stale" != "ok" ]; then
    LOG "停更告警：data.json 仍是旧数据（generated_at 非今日），限流兜底保留旧表——请排查数据源"
    exit 1
fi

# 4. 提交推送（无变化跳过）
git add frontend/public/data.json backend/cache/
if git diff --cached --quiet; then
    LOG "数据无变化，跳过提交"
    exit 0
fi
git commit -m "📊 本地数据快照 $(TZ=Asia/Shanghai date +%F)"
git push || { LOG "push 失败"; exit 1; }
LOG "本地更新完成并推送"
