#!/usr/bin/env python3
"""
快速扫描监控器 — 5分钟扫50平台，秒级定位科技项目

流程:
  1. 逐平台爬取标题列表（仅列表页，不下载文件）
  2. 关键词预筛 + 时效评分
  3. 高优先级项目标记为"待深度分析"
  4. 结果实时更新到数据库 + Web界面
"""
import os, sys, json, logging, asyncio, time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sgcc_scraper.platforms import CrawlerEngine, get_enabled, get_stats
from sgcc_scraper.platforms.registry import PLATFORMS, get_by_key
from sgcc_scraper.smart_filter import keyword_prefilter, compute_final_score, urgency_score
from sgcc_scraper.utils import setup_logging
from sgcc_scraper.db import init_db, insert_crawler_log

logger = logging.getLogger(__name__)

STATUS_FILE = os.path.join(os.path.dirname(__file__), "data", "quick_scan_status.json")
PID_FILE = os.path.join(os.path.dirname(__file__), "data", "quick_scan.pid")


class QuickScanner:
    """快速扫描器"""

    def __init__(self):
        self.tech_findings = []     # 发现的科技项目
        self.total_scanned = 0
        self.start_time = None

    async def scan_platform(self, platform: dict, max_pages: int = 1, run_id: str = "") -> list:
        """快速扫描单个平台（只爬列表，不下载文件）"""
        key = platform["key"]
        name = platform["name"]
        strategy = platform.get("strategy", "spa_playwright")
        t0 = datetime.now()

        findings = []
        tech_items = []
        error_msg = ""

        try:
            if strategy == "spa_sgcc":
                findings = await self._scan_sgcc(platform, max_pages)
            elif strategy == "html_requests":
                findings = await self._scan_html(platform, max_pages)
            else:
                findings = await self._scan_spa(platform, max_pages)

            # 评分
            for f in findings:
                f["platform_key"] = key
                f["platform_name"] = name
                f["platform_type"] = platform.get("type", "")
                f["platform_group"] = platform.get("group", "")
                analysis = compute_final_score(f)
                f.update(analysis)

            # 过滤出科技项目
            tech_items = [f for f in findings if f.get("is_tech") and f.get("final_score", 0) >= 30]

            self.total_scanned += len(findings)
            self.tech_findings.extend(tech_items)

            logger.info(f"  [{name}] 扫描{len(findings)}条 → 🔬{len(tech_items)}个科技项目")

        except Exception as e:
            error_msg = str(e)[:500]
            logger.error(f"  [{name}] 扫描失败: {e}")

        # 写入爬虫日志
        if run_id:
            duration_ms = int((datetime.now() - t0).total_seconds() * 1000)
            insert_crawler_log(
                run_id=run_id, platform_key=key, platform_name=name,
                strategy="quick_scan", status="error" if error_msg else "success",
                items_found=len(findings), items_new=len(tech_items),
                error_msg=error_msg, duration_ms=duration_ms
            )

        return tech_items

    async def _scan_spa(self, platform, max_pages):
        """SPA平台快速扫描"""
        try:
            from playwright.async_api import async_playwright
        except:
            return []
        items = []
        pw = await async_playwright().start()
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(platform["url"], wait_until="domcontentloaded", timeout=45000)
            await asyncio.sleep(3)
            for pg in range(max_pages):
                new_items = await page.evaluate("""
                    () => {
                        const results = [];
                        document.querySelectorAll('a[href]').forEach(a => {
                            const text = a.textContent.trim();
                            if (text.length > 8 && text.length < 200) {
                                results.push({title: text});
                            }
                        });
                        return [...new Map(results.map(r=>[r.title,r])).values()].slice(0,15);
                    }
                """)
                items.extend(new_items)
                if pg < max_pages - 1:
                    next_btn = page.locator('[class*="next"], a:has-text("下一页")')
                    if await next_btn.count() > 0:
                        await next_btn.first.click()
                        await asyncio.sleep(2)
                    else:
                        break
            return items
        finally:
            await browser.close()
            await pw.stop()

    async def _scan_html(self, platform, max_pages):
        """HTML平台快速扫描"""
        try:
            import requests
            from bs4 import BeautifulSoup
        except:
            return []
        items = []
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})
        try:
            url = platform["url"]
            for pg in range(max_pages):
                page_url = url if pg == 0 else f"{url}index_{pg}.htm"
                resp = session.get(page_url, timeout=20)
                resp.encoding = 'utf-8'
                soup = BeautifulSoup(resp.text, 'html.parser')
                for a in soup.find_all('a'):
                    title = a.get_text(strip=True)
                    if 8 < len(title) < 200:
                        items.append({"title": title})
                if len(items) > 30:
                    break
            return items[:50]
        except:
            return items

    async def _scan_sgcc(self, platform, max_pages):
        """SGCC平台快速扫描"""
        try:
            from sgcc_scraper.scraper import SGCCScraper
        except:
            return []
        items = []
        scraper = SGCCScraper(headless=True)
        try:
            await scraper.start()
            await scraper.fetch_announcement_list(max_pages=max_pages)
            for item in scraper.announcement_list:
                items.append({
                    "title": item.get("title", ""),
                    "notice_publish_time": item.get("noticePublishTime", ""),
                    "bid_org": item.get("bidOrg", ""),
                })
        except Exception as e:
            logger.error(f"SGCC扫描失败: {e}")
        finally:
            await scraper.stop()
        return items

    async def scan_all(self, max_pages: int = 1, max_platforms: int = None) -> dict:
        """扫描所有平台"""
        import uuid
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-qs-" + uuid.uuid4().hex[:6]

        self.start_time = time.time()
        platforms = get_enabled()
        if max_platforms:
            platforms = platforms[:max_platforms]

        logger.info(f"🔍 快速扫描启动: {len(platforms)} 个平台, 每站{max_pages}页 (run={run_id})")
        self.tech_findings = []
        self.total_scanned = 0

        update_status("scanning", f"扫描中 0/{len(platforms)}")

        for i, p in enumerate(platforms):
            update_status("scanning", f"[{i+1}/{len(platforms)}] {p['name']}")
            await self.scan_platform(p, max_pages, run_id=run_id)
            await asyncio.sleep(0.5)  # 平台间短暂延迟

        elapsed = time.time() - self.start_time

        # 按综合分排序
        self.tech_findings.sort(key=lambda x: x.get("final_score", 0), reverse=True)

        summary = {
            "total_platforms": len(platforms),
            "total_scanned": self.total_scanned,
            "tech_found": len(self.tech_findings),
            "elapsed_seconds": round(elapsed, 1),
            "top_findings": self.tech_findings[:10],
            "time": datetime.now().isoformat(),
        }

        update_status("done", f"完成: {summary['tech_found']}个科技项目 / {summary['total_scanned']}条公告 / {elapsed:.0f}秒")
        logger.info(f"✅ 扫描完成: {summary['tech_found']}个科技项目 ({elapsed:.0f}秒)")

        # 保存结果
        os.makedirs(os.path.dirname(STATUS_FILE), exist_ok=True)
        with open(STATUS_FILE, "w") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        return summary


