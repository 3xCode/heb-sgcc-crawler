"""
中国移动采购与招标网 (CMCC) 爬虫 - 基于Playwright
"""
import json
import logging
import asyncio
from datetime import datetime

from .base import BaseCrawler, CrawlResult

logger = logging.getLogger(__name__)


class CMCCSiteCrawler(BaseCrawler):
    """中国移动采购与招标网"""

    def __init__(self, headless: bool = True):
        super().__init__("cmcc", "中国移动采购与招标网", headless)
        self.browser = None
        self.page = None
        self._playwright = None

    async def start(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise ImportError("请安装 playwright: pip install playwright && playwright install chromium")
        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(headless=self.headless)
        self.page = await self.browser.new_page()

    async def stop(self):
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def fetch_list(self, max_pages: int = 3) -> list:
        """爬取公告列表"""
        items = []
        try:
            # 中国移动采购网招标公告列表
            url = "https://b2b.10086.cn/b2b/main/listVendorNotice.html?noticeType=2"
            await self.page.goto(url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(5)

            for page in range(max_pages):
                # 从页面提取公告列表
                new_items = await self.page.evaluate("""
                    () => {
                        const items = [];
                        document.querySelectorAll('table tbody tr, .list-table tr, .notice-list li').forEach(row => {
                            const cells = row.querySelectorAll('td');
                            const link = row.querySelector('a');
                            if (link && link.href) {
                                items.push({
                                    title: link.textContent.trim(),
                                    url: link.href,
                                    notice_id: link.href.split('/').pop() || link.href,
                                    pub_time: cells.length > 1 ? cells[cells.length-1].textContent.trim() : '',
                                });
                            }
                        });
                        return items;
                    }
                """)
                items.extend(new_items)

                # 翻页
                if page < max_pages - 1:
                    next_btn = self.page.locator('a:has-text("下一页"), .next-page, [class*="next"]')
                    if await next_btn.count() > 0:
                        await next_btn.first.click()
                        await asyncio.sleep(3)
                    else:
                        break

            logger.info(f"[CMCC] 获取 {len(items)} 条公告")
        except Exception as e:
            logger.error(f"[CMCC] 列表爬取失败: {e}")
        return items

    async def fetch_detail(self, item: dict) -> CrawlResult:
        url = item.get("url", "")
        if not url:
            return None
        try:
            await self.page.goto(url, wait_until="networkidle", timeout=30000)
            await asyncio.sleep(2)

            detail = await self.page.evaluate("""
                () => {
                    const getText = (sel) => {
                        const el = document.querySelector(sel);
                        return el ? el.textContent.trim() : '';
                    };
                    return {
                        title: getText('h1, h2, .title, .notice-title'),
                        code: getText('[class*="code"], [class*="编号"]'),
                        bid_org: getText('[class*="purchaser"], [class*="采购人"]'),
                        content: getText('.content, .notice-content, .detail-content, article'),
                        pub_time: document.body.innerText.match(/(\\d{4}-\\d{2}-\\d{2}\\s*\\d{2}:\\d{2}(:\\d{2})?)/)?.[0] || '',
                    };
                }
            """)

            return CrawlResult(
                site_key="cmcc",
                site_name="中国移动采购与招标网",
                notice_id=item.get("notice_id", ""),
                title=detail.get("title") or item.get("title", ""),
                code=detail.get("code", ""),
                bid_org=detail.get("bid_org") or "中国移动",
                bid_agt="",
                notice_type="cmcc_notice",
                notice_type_name="招标公告",
                pur_type_name="通信设备/服务",
                purprj_name=detail.get("title", ""),
                notice_publish_time=detail.get("pub_time") or item.get("pub_time", ""),
                prj_introduce=detail.get("content", "")[:2000],
                file_url="",
                raw_data=item,
                source_url=url,
            )
        except Exception as e:
            logger.error(f"[CMCC] 详情获取失败: {e}")
            return None

    async def download_file(self, item: CrawlResult) -> str:
        return None  # CMCC附件通常需登录
