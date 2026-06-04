#!/usr/bin/env python3
"""
SGCC ECP 招标公告爬虫 - Web管理界面

Flask Web应用，用于浏览、搜索和分析招标公告。
"""
import os
import sys
import json
import logging
import asyncio
import tempfile
import shutil
import subprocess
import signal
from datetime import datetime
from pathlib import Path

# 确保项目根目录在 path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, render_template, request, jsonify, redirect, url_for, send_file, send_from_directory
from sgcc_scraper.db import (
    init_db, get_all_announcements, get_announcement_detail,
    search_announcements, get_tech_innovation_stats,
    get_stats_by_type, get_stats_by_org, insert_analysis,
    update_analysis_result, get_db,
    toggle_favorite, is_favorited, get_favorites, batch_check_favorites,
    get_crawler_logs, get_crawler_runs, get_crawler_log_summary,
)
from sgcc_scraper.parser import AnnouncementParser
from sgcc_scraper.analyzer import DeepSeekAnalyzer
from sgcc_scraper.bid_advisor import run_full_analysis, analyze_announcement_enhanced
from sgcc_scraper.utils import sanitize_filename

logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

# 注册自定义模板过滤器
@app.template_filter('fromjson')
def fromjson_filter(value):
    """Jinja2 filter: parse JSON string"""
    import json
    if not value:
        return []
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return []

# 初始化数据库
init_db()

# 解析器和分析器
parser = AnnouncementParser()
analyzer = DeepSeekAnalyzer()

# 文件提取缓存目录
EXTRACT_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "extracted")
os.makedirs(EXTRACT_CACHE_DIR, exist_ok=True)


@app.route("/")
def index():
    """首页 - 公告列表"""
    page = request.args.get("page", 1, type=int)
    tech_only = request.args.get("tech_only", "0") == "1"
    keyword = request.args.get("keyword", "").strip()

    announcements, total = get_all_announcements(
        page=page, per_page=20, tech_only=tech_only, keyword=keyword or None
    )

    stats = get_tech_innovation_stats()

    total_pages = (total + 19) // 20

    return render_template(
        "index.html",
        announcements=announcements,
        stats=stats,
        page=page,
        total_pages=total_pages,
        total=total,
        tech_only=tech_only,
        keyword=keyword,
    )


@app.route("/detail/<notice_id>")
def detail(notice_id):
    """公告详情页"""
    detail_data = get_announcement_detail(notice_id)

    if not detail_data:
        return "公告不存在", 404

    return render_template("detail.html", ann=detail_data)


@app.route("/api/analyze/<notice_id>", methods=["POST"])
def api_analyze(notice_id):
    """API: 分析公告"""
    detail_data = get_announcement_detail(notice_id)
    if not detail_data:
        return jsonify({"error": "公告不存在"}), 404

    # 提取文件文本
    file_texts = []
    if detail_data.get("files"):
        for f in detail_data["files"]:
            if f.get("extracted_text"):
                file_texts.append(f["extracted_text"])
            elif f.get("file_path") and os.path.exists(f["file_path"]):
                result = parser.parse_file(f["file_path"])
                if result:
                    text = result.get("text_preview", "")
                    if len(text) > 500:
                        text = result.get("text_preview", "")[:500]
                    file_texts.append(text)

    # 调用分析
    notice_info = {
        "title": detail_data.get("title", ""),
        "code": detail_data.get("code", ""),
        "purprj_name": detail_data.get("purprj_name", ""),
        "bid_org": detail_data.get("bid_org", ""),
        "bid_agt": detail_data.get("bid_agt", ""),
        "notice_type_name": detail_data.get("notice_type_name", ""),
        "pur_type_name": detail_data.get("pur_type_name", ""),
        "openbid_time": detail_data.get("openbid_time", ""),
        "bidbook_buy_end_time": detail_data.get("bidbook_buy_end_time", ""),
        "prj_introduce": detail_data.get("prj_introduce", ""),
        "contact": detail_data.get("contact", ""),
        "tel": detail_data.get("tel", ""),
        "email": detail_data.get("email", ""),
    }

    analysis = analyzer.analyze_announcement(notice_info, file_texts)

    # 存入数据库
    insert_analysis(notice_id, analysis)
    update_analysis_result(notice_id, analysis)

    return jsonify(analysis)


