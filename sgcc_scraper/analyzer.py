"""
SGCC ECP 招标公告爬虫 - DeepSeek AI 分析模块

使用DeepSeek V4大模型分析招标公告，识别科技创新项目。
"""
import os
import json
import logging
import re
from datetime import datetime

logger = logging.getLogger(__name__)

# DeepSeek API 配置（兼容OpenAI格式）
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")  # deepseek-v4 对应 deepseek-chat

# 如果未设置API Key，尝试从常见位置读取
if not DEEPSEEK_API_KEY:
    config_paths = [
        os.path.expanduser("~/.deepseek_api_key"),
        os.path.join(os.path.dirname(__file__), "..", ".deepseek_api_key"),
    ]
    for p in config_paths:
        if os.path.exists(p):
            with open(p) as f:
                DEEPSEEK_API_KEY = f.read().strip()
            break


class DeepSeekAnalyzer:
    """DeepSeek大模型分析器"""

    def __init__(self, api_key=None, base_url=None, model=None):
        self.api_key = api_key or DEEPSEEK_API_KEY
        self.base_url = base_url or DEEPSEEK_BASE_URL
        self.model = model or DEEPSEEK_MODEL
        self._client = None

    @property
    def is_available(self):
        return bool(self.api_key)

    @property
    def client(self):
        if self._client is None and self.api_key:
            try:
                from openai import OpenAI
                self._client = OpenAI(
                    api_key=self.api_key,
                    base_url=self.base_url,
                )
            except ImportError:
                logger.error("请安装 openai 库: pip install openai")
                return None
            except Exception as e:
                logger.error(f"初始化DeepSeek客户端失败: {e}")
                return None
        return self._client

    def analyze_announcement(self, notice_info, file_texts=None):
        """
        分析招标公告

        Args:
            notice_info: dict, 公告基本信息
            file_texts: list of str, 公告附件文本内容列表

        Returns:
            dict: 分析结果
        """
        if not self.is_available:
            return self._fallback_analysis(notice_info, file_texts)

        # 构建提示词
        prompt = self._build_prompt(notice_info, file_texts)

        try:
            client = self.client
            if not client:
                return self._fallback_analysis(notice_info, file_texts)

            response = client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": """你是一个专业的国家电网招投标分析专家。你的任务是：
1. 分析招标公告，判断是否属于"科技创新"类项目（如：数字化、信息化、新技术应用、智能电网、AI、大数据、物联网、芯片、软件平台、系统研发、科技项目等）
2. 提取关键技术要求和技术规范
3. 评估投标可行性
4. 给出投标建议

请严格按JSON格式输出。"""
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=4096,
            )

            raw_response = response.choices[0].message.content
            logger.info(f"DeepSeek分析完成，响应长度: {len(raw_response)}")

            # 解析JSON响应
            analysis = self._parse_response(raw_response, notice_info)
            analysis["raw_response"] = raw_response
            analysis["model_used"] = self.model

            return analysis

        except Exception as e:
            logger.error(f"DeepSeek分析失败: {e}")
            return self._fallback_analysis(notice_info, file_texts)

    def _build_prompt(self, notice_info, file_texts):
        """构建分析提示词"""
        parts = []

        parts.append("请分析以下国家电网招标公告：\n")

        # 基本信息
        parts.append("## 公告基本信息")
        parts.append(f"- 标题: {notice_info.get('title', 'N/A')}")
        parts.append(f"- 项目编号: {notice_info.get('code', 'N/A')}")
        parts.append(f"- 项目名称: {notice_info.get('purprj_name', notice_info.get('title', 'N/A'))}")
        parts.append(f"- 招标人: {notice_info.get('bid_org', 'N/A')}")
        parts.append(f"- 招标代理: {notice_info.get('bid_agt', 'N/A')}")
        parts.append(f"- 公告类型: {notice_info.get('notice_type_name', 'N/A')}")
        parts.append(f"- 采购类型: {notice_info.get('pur_type_name', 'N/A')}")
        parts.append(f"- 开标时间: {notice_info.get('openbid_time', 'N/A')}")
        parts.append(f"- 招标文件获取截止: {notice_info.get('bidbook_buy_end_time', 'N/A')}")
        parts.append(f"- 项目介绍: {notice_info.get('prj_introduce', '无')}")
        parts.append(f"- 联系人: {notice_info.get('contact', 'N/A')}")
        parts.append(f"- 联系电话: {notice_info.get('tel', 'N/A')}")
        parts.append(f"- 邮箱: {notice_info.get('email', 'N/A')}")

        # 附件内容
        if file_texts:
            combined = "\n".join(file_texts)
            # 限制长度避免超token
            if len(combined) > 12000:
                combined = combined[:6000] + "\n...(内容过长已截断)...\n" + combined[-6000:]
            parts.append(f"\n## 公告附件内容\n{combined}")

        parts.append("""
## 分析要求

请输出以下JSON格式的分析结果（严格JSON，不要markdown代码块）：

{
    "is_tech_innovation": true/false,
    "tech_field": "所属技术领域（如：电力信息化、智能电网、数字化平台、AI应用、新能源、通信技术等）",
    "tech_score": 1-10的整数（科技创新程度评分，10为最高）,
    "bid_recommendation": "投标建议（强烈推荐/推荐/可以考虑/不推荐）",
    "tech_requirements": "关键技术要求概述（200字内）",
    "tech_spec": "主要技术规格/参数要求（300字内）",
    "eligibility_requirements": "投标资格要求（200字内）",
    "key_points": "投标关键注意事项（200字内）",
    "risk_warning": "潜在风险提示（200字内）",
    "suggested_approach": "建议的技术方案方向（300字内）",
    "full_analysis": "完整分析总结（500字内）"
}

