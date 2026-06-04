"""
SGCC ECP 招标公告爬虫 - SQLite数据库模块
"""
import os
import sqlite3
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "sgcc_bids.db")


def get_db():
    """获取数据库连接"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """初始化数据库表"""
    conn = get_db()
    cursor = conn.cursor()

    cursor.executescript("""
        -- 公告主表
        CREATE TABLE IF NOT EXISTS announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            notice_id TEXT UNIQUE NOT NULL,
            site_key TEXT DEFAULT 'sgcc',
            site_name TEXT DEFAULT '国家电网电工交易专区',
            title TEXT,
            code TEXT,
            bid_org TEXT,
            bid_agt TEXT,
            notice_type TEXT,
            notice_type_name TEXT,
            doc_type TEXT,
            prj_status INTEGER,
            prj_status_name TEXT,
            notice_publish_time TEXT,
            openbid_time TEXT,
            openbid_addr TEXT,
            pur_type_name TEXT,
            purprj_name TEXT,
            contact TEXT,
            tel TEXT,
            email TEXT,
            bid_agt_addr TEXT,
            bid_agt_addr_zip_code TEXT,
            bidbook_buy_end_time TEXT,
            clarification_end_time TEXT,
            prj_introduce TEXT,
            publish_org_name TEXT,
            raw_data TEXT,
            file_downloaded INTEGER DEFAULT 0,
            file_path TEXT,
            file_analyzed INTEGER DEFAULT 0,
            is_tech_innovation INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at TEXT DEFAULT (datetime('now', 'localtime'))
        );

        -- DeepSeek分析结果表
        CREATE TABLE IF NOT EXISTS analysis_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            notice_id TEXT NOT NULL,
            is_tech_innovation INTEGER DEFAULT 0,
            tech_field TEXT,
            tech_score INTEGER,
            bid_recommendation TEXT,
            tech_requirements TEXT,
            tech_spec TEXT,
            eligibility_requirements TEXT,
            key_points TEXT,
            risk_warning TEXT,
            suggested_approach TEXT,
            full_analysis TEXT,
            raw_response TEXT,
            model_used TEXT,
            analyzed_at TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (notice_id) REFERENCES announcements(notice_id)
        );

        -- 公告文件表
        CREATE TABLE IF NOT EXISTS announcement_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            notice_id TEXT,
            file_name TEXT,
            file_path TEXT,
            file_type TEXT,
            file_size INTEGER,
            extracted_text TEXT,
            downloaded_at TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (notice_id) REFERENCES announcements(notice_id)
        );

        -- 创建索引
        CREATE INDEX IF NOT EXISTS idx_announcements_notice_id ON announcements(notice_id);
        CREATE INDEX IF NOT EXISTS idx_announcements_code ON announcements(code);
        CREATE INDEX IF NOT EXISTS idx_announcements_type ON announcements(notice_type_name);
        CREATE INDEX IF NOT EXISTS idx_announcements_tech ON announcements(is_tech_innovation);
        CREATE INDEX IF NOT EXISTS idx_announcements_site ON announcements(site_key);
        CREATE INDEX IF NOT EXISTS idx_analysis_notice_id ON analysis_results(notice_id);
        CREATE INDEX IF NOT EXISTS idx_files_notice_id ON announcement_files(notice_id);

        -- 收藏表
        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            notice_id TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (notice_id) REFERENCES announcements(notice_id),
            UNIQUE(notice_id)
        );
        CREATE INDEX IF NOT EXISTS idx_favorites_notice_id ON favorites(notice_id);

        -- 爬虫运行日志表
        CREATE TABLE IF NOT EXISTS crawler_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            platform_key TEXT NOT NULL,
            platform_name TEXT NOT NULL,
            strategy TEXT DEFAULT '',
            status TEXT DEFAULT 'success',
            items_found INTEGER DEFAULT 0,
            items_new INTEGER DEFAULT 0,
            error_msg TEXT DEFAULT '',
            error_traceback TEXT DEFAULT '',
            url TEXT DEFAULT '',
            selector_used TEXT DEFAULT '',
            page_title TEXT DEFAULT '',
            http_status INTEGER DEFAULT 0,
            sample_data TEXT DEFAULT '',
            detail_json TEXT DEFAULT '',
            started_at TEXT DEFAULT (datetime('now', 'localtime')),
            finished_at TEXT DEFAULT (datetime('now', 'localtime')),
            duration_ms INTEGER DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_crawler_logs_run ON crawler_logs(run_id);
        CREATE INDEX IF NOT EXISTS idx_crawler_logs_platform ON crawler_logs(platform_key);
        CREATE INDEX IF NOT EXISTS idx_crawler_logs_time ON crawler_logs(started_at);
    """)

    conn.commit()

    # 为旧数据库添加新列（如果不存在）
    try:
        cursor.execute("ALTER TABLE announcements ADD COLUMN site_key TEXT DEFAULT 'sgcc'")
    except:
        pass
    try:
        cursor.execute("ALTER TABLE announcements ADD COLUMN site_name TEXT DEFAULT '国家电网电工交易专区'")
    except:
        pass
    try:
        cursor.execute("ALTER TABLE announcements ADD COLUMN source_url TEXT DEFAULT ''")
    except:
        pass
    # 爬虫日志扩展列
    for col, col_type in [
        ("error_traceback", "TEXT DEFAULT ''"),
        ("url", "TEXT DEFAULT ''"),
        ("selector_used", "TEXT DEFAULT ''"),
        ("page_title", "TEXT DEFAULT ''"),
        ("http_status", "INTEGER DEFAULT 0"),
        ("sample_data", "TEXT DEFAULT ''"),
        ("detail_json", "TEXT DEFAULT ''"),
    ]:
        try:
            cursor.execute(f"ALTER TABLE crawler_logs ADD COLUMN {col} {col_type}")
        except:
            pass

    conn.close()
    logger.info("数据库初始化完成")


# ---- 公告操作 ----

def insert_announcement_simple(notice_id, title, code="", bid_org="", site_key="sgcc", site_name="国家电网", source_url=""):
    """简化版插入（用于外部爬虫引擎，只需要基本字段）"""
    conn = get_db()
    try:
        conn.execute("""
            INSERT OR IGNORE INTO announcements (
                site_key, site_name, notice_id, title, code, bid_org, source_url,
                notice_type_name, prj_status, prj_status_name,
                raw_data, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '招标公告', 1, '正在招标', '{}', datetime('now','localtime'))
        """, (site_key, site_name, str(notice_id), title, code, bid_org, source_url or ""))
        conn.commit()
    except Exception as e:
        logger.debug(f"简化插入失败: {e}")
    finally:
        conn.close()


def insert_announcement(item, notice_data=None, site_key="sgcc", site_name="国家电网电工交易专区"):
    """插入或更新公告记录"""
    conn = get_db()
    cursor = conn.cursor()

    notice_id = str(item.get("noticeId") or item.get("id"))
    raw_data = json.dumps(item, ensure_ascii=False)

    # 映射prj_status
    status_map = {1: "正在招标", 2: "已经截止", 3: "即将招标"}

    # 从notice_data补充详情
    notice = notice_data or {}
    title = notice.get("TITLE") or item.get("title", "")
    code = notice.get("PURPRJ_CODE") or item.get("code", "")
    bid_org = notice.get("BID_ORG") or item.get("bidOrg", "")
    bid_agt = notice.get("BID_AGT") or item.get("bidAgt", "")
    notice_type = notice.get("NOTICE_TYPE_NAME") or ""
    pur_type = notice.get("PUR_TYPE_NAME") or ""
    purprj_name = notice.get("PURPRJ_NAME") or item.get("purprjName", "")
    contact = notice.get("CONTACT") or ""
    tel = notice.get("TEL") or ""
    email = notice.get("E_MAIL") or ""
    bid_agt_addr = notice.get("BID_AGT_ADDR") or ""
    zip_code = notice.get("BID_AGT_ADDR_ZIP_CODE") or ""
    openbid_time = notice.get("OPENBID_TIME") or parse_openbid_time(item.get("openbidTime"))
    openbid_addr = notice.get("OPENBID_ADDR") or item.get("openbidAddr", "")
    buy_end = notice.get("BIDBOOK_BUY_END_TIME") or ""
    clarification = notice.get("CLARIFICATION_PROBLEM_END_TIME") or ""
    prj_intro = notice.get("PRJ_INTRODUCE") or ""
    pub_org = notice.get("PUBLISH_ORG_NAME") or item.get("publishOrgName", "")
    pub_time = notice.get("PUB_TIME") or item.get("noticePublishTime", "")
    prj_status = item.get("prjStatus", 0)
    prj_status_name = status_map.get(prj_status, "")

    try:
        cursor.execute("""
            INSERT INTO announcements (
                site_key, site_name,
                notice_id, title, code, bid_org, bid_agt,
                notice_type, notice_type_name, doc_type,
                prj_status, prj_status_name,
                notice_publish_time, openbid_time, openbid_addr,
                pur_type_name, purprj_name,
                contact, tel, email,
                bid_agt_addr, bid_agt_addr_zip_code,
                bidbook_buy_end_time, clarification_end_time,
                prj_introduce, publish_org_name,
                raw_data, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
            ON CONFLICT(notice_id) DO UPDATE SET
                site_key=excluded.site_key, site_name=excluded.site_name,
                title=excluded.title, code=excluded.code,
                bid_org=excluded.bid_org, bid_agt=excluded.bid_agt,
                notice_type_name=excluded.notice_type_name,
                openbid_time=excluded.openbid_time,
                openbid_addr=excluded.openbid_addr,
                pur_type_name=excluded.pur_type_name,
                contact=excluded.contact, tel=excluded.tel,
                email=excluded.email,
                bidbook_buy_end_time=excluded.bidbook_buy_end_time,
                prj_introduce=excluded.prj_introduce,
                raw_data=excluded.raw_data,
                updated_at=datetime('now', 'localtime')
        """, (
            site_key, site_name,
            notice_id, title, code, bid_org, bid_agt,
            notice_type, notice_type, item.get("doctype", ""),
            prj_status, prj_status_name,
            pub_time, openbid_time, openbid_addr,
            pur_type, purprj_name,
            contact, tel, email,
            bid_agt_addr, zip_code,
            buy_end, clarification,
            prj_intro, pub_org,
            raw_data,
        ))
        conn.commit()
        logger.debug(f"公告已入库: {notice_id} - {title}")
    except Exception as e:
        logger.error(f"插入公告失败: {e}")
    finally:
        conn.close()

    return notice_id


def update_file_downloaded(notice_id, file_path):
    """更新文件下载状态"""
    conn = get_db()
    conn.execute(
        "UPDATE announcements SET file_downloaded=1, file_path=?, updated_at=datetime('now','localtime') WHERE notice_id=?",
        (file_path, str(notice_id))
    )
    conn.commit()
    conn.close()


def update_analysis_result(notice_id, analysis):
    """更新分析结果"""
    conn = get_db()
    conn.execute(
        "UPDATE announcements SET file_analyzed=1, is_tech_innovation=?, updated_at=datetime('now','localtime') WHERE notice_id=?",
        (1 if analysis.get("is_tech_innovation") else 0, str(notice_id))
    )
    conn.commit()
    conn.close()


def insert_analysis(notice_id, analysis_data):
    """插入DeepSeek分析结果"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO analysis_results (
                notice_id, is_tech_innovation, tech_field, tech_score,
                bid_recommendation, tech_requirements, tech_spec,
                eligibility_requirements, key_points, risk_warning,
                suggested_approach, full_analysis, raw_response, model_used
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
        """, (
            str(notice_id),
            1 if analysis_data.get("is_tech_innovation") else 0,
            analysis_data.get("tech_field", ""),
            analysis_data.get("tech_score", 0),
            analysis_data.get("bid_recommendation", ""),
            analysis_data.get("tech_requirements", ""),
            analysis_data.get("tech_spec", ""),
            analysis_data.get("eligibility_requirements", ""),
            analysis_data.get("key_points", ""),
            analysis_data.get("risk_warning", ""),
            analysis_data.get("suggested_approach", ""),
            analysis_data.get("full_analysis", ""),
            analysis_data.get("raw_response", ""),
            analysis_data.get("model_used", "deepseek-v4"),
        ))
        conn.commit()
    except Exception as e:
        logger.error(f"插入分析结果失败: {e}")
    finally:
        conn.close()


def insert_file_record(notice_id, file_name, file_path, file_type, file_size, extracted_text=""):
    """插入文件记录"""
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO announcement_files (notice_id, file_name, file_path, file_type, file_size, extracted_text) VALUES (?, ?, ?, ?, ?, ?)",
            (str(notice_id), file_name, file_path, file_type, file_size, extracted_text)
        )
        conn.commit()
    except Exception as e:
        logger.error(f"插入文件记录失败: {e}")
    finally:
        conn.close()


# ---- 查询操作 ----

def get_all_announcements(page=1, per_page=20, tech_only=False, keyword=None):
    """分页查询公告列表"""
    conn = get_db()
    offset = (page - 1) * per_page

    where = "WHERE 1=1"
    params = []
    if tech_only:
        where += " AND is_tech_innovation=1"
    if keyword:
        where += " AND (title LIKE ? OR code LIKE ? OR purprj_name LIKE ? OR bid_org LIKE ?)"
        kw = f"%{keyword}%"
        params.extend([kw, kw, kw, kw])

    # 总数
    total = conn.execute(f"SELECT COUNT(*) FROM announcements {where}", params).fetchone()[0]

    # 列表
    rows = conn.execute(
        f"SELECT * FROM announcements {where} ORDER BY notice_publish_time DESC LIMIT ? OFFSET ?",
        params + [per_page, offset]
    ).fetchall()

    conn.close()
    return [dict(r) for r in rows], total


def get_announcement_detail(notice_id):
    """获取公告详情（含分析结果）"""
    conn = get_db()

    ann = conn.execute("SELECT * FROM announcements WHERE notice_id=?", (str(notice_id),)).fetchone()
    if not ann:
        conn.close()
        return None

    analysis = conn.execute(
        "SELECT * FROM analysis_results WHERE notice_id=? ORDER BY id DESC LIMIT 1",
        (str(notice_id),)
    ).fetchone()

    files = conn.execute(
        "SELECT * FROM announcement_files WHERE notice_id=?",
        (str(notice_id),)
    ).fetchall()

    conn.close()

    result = dict(ann)
    result["analysis"] = dict(analysis) if analysis else None
    result["files"] = [dict(f) for f in files]
    return result


def get_tech_innovation_stats():
    """获取科技创新统计"""
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) FROM announcements").fetchone()[0]
    tech_count = conn.execute("SELECT COUNT(*) FROM announcements WHERE is_tech_innovation=1").fetchone()[0]
    analyzed = conn.execute("SELECT COUNT(*) FROM announcements WHERE file_analyzed=1").fetchone()[0]
    downloaded = conn.execute("SELECT COUNT(*) FROM announcements WHERE file_downloaded=1").fetchone()[0]
    conn.close()
    return {
        "total": total,
        "tech_innovation": tech_count,
        "analyzed": analyzed,
        "downloaded": downloaded,
    }


def search_announcements(keyword, page=1, per_page=20):
    """搜索公告"""
    return get_all_announcements(page=page, per_page=per_page, keyword=keyword)


def get_stats_by_type():
    """按类型统计"""
    conn = get_db()
    rows = conn.execute(
        "SELECT notice_type_name, COUNT(*) as cnt FROM announcements GROUP BY notice_type_name ORDER BY cnt DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats_by_org():
    """按招标人统计"""
    conn = get_db()
    rows = conn.execute(
        "SELECT bid_org, COUNT(*) as cnt FROM announcements WHERE bid_org != '' GROUP BY bid_org ORDER BY cnt DESC LIMIT 20"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def parse_openbid_time(ts_ms):
    """转换毫秒时间戳"""
    if ts_ms and ts_ms > 0:
        try:
            from datetime import datetime
            return datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d %H:%M:%S")
        except:
            return ""
    return ""


# ---- 收藏操作 ----

def toggle_favorite(notice_id):
    """切换收藏状态，返回是否已收藏"""
    conn = get_db()
    existing = conn.execute("SELECT id FROM favorites WHERE notice_id=?", (str(notice_id),)).fetchone()
    if existing:
        conn.execute("DELETE FROM favorites WHERE notice_id=?", (str(notice_id),))
        conn.commit()
        conn.close()
        return False
    else:
        conn.execute("INSERT INTO favorites (notice_id) VALUES (?)", (str(notice_id),))
        conn.commit()
        conn.close()
        return True


def is_favorited(notice_id):
    """检查是否已收藏"""
    conn = get_db()
    row = conn.execute("SELECT id FROM favorites WHERE notice_id=?", (str(notice_id),)).fetchone()
    conn.close()
    return row is not None


def get_favorites(page=1, per_page=20):
    """获取收藏列表"""
    conn = get_db()
    offset = (page - 1) * per_page
    total = conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0]
    rows = conn.execute("""
        SELECT a.*, f.created_at as fav_time
        FROM favorites f
        JOIN announcements a ON f.notice_id = a.notice_id
        ORDER BY f.created_at DESC
        LIMIT ? OFFSET ?
    """, (per_page, offset)).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def batch_check_favorites(notice_ids):
    """批量检查收藏状态"""
    if not notice_ids:
        return set()
    conn = get_db()
    placeholders = ','.join(['?'] * len(notice_ids))
    rows = conn.execute(
        f"SELECT notice_id FROM favorites WHERE notice_id IN ({placeholders})",
        [str(n) for n in notice_ids]
    ).fetchall()
    conn.close()
    return set(r["notice_id"] for r in rows)


# ---- 爬虫日志操作 ----

def insert_crawler_log(run_id, platform_key, platform_name, strategy="",
                       status="success", items_found=0, items_new=0,
                       error_msg="", error_traceback="", duration_ms=0,
                       url="", selector_used="", page_title="",
                       http_status=0, sample_data="", detail_json=""):
    """插入爬虫运行日志（含详细诊断信息）"""
    conn = get_db()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Truncate long fields for DB safety
    error_traceback = (error_traceback or "")[:10000]
    sample_data = (sample_data or "")[:5000]
    detail_json = (detail_json or "")[:8000]
    page_title = (page_title or "")[:500]
    url = (url or "")[:1000]
    selector_used = (selector_used or "")[:500]

    conn.execute("""
        INSERT INTO crawler_logs (run_id, platform_key, platform_name, strategy,
                                  status, items_found, items_new,
                                  error_msg, error_traceback,
                                  url, selector_used, page_title, http_status,
                                  sample_data, detail_json,
                                  started_at, finished_at, duration_ms)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (run_id, platform_key, platform_name, strategy, status,
          items_found, items_new, error_msg, error_traceback,
          url, selector_used, page_title, http_status,
          sample_data, detail_json,
          now, now, duration_ms))
    conn.commit()
    conn.close()


