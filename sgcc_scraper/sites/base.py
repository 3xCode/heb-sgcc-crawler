"""
多源招投标爬虫 - 基础爬虫类

所有站点爬虫继承此类，统一接口。
"""
import os
import json
import logging
import asyncio
from datetime import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any

logger = logging.getLogger(__name__)


@dataclass
class CrawlResult:
    """统一的爬取结果"""
    site_key: str               # 站点标识: sgcc/ccgp/cmcc/ctcc/cucc
    site_name: str              # 站点名称
    notice_id: str              # 公告唯一ID
    title: str                  # 标题
    code: str                   # 项目编号
    bid_org: str                # 招标人/采购人
    bid_agt: str                # 招标代理机构
    notice_type: str            # 公告类型（招标公告/变更公告等）
    notice_type_name: str
    pur_type_name: str          # 采购类型（物资/服务/工程）
    purprj_name: str            # 项目名称
    prj_status: int = 1         # 项目状态 1=招标中
    prj_status_name: str = "正在招标"
    notice_publish_time: str = ""  # 发布时间
    openbid_time: str = ""      # 开标时间
    openbid_addr: str = ""      # 开标地点
    bidbook_buy_end_time: str = ""  # 招标文件获取截止
    contact: str = ""
    tel: str = ""
    email: str = ""
    prj_introduce: str = ""
    doc_type: str = ""
    file_url: str = ""          # 附件下载URL
    raw_data: Dict = field(default_factory=dict)
    source_url: str = ""        # 公告详情页URL


class BaseCrawler(ABC):
    """爬虫基类"""

    def __init__(self, site_key: str, site_name: str, headless: bool = True):
        self.site_key = site_key
        self.site_name = site_name
        self.headless = headless
        self.results: List[CrawlResult] = []

    @abstractmethod
    async def start(self):
        """初始化（启动浏览器等）"""
        pass

    @abstractmethod
    async def stop(self):
        """清理资源"""
        pass

    @abstractmethod
    async def fetch_list(self, max_pages: int = 5) -> List[Dict]:
        """
        爬取公告列表
        返回原始数据列表，每条包含 notice_id, title, code 等基本字段
        """
        pass

    @abstractmethod
    async def fetch_detail(self, item: Dict) -> CrawlResult:
        """爬取单条公告详情，返回统一的 CrawlResult"""
        pass

    @abstractmethod
    async def download_file(self, item: CrawlResult) -> Optional[str]:
        """下载公告附件，返回文件路径"""
        pass

    async def crawl_all(self, max_pages: int = 5, download: bool = True) -> List[CrawlResult]:
        """完整爬取流程"""
        logger.info(f"[{self.site_name}] 开始爬取...")
        await self.start()

        try:
            items = await self.fetch_list(max_pages=max_pages)
            logger.info(f"[{self.site_name}] 获取 {len(items)} 条公告")

            results = []
            for i, item in enumerate(items):
                try:
                    logger.info(f"[{self.site_name}] [{i+1}/{len(items)}] {item.get('title','')[:40]}")
                    result = await self.fetch_detail(item)
                    if result:
                        results.append(result)
                        if download and result.file_url:
                            await self.download_file(result)
                    await asyncio.sleep(1)
                except Exception as e:
                    logger.error(f"[{self.site_name}] 处理失败: {e}")

            self.results = results
            return results
        finally:
            await self.stop()

    def to_db_records(self) -> List[Dict]:
        """转换为数据库记录格式"""
        records = []
        for r in self.results:
            records.append({
                "site_key": r.site_key,
                "site_name": r.site_name,
                "notice_id": f"{r.site_key}_{r.notice_id}",
                "title": r.title,
                "code": r.code,
                "bid_org": r.bid_org,
                "bid_agt": r.bid_agt,
                "notice_type": r.notice_type,
                "notice_type_name": r.notice_type_name,
                "pur_type_name": r.pur_type_name,
                "purprj_name": r.purprj_name,
                "prj_status": r.prj_status,
                "prj_status_name": r.prj_status_name,
                "notice_publish_time": r.notice_publish_time,
                "openbid_time": r.openbid_time,
                "openbid_addr": r.openbid_addr,
                "bidbook_buy_end_time": r.bidbook_buy_end_time,
                "contact": r.contact,
                "tel": r.tel,
                "email": r.email,
                "prj_introduce": r.prj_introduce,
                "doc_type": r.doc_type,
                "file_url": r.file_url,
                "source_url": r.source_url,
                "raw_data": json.dumps(r.raw_data, ensure_ascii=False),
            })
        return records
