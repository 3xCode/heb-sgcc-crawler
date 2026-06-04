"""
SGCC ECP 招标公告爬虫 - 核心爬虫模块

使用 Playwright 进行浏览器自动化，拦截API响应获取数据。
网站使用 SM2/SM3/SM4 加密，因此必须使用真实浏览器环境。
"""
import os
import json
import time
import logging
import asyncio
from datetime import datetime

from .config import (
    BASE_URL, PORTAL_URL, NOTE_LIST_API, NOTICE_BID_API,
    LIST_MENU_ID, PAGE_SIZE, MAX_PAGES, START_PAGE,
    REQUEST_DELAY, DOWNLOAD_TIMEOUT, FILES_DIR, ANNOUNCEMENTS_DIR,
    OUTPUT_DIR, DOCTYPE_MAP, PRJ_STATUS_MAP,
)
from .utils import (
    save_json, load_json, sanitize_filename,
    format_notice_info, ProgressTracker, parse_timestamp,
)
from .db import (
    init_db, insert_announcement, update_file_downloaded,
    insert_file_record,
)

logger = logging.getLogger(__name__)


class SGCCScraper:
    """国网电子商务平台招标公告爬虫"""

    def __init__(self, headless=True):
        """
        初始化爬虫

        Args:
            headless: 是否使用无头模式
        """
        self.headless = headless
        self.browser = None
        self.context = None
        self.page = None
        self.announcement_list = []      # 公告列表
        self.announcement_details = []   # 公告详情
        self.downloaded_files = []       # 已下载文件列表
        self.progress = ProgressTracker(
            os.path.join(ANNOUNCEMENTS_DIR, "progress.json")
        )

    async def start(self):
        """启动浏览器"""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise ImportError(
                "请先安装 playwright: pip install playwright && playwright install chromium"
            )

        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ]
        )
        self.context = await self.browser.new_context(
            accept_downloads=True,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
        )
        self.page = await self.context.new_page()
        logger.info("浏览器已启动")

    async def stop(self):
        """关闭浏览器"""
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("浏览器已关闭")

    async def _intercept_response(self, response):
        """拦截API响应"""
        url = response.url
        try:
            if NOTE_LIST_API in url:
                body = await response.text()
                data = json.loads(body)
                if data.get("successful"):
                    rv = data.get("resultValue", {})
                    note_list = rv.get("noteList", [])
                    if note_list:
                        self.announcement_list.extend(note_list)
                        logger.info(
                            f"拦截到公告列表数据: {len(note_list)} 条, "
                            f"总计: {rv.get('count', '?')} 条"
                        )

            elif NOTICE_BID_API in url:
                body = await response.text()
                data = json.loads(body)
                if data.get("successful"):
                    notice = data.get("resultValue", {}).get("notice", {})
                    file_flag = data.get("resultValue", {}).get("fileFlag", "0")
                    if notice:
                        detail = {
                            "notice": notice,
                            "fileFlag": file_flag,
                            "fetch_time": datetime.now().isoformat(),
                        }
                        self.announcement_details.append(detail)
                        logger.info(f"拦截到公告详情: {notice.get('TITLE', 'N/A')}")
        except Exception as e:
            logger.debug(f"拦截响应出错: {e}")

    async def fetch_announcement_list(self, max_pages=MAX_PAGES, start_page=START_PAGE):
        """
        爬取公告列表

        Args:
            max_pages: 最大页数，None 表示全部
            start_page: 起始页码
        """
        logger.info("开始爬取公告列表...")
        self.announcement_list = []

        # 用于存储拦截数据的列表
        intercepted_data = []
        list_done = asyncio.Event()

        async def on_response(response):
            url = response.url
            if NOTE_LIST_API in url:
                try:
                    body = await response.text()
                    data = json.loads(body)
                    if data.get("successful"):
                        rv = data.get("resultValue", {})
                        note_list = rv.get("noteList", [])
                        total = rv.get("count", 0)
                        if note_list:
                            intercepted_data.append({
                                "items": note_list,
                                "total": total,
                                "page": len(intercepted_data) + 1,
                            })
                            logger.info(
                                f"第{len(intercepted_data)}页: {len(note_list)}条, "
                                f"总计{total}条"
                            )
                        list_done.set()
                except Exception as e:
                    logger.debug(f"拦截响应出错: {e}")

        self.page.on("response", on_response)

        try:
            # 先访问列表页首页
            list_url = (
                f"{PORTAL_URL}#/list/list-spe/"
                f"2018032600000014_5_{LIST_MENU_ID}/old/22"
            )
            await self.page.goto(list_url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(5)
            await list_done.wait()
            list_done.clear()

            # 获取总页数
            total_count = intercepted_data[0]["total"] if intercepted_data else 0
            total_pages = (total_count + PAGE_SIZE - 1) // PAGE_SIZE if total_count else 1

            if max_pages:
                total_pages = min(total_pages, max_pages)

            logger.info(f"总共 {total_count} 条公告，{total_pages} 页，计划爬取 {total_pages} 页")

            # 逐页翻页
            for page_num in range(2, total_pages + 1):
                logger.info(f"正在翻到第 {page_num}/{total_pages} 页...")
                
                # 先滚动到底部确保分页组件可见
                await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await asyncio.sleep(1)
                
                await self._go_to_page(page_num)
                await asyncio.sleep(REQUEST_DELAY + 1)

                try:
                    await asyncio.wait_for(list_done.wait(), timeout=30)
                    list_done.clear()
                except asyncio.TimeoutError:
                    logger.warning(f"第 {page_num} 页数据加载超时，尝试重试...")
                    await self._go_to_page(page_num)
                    await asyncio.sleep(REQUEST_DELAY + 3)
                    try:
                        await asyncio.wait_for(list_done.wait(), timeout=30)
                        list_done.clear()
                    except asyncio.TimeoutError:
                        logger.error(f"第 {page_num} 页数据加载失败，跳过")
                        continue

            # 合并所有数据
            all_items = []
            for batch in intercepted_data:
                all_items.extend(batch["items"])

            self.announcement_list = all_items
            logger.info(f"公告列表爬取完成，共 {len(all_items)} 条")

            # 保存原始数据
            save_json(
                {"total": total_count, "items": all_items, "fetch_time": datetime.now().isoformat()},
                os.path.join(ANNOUNCEMENTS_DIR, "announcement_list.json"),
            )

        finally:
            self.page.remove_listener("response", on_response)

        return self.announcement_list

    async def _go_to_page(self, page_num):
        """翻到指定页码"""
        try:
            # 先滚动到底部让分页组件可见
            await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(1)

            # 尝试点击目标页码按钮
            btn = self.page.locator(f'button.btn-page:has-text("{page_num}")')
            if await btn.count() > 0:
                # 确认找到的是数字按钮（排除 ">" 和 "»" ）
                text = await btn.first.text_content()
                if text.strip().isdigit():
                    await btn.first.click()
                    return

            # 页码不在当前显示范围，点击 ">" (下一页) 按钮
            # ">" 按钮也是 button.btn-page，但文字是 ">"
            next_btn = self.page.locator('button.btn-page:has-text(">")')
            count = await next_btn.count()
            if count > 0:
                # 可能有多个，取最后一个（最接近页码的那个）
                await next_btn.last.click()
                await asyncio.sleep(1.5)
                # 重试：现在目标页码应该可见了
                return await self._go_to_page(page_num)

            logger.warning(f"无法找到翻页按钮: page={page_num}")
        except Exception as e:
            logger.warning(f"翻页失败: {e}")

    async def fetch_and_download(self, item, download_files=True):
        """
        获取公告详情并下载附件（单次导航）

        Args:
            item: 公告列表项
            download_files: 是否下载附件

        Returns:
            tuple: (detail_data, download_path)
        """
        notice_id = item.get("noticeId") or item.get("id")
        first_page_doc_id = item.get("firstPageDocId")
        doc_type = item.get("doctype", "doci-bid")
        title = item.get("title", "N/A")
        code = item.get("code", "N/A")

        detail_url = (
            f"{PORTAL_URL}#/doc/{doc_type}/"
            f"{notice_id}_{LIST_MENU_ID}_{first_page_doc_id}/old"
        )

        detail_data = {"notice": {}, "fileFlag": "0"}
        download_path = None

        try:
            # 记录导航前的h1内容，用于判断SPA是否完成更新
            old_h1 = await self.page.evaluate(
                "() => { const h1 = document.querySelector('h1'); return h1 ? h1.textContent.trim() : ''; }"
            )

            # 导航到详情页
            await self.page.goto(detail_url, wait_until="domcontentloaded", timeout=60000)

            # SPA：等待页面内容真正更新
            # 策略：等待h1元素出现且内容与之前不同（或等待超时）
            escaped_old_h1 = old_h1.replace("'", "\\'")
            try:
                await self.page.wait_for_function(
                    f"""
                    () => {{
                        const h1 = document.querySelector('h1');
                        if (!h1) return false;
                        const text = h1.textContent.trim();
                        return text.length > 0 && text !== '{escaped_old_h1}';
                    }}
                    """,
                    timeout=20000,
                )
            except Exception:
                # 如果等待超时，再等2秒
                logger.debug(f"等待h1更新超时: {notice_id}")
                await asyncio.sleep(2)

            # 再短暂等待确保数据完全渲染
            await asyncio.sleep(1)

            # 从DOM提取数据
            notice = await self._extract_detail_from_dom()
            extracted_title = notice.get('TITLE', '')

            detail_data = {
                "notice": notice,
                "fileFlag": "1" if notice else "0",
                "fetch_time": datetime.now().isoformat(),
                "url": detail_url,
            }

            if extracted_title:
                logger.info(f"获取公告详情: {extracted_title}")
            else:
                logger.warning(f"未能提取标题: {notice_id}")

            # 下载附件
            if download_files and notice.get('HAS_DOWNLOAD') == '1':
                download_path = await self._do_download(code, title)

        except Exception as e:
            logger.error(f"处理详情失败 ({notice_id}): {e}")
            detail_data = {
                "notice": {},
                "fileFlag": "0",
                "fetch_time": datetime.now().isoformat(),
                "url": detail_url,
                "error": str(e),
            }

        return detail_data, download_path

    async def _do_download(self, code, title):
        """在当前页面执行文件下载"""
        try:
            # 查找下载链接
            download_btn = self.page.locator('a:has-text("下载公告文件")')
            if await download_btn.count() == 0:
                download_btn = self.page.locator('a:has-text("下载")')

            if await download_btn.count() == 0:
                logger.warning(f"未找到下载按钮: {title}")
                return None

            # 等待下载事件
            try:
                async with self.page.expect_download(timeout=DOWNLOAD_TIMEOUT * 1000) as download_info:
                    await download_btn.first.click()

                download = await download_info.value
                filename = download.suggested_filename or f"{code}_{title}.zip"

                safe_filename = sanitize_filename(filename)
                safe_title = sanitize_filename(title)
                notice_dir = os.path.join(FILES_DIR, f"{code}_{safe_title}")
                os.makedirs(notice_dir, exist_ok=True)
                save_path = os.path.join(notice_dir, safe_filename)

                await download.save_as(save_path)
                logger.info(f"文件下载成功: {save_path}")

                self.downloaded_files.append({
                    "title": title,
                    "code": code,
                    "file_path": save_path,
                    "filename": safe_filename,
                    "download_time": datetime.now().isoformat(),
                })

                return save_path

            except Exception as e:
                logger.warning(f"下载失败 ({title}): {e}")
                return None

        except Exception as e:
            logger.error(f"下载出错 ({title}): {e}")
            return None

    async def _extract_detail_from_dom(self):
        """从渲染后的DOM中提取公告详情"""
        try:
            # 使用JS在页面中提取数据
            notice = await self.page.evaluate("""
                () => {
                    const result = {};

                    // 提取标题
                    const h1 = document.querySelector('h1');
                    if (h1) result.TITLE = h1.textContent.trim();

                    // 提取所有表格行
                    const rows = document.querySelectorAll('table tr');
                    const keyMap = {
                        '采购项目状态': 'PURPRJ_STATUS_NAME',
                        '采购项目编号': 'PURPRJ_CODE',
                        '采购项目名称': 'PURPRJ_NAME',
                        '采购类型': 'PUR_TYPE_NAME',
                        '招标文件获取截止时间': 'BIDBOOK_BUY_END_TIME',
                        '开标（截标）时间': 'OPENBID_TIME',
                        '供应商提出澄清问题截止时间': 'CLARIFICATION_PROBLEM_END_TIME',
                        '开标地点': 'OPENBID_ADDR',
                        '招标人': 'BID_ORG',
                        '招标代理机构': 'BID_AGT',
                        '招标代理机构地址': 'BID_AGT_ADDR',
                        '招标代理机构邮编': 'BID_AGT_ADDR_ZIP_CODE',
                        '联系人': 'CONTACT',
                        '联系电话': 'TEL',
                        '传真': 'TAX',
                        '电子邮箱': 'E_MAIL',
                        '项目介绍': 'PRJ_INTRODUCE',
                    };

                    rows.forEach(row => {
                        const cells = row.querySelectorAll('td');
                        if (cells.length >= 2) {
                            const key = cells[0].textContent.trim();
                            const val = cells[1].textContent.trim();
                            if (keyMap[key]) {
                                result[keyMap[key]] = val;
                            } else if (key && val) {
                                result[key] = val;
                            }
                        }
                        if (cells.length >= 4) {
                            const key1 = cells[0].textContent.trim();
                            const val1 = cells[1].textContent.trim();
                            const key2 = cells[2].textContent.trim();
                            const val2 = cells[3].textContent.trim();
                            if (keyMap[key1]) result[keyMap[key1]] = val1;
                            else if (key1 && val1) result[key1] = val1;
                            if (keyMap[key2]) result[keyMap[key2]] = val2;
                            else if (key2 && val2) result[key2] = val2;
                        }
                    });

                    // 提取公告类型标签
                    const h4s = document.querySelectorAll('h4');
                    h4s.forEach(h4 => {
                        const text = h4.textContent.trim();
                        if (text.includes('招标公告') || text.includes('变更公告') ||
                            text.includes('采购公告') || text.includes('中标公告')) {
                            result.NOTICE_TYPE_NAME = text;
                        }
                    });

                    // 提取发布日期
                    const dateEl = document.querySelector('h4:last-of-type');
                    if (dateEl) {
                        const dateMatch = dateEl.textContent.match(/(\\d{4}-\\d{2}-\\d{2})/);
                        if (dateMatch) result.PUB_TIME = dateMatch[1];
                    }

                    // 提取公告文件下载链接
                    const downloadLinks = document.querySelectorAll('a');
                    downloadLinks.forEach(a => {
                        if (a.textContent.includes('下载公告文件')) {
                            result.HAS_DOWNLOAD = '1';
                        }
                    });

                    return result;
                }
            """)

            return notice
        except Exception as e:
            logger.debug(f"DOM提取失败: {e}")
            return {}

    async def download_announcement_file(self, notice_info, save_dir=FILES_DIR):
        """
        下载公告附件文件

        Args:
            notice_info: 公告信息 (dict, 包含 title, code, noticeId, firstPageDocId, doctype)
            save_dir: 保存目录

        Returns:
            str: 下载文件的路径，失败返回 None
        """
        title = notice_info.get("title", "unknown")
        code = notice_info.get("code", "unknown")
        notice_id = notice_info.get("noticeId") or notice_info.get("id")
        first_page_doc_id = notice_info.get("firstPageDocId")
        doc_type = notice_info.get("doctype", "doci-bid")

        # 构建详情页URL
        detail_url = (
            f"{PORTAL_URL}#/doc/{doc_type}/"
            f"{notice_id}_{LIST_MENU_ID}_{first_page_doc_id}/old"
        )

        logger.info(f"正在访问详情页以下载文件: {title}")

        try:
            await self.page.goto(detail_url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(3)

            # 查找下载链接
            download_btn = self.page.locator('a:has-text("下载公告文件")')
            if await download_btn.count() == 0:
                download_btn = self.page.locator('a:has-text("下载")')
            if await download_btn.count() == 0:
                download_btn = self.page.locator('[class*="download"]')
            if await download_btn.count() == 0:
                logger.warning(f"未找到下载按钮: {title}")
                return None

            # 等待下载事件
            try:
                async with self.page.expect_download(timeout=DOWNLOAD_TIMEOUT * 1000) as download_info:
                    await download_btn.first.click()

                download = await download_info.value
                filename = download.suggested_filename or f"{code}_{title}.docx"

                # 清理文件名
                safe_filename = sanitize_filename(filename)
                safe_title = sanitize_filename(title)
                # 按公告分类保存
                notice_dir = os.path.join(save_dir, f"{code}_{safe_title}")
                os.makedirs(notice_dir, exist_ok=True)
                save_path = os.path.join(notice_dir, safe_filename)

                await download.save_as(save_path)
                logger.info(f"文件下载成功: {save_path}")

                self.downloaded_files.append({
                    "title": title,
                    "code": code,
                    "file_path": save_path,
                    "filename": safe_filename,
                    "download_time": datetime.now().isoformat(),
                })

                return save_path

            except Exception as e:
                logger.warning(f"下载文件失败 ({title}): {e}")
                return None

        except Exception as e:
            logger.error(f"访问详情页失败 ({title}): {e}")
            return None

    async def crawl_all(self, max_pages=MAX_PAGES, download_files=True):
        """
        执行完整爬取流程

        Args:
            max_pages: 最大爬取页数
            download_files: 是否下载附件

        Returns:
            dict: 爬取结果汇总
        """
        logger.info("=" * 60)
        logger.info("开始执行完整爬取流程")
        logger.info("=" * 60)

        # 初始化数据库
        init_db()

        # Step 1: 爬取公告列表
        await self.fetch_announcement_list(max_pages=max_pages)

        if not self.announcement_list:
            logger.warning("未获取到任何公告，请检查网络或网站状态")
            return {"error": "未获取到公告列表"}

        # 先批量插入公告列表基本信息到数据库
        for item in self.announcement_list:
            insert_announcement(item)

        # Step 2: 逐条爬取详情并下载
        total = len(self.announcement_list)
        success_count = 0
        fail_count = 0
        skip_count = 0

        for idx, item in enumerate(self.announcement_list):
            notice_id = item.get("noticeId") or item.get("id")
            title = item.get("title", "N/A")
            code = item.get("code", "N/A")

            logger.info(f"[{idx + 1}/{total}] 处理: {title} ({code})")

            # 检查是否已处理
            if self.progress.is_processed(notice_id):
                logger.info(f"  已处理，跳过")
                skip_count += 1
                continue

            try:
                # 一次导航获取详情并下载文件
                detail, download_path = await self.fetch_and_download(
                    item, download_files=download_files
                )

                # 保存详情到JSON文件（备份）
                notice = detail.get("notice", {})
                if notice:
                    save_json(
                        detail,
                        os.path.join(
                            ANNOUNCEMENTS_DIR,
                            f"{sanitize_filename(code)}_{sanitize_filename(title)}.json",
                        ),
                    )

                    # 生成可读文本
                    text_content = format_notice_info(notice)
                    text_path = os.path.join(
                        ANNOUNCEMENTS_DIR,
                        f"{sanitize_filename(code)}_{sanitize_filename(title)}.txt",
                    )
                    with open(text_path, "w", encoding="utf-8") as f:
                        f.write(text_content)

                # 更新数据库中的详情信息
                insert_announcement(item, notice_data=notice)

                # 记录文件下载
                if download_path:
                    update_file_downloaded(notice_id, download_path)
                    # 记录文件信息
                    file_size = os.path.getsize(download_path) if os.path.exists(download_path) else 0
                    insert_file_record(
                        notice_id,
                        os.path.basename(download_path),
                        download_path,
                        os.path.splitext(download_path)[1],
                        file_size,
                    )

                self.progress.mark_processed(notice_id)
                success_count += 1

            except Exception as e:
                logger.error(f"  处理失败: {e}")
                fail_count += 1

            # 延迟，避免请求过快
            await asyncio.sleep(REQUEST_DELAY)

        # 汇总结果
        result = {
            "total_announcements": total,
            "success": success_count,
            "failed": fail_count,
            "skipped": skip_count,
            "downloaded_files": len(self.downloaded_files),
            "files": self.downloaded_files,
            "finish_time": datetime.now().isoformat(),
        }

        # 保存结果汇总
        save_json(result, os.path.join(OUTPUT_DIR, "crawl_summary.json"))

        # 保存下载文件列表
        save_json(
            self.downloaded_files,
            os.path.join(OUTPUT_DIR, "downloaded_files.json"),
        )

        logger.info("=" * 60)
        logger.info(f"爬取完成！成功: {success_count}, 失败: {fail_count}, 跳过: {skip_count}")
        logger.info(f"下载文件数: {len(self.downloaded_files)}")
        logger.info("=" * 60)

        return result
