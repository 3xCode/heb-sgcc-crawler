"""
通用爬虫引擎 — 根据平台配置自动选择爬取策略

策略选择:
  - sgcc系(*.sgcc.com.cn / sgccetp.com.cn) → 复用SGCCScraper
  - html_requests → requests+BeautifulSoup
  - spa_playwright + selector → Playwright + 指定CSS选择器
  - 无selector → 跳过(需手动配置)
"""
import os, json, logging, asyncio, re, traceback
from datetime import datetime
from typing import List, Dict
from dataclasses import dataclass, field

from .registry import PLATFORMS, get_enabled, get_by_key
from ..db import init_db, insert_announcement_simple, insert_crawler_log

logger = logging.getLogger(__name__)


@dataclass
class BidItem:
    platform_key: str; platform_name: str; notice_id: str
    title: str = ""; code: str = ""; bid_org: str = ""; bid_agt: str = ""
    notice_type_name: str = "招标公告"; pur_type_name: str = ""; purprj_name: str = ""
    prj_status: int = 1; prj_status_name: str = "正在招标"
    notice_publish_time: str = ""; openbid_time: str = ""; openbid_addr: str = ""
    bidbook_buy_end_time: str = ""; contact: str = ""; tel: str = ""; email: str = ""
    prj_introduce: str = ""; file_url: str = ""; source_url: str = ""
    raw_data: Dict = field(default_factory=dict)


