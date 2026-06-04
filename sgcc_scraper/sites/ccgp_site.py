"""
中国政府采购网 (CCGP) 爬虫

使用 HTTP 请求 + HTML 解析，无需浏览器。
"""
import re
import json
import logging
import asyncio
from datetime import datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .base import BaseCrawler, CrawlResult

logger = logging.getLogger(__name__)

BASE_URL = "http://www.ccgp.gov.cn"
LIST_URLS = [
    # 中央公告 - 公开招标
    f"{BASE_URL}/cggg/zygg/gkzb/",
    # 中央公告 - 竞争性谈判
    f"{BASE_URL}/cggg/zygg/jzxtpgg/",
    # 中央公告 - 竞争性磋商
    f"{BASE_URL}/cggg/zygg/jzxcs/",
    # 地方公告 - 公开招标
    f"{BASE_URL}/cggg/dfgg/gkzb/",
    # 地方公告 - 竞争性谈判
    f"{BASE_URL}/cggg/dfgg/jzxtpgg/",
    # 地方公告 - 竞争性磋商
    f"{BASE_URL}/cggg/dfgg/jzxcs/",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
}


class CCGPSiteCrawler(BaseCrawler):
    """中国政府采购网爬虫"""

    def __init__(self, headless: bool = True):
        super().__init__("ccgp", "中国政府采购网", headless)
        self.session = None

    async def start(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    async def stop(self):
        if self.session:
            self.session.close()

    async def fetch_list(self, max_pages: int = 5) -> list:
        """爬取公告列表"""
        all_items = []

        for list_url in LIST_URLS:
            logger.info(f"[CCGP] 爬取: {list_url}")
            try:
                items = await self._fetch_list_page(list_url, max_pages)
                all_items.extend(items)
                logger.info(f"[CCGP] 获取 {len(items)} 条")
            except Exception as e:
                logger.error(f"[CCGP] 列表爬取失败: {list_url}: {e}")

        return all_items

    async def _fetch_list_page(self, url: str, max_pages: int) -> list:
        """爬取单个列表页（含翻页）"""
        items = []

        for page in range(max_pages):
            page_url = url if page == 0 else f"{url}index_{page}.htm"
            try:
                resp = self.session.get(page_url, timeout=30)
                resp.encoding = 'utf-8'
                soup = BeautifulSoup(resp.text, 'html.parser')

                # 解析公告列表 - CCGP使用 class="c_list_bid"
                found = 0
                for li in soup.select('.c_list_bid li, ul.c_list_bid li, [class*="list_bid"] li, .vT-list li'):
                    try:
                        a_tag = li.find('a')
                        if not a_tag or not a_tag.get('href'):
                            continue

                        title = a_tag.get('title') or a_tag.text.strip()
                        href = a_tag['href']
                        if not href.endswith('.htm'):
                            continue

                        detail_url = urljoin(BASE_URL, href)
                        span = li.find('span')
                        pub_time = span.text.strip() if span else ""

                        items.append({
                            "title": title,
                            "url": detail_url,
                            "notice_id": (re.search(r'/(\d{8})_(\d+)\.htm', href).group(2) 
                                         if re.search(r'/(\d{8})_(\d+)\.htm', href) else href[-15:]),
                            "pub_time": pub_time,
                            "source_list": url,
                        })
                        found += 1
                    except Exception:
                        continue

                if found == 0:
                    break  # 没有更多数据

            except Exception as e:
                logger.warning(f"[CCGP] 页面请求失败 {page_url}: {e}")
                break

        return items

    async def fetch_detail(self, item: dict) -> CrawlResult:
        """爬取公告详情"""
        url = item.get("url", "")
        if not url:
            return None

        try:
            resp = self.session.get(url, timeout=30)
            resp.encoding = 'utf-8'
            soup = BeautifulSoup(resp.text, 'html.parser')

            # 提取详情内容
            title = ""
            code = ""
            bid_org = ""
            bid_agt = ""
            contact = ""
            tel = ""
            pub_time = item.get("pub_time", "")

            # 标题
            h1 = soup.find('h1') or soup.find('h2')
            if h1:
                title = h1.text.strip()

            # 从表格提取详细信息
            for tr in soup.select('table tr'):
                tds = tr.find_all('td')
                if len(tds) >= 2:
                    key = tds[0].text.strip().replace('：', '').replace(':', '')
                    val = tds[1].text.strip()
                    if '项目名称' in key or '采购项目名称' in key:
                        title = val or title
                    elif '项目编号' in key or '采购编号' in key or '招标编号' in key:
                        code = val
                    elif '采购人' in key or '招标人' in key:
                        bid_org = val
                    elif '采购代理' in key or '招标代理' in key:
                        bid_agt = val
                    elif '联系' in key and '电话' in key:
                        tel = val
                    elif '联系人' in key:
                        contact = val

            # 从文本提取发布时间
            if not pub_time:
                time_match = re.search(r'(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s*\d{1,2}:\d{2})', resp.text[:2000])
                if time_match:
                    pub_time = time_match.group(1)

            # 提取正文内容作为项目介绍
            content_div = soup.select_one('.vF_detail_content, #detail_content, .article_content, .detail_content')
            prj_intro = ""
            if content_div:
                prj_intro = content_div.text.strip()[:2000]

            # 查找附件
            file_url = ""
            for a in soup.select('.vF_detail_content a, #detail_content a, a[href$=".pdf"], a[href$=".doc"], a[href$=".docx"], a[href$=".xls"], a[href$=".xlsx"]'):
                href = a.get('href', '')
                if href and any(href.lower().endswith(ext) for ext in ['.pdf','.doc','.docx','.xls','.xlsx','.zip']):
                    file_url = urljoin(url, href)
                    break

            notice_type_map = {
                'gkzb': '公开招标', 'jzxtpgg': '竞争性谈判',
                'jzxcs': '竞争性磋商', 'dyly': '单一来源',
                'cjgg': '成交公告', 'zbgg': '中标公告',
                'qtgg': '其他公告', 'fblbgg': '废标公告',
            }
            list_url = item.get("source_list", "")
            notice_type = "公开招标"
            for k, v in notice_type_map.items():
                if k in list_url:
                    notice_type = v
                    break

            return CrawlResult(
                site_key="ccgp",
                site_name="中国政府采购网",
                notice_id=item.get("notice_id", url[-20:]),
                title=title or item.get("title", ""),
                code=code,
                bid_org=bid_org,
                bid_agt=bid_agt,
                notice_type="ccgp_gkzb",
                notice_type_name=notice_type,
                pur_type_name="政府采购",
                purprj_name=title,
                prj_status=1,
                prj_status_name="正在招标",
                notice_publish_time=pub_time,
                contact=contact,
                tel=tel,
                prj_introduce=prj_intro,
                file_url=file_url,
                raw_data=item,
                source_url=url,
            )
        except Exception as e:
            logger.error(f"[CCGP] 详情解析失败 {url}: {e}")
            return None

    async def download_file(self, item: CrawlResult) -> str:
        """下载附件"""
        if not item.file_url:
            return None
        try:
            from ..config import FILES_DIR
            from ..utils import sanitize_filename

            resp = self.session.get(item.file_url, timeout=60)
            if resp.status_code == 200:
                fname = item.file_url.split('/')[-1]
                safe_name = sanitize_filename(f"{item.code}_{fname}")
                save_dir = os.path.join(FILES_DIR, "ccgp", item.notice_id)
                os.makedirs(save_dir, exist_ok=True)
                save_path = os.path.join(save_dir, safe_name)
                with open(save_path, 'wb') as f:
                    f.write(resp.content)
                logger.info(f"[CCGP] 文件下载: {save_path}")
                return save_path
        except Exception as e:
            logger.error(f"[CCGP] 下载失败: {e}")
        return None
