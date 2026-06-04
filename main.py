#!/usr/bin/env python3
"""
SGCC ECP 招标公告爬虫 - 主入口

用法:
    # 爬取前5页公告列表（不下载文件）
    python main.py --pages 5 --no-download

    # 爬取全部公告并下载文件
    python main.py --pages all

    # 爬取 + 下载 + 解析（完整流程）
    python main.py --full

    # 启动Web管理界面
    python main.py --web

    # 批量分析已下载的公告（使用DeepSeek）
    python main.py --analyze-all

    # 仅解析已下载的文件
    python main.py --parse-only
"""
import os
import sys
import asyncio
import argparse

# 确保项目根目录在 path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sgcc_scraper import SGCCScraper, AnnouncementParser, DeepSeekAnalyzer
from sgcc_scraper.config import FILES_DIR, OUTPUT_DIR
from sgcc_scraper.db import init_db, get_all_announcements, get_announcement_detail, insert_analysis, update_analysis_result
from sgcc_scraper.utils import setup_logging


async def run_scraper(max_pages=None, download_files=True, headless=True):
    """运行爬虫"""
    scraper = SGCCScraper(headless=headless)

    try:
        await scraper.start()
        result = await scraper.crawl_all(max_pages=max_pages, download_files=download_files)
        return result
    finally:
        await scraper.stop()


def run_parser():
    """运行文件解析"""
    parser = AnnouncementParser()
    results = parser.batch_parse(FILES_DIR)
    print(f"\n解析完成，共处理 {len(results)} 份文件")
    print(f"解读报告保存在: {os.path.join(OUTPUT_DIR, 'parsed', 'analysis_report.txt')}")
    return results


def run_web_server(host="0.0.0.0", port=5000, debug=False):
    """启动Web管理界面"""
    from web_server import app
    print(f"\n🌐 Web管理界面已启动: http://{host}:{port}")
    print(f"   按 Ctrl+C 停止服务\n")
    app.run(host=host, port=port, debug=debug)


def run_analyze_all():
    """批量分析所有已下载公告"""
    init_db()
    parser = AnnouncementParser()
    analyzer = DeepSeekAnalyzer()

    if not analyzer.is_available:
        print("⚠️  DeepSeek API Key 未设置！")
        print("   请设置环境变量 DEEPSEEK_API_KEY")
        print("   或创建文件 ~/.deepseek_api_key 写入API Key")
        print("   将使用关键词匹配进行回退分析...")
        print()

    announcements, total = get_all_announcements(page=1, per_page=10000)

    print(f"共 {total} 条公告，开始批量分析...")
    analyzed = 0
    tech_count = 0

    for ann in announcements:
        notice_id = ann["notice_id"]

        # 检查是否已分析
        if ann.get("file_analyzed"):
            continue

        # 获取文件文本
        file_texts = []
        detail = get_announcement_detail(notice_id)
        if detail and detail.get("files"):
            for f in detail["files"]:
                if f.get("file_path") and os.path.exists(f["file_path"]):
                    result = parser.parse_file(f["file_path"])
                    if result and result.get("text_preview"):
                        file_texts.append(result["text_preview"][:6000])

        # 构建公告信息
        notice_info = {
            "title": ann.get("title", ""),
            "code": ann.get("code", ""),
            "purprj_name": ann.get("purprj_name", ""),
            "bid_org": ann.get("bid_org", ""),
            "bid_agt": ann.get("bid_agt", ""),
            "notice_type_name": ann.get("notice_type_name", ""),
            "pur_type_name": ann.get("pur_type_name", ""),
            "openbid_time": ann.get("openbid_time", ""),
            "bidbook_buy_end_time": ann.get("bidbook_buy_end_time", ""),
            "prj_introduce": ann.get("prj_introduce", ""),
            "contact": ann.get("contact", ""),
            "tel": ann.get("tel", ""),
            "email": ann.get("email", ""),
        }

        analysis = analyzer.analyze_announcement(notice_info, file_texts)
        insert_analysis(notice_id, analysis)
        update_analysis_result(notice_id, analysis)

        analyzed += 1
        if analysis.get("is_tech_innovation"):
            tech_count += 1

        if analyzed % 10 == 0:
            print(f"  已分析: {analyzed}/{total}, 科技创新: {tech_count}")

    print(f"\n✅ 批量分析完成！")
    print(f"   分析总数: {analyzed}")
    print(f"   科技创新: {tech_count}")

    return analyzed, tech_count