class CrawlerEngine:

    def __init__(self):
        self.results: List[BidItem] = []

    # ========== 判断平台类型 ==========

    def _is_sgcc_family(self, url: str) -> bool:
        """判断是否为国网系平台（可复用SGCCScraper）"""
        return bool(re.search(r'sgcc(etp)?\.com\.cn|sgcc\.cn|\.sgcc\.', url))

    # ========== SGCC系专用 ==========

    async def _crawl_sgcc(self, platform: dict, max_pages: int) -> List[BidItem]:
        """国网系平台爬取（复用已有SGCCScraper）"""
        try:
            from ..scraper import SGCCScraper
        except Exception as e:
            logger.error(f"SGCCScraper导入失败: {e}")
            return []

        results = []
        scraper = SGCCScraper(headless=True)
        try:
            await scraper.start()
            await scraper.fetch_announcement_list(max_pages=max_pages)

            for item in scraper.announcement_list:
                notice_id = str(item.get("noticeId") or item.get("id"))
                # 构建国网详情页链接
                src_url = f"https://sgccetp.com.cn/portal/#/notice/detail?id={notice_id}"
                results.append(BidItem(
                    platform_key=platform["key"],
                    platform_name=platform["name"],
                    notice_id=notice_id,
                    title=item.get("title", ""),
                    code=item.get("code", ""),
                    bid_org=item.get("bidOrg", ""),
                    bid_agt=item.get("bidAgt", ""),
                    notice_publish_time=item.get("noticePublishTime", ""),
                    openbid_time=str(item.get("openbidTime", "")),
                    openbid_addr=item.get("openbidAddr", ""),
                    source_url=src_url,
                ))

            logger.info(f"[{platform['name']}] SGCC获取 {len(results)} 条")
        except Exception as e:
            logger.error(f"[{platform['name']}] SGCC失败: {e}")
        finally:
            await scraper.stop()

        return results

    # ========== HTML请求型 ==========

    async def _crawl_html(self, platform: dict, max_pages: int) -> List[BidItem]:
        """HTML平台爬取"""
        try:
            import requests
            from bs4 import BeautifulSoup
        except:
            return []

        results = []
        self._last_page_title = ""
        self._last_http_status = 0

        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})
        url = platform["url"]
        selector = platform.get("list_item_selector", "a[href*='.htm']")

        try:
            for pg in range(max_pages):
                page_url = url if pg == 0 else f"{url}index_{pg}.htm"
                resp = session.get(page_url, timeout=30)
                self._last_http_status = resp.status_code
                resp.encoding = 'utf-8'
                soup = BeautifulSoup(resp.text, 'html.parser')
                self._last_page_title = soup.title.string if soup.title else ""

                for el in soup.select(selector)[:30]:
                    title = el.get_text(strip=True)
                    href = el.get('href', '')
                    if 8 < len(title) < 200:
                        full_url = href if href.startswith('http') else url.rstrip('/') + '/' + href.lstrip('/')
                        results.append(BidItem(
                            platform_key=platform["key"],
                            platform_name=platform["name"],
                            notice_id=f"{platform['key']}_{abs(hash(full_url))}",
                            title=title,
                            source_url=full_url,
                        ))
        except Exception as e:
            logger.error(f"[{platform['name']}] HTML失败: {e}")

        return results

    # ========== SPA + 选择器型 ==========

    async def _crawl_spa_selector(self, platform: dict, max_pages: int) -> List[BidItem]:
        """SPA平台(有CSS选择器的)"""
        try:
            from playwright.async_api import async_playwright
        except:
            return []

        results = []
        selector = platform.get("list_item_selector", "")
        if not selector:
            logger.warning(f"[{platform['name']}] 无list_item_selector，跳过")
            return []

        pw = await async_playwright().start()
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()

        try:
            await page.goto(platform["url"], wait_until="networkidle", timeout=60000)
            await asyncio.sleep(5)
            try:
                self._last_page_title = await page.title()
            except:
                pass

            for pg in range(max_pages):
                # 用参数传递避免引号冲突；主选择器失败时自动降级为全局a[href]
                items = await page.evaluate("""
                    (selector) => {
                        const results = [];
                        const collect = (els) => {
                            els.forEach(el => {
                                const text = el.textContent.trim();
                                const href = el.href || el.getAttribute('href') || '';
                                // 放宽长度限制：6-300字符，排除纯数字/纯符号
                                if (text.length >= 6 && text.length < 300 &&
                                    !/^[\d\s\.\-_\/]+$/.test(text)) {
                                    results.push({title: text, url: href});
                                }
                            });
                        };
                        // 第一遍：用配置的选择器
                        try { collect(document.querySelectorAll(selector)); } catch(e) {}
                        // 降级：选择器没匹配到任何内容时，扫全部链接
                        if (results.length === 0) {
                            try {
                                document.querySelectorAll('a[href]').forEach(el => {
                                    const text = el.textContent.trim();
                                    if (text.length >= 6 && text.length < 300 &&
                                        !/^[\d\s\.\-_\/]+$/.test(text)) {
                                        results.push({title: text, url: el.href || el.getAttribute('href') || ''});
                                    }
                                });
                            } catch(e) {}
                        }
                        return [...new Map(results.map(r=>[r.title,r])).values()].slice(0,20);
                    }
                """, selector)

                for item in items:
                    results.append(BidItem(
                        platform_key=platform["key"],
                        platform_name=platform["name"],
                        notice_id=f"{platform['key']}_{abs(hash(item.get('url','') or item.get('title','')))}",
                        title=item.get("title", ""),
                        source_url=item.get("url", ""),
                    ))

                if pg < max_pages - 1:
                    try:
                        next_btn = page.locator('[class*="next"]:not([class*="disabled"]), a:has-text("下一页"), a:has-text(">")')
                        if await next_btn.count() > 0:
                            await next_btn.first.click(timeout=5000)
                            await asyncio.sleep(3)
                        else:
                            break
                    except Exception:
                        break  # 分页失败，停止翻页（保留已获取的数据）

            logger.info(f"[{platform['name']}] SPA+selector获取 {len(results)} 条")
        except Exception as e:
            logger.error(f"[{platform['name']}] SPA失败: {e}")
        finally:
            await browser.close()
            await pw.stop()

        return results

    # ========== 统一入口 ==========

    async def crawl_platform(self, platform: dict, max_pages: int = 2, run_id: str = "") -> List[BidItem]:
        """爬取单个平台（自动选择最佳策略）"""
        name = platform["name"]
        url = platform["url"]
        strategy = platform.get("strategy", "")
        selector = platform.get("list_item_selector", "")
        t0 = datetime.now()
        items = []
        new_count = 0
        error_msg = ""
        error_traceback = ""
        page_title = ""
        sample_data = ""
        detail = {}
        self._last_page_title = ""  # reset for this crawl

        try:
            # 国网系 → SGCC专用爬虫
            if self._is_sgcc_family(url) or strategy == "spa_sgcc":
                items = await self._crawl_sgcc(platform, max_pages)
            elif strategy == "html_requests":
                items = await self._crawl_html(platform, max_pages)
            elif platform.get("list_item_selector"):
                items = await self._crawl_spa_selector(platform, max_pages)
            else:
                logger.debug(f"[{name}] 跳过(无selector): {url}")
                items = []

            # 入库
            for item in items:
                try:
                    insert_announcement_simple(
                        item.notice_id, item.title, item.code, item.bid_org,
                        site_key=item.platform_key, site_name=item.platform_name,
                        source_url=item.source_url
                    )
                    new_count += 1
                except Exception as e:
                    logger.debug(f"入库失败: {e}")

            # 采样前5条标题
            sample_data = json.dumps([
                it.title[:120] if hasattr(it, 'title') else str(it)[:120]
                for it in items[:5]
            ], ensure_ascii=False)

            duration_ms = int((datetime.now() - t0).total_seconds() * 1000)
            page_title = getattr(self, '_last_page_title', '') or ''
            http_status = getattr(self, '_last_http_status', 0) or 0
            logger.info(f"[{name}] 获取{len(items)}条, 入库{new_count}条")
            detail = {"max_pages": max_pages, "items_total": len(items)}

        except Exception as e:
            duration_ms = int((datetime.now() - t0).total_seconds() * 1000)
            error_msg = str(e)[:1000]
            error_traceback = traceback.format_exc()[-5000:]  # last 5000 chars
            logger.error(f"[{name}] 失败: {e}")

        # 写入爬虫日志（含完整诊断信息）
        if run_id:
            insert_crawler_log(
                run_id=run_id,
                platform_key=platform["key"],
                platform_name=name,
                strategy=strategy,
                status="error" if error_msg else "success",
                items_found=len(items),
                items_new=new_count,
                error_msg=error_msg,
                error_traceback=error_traceback,
                duration_ms=duration_ms,
                url=url,
                selector_used=selector,
                page_title=page_title,
                http_status=http_status,
                sample_data=sample_data,
                detail_json=json.dumps(detail, ensure_ascii=False),
            )

        return items

    async def crawl_all(self, max_pages: int = 2) -> Dict:
        """爬取所有启用的平台"""
        import uuid
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]

        platforms = [p for p in get_enabled() if self._is_sgcc_family(p["url"]) or
                     p.get("strategy") == "html_requests" or p.get("list_item_selector")]
        logger.info(f"🚀 爬取 {len(platforms)} 个可爬取平台... (run={run_id})")

        total = 0
        for p in platforms:
            try:
                items = await self.crawl_platform(p, max_pages, run_id=run_id)
                total += len(items)
                await asyncio.sleep(2)
            except Exception as e:
                logger.error(f"[{p['name']}] 失败: {e}")

        logger.info(f"✅ 完成: {total} 条")
        return {"platforms_crawled": len(platforms), "total_items": total, "run_id": run_id}