@app.route("/api/files/<notice_id>/extract", methods=["POST"])
def api_extract_files(notice_id):
    """API: 提取文件文本"""
    detail_data = get_announcement_detail(notice_id)
    if not detail_data:
        return jsonify({"error": "公告不存在"}), 404

    results = []
    if detail_data.get("files"):
        for f in detail_data["files"]:
            if f.get("file_path") and os.path.exists(f["file_path"]):
                result = parser.parse_file(f["file_path"])
                if result:
                    results.append({
                        "filename": f["file_name"],
                        "text_length": result["text_length"],
                        "preview": result["text_preview"][:1000],
                    })

    return jsonify({"files": results, "count": len(results)})


@app.route("/search")
def search():
    """搜索页"""
    keyword = request.args.get("q", "").strip()
    if not keyword:
        return redirect(url_for("index"))

    page = request.args.get("page", 1, type=int)
    announcements, total = search_announcements(keyword, page=page)
    total_pages = (total + 19) // 20 if total > 0 else 1
    stats = get_tech_innovation_stats()

    return render_template(
        "index.html",
        announcements=announcements,
        stats=stats,
        page=page,
        total_pages=total_pages,
        total=total,
        tech_only=False,
        keyword=keyword,
    )


@app.route("/stats")
def stats():
    """统计页"""
    general_stats = get_tech_innovation_stats()
    type_stats = get_stats_by_type()
    org_stats = get_stats_by_org()
    return render_template(
        "stats.html",
        general_stats=general_stats,
        type_stats=type_stats,
        org_stats=org_stats,
    )


@app.route("/crawler-logs")
def crawler_logs():
    """爬虫日志页"""
    import json as _json
    run_id = request.args.get("run_id", "")
    page = request.args.get("page", 1, type=int)
    per_page = 50
    offset = (page - 1) * per_page

    runs = get_crawler_runs(limit=20)
    logs, total = get_crawler_logs(run_id=run_id or None, limit=per_page, offset=offset)
    summary = get_crawler_log_summary()

    # Pre-parse sample_data JSON for the template
    for l in logs:
        l["_samples"] = []
        if l.get("sample_data"):
            try:
                l["_samples"] = _json.loads(l["sample_data"])
            except:
                pass

    return render_template(
        "crawler_logs.html",
        runs=runs,
        logs=logs,
        total=total,
        page=page,
        per_page=per_page,
        summary=summary,
        selected_run=run_id,
    )


@app.route("/bid-helper")
def bid_helper():
    """投标助手页 - 展示所有科技创新项目及投标建议"""
    conn = get_db()
    rows = conn.execute("""
        SELECT a.*, r.tech_field, r.tech_score, r.bid_recommendation,
               r.tech_requirements, r.tech_spec, r.eligibility_requirements,
               r.key_points, r.risk_warning, r.suggested_approach, r.full_analysis
        FROM announcements a
        LEFT JOIN analysis_results r ON a.notice_id = r.notice_id
        WHERE a.is_tech_innovation = 1
        ORDER BY a.notice_publish_time DESC
    """).fetchall()
    conn.close()

    tech_projects = [dict(r) for r in rows]
    stats = get_tech_innovation_stats()

    return render_template(
        "bid_helper.html",
        projects=tech_projects,
        stats=stats,
    )


@app.route("/bid-advisor")
def bid_advisor():
    """投标顾问页 - 显示已分析的分包推荐"""
    notice_id = request.args.get("notice_id", "")
    action = request.args.get("action", "")

    # 如果指定了公告ID，运行深度分析
    if notice_id and action == "analyze":
        return redirect(url_for("bid_advisor_analyze", notice_id=notice_id))

    # 列出所有公告（默认按时间倒序，支持搜索）
    search = request.args.get("search", "")
    conn = get_db()
    if search:
        all_notices = conn.execute("""
            SELECT notice_id, title, code, bid_org, site_name, is_tech_innovation,
                   notice_publish_time
            FROM announcements
            WHERE title LIKE ? OR code LIKE ? OR bid_org LIKE ?
            ORDER BY notice_publish_time DESC LIMIT 100
        """, (f"%{search}%", f"%{search}%", f"%{search}%")).fetchall()
    else:
        all_notices = conn.execute("""
            SELECT notice_id, title, code, bid_org, site_name, is_tech_innovation,
                   notice_publish_time
            FROM announcements
            ORDER BY notice_publish_time DESC LIMIT 100
        """).fetchall()
    conn.close()

    return render_template(
        "bid_advisor.html",
        notices=[dict(r) for r in all_notices],
        selected_notice_id=notice_id,
        analysis_result=None,
        search=search,
    )