def update_status(state, progress):
    try:
        with open(STATUS_FILE, "w") as f:
            json.dump({"state": state, "progress": progress, "time": datetime.now().isoformat()}, f)
    except:
        pass


async def main_loop(interval_minutes=15):
    """持续快速扫描"""
    scanner = QuickScanner()
    logger.info(f"🚀 快速扫描监控启动 | 每{interval_minutes}分钟一轮")
    while True:
        try:
            with open(PID_FILE, "w") as f:
                f.write(str(os.getpid()))
            await scanner.scan_all(max_pages=1)
        except Exception as e:
            logger.error(f"扫描周期出错: {e}")
        finally:
            try: os.remove(PID_FILE)
            except: pass
        await asyncio.sleep(interval_minutes * 60)


def main():
    import argparse
    p = argparse.ArgumentParser(description="快速科技项目扫描器")
    p.add_argument("--interval", type=int, default=15, help="扫描间隔(分钟)")
    p.add_argument("--pages", type=int, default=1, help="每平台扫描页数")
    p.add_argument("--once", action="store_true", help="仅运行一次")
    p.add_argument("--top", type=int, default=10, help="显示TOP N")
    args = p.parse_args()

    setup_logging(log_file=os.path.join(os.path.dirname(__file__), "quick_scan.log"))

    if args.once:
        scanner = QuickScanner()
        result = asyncio.run(scanner.scan_all(max_pages=args.pages))
        print(f"\n{'='*60}")
        print(f"🔍 快速扫描结果")
        print(f"{'='*60}")
        print(f"扫描平台: {result['total_platforms']}个")
        print(f"扫描公告: {result['total_scanned']}条")
        print(f"科技项目: {result['tech_found']}个")
        print(f"耗时: {result['elapsed_seconds']}秒")
        print(f"\n🏆 TOP {args.top} 科技项目:")
        for i, f in enumerate(result.get("top_findings", [])[:args.top]):
            print(f"  {i+1}. [{f.get('platform_name','')}] {f.get('title','')[:60]}")
            print(f"     评分: {f.get('final_score',0)} | {f.get('recommendation','')} | {f.get('urgency_label','')}")
            if f.get('matched_keywords'):
                print(f"     关键词: {', '.join(f['matched_keywords'][:5])}")
    else:
        try:
            asyncio.run(main_loop(interval_minutes=args.interval))
        except KeyboardInterrupt:
            logger.info("扫描已停止")


if __name__ == "__main__":
    main()
