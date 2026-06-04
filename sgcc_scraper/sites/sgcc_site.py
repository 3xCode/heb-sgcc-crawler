"""
国网电工交易专区 (SGCC) 爬虫
"""
import os
import json
import logging
import asyncio
from datetime import datetime

from .base import BaseCrawler, CrawlResult

logger = logging.getLogger(__name__)

# 复用现有的 SGCCScraper
from ..scraper import SGCCScraper
from ..db import insert_announcement, update_file_downloaded, insert_file_record


class SGCCSiteCrawler(BaseCrawler):
    """国家电网电工交易专区爬虫"""

    def __init__(self, headless: bool = True):
        super().__init__("sgcc", "国家电网电工交易专区", headless)
        self._scraper = None

    async def start(self):
        self._scraper = SGCCScraper(headless=self.headless)
        await self._scraper.start()

    async def stop(self):
        if self._scraper:
            await self._scraper.stop()

    async def fetch_list(self, max_pages: int = 5) -> list:
        await self._scraper.fetch_announcement_list(max_pages=max_pages)
        return self._scraper.announcement_list

    async def fetch_detail(self, item: dict) -> CrawlResult:
        notice_id = item.get("noticeId") or item.get("id")
        first_page_doc_id = item.get("firstPageDocId")
        doc_type = item.get("doctype", "doci-bid")

        detail, download_path = await self._scraper.fetch_and_download(
            item, download_files=True
        )

        notice = detail.get("notice", {})

        return CrawlResult(
            site_key="sgcc",
            site_name="国家电网电工交易专区",
            notice_id=str(notice_id),
            title=item.get("title", ""),
            code=notice.get("PURPRJ_CODE") or item.get("code", ""),
            bid_org=notice.get("BID_ORG") or item.get("bidOrg", ""),
            bid_agt=notice.get("BID_AGT") or "",
            notice_type=doc_type,
            notice_type_name=notice.get("NOTICE_TYPE_NAME", "招标公告"),
            pur_type_name=notice.get("PUR_TYPE_NAME", ""),
            purprj_name=notice.get("PURPRJ_NAME", ""),
            prj_status=item.get("prjStatus", 1),
            prj_status_name="正在招标" if item.get("prjStatus") == 1 else "已截止",
            notice_publish_time=item.get("noticePublishTime", ""),
            openbid_time=notice.get("OPENBID_TIME", ""),
            openbid_addr=notice.get("OPENBID_ADDR", ""),
            bidbook_buy_end_time=notice.get("BIDBOOK_BUY_END_TIME", ""),
            contact=notice.get("CONTACT", ""),
            tel=notice.get("TEL", ""),
            email=notice.get("E_MAIL", ""),
            prj_introduce=notice.get("PRJ_INTRODUCE", ""),
            doc_type=doc_type,
            file_url=download_path or "",
            raw_data=item,
            source_url=f"https://sgccetp.com.cn/portal/#/doc/{doc_type}/{notice_id}_2018032700291334_{first_page_doc_id}/old",
        )

    async def download_file(self, item: CrawlResult) -> str:
        return item.file_url  # Already downloaded in fetch_detail
