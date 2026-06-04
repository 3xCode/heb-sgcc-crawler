"""
智能过滤器 — 关键词预筛 + 标题AI评分 + 时效计算

三层过滤，快速定位科技项目：
  Layer 1: 关键词预筛（毫秒级，过滤90%非科技项目）
  Layer 2: 标题AI评分（秒级，无需下载文件）
  Layer 3: 完整AI分析（仅在用户确认后触发）
"""
import re
import json
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Tuple

logger = logging.getLogger(__name__)

# ============================================================
# Layer 1: 关键词预筛
# ============================================================

# 强科技关键词（标题包含任一即标记为"高概率科技项目"）
STRONG_TECH_KEYWORDS = [
    # 数字化/信息化
    "数字化", "信息化", "智能化", "智慧", "智能电网",
    # AI/数据
    "人工智能", "AI", "机器学习", "深度学习", "大数据", "数据中台", "数据治理",
    "数据挖掘", "数据分析", "算法",
    # 软件/平台
    "软件", "系统开发", "平台建设", "SaaS", "PaaS", "微服务", "中台",
    "管理系统", "信息系统", "ERP", "MES",
    # 通信/物联网
    "5G", "物联网", "IoT", "传感器", "RFID", "NB-IoT", "LoRa",
    "光纤", "通信", "无线",
    # 新能源/储能
    "光伏", "风电", "储能", "充电桩", "新能源", "分布式", "微电网",
    "氢能", "碳中和", "碳达峰",
    # 芯片/硬件
    "芯片", "集成电路", "半导体", "模组", "终端",
    # 研发/创新
    "研发", "研制", "开发", "创新", "科技项目", "技术研究", "试点",
    # 安全
    "网络安全", "信息安全", "数据安全", "安全防护",
    # 自动化
    "自动化", "机器人", "无人机", "巡检", "RPA",
    # 云计算
    "云计算", "云平台", "边缘计算", "容器", "K8s", "Docker",
]

# 弱科技关键词（标题包含可能为科技项目）
WEAK_TECH_KEYWORDS = [
    "服务", "咨询", "运维", "监测", "监控", "检测", "诊断",
    "升级", "改造", "优化", "集成", "实施",
    "采集", "处理", "分析", "展示", "可视化",
]

# 排除词（即使包含科技词，也是非科技的）
EXCLUDE_KEYWORDS = [
    "食堂", "物业", "保洁", "保安", "绿化", "印刷", "办公用品",
    "车辆维修", "空调维修", "电梯", "消防", "装修", "家具",
    "体检", "保险", "法律", "审计", "评估", "培训",
]


def keyword_prefilter(title: str) -> Tuple[bool, int, List[str]]:
    """
    Layer 1: 关键词预筛
    Returns: (is_tech, score_1to5, matched_keywords)
    """
    if not title:
        return False, 0, []

    # 排除词检查
    for kw in EXCLUDE_KEYWORDS:
        if kw in title:
            return False, 0, []

    # 强科技词匹配
    matched = []
    for kw in STRONG_TECH_KEYWORDS:
        if kw.lower() in title.lower():
            matched.append(kw)

    if len(matched) >= 3:
        return True, 5, matched
    elif len(matched) >= 2:
        return True, 4, matched
    elif len(matched) >= 1:
        return True, 3, matched

    # 弱科技词匹配
    weak_matched = []
    for kw in WEAK_TECH_KEYWORDS:
        if kw in title.lower():
            weak_matched.append(kw)

    if len(weak_matched) >= 2:
        return True, 2, weak_matched
    elif len(weak_matched) >= 1:
        return True, 1, weak_matched

    return False, 0, []


# ============================================================
# Layer 2: 标题AI快速评分（可选）
# ============================================================

QUICK_SCAN_PROMPT = """分析以下招标公告标题，判断是否属于"科技创新"类项目。
只输出一个JSON: {"is_tech": true/false, "score": 1-10, "field": "技术领域", "reason": "一句话理由"}

标题列表:
{titles}
"""


