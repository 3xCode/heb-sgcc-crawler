#!/usr/bin/env python3
"""
SGCC ECP 招标公告爬虫 - 自动监控模块

定时爬取新公告、自动下载、DeepSeek分析，发现科技创新项目时通知。
"""
import os
import sys
import time
import json
import logging
import asyncio
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sgcc_scraper import SGCCScraper, AnnouncementParser, DeepSeekAnalyzer
from sgcc_scraper.config import FILES_DIR
from sgcc_scraper.db import (
    init_db, get_db, insert_announcement, update_file_downloaded,
    insert_file_record, insert_analysis, update_analysis_result,
    get_announcement_detail, get_all_announcements, get_tech_innovation_stats,
)
from sgcc_scraper.utils import setup_logging, save_json

logger = logging.getLogger(__name__)

# 监控状态文件
MONITOR_STATE_FILE = os.path.join(os.path.dirname(__file__), "data", "monitor_state.json")
CRAWLER_STATUS_FILE = os.path.join(os.path.dirname(__file__), "data", "crawler_status.json")


def update_crawler_status(progress, result=None):
    """更新爬虫运行状态（供Web前端读取）"""
    data = {
        "last_run": datetime.now().isoformat(),
        "progress": progress,
    }
    if result:
        data["last_result"] = result
    try:
        os.makedirs(os.path.dirname(CRAWLER_STATUS_FILE), exist_ok=True)
        with open(CRAWLER_STATUS_FILE, "w") as f:
            json.dump(data, f)
    except Exception:
        pass


def clear_crawler_status():
    """清理爬虫状态文件"""
    try:
        if os.path.exists(CRAWLER_STATUS_FILE):
            os.remove(CRAWLER_STATUS_FILE)
    except Exception:
        pass


class MonitorState:
    """监控状态管理"""

    def __init__(self):
        self.data = self._load()

    def _load(self):
        if os.path.exists(MONITOR_STATE_FILE):
            with open(MONITOR_STATE_FILE) as f:
                return json.load(f)
        return {
            "last_crawl_time": None,
            "total_crawled": 0,
            "total_analyzed": 0,
            "tech_innovation_found": 0,
            "crawl_history": [],
            "tech_findings": [],
        }

    def save(self):
        os.makedirs(os.path.dirname(MONITOR_STATE_FILE), exist_ok=True)
        with open(MONITOR_STATE_FILE, "w") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def record_crawl(self, pages, new_items, duration):
        self.data["last_crawl_time"] = datetime.now().isoformat()
        self.data["total_crawled"] += new_items
        self.data["crawl_history"].append({
            "time": datetime.now().isoformat(),
            "pages": pages,
            "new_items": new_items,
            "duration_seconds": duration,
        })
        # 只保留最近100条记录
        if len(self.data["crawl_history"]) > 100:
            self.data["crawl_history"] = self.data["crawl_history"][-100:]
        self.save()

    def record_analysis(self, notice_id, is_tech, tech_field):
        self.data["total_analyzed"] += 1
        if is_tech:
            self.data["tech_innovation_found"] += 1
            self.data["tech_findings"].append({
                "time": datetime.now().isoformat(),
                "notice_id": notice_id,
                "tech_field": tech_field,
            })
            if len(self.data["tech_findings"]) > 50:
                self.data["tech_findings"] = self.data["tech_findings"][-50:]
        self.save()

    def get_new_notice_ids(self):
        """获取已入库的notice_id集合，用于去重"""
        conn = get_db()
        rows = conn.execute("SELECT notice_id FROM announcements").fetchall()
        conn.close()
        return set(r["notice_id"] for r in rows)