判断是否"科技创新"的标准：
- 项目涉及数字化、信息化、智能化技术
- 项目涉及新技术研发、系统开发、平台建设
- 项目涉及芯片、传感器、物联网、AI、大数据、云计算
- 项目涉及新能源、储能、智能电网相关技术
- 项目名称或内容包含"科技"、"创新"、"研发"、"数字化"、"智能"等关键词
""")

        return "\n".join(parts)

    def _parse_response(self, raw_response, notice_info):
        """解析AI响应"""
        try:
            # 尝试直接解析JSON
            # 移除可能的markdown代码块
            text = raw_response.strip()
            if text.startswith("```"):
                text = re.sub(r"^```\w*\s*", "", text)
                text = re.sub(r"\s*```$", "", text)

            analysis = json.loads(text)

            # 确保必要字段
            defaults = {
                "is_tech_innovation": False,
                "tech_field": "",
                "tech_score": 0,
                "bid_recommendation": "",
                "tech_requirements": "",
                "tech_spec": "",
                "eligibility_requirements": "",
                "key_points": "",
                "risk_warning": "",
                "suggested_approach": "",
                "full_analysis": "",
            }
            for k, v in defaults.items():
                if k not in analysis:
                    analysis[k] = v

            return analysis

        except json.JSONDecodeError:
            logger.warning("AI响应JSON解析失败，使用启发式提取")
            return self._heuristic_extract(raw_response, notice_info)

    def _heuristic_extract(self, text, notice_info):
        """启发式提取分析结果"""
        analysis = {
            "is_tech_innovation": False,
            "tech_field": "",
            "tech_score": 0,
            "bid_recommendation": "",
            "tech_requirements": "",
            "tech_spec": "",
            "eligibility_requirements": "",
            "key_points": "",
            "risk_warning": "",
            "suggested_approach": "",
            "full_analysis": text[:500],
        }

        # 简单关键词判断
        tech_keywords = [
            "科技", "创新", "研发", "数字化", "智能", "信息化",
            "AI", "人工智能", "大数据", "云计算", "物联网", "IoT",
            "芯片", "传感器", "新能源", "储能", "平台", "系统开发",
            "软件", "算法", "5G", "通信", "自动化", "机器人",
            "无人机", "巡检", "监测", "感知", "边缘计算",
        ]

        title = notice_info.get("title", "") + notice_info.get("purprj_name", "")
        combined = title + text[:2000]

        matched = [kw for kw in tech_keywords if kw.lower() in combined.lower()]
        if matched:
            analysis["is_tech_innovation"] = True
            analysis["tech_field"] = "、".join(matched[:5])
            analysis["tech_score"] = min(len(matched), 10)
            analysis["bid_recommendation"] = "推荐（AI未完全分析，建议人工复核）"

        return analysis

    def _fallback_analysis(self, notice_info, file_texts=None):
        """无API时的回退分析（基于关键词）"""
        logger.info("使用关键词匹配进行回退分析")

        tech_keywords_map = {
            "电力信息化": ["信息化", "数字化", "软件", "系统", "平台", "数据", "服务器", "网络"],
            "智能电网": ["智能电网", "智能变电站", "配电自动化", "智能巡检", "在线监测"],
            "AI与大数据": ["人工智能", "AI", "机器学习", "深度学习", "大数据", "数据挖掘", "算法"],
            "通信技术": ["5G", "通信", "光纤", "无线", "物联", "IoT", "传感器", "RFID"],
            "新能源": ["光伏", "风电", "储能", "充电桩", "新能源", "分布式", "微电网"],
            "芯片与硬件": ["芯片", "集成电路", "模组", "终端", "采集器", "集中器", "电能表"],
            "研发与创新": ["研发", "研制", "开发", "创新", "科技项目", "技术研究", "试点"],
        }

        title = notice_info.get("title", "")
        purprj = notice_info.get("purprj_name", "")
        intro = notice_info.get("prj_introduce", "")
        combined = f"{title} {purprj} {intro}"

        if file_texts:
            combined += " " + " ".join(file_texts)[:3000]

        matched_fields = []
        for field, keywords in tech_keywords_map.items():
            if any(kw in combined for kw in keywords):
                matched_fields.append(field)

        is_tech = len(matched_fields) > 0

        return {
            "is_tech_innovation": is_tech,
            "tech_field": "、".join(matched_fields) if matched_fields else "未识别",
            "tech_score": min(len(matched_fields) * 2, 10),
            "bid_recommendation": "推荐分析" if is_tech else "需人工判断",
            "tech_requirements": "详见公告文件",
            "tech_spec": "详见公告文件",
            "eligibility_requirements": "详见公告文件",
            "key_points": "",
            "risk_warning": "",
            "suggested_approach": "建议详细阅读招标文件后制定技术方案",
            "full_analysis": f"关键词匹配分析：该项目可能涉及 {', '.join(matched_fields) if matched_fields else '未明确识别'} 等技术领域。建议人工复核确认。",
            "raw_response": "",
            "model_used": "keyword-fallback",
        }


# 便捷函数
def analyze_notice(notice_info, file_texts=None, api_key=None):
    """分析单条公告"""
    analyzer = DeepSeekAnalyzer(api_key=api_key)
    return analyzer.analyze_announcement(notice_info, file_texts)