@app.route("/bid-advisor/<notice_id>")
def bid_advisor_analyze(notice_id):
    """显示公告详情页（分析通过AJAX异步触发，有缓存则直接显示）"""
    detail = get_announcement_detail(notice_id)
    if not detail:
        return "公告不存在", 404

    # 检查是否有缓存的分析结果
    import json as _json
    cache_file = os.path.join(EXTRACT_CACHE_DIR, notice_id, "_bid_analysis.json")
    cached_result = None
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_result = _json.load(f)
        except Exception:
            pass

    # 列出侧边栏（全部公告）
    conn = get_db()
    all_notices = conn.execute("""
        SELECT notice_id, title, code, bid_org, site_name, is_tech_innovation,
               notice_publish_time
        FROM announcements
        ORDER BY notice_publish_time DESC LIMIT 200
    """).fetchall()
    conn.close()

    return render_template(
        "bid_advisor.html",
        notices=[dict(r) for r in all_notices],
        selected_notice_id=notice_id,
        analysis_result=cached_result,
        notice_info=detail,
    )


@app.route("/api/bid-advisor/analyze/<notice_id>", methods=["POST"])
def api_bid_advisor_analyze(notice_id):
    """API: 触发深度分析"""
    import json as _json, re as _re
    detail = get_announcement_detail(notice_id)
    if not detail:
        return jsonify({"error": "公告不存在"}), 404

    file_contents = []
    cache_dir = os.path.join(EXTRACT_CACHE_DIR, notice_id)
    if os.path.exists(cache_dir):
        for fn in sorted(os.listdir(cache_dir)):
            if fn.endswith(".html") and not fn.startswith("_"):
                fpath = os.path.join(cache_dir, fn)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        html = f.read()
                    text = _re.sub(r'<[^>]+>', ' ', html)
                    text = _re.sub(r'\s+', ' ', text).strip()
                    if len(text) > 100:
                        file_contents.append(text)
                except Exception:
                    pass

    if not file_contents and detail.get("files"):
        for f in detail["files"]:
            fp = f.get("file_path", "")
            if fp and os.path.exists(fp):
                try:
                    inner = parser._extract_and_render_all(fp)
                    for item in inner:
                        text = _re.sub(r'<[^>]+>', ' ', item.get("html", ""))
                        text = _re.sub(r'\s+', ' ', text).strip()
                        if len(text) > 100:
                            file_contents.append(text)
                except Exception:
                    pass

    logger.info(f"🔍 深度分析: {notice_id}, 文件片段: {len(file_contents)}")

    result = run_full_analysis(detail, file_contents)

    # 缓存结果
    os.makedirs(cache_dir, exist_ok=True)
    cache_file = os.path.join(cache_dir, "_bid_analysis.json")
    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            _json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    # 同时更新DB中的分析标记
    try:
        from sgcc_scraper.db import get_db as _get_db
        conn = _get_db()
        conn.execute("UPDATE announcements SET is_tech_innovation=1, file_analyzed=1 WHERE notice_id=?", (notice_id,))
        conn.commit()
        conn.close()
    except Exception:
        pass

    return jsonify(result)


@app.route("/download/<notice_id>")
def download_file(notice_id):
    """下载公告附件"""
    detail = get_announcement_detail(notice_id)
    if not detail or not detail.get("files"):
        return "文件不存在", 404

    # 找到第一个文件
    file_info = detail["files"][0]
    file_path = file_info.get("file_path")
    if not file_path or not os.path.exists(file_path):
        return "文件路径无效", 404

    return send_file(file_path, as_attachment=True, download_name=file_info.get("file_name", "download.zip"))


