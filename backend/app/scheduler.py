# -*- coding: utf-8 -*-
"""APScheduler 定时任务：每个交易日（周一~周五）17:30 收盘后自动跑每日一表。

说明：A股 15:00 收盘，行情快照与分红数据一般在 17:00 后稳定，
财务数据按报告期在晚间更新，17:30 触发可一次拿到当日最新口径。
"""
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .snapshot import build_snapshot

log = logging.getLogger(__name__)


def daily_job():
    try:
        df = build_snapshot()
        log.info("每日一表完成：%d 行", len(df))
    except Exception:
        log.exception("每日一表执行失败")


def start_scheduler():
    sched = BackgroundScheduler(timezone="Asia/Shanghai")
    sched.add_job(daily_job, CronTrigger(day_of_week="mon-fri",
                                         hour=17, minute=30),
                  id="daily_snapshot", replace_existing=True)
    sched.start()
    log.info("定时任务已启动：交易日 17:30")
    return sched