def main():
    parser_arg = argparse.ArgumentParser(
        description="国网电子商务平台(ECP)-电工交易专区 招标公告爬虫"
    )
    parser_arg.add_argument(
        "--pages", type=str, default="15",
        help="爬取页数，默认为15页（约300条，覆盖约1周），使用 'all' 表示全部"
    )
    parser_arg.add_argument(
        "--no-download", action="store_true",
        help="不下载公告附件文件"
    )
    parser_arg.add_argument(
        "--parse-only", action="store_true",
        help="仅解析已下载的文件，不爬取"
    )
    parser_arg.add_argument(
        "--full", action="store_true",
        help="完整流程：爬取 + 下载 + 解析"
    )
    parser_arg.add_argument(
        "--web", action="store_true",
        help="启动Web管理界面"
    )
    parser_arg.add_argument(
        "--web-port", type=int, default=5000,
        help="Web服务端口 (默认: 5000)"
    )
    parser_arg.add_argument(
        "--analyze-all", action="store_true",
        help="批量分析所有已下载的公告（使用DeepSeek）"
    )
    parser_arg.add_argument(
        "--show-browser", action="store_true",
        help="显示浏览器窗口（非无头模式）"
    )
    parser_arg.add_argument(
        "--verbose", action="store_true",
        help="输出详细日志"
    )

    args = parser_arg.parse_args()

    # 设置日志
    log_level = "DEBUG" if args.verbose else "INFO"
    setup_logging(
        log_file=os.path.join(os.path.dirname(__file__), "crawler.log"),
        level=getattr(__import__("logging"), log_level),
    )

    # Web服务模式
    if args.web:
        print("=" * 50)
        print("启动Web管理界面")
        print("=" * 50)
        run_web_server(port=args.web_port)
        return

    # 批量分析模式
    if args.analyze_all:
        print("=" * 50)
        print("批量AI分析模式")
        print("=" * 50)
        run_analyze_all()
        return

    # 仅解析模式
    if args.parse_only:
        print("=" * 50)
        print("仅解析已下载的文件")
        print("=" * 50)
        run_parser()
        return

    # 确定页数
    if args.pages.lower() == "all":
        max_pages = None
    else:
        try:
            max_pages = int(args.pages)
        except ValueError:
            print(f"无效的页数: {args.pages}，使用默认值 3")
            max_pages = 3

    download_files = not args.no_download
    headless = not args.show_browser

    print("=" * 50)
    print("国网电子商务平台(ECP) 招标公告爬虫")
    print("=" * 50)
    print(f"爬取页数: {'全部' if max_pages is None else max_pages}")
    print(f"下载文件: {'是' if download_files else '否'}")
    print(f"无头模式: {'是' if headless else '否'}")
    print("=" * 50)
    print()

    # 运行爬虫
    result = asyncio.run(
        run_scraper(max_pages=max_pages, download_files=download_files, headless=headless)
    )

    if result.get("error"):
        print(f"爬取出错: {result['error']}")
        return

    print()
    print(f"爬取完成！")
    print(f"  总公告数: {result.get('total_announcements', 0)}")
    print(f"  成功处理: {result.get('success', 0)}")
    print(f"  失败: {result.get('failed', 0)}")
    print(f"  跳过: {result.get('skipped', 0)}")
    print(f"  下载文件: {result.get('downloaded_files', 0)}")
    print()

    # 如果使用完整流程，继续解析
    if args.full and result.get("downloaded_files", 0) > 0:
        print("开始解析下载的文件...")
        run_parser()

    print("全部任务完成！")


if __name__ == "__main__":
    main()


if __name__ == "__main__":
    main()
