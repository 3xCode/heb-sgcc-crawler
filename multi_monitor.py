#!/usr/bin/env python3
"""
多源招投标爬虫 v2 — 基于平台注册表，50+平台统一监控
"""
import os, sys, json, logging, asyncio
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sgcc_scraper.platforms import CrawlerEngine, get_enabled, get_stats
from sgcc_scraper.db import init_db, get_db
from sgcc_scraper.analyzer import DeepSeekAnalyzer
from sgcc_scraper.parser import AnnouncementParser
from sgcc_scraper.utils import setup_logging

logger = logging.getLogger(__name__)
STATUS_FILE = os.path.join(os.path.dirname(__file__), "data", "crawler_status.json")
PID_FILE = os.path.join(os.path.dirname(__file__), "data", "crawler.pid")


async def run_once(pages=2, platform_key=None):
    """运行一次爬取"""
    init_db()
    engine = CrawlerEngine()

    if platform_key:
        from sgcc_scraper.platforms.registry import get_by_key
        p = get_by_key(platform_key)
        if not p:
            print(f"未知平台: {platform_key}")
            return
        items = await engine.crawl_platform(p, max_pages=pages)
        print(f"[{p['name']}] 获取 {len(items)} 条")
    else:
        summary = await engine.crawl_all(max_pages=pages)
        stats = get_stats()
        print(f"\n平台总数: {stats['total']} | 启用: {stats['enabled']}")
        print(f"本轮新增: {summary['total_items']} 条")
        # 自动分析新公告
        await auto_analyze()


async def run_loop(interval_minutes=60, pages=2):
    """持续循环监控"""
    init_db()
    engine = CrawlerEngine()
    stats = get_stats()
    logger.info(f"🚀 多源监控启动 | {stats['enabled']}个平台 | 每{interval_minutes}分钟 | 每站{pages}页")

    while True:
        try:
            with open(PID_FILE, "w") as f:
                f.write(str(os.getpid()))
            json.dump({"last_run": datetime.now().isoformat(), "progress": "爬取中..."},
                      open(STATUS_FILE, "w"))

            summary = await engine.crawl_all(max_pages=pages)
            logger.info(f"✅ 本轮完成: {summary['total_items']} 条")

            await auto_analyze()

        except Exception as e:
            logger.error(f"周期出错: {e}")
        finally:
            try: os.remove(PID_FILE)
            except: pass

        logger.info(f"⏰ 下次: {datetime.now().replace(minute=0,second=0)} + {interval_minutes}min")
        await asyncio.sleep(interval_minutes * 60)


async def auto_analyze():
    """自动分析新入库公告"""
    analyzer = DeepSeekAnalyzer()
    if not analyzer.is_available:
        return
    parser = AnnouncementParser()
    conn = get_db()
    rows = conn.execute(
        "SELECT notice_id,title,code,bid_org FROM announcements WHERE file_analyzed=0 LIMIT 10"
    ).fetchall()
    conn.close()
    if not rows:
        return
    logger.info(f"🤖 分析 {len(rows)} 条...")
    from sgcc_scraper.db import insert_analysis, update_analysis_result
    for r in rows:
        try:
            info = {"title": r["title"], "code": r["code"], "bid_org": r["bid_org"]}
            analysis = analyzer.analyze_announcement(info)
            insert_analysis(r["notice_id"], analysis)
            update_analysis_result(r["notice_id"], analysis)
        except Exception as e:
            logger.debug(f"分析失败: {e}")


def main():
    import argparse
    p = argparse.ArgumentParser(description="多源招投标监控 v2 (50+平台)")
    p.add_argument("--interval", type=int, default=60, help="检查间隔(分钟)")
    p.add_argument("--pages", type=int, default=2, help="每站爬取页数")
    p.add_argument("--once", action="store_true", help="运行一次")
    p.add_argument("--site", type=str, help="指定平台key")
    p.add_argument("--list", action="store_true", help="列出现有平台")
    args = p.parse_args()

    setup_logging(log_file=os.path.join(os.path.dirname(__file__), "multi_monitor.log"))

    if args.list:
        stats = get_stats()
        print(f"总计 {stats['total']} 平台, 启用 {stats['enabled']}")
        print(f"\n按分组:")
        for g, c in sorted(stats['by_group'].items()):
            print(f"  {g}: {c}个")
        return

    if args.once:
        asyncio.run(run_once(pages=args.pages, platform_key=args.site))
    else:
        try:
            asyncio.run(run_loop(interval_minutes=args.interval, pages=args.pages))
        except KeyboardInterrupt:
            logger.info("监控已停止")


if __name__ == "__main__":
    main()