class AutoMonitor:
    """自动监控器"""

    def __init__(self, check_interval_minutes=30, max_pages=2, headless=True):
        self.check_interval = check_interval_minutes * 60  # 转为秒
        self.max_pages = max_pages
        self.headless = headless
        self.state = MonitorState()
        self.parser = AnnouncementParser()
        self.analyzer = DeepSeekAnalyzer()
        self.running = True

    async def crawl_and_process(self):
        """爬取并处理新公告"""
        start_time = time.time()
        logger.info("=" * 60)
        logger.info(f"🕐 自动监控检查 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info("=" * 60)

        # 写PID和状态文件（供Web前端读取）
        CRAWLER_PID_FILE = os.path.join(os.path.dirname(__file__), "data", "crawler.pid")
        try:
            with open(CRAWLER_PID_FILE, "w") as f:
                f.write(str(os.getpid()))
        except:
            pass
        update_crawler_status("正在爬取列表...")

        scraper = SGCCScraper(headless=self.headless)
        existing_ids = self.state.get_new_notice_ids()
        new_count = 0
        tech_found = 0

        try:
            await scraper.start()

            # 爬取列表
            await scraper.fetch_announcement_list(max_pages=self.max_pages)

            if not scraper.announcement_list:
                logger.info("未获取到公告数据")
                return 0, 0

            # 过滤新公告
            new_items = []
            for item in scraper.announcement_list:
                nid = str(item.get("noticeId") or item.get("id"))
                if nid not in existing_ids:
                    new_items.append(item)
                    # 先入库基本信息
                    insert_announcement(item)

            logger.info(f"共 {len(scraper.announcement_list)} 条公告，其中 {len(new_items)} 条为新公告")
            update_crawler_status(f"发现 {len(new_items)} 条新公告，开始逐条处理...")

            if not new_items:
                logger.info("没有新公告，等待下次检查...")
                update_crawler_status("无新公告", "无新公告")
                return 0, 0

            # 逐条处理新公告
            for idx, item in enumerate(new_items):
                notice_id = str(item.get("noticeId") or item.get("id"))
                title = item.get("title", "N/A")
                code = item.get("code", "N/A")

                logger.info(f"[{idx+1}/{len(new_items)}] {title}")
                update_crawler_status(f"处理中 [{idx+1}/{len(new_items)}] {title[:30]}...")

                try:
                    # 获取详情并下载
                    detail, download_path = await scraper.fetch_and_download(
                        item, download_files=True
                    )

                    notice = detail.get("notice", {})
                    insert_announcement(item, notice_data=notice)

                    if download_path:
                        update_file_downloaded(notice_id, download_path)
                        file_size = os.path.getsize(download_path) if os.path.exists(download_path) else 0
                        insert_file_record(notice_id, os.path.basename(download_path),
                                         download_path, os.path.splitext(download_path)[1], file_size)

                    # AI分析
                    file_texts = []
                    if download_path and os.path.exists(download_path):
                        result = self.parser.parse_file(download_path)
                        if result and (result.get("full_text") or result.get("text_preview")):
                            txt = result.get("full_text") or result.get("text_preview")
                            file_texts.append(txt[:8000])

                    notice_info = {
                        "title": title,
                        "code": code,
                        "purprj_name": notice.get("PURPRJ_NAME", ""),
                        "bid_org": notice.get("BID_ORG", item.get("bidOrg", "")),
                        "bid_agt": notice.get("BID_AGT", ""),
                        "notice_type_name": notice.get("NOTICE_TYPE_NAME", ""),
                        "pur_type_name": notice.get("PUR_TYPE_NAME", ""),
                        "openbid_time": notice.get("OPENBID_TIME", ""),
                        "bidbook_buy_end_time": notice.get("BIDBOOK_BUY_END_TIME", ""),
                        "prj_introduce": notice.get("PRJ_INTRODUCE", ""),
                        "contact": notice.get("CONTACT", ""),
                        "tel": notice.get("TEL", ""),
                        "email": notice.get("E_MAIL", ""),
                    }

                    analysis = self.analyzer.analyze_announcement(notice_info, file_texts)
                    insert_analysis(notice_id, analysis)
                    update_analysis_result(notice_id, analysis)

                    is_tech = analysis.get("is_tech_innovation", False)
                    tech_field = analysis.get("tech_field", "")
                    self.state.record_analysis(notice_id, is_tech, tech_field)

                    if is_tech:
                        tech_found += 1
                        logger.info(f"  🔬 发现科技创新项目！领域: {tech_field}")
                        self._notify_tech_finding(notice_info, analysis)

                    new_count += 1

                except Exception as e:
                    logger.error(f"  处理失败: {e}")
                    continue

                await asyncio.sleep(2)  # 请求间隔

        finally:
            await scraper.stop()

        # 记录状态
        duration = time.time() - start_time
        self.state.record_crawl(self.max_pages, new_count, duration)

        # 清理PID文件
        try:
            if os.path.exists(CRAWLER_PID_FILE):
                os.remove(CRAWLER_PID_FILE)
        except:
            pass

        # 打印本次结果
        logger.info(f"✅ 本次检查完成: 新增 {new_count} 条, 科技创新 {tech_found} 个, 耗时 {duration:.0f}秒")
        update_crawler_status("空闲", f"完成: +{new_count}条, 🔬{tech_found}个科创")

        stats = get_tech_innovation_stats()
        logger.info(f"📊 数据库总计: {stats['total']} 条公告, {stats['tech_innovation']} 个科技创新项目")

        return new_count, tech_found

    def _notify_tech_finding(self, notice_info, analysis):
        """发现科技创新项目时的通知"""
        msg = f"""
╔══════════════════════════════════════════════════════╗
║  🔬 发现科技创新项目！
╠══════════════════════════════════════════════════════╣
║  标题: {notice_info.get('title', 'N/A')[:50]}
║  编号: {notice_info.get('code', 'N/A')}
║  技术领域: {analysis.get('tech_field', 'N/A')}
║  科创评分: {analysis.get('tech_score', 0)}/10
║  投标建议: {analysis.get('bid_recommendation', 'N/A')}
║  开标时间: {notice_info.get('openbid_time', 'N/A')}
╚══════════════════════════════════════════════════════╝
"""
        logger.info(msg)

        # 同时写入发现日志
        findings_log = os.path.join(os.path.dirname(__file__), "data", "tech_findings.log")
        with open(findings_log, "a", encoding="utf-8") as f:
            f.write(f"\n{'='*60}\n")
            f.write(f"时间: {datetime.now().isoformat()}\n")
            f.write(f"标题: {notice_info.get('title', 'N/A')}\n")
            f.write(f"编号: {notice_info.get('code', 'N/A')}\n")
            f.write(f"技术领域: {analysis.get('tech_field', 'N/A')}\n")
            f.write(f"科创评分: {analysis.get('tech_score', 0)}/10\n")
            f.write(f"投标建议: {analysis.get('bid_recommendation', 'N/A')}\n")
            f.write(f"技术要求: {analysis.get('tech_requirements', 'N/A')}\n")
            f.write(f"建议方案: {analysis.get('suggested_approach', 'N/A')}\n")

    async def run_forever(self):
        """持续运行监控"""
        logger.info(f"🚀 自动监控启动！检查间隔: {self.check_interval//60} 分钟, 每次爬取 {self.max_pages} 页")
        logger.info(f"   按 Ctrl+C 停止监控")
        logger.info(f"   Web管理界面: http://localhost:5000")
        logger.info("")

        while self.running:
            try:
                await self.crawl_and_process()
            except Exception as e:
                logger.error(f"监控周期出错: {e}")
                update_crawler_status(f"出错: {str(e)[:50]}")

            # 等待下一次检查
            logger.info(f"⏰ 下次检查时间: {(datetime.now() + timedelta(seconds=self.check_interval)).strftime('%H:%M:%S')}")
            logger.info("")

            for _ in range(int(self.check_interval)):
                if not self.running:
                    break
                await asyncio.sleep(1)

        logger.info("监控已停止")

    def stop(self):
        self.running = False


def main():
    import argparse
    parser = argparse.ArgumentParser(description="SGCC招标公告自动监控")
    parser.add_argument("--interval", type=int, default=30, help="检查间隔（分钟），默认30")
    parser.add_argument("--pages", type=int, default=15, help="每次爬取页数，默认15（约300条，覆盖约1周）")
    parser.add_argument("--once", action="store_true", help="仅运行一次（不循环）")
    parser.add_argument("--verbose", action="store_true", help="详细日志")
    args = parser.parse_args()

    log_level = "DEBUG" if args.verbose else "INFO"
    setup_logging(
        log_file=os.path.join(os.path.dirname(__file__), "monitor.log"),
        level=getattr(logging, log_level),
    )

    init_db()
    monitor = AutoMonitor(
        check_interval_minutes=args.interval,
        max_pages=args.pages,
        headless=True,
    )

    if args.once:
        asyncio.run(monitor.crawl_and_process())
    else:
        try:
            asyncio.run(monitor.run_forever())
        except KeyboardInterrupt:
            monitor.stop()
            logger.info("收到停止信号，监控已终止")


if __name__ == "__main__":
    main()
