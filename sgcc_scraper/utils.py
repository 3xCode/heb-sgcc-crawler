"""
SGCC ECP 招标公告爬虫 - 工具函数
"""
import os
import json
import time
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def setup_logging(log_file=None, level=logging.INFO):
    """配置日志"""
    fmt = "%(asctime)s [%(levelname)s] %(message)s"
    handlers = [logging.StreamHandler()]
    if log_file:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=level,
        format=fmt,
        handlers=handlers,
    )


def save_json(data, filepath):
    """保存JSON数据到文件"""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    logger.info(f"数据已保存: {filepath}")


def load_json(filepath):
    """从文件加载JSON数据"""
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def sanitize_filename(filename):
    """清理文件名，移除不合法字符"""
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, "_")
    # 限制长度
    if len(filename) > 200:
        filename = filename[:200]
    return filename.strip()


def parse_timestamp(ts_ms):
    """将毫秒时间戳转换为日期字符串"""
    if ts_ms and ts_ms > 0:
        try:
            return datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, OSError):
            return str(ts_ms)
    return ""


def format_notice_info(notice):
    """格式化公告信息为可读文本"""
    lines = []
    lines.append(f"标题: {notice.get('TITLE', 'N/A')}")
    lines.append(f"项目编号: {notice.get('PURPRJ_CODE', 'N/A')}")
    lines.append(f"项目名称: {notice.get('PURPRJ_NAME', 'N/A')}")
    lines.append(f"公告类型: {notice.get('NOTICE_TYPE_NAME', 'N/A')}")
    lines.append(f"招标人: {notice.get('BID_ORG', 'N/A')}")
    lines.append(f"招标代理机构: {notice.get('BID_AGT', 'N/A')}")
    lines.append(f"联系人: {notice.get('CONTACT', 'N/A')}")
    lines.append(f"联系电话: {notice.get('TEL', 'N/A')}")
    lines.append(f"邮箱: {notice.get('E_MAIL', 'N/A')}")
    lines.append(f"开标时间: {notice.get('OPENBID_TIME', 'N/A')}")
    lines.append(f"开标地点: {notice.get('OPENBID_ADDR', 'N/A')}")
    lines.append(f"招标文件获取截止时间: {notice.get('BIDBOOK_BUY_END_TIME', 'N/A')}")
    lines.append(f"发布日期: {notice.get('PUB_TIME', 'N/A')}")
    lines.append(f"采购类型: {notice.get('PUR_TYPE_NAME', 'N/A')}")
    lines.append(f"项目介绍: {notice.get('PRJ_INTRODUCE', 'N/A') or '无'}")
    return "\n".join(lines)


class ProgressTracker:
    """进度跟踪器"""

    def __init__(self, save_path):
        self.save_path = save_path
        self.data = self._load()

    def _load(self):
        if os.path.exists(self.save_path):
            return load_json(self.save_path)
        return {"processed_ids": [], "total": 0, "last_page": 0}

    def save(self):
        save_json(self.data, self.save_path)

    def is_processed(self, notice_id):
        return str(notice_id) in self.data["processed_ids"]

    def mark_processed(self, notice_id):
        nid = str(notice_id)
        if nid not in self.data["processed_ids"]:
            self.data["processed_ids"].append(nid)
            self.data["total"] += 1
            self.save()

    def update_page(self, page):
        self.data["last_page"] = page
        self.save()
