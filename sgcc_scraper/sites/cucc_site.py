"""
中国联通采购与招标网 (CUCC) 爬虫 - 基于Playwright
"""
import logging
import asyncio

from .base import CrawlResult
from .cmcc_site import CMCCSiteCrawler

logger = logging.getLogger(__name__)


class CUCCSiteCrawler(CMCCSiteCrawler):
    """中国联通采购与招标网"""

    def __init__(self, headless: bool = True):
        super().__init__(headless)
        self.site_key = "cucc"
        self.site_name = "中国联通采购与招标网"

    async def fetch_list(self, max_pages: int = 3) -> list:
        items = []
        try:
            url = "https://www.chinaunicombidding.cn/jsp/cnceb/web/business/ysNotice.jsp"
            await self.page.goto(url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(5)

            for page in range(max_pages):
                new_items = await self.page.evaluate("""
                    () => {
                        const items = [];
                        document.querySelectorAll('table tr, .list-tr, [class*="list"] tr').forEach(row => {
                            const link = row.querySelector('a[href*="notice"], a[href*="detail"]');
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

            logger.info(f"[CUCC] 获取 {len(items)} 条公告")
        except Exception as e:
            logger.error(f"[CUCC] 列表爬取失败: {e}")
        return items