@app.route("/view-file/<notice_id>")
def view_file_content(notice_id):
    """查看解压后的文件内容（支持Word/Excel格式化预览）"""
    detail = get_announcement_detail(notice_id)
    if not detail:
        return "公告不存在", 404

    notice_info = {
        "title": detail.get("title", ""),
        "code": detail.get("code", ""),
        "bid_org": detail.get("bid_org", ""),
    }

    cache_dir = os.path.join(EXTRACT_CACHE_DIR, notice_id)
    rendered_files = []

    # 检查缓存（仅当缓存文件数≥1且无"渲染失败"标记时使用）
    cache_valid = False
    if os.path.exists(cache_dir):
        cached = []
        for fn in sorted(os.listdir(cache_dir)):
            fpath = os.path.join(cache_dir, fn)
            if fn.endswith(".html"):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        html = f.read()
                    # 跳过包含错误标记的缓存（之前渲染失败的）
                    if "渲染失败" in html or "openpyxl does not support" in html:
                        os.unlink(fpath)  # 删除错误缓存
                        logger.info(f"  删除错误缓存: {fn}")
                        continue
                    cached.append({"name": fn.replace(".html", ""), "html": html})
                except Exception:
                    pass
        if cached:
            rendered_files = cached
            cache_valid = True

    # 如果缓存无效，提取并渲染
    if not cache_valid and detail.get("files"):
        os.makedirs(cache_dir, exist_ok=True)

        for f in detail["files"]:
            file_path = f.get("file_path", "")
            if not file_path or not os.path.exists(file_path):
                continue

            logger.info(f"正在渲染文件: {file_path}")
            try:
                # 解压ZIP，逐个渲染内部文件
                inner_files = parser._extract_and_render_all(file_path)
                for inner in inner_files:
                    safe_name = sanitize_filename(inner["name"])
                    html_path = os.path.join(cache_dir, f"{safe_name}.html")
                    with open(html_path, "w", encoding="utf-8") as hf:
                        hf.write(inner["html"])
                    rendered_files.append({
                        "name": inner["name"],
                        "html": inner["html"],
                    })
                    logger.info(f"  渲染完成: {inner['name']} ({len(inner['html'])} 字符)")
            except Exception as e:
                logger.error(f"渲染失败: {f['file_name']}: {e}")

    return render_template(
        "file_view.html",
        notice=notice_info,
        notice_id=notice_id,
        files=rendered_files,
        analysis=detail.get("analysis"),
    )


@app.route("/api/stats")
def api_stats():
    """API: 统计数据"""
    return jsonify(get_tech_innovation_stats())


# ---- 收藏功能 ----

@app.route("/api/favorite/<notice_id>", methods=["POST"])
def api_toggle_favorite(notice_id):
    """切换收藏"""
    favorited = toggle_favorite(notice_id)
    return jsonify({"ok": True, "favorited": favorited})


@app.route("/api/favorite/<notice_id>", methods=["GET"])
def api_check_favorite(notice_id):
    """检查收藏状态"""
    return jsonify({"favorited": is_favorited(notice_id)})


@app.route("/favorites")
def favorites_page():
    """收藏列表页"""
    page = request.args.get("page", 1, type=int)
    items, total = get_favorites(page=page)
    total_pages = (total + 19) // 20 if total > 0 else 1
    stats = get_tech_innovation_stats()
    return render_template("index.html", announcements=items, stats=stats,
                          page=page, total_pages=total_pages, total=total,
                          tech_only=False, keyword="", favorites_mode=True)


# ---- 爬虫状态与手动触发 ----

CRAWLER_PID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "crawler.pid")
CRAWLER_STATUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "crawler_status.json")
CRAWLER_LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "crawler_run.log")