async def batch_title_analyze(titles: List[str], analyzer=None) -> List[Dict]:
    """
    Layer 2: 批量标题AI分析
    一次API调用分析多个标题（节省成本和时间）
    """
    if not analyzer or not analyzer.is_available:
        # 回退到关键词
        return [{"is_tech": keyword_prefilter(t)[0], "score": keyword_prefilter(t)[1],
                 "field": "", "reason": "关键词匹配"} for t in titles]

    # 分批（每批最多20个标题，避免token超限）
    batch_size = 20
    all_results = []

    for i in range(0, len(titles), batch_size):
        batch = titles[i:i + batch_size]
        titles_text = "\n".join(f"{j+1}. {t}" for j, t in enumerate(batch))

        try:
            from openai import OpenAI
            client = OpenAI(api_key=analyzer.api_key, base_url=analyzer.base_url)
            resp = client.chat.completions.create(
                model=analyzer.model,
                messages=[
                    {"role": "system", "content": "你是招投标分析专家。只输出JSON。"},
                    {"role": "user", "content": QUICK_SCAN_PROMPT.format(titles=titles_text)},
                ],
                temperature=0.1,
                max_tokens=2000,
            )
            result_text = resp.choices[0].message.content
            # 尝试解析结果
            try:
                parsed = json.loads(result_text.strip().lstrip("```json").rstrip("```"))
                if isinstance(parsed, list):
                    all_results.extend(parsed)
                elif isinstance(parsed, dict):
                    all_results.append(parsed)
            except json.JSONDecodeError:
                # 逐行匹配
                for t in batch:
                    all_results.append({"is_tech": False, "score": 0, "field": "", "reason": "解析失败"})
        except Exception as e:
            logger.debug(f"标题AI分析失败: {e}")
            for t in batch:
                is_tech, score, _ = keyword_prefilter(t)
                all_results.append({"is_tech": is_tech, "score": score, "field": "", "reason": "关键词"})

    return all_results[:len(titles)]


# ============================================================
# 时效评分
# ============================================================

def urgency_score(publish_time: str, bid_end_time: str = "") -> Tuple[int, str]:
    """
    计算时效紧迫度
    Returns: (urgency_1to5, label)
    """
    now = datetime.now()

    # 从发布时间计算新鲜度
    if publish_time:
        try:
            pub_date = None
            for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"]:
                try:
                    pub_date = datetime.strptime(publish_time[:19], fmt)
                    break
                except:
                    continue
            if pub_date:
                days_old = (now - pub_date).days
                if days_old <= 1:
                    return 5, "🔥 今日发布"
                elif days_old <= 3:
                    return 4, "🆕 3天内"
                elif days_old <= 7:
                    return 3, "📅 一周内"
                elif days_old <= 14:
                    return 2, "📅 两周内"
                else:
                    return 1, "⏰ 较久"
        except:
            pass

    # 从截止时间计算紧迫度
    if bid_end_time:
        try:
            end_date = datetime.strptime(bid_end_time[:19], "%Y-%m-%d %H:%M:%S")
            days_left = (end_date - now).days
            if days_left <= 1:
                return 5, "🚨 明天截止"
            elif days_left <= 3:
                return 5, "🚨 即将截止"
            elif days_left <= 7:
                return 4, "⚠️ 一周内截止"
            elif days_left <= 14:
                return 3, "📅 两周"
            else:
                return 2, "✅ 充足"
        except:
            pass

    return 3, "📅 正常"


# ============================================================
# 综合评分
# ============================================================

def compute_final_score(item: Dict) -> Dict:
    """
    综合评分 = 科技分(50%) + 时效分(30%) + 来源分(20%)
    """
    title = item.get("title", "")

    # Layer 1: 关键词评分
    is_tech, kw_score, matched = keyword_prefilter(title)

    # 来源权重（央企/政府 > 地方 > 第三方）
    source_weight = {
        "央企": 5, "政府": 4, "军队": 4,
        "地方国企": 3, "运营商": 4, "第三方": 2,
    }
    source_score = source_weight.get(item.get("type", "第三方"), 2)

    # 时效评分
    urg, urg_label = urgency_score(
        item.get("notice_publish_time", ""),
        item.get("bidbook_buy_end_time", "")
    )

    # 综合分（0-100）
    tech_weighted = kw_score * 10  # 0-50
    urgency_weighted = urg * 6     # 0-30
    source_weighted = source_score * 4  # 0-20

    final = tech_weighted + urgency_weighted + source_weighted

    # 推荐等级
    if final >= 70 and is_tech:
        recommendation = "🔬 强烈推荐"
    elif final >= 50 and is_tech:
        recommendation = "✅ 推荐"
    elif final >= 30:
        recommendation = "🤔 可以考虑"
    else:
        recommendation = "⏭ 跳过"

    return {
        "is_tech": is_tech,
        "tech_score": kw_score,
        "matched_keywords": matched[:5],
        "urgency_score": urg,
        "urgency_label": urg_label,
        "source_score": source_score,
        "final_score": final,
        "recommendation": recommendation,
    }
