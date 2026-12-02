# -*- coding: utf-8 -*-
"""全局系统级配置（数据库/缓存/路径）。

策略参数（门槛/权重/阈值/黑名单/预筛）100% 来自 strategy_params.json，
本文件不包含任何业务阈值，只保留数据库账号、缓存地址、路径等系统配置。
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------- 连接配置（环境变量优先） ----------
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./gusi.db")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# ---------- 路径 ----------
STATIC_LIST_DIR = BASE_DIR / "data_static"          # 央企国企/区域银行静态名单
PARAMS_PATH = os.getenv("STRATEGY_PARAMS_PATH")      # 策略参数覆盖路径
