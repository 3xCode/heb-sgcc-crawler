"""
中国电信阳光采购网 (CTCC) 爬虫 - 基于Playwright
"""
import logging
import asyncio

from .base import BaseCrawler, CrawlResult
from .cmcc_site import CMCCSiteCrawler  # 复用Playwright逻辑

logger = logging.getLogger(__name__)


class CTCCSiteCrawler(CMCCSiteCrawler):
    """中国电信阳光采购网"""

    def __init__(self, headless: bool = True):
        super().__init__(headless)
        self.site_key = "ctcc"
        self.site_name = "中国电信阳光采购网"

    async def fetch_list(self, max_pages: int = 3) -> list:
        items = []
        try:
            url = "https://caigou.chinatelecom.com.cn/MSS-PORTAL/announcementjoin/list.do?provinceJT=JT"
            await self.page.goto(url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(5)

            for page in range(max_pages):
                new_items = await self.page.evaluate("""
                    () => {
                        const items = [];
                        document.querySelectorAll('table tr, .list-tr, [class*="list"] tr').forEach(row => {
                            const link = row.querySelector('a[href*="announcement"]');
                            const cells = row.querySelectorAll('td');
                            if (link) {
                                items.push({
                                    title: link.textContent.trim(),
                                    url: link.href,
                                    notice_id: link.href.split('=').pop() || link.href,
                                    pub_time: cells.length > 2 ? cells[2].textContent.trim() : '',
                                });
                            }
                        });
                        return items;
                    }
                """)
                items.extend(new_items)

                if page < max_pages - 1:
                    next_btn = self.page.locator('a:has-text("下一页"), [class*="next"]')
                    if await next_btn.count() > 0:
                        await next_btn.first.click()
                        await asyncio.sleep(3)
                    else:
                        break

            logger.info(f"[CTCC] 获取 {len(items)} 条公告")
        except Exception as e:
            logger.error(f"[CTCC] 列表爬取失败: {e}")
        return items