def get_crawler_logs(run_id=None, limit=100, offset=0):
    """获取爬虫日志列表"""
    conn = get_db()
    if run_id:
        rows = conn.execute("""
            SELECT * FROM crawler_logs WHERE run_id=?
            ORDER BY started_at DESC LIMIT ? OFFSET ?
        """, (run_id, limit, offset)).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM crawler_logs WHERE run_id=?",
                            (run_id,)).fetchone()[0]
    else:
        rows = conn.execute("""
            SELECT * FROM crawler_logs
            ORDER BY started_at DESC LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM crawler_logs").fetchone()[0]
    conn.close()
    return [dict(r) for r in rows], total


def get_crawler_runs(limit=20):
    """获取最近的爬虫运行批次"""
    conn = get_db()
    rows = conn.execute("""
        SELECT run_id,
               MIN(started_at) as started,
               MAX(finished_at) as finished,
               COUNT(*) as platforms,
               SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) as success_count,
               SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) as error_count,
               SUM(items_found) as total_found,
               SUM(items_new) as total_new
        FROM crawler_logs
        GROUP BY run_id
        ORDER BY started DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_crawler_log_summary():
    """获取爬虫日志汇总统计"""
    conn = get_db()
    # 最新一次运行
    latest = conn.execute("""
        SELECT run_id, MAX(finished_at) as finished,
               COUNT(*) as platforms, SUM(items_found) as found, SUM(items_new) as new
        FROM crawler_logs GROUP BY run_id ORDER BY finished DESC LIMIT 1
    """).fetchone()
    # 最近24小时统计
    day_stats = conn.execute("""
        SELECT COUNT(*) as runs, SUM(items_found) as found, SUM(items_new) as new,
               SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) as errors
        FROM crawler_logs
        WHERE started_at >= datetime('now', '-1 day')
    """).fetchone()
    conn.close()
    return {
        "latest": dict(latest) if latest else None,
        "day": dict(day_stats) if day_stats else None,
    }