def _get_crawler_status():
    """获取爬虫运行状态"""
    status = {
        "running": False,
        "pid": None,
        "last_run": None,
        "last_result": None,
        "progress": None,
        "log_tail": [],
    }

    # 检查PID文件
    if os.path.exists(CRAWLER_PID_FILE):
        try:
            with open(CRAWLER_PID_FILE) as f:
                pid = int(f.read().strip())
            # 检查进程是否存活
            os.kill(pid, 0)
            status["running"] = True
            status["pid"] = pid
        except (OSError, ValueError):
            os.remove(CRAWLER_PID_FILE)

    # 读取状态文件
    if os.path.exists(CRAWLER_STATUS_FILE):
        try:
            with open(CRAWLER_STATUS_FILE) as f:
                saved = json.load(f)
            status["last_run"] = saved.get("last_run")
            status["last_result"] = saved.get("last_result")
            status["progress"] = saved.get("progress")
        except Exception:
            pass

    # 读取最近日志
    if os.path.exists(CRAWLER_LOG_FILE):
        try:
            with open(CRAWLER_LOG_FILE) as f:
                lines = f.readlines()
            status["log_tail"] = [l.strip() for l in lines[-15:]]
        except Exception:
            pass

    return status


@app.route("/api/crawler/status")
def api_crawler_status():
    """API: 爬虫运行状态"""
    return jsonify(_get_crawler_status())


@app.route("/api/crawler/start", methods=["POST"])
def api_crawler_start():
    """API: 手动触发爬虫"""
    status = _get_crawler_status()
    if status["running"]:
        return jsonify({"ok": False, "message": "爬虫已在运行中", "status": status})

    # 获取参数
    data = request.get_json(silent=True) or {}
    pages = data.get("pages", 5)

    try:
        pages = int(pages)
        pages = max(1, min(pages, 50))  # 限制1-50页
    except (ValueError, TypeError):
        pages = 5

    # 启动爬虫子进程
    project_dir = os.path.dirname(os.path.abspath(__file__))
    monitor_script = os.path.join(project_dir, "monitor.py")
    python_cmd = [
        "/home/dell/anaconda3/bin/conda", "run", "-p", "/home/dell/anaconda3",
        "--no-capture-output", "python", monitor_script,
        "--once", "--pages", str(pages),
    ]

    try:
        # 写入初始状态
        with open(CRAWLER_STATUS_FILE, "w") as f:
            json.dump({
                "last_run": datetime.now().isoformat(),
                "progress": "正在启动...",
                "pages": pages,
            }, f)

        # 打开日志文件
        log_f = open(CRAWLER_LOG_FILE, "w")
        log_f.write(f"=== 手动触发爬取 {datetime.now().isoformat()} ===\n")
        log_f.write(f"页数: {pages}\n")

        proc = subprocess.Popen(
            python_cmd,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            cwd=project_dir,
        )

        # 写PID文件
        with open(CRAWLER_PID_FILE, "w") as f:
            f.write(str(proc.pid))

        logger.info(f"手动触发爬虫启动: PID={proc.pid}, pages={pages}")

        return jsonify({
            "ok": True,
            "message": f"爬虫已启动，正在爬取 {pages} 页",
            "pid": proc.pid,
            "pages": pages,
        })

    except Exception as e:
        logger.error(f"启动爬虫失败: {e}")
        return jsonify({"ok": False, "message": f"启动失败: {str(e)}"}), 500


@app.route("/api/crawler/stop", methods=["POST"])
def api_crawler_stop():
    """API: 停止爬虫"""
    status = _get_crawler_status()
    if not status["running"]:
        return jsonify({"ok": False, "message": "爬虫未在运行"})

    pid = status["pid"]
    try:
        os.kill(pid, signal.SIGTERM)
        # 清理
        if os.path.exists(CRAWLER_PID_FILE):
            os.remove(CRAWLER_PID_FILE)
        if os.path.exists(CRAWLER_STATUS_FILE):
            os.remove(CRAWLER_STATUS_FILE)
        logger.info(f"已停止爬虫 PID={pid}")
        return jsonify({"ok": True, "message": "爬虫已停止"})
    except Exception as e:
        return jsonify({"ok": False, "message": f"停止失败: {str(e)}"}), 500


def main():
    import argparse
    parser_arg = argparse.ArgumentParser(description="SGCC招标公告Web管理界面")
    parser_arg.add_argument("--host", default="0.0.0.0", help="监听地址")
    parser_arg.add_argument("--port", type=int, default=5000, help="监听端口")
    parser_arg.add_argument("--debug", action="store_true", help="调试模式")
    args = parser_arg.parse_args()

    print(f"启动Web服务: http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
