"""
投标顾问引擎 — 多轮DeepSeek分析流水线

流程:
  1. 提取分包 → 从公告附件中提取所有分包/标包信息
  2. 分析分包 → 逐包评估技术相关性、竞争度、投标可行性
  3. 生成建议 → 排序推荐，给出明确的投标策略
"""
import os, json, logging, re
from datetime import datetime
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

# DeepSeek配置
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

if not DEEPSEEK_API_KEY:
    for p in [os.path.expanduser("~/.deepseek_api_key"),
              os.path.join(os.path.dirname(__file__), "..", ".deepseek_api_key")]:
        if os.path.exists(p):
            with open(p) as f:
                DEEPSEEK_API_KEY = f.read().strip()
            break


def _get_client():
    """获取DeepSeek客户端"""
    try:
        from openai import OpenAI
        return OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)
    except Exception as e:
        logger.error(f"DeepSeek客户端初始化失败: {e}")
        return None


def _call_deepseek(system_prompt: str, user_prompt: str, temperature=0.3, max_tokens=4096) -> Optional[str]:
    """调用DeepSeek API"""
    client = _get_client()
    if not client:
        return None
    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content
    except Exception as e:
        logger.error(f"DeepSeek调用失败: {e}")
        return None


def _parse_json_response(text: str) -> dict:
    """安全解析DeepSeek返回的JSON"""
    if not text:
        return {}
    text = text.strip()
    # 移除markdown代码块
    text = re.sub(r'^```\w*\s*', '', text)
    text = re.sub(r'\s*```$', '', text)
    try:
        return json.loads(text)
    except:
        # 尝试提取第一个{...}
        m = re.search(r'\{.*\}', text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group())
            except:
                pass
        return {}


# ============================================================
# 流水线 Step 1: 从公告内容提取所有分包
# ============================================================

EXTRACT_PACKAGES_SYSTEM = """你是一个专业的招投标分析专家，服务于一家**科技公司**。你的任务是从招标公告内容中**精确提取每一个分包/标包**的详细信息。

特别关注以下类型的标包（这些是我司核心业务方向）:
- 信息化、数字化、智能化系统开发/集成
- 软件平台、SaaS服务、APP开发
- AI人工智能、大数据分析、物联网IoT
- 芯片/半导体、智能传感器、通信设备
- 新能源、储能、节能环保技术
- 电力自动化、智能电网、配电智能化

对于每个分包，提取：
- 包号/分标编号
- 包名称
- 采购内容(物资/服务/工程)
- 技术规格简述
- 预算金额(万元，如有)
- 最高限价(如有)
- 特殊资格/资质要求
- 是否接受代理/联合体
- 交货期/服务期
- 交货/服务地点

输出严格JSON数组，不要添加解释:
[{"package_no":"包号","package_name":"包名称","procurement_type":"物资/服务/工程","scope_description":"简述(50字)","tech_description":"技术规格(100字)","budget_amount":"预算或'未明确'","max_price":"限价或'未明确'","qualification_requirements":"资质要求","accept_agent":"是/否/未说明","delivery_period":"交货期","delivery_location":"地点"}]

如无明确分包则返回 []"""


def extract_packages(notice_info: dict, file_contents: list) -> List[dict]:
    """Step 1: 从公告内容中提取所有分包信息"""
    if not DEEPSEEK_API_KEY:
        logger.warning("DeepSeek API不可用，跳过分包提取")
        return []

    # 构建输入
    parts = ["## 公告基本信息"]
    parts.append(f"标题: {notice_info.get('title', 'N/A')}")
    parts.append(f"项目编号: {notice_info.get('code', 'N/A')}")
    parts.append(f"招标人: {notice_info.get('bid_org', 'N/A')}")
    parts.append(f"公告类型: {notice_info.get('notice_type_name', 'N/A')}")
    parts.append(f"项目介绍: {notice_info.get('prj_introduce', '无')}")

    if file_contents:
        combined = "\n\n".join(file_contents)
        # 截断以避免超token (deepseek-chat 64K context)
        max_chars = 40000
        if len(combined) > max_chars:
            combined = combined[:max_chars//2] + "\n...(中间内容已截断)...\n" + combined[-max_chars//2:]
        parts.append(f"\n## 公告附件内容\n{combined}")

    user_prompt = "\n".join(parts)

    logger.info(f"🔍 提取分包中... (内容长度: {len(user_prompt)} 字)")
    raw = _call_deepseek(EXTRACT_PACKAGES_SYSTEM, user_prompt, temperature=0.1, max_tokens=4096)

    if not raw:
        return []

    packages = _parse_json_response(raw)
    if isinstance(packages, dict):
        packages = packages.get("packages", []) or []
    if not isinstance(packages, list):
        packages = []

    logger.info(f"  提取到 {len(packages)} 个分包")
    return packages


# ============================================================
# 流水线 Step 2: 分析每个分包的投标价值
# ============================================================

ANALYZE_PACKAGE_SYSTEM = """你是一个专业的科技公司投标策略分析师。你的客户是一家专注于**科技创新**的企业，核心能力在:
- 电力信息化、数字化平台、智能电网
- AI人工智能、大数据分析、物联网IoT
- 芯片/半导体、传感器、通信模块
- 软件研发、系统集成、SaaS平台
- 新能源、储能、节能环保技术

你的任务是分析一个具体的招标分包，**从科技公司视角**评估投标价值。

评分维度(1-10分):
1. **技术匹配度 (权重50%)**: 该分包是否涉及上述科技领域? (10=核心科技项目, 5=有技术含量但不是核心, 1=纯传统劳务/施工)
2. **竞争可行性**: 是否适合科技型中小企业投标? (10=非常适合, 1=只适合大型国央企业)
3. **利润率预估**: 根据采购内容和技术含量预估利润率 (10=高利润科技服务, 1=低利润纯劳务)
4. **资质门槛**: 资质要求是否可达? (10=无特殊资质要求, 1=需要特级/一级资质等不可达门槛)
5. **紧急程度**: 投标准备时间是否充裕?

**综合评分规则**: overall_score = tech_score * 0.5 + competition_score * 0.15 + profit_score * 0.15 + barrier_score * 0.1 + urgency_score * 0.1

**推荐规则**:
- overall_score >= 7 且 tech_score >= 6: "强烈推荐" 
- overall_score >= 5 且 tech_score >= 4: "推荐"
- overall_score >= 3 且 tech_score >= 2: "可考虑"
- 否则: "不推荐(非我司技术方向)"

输出严格JSON:
{
    "package_no": "包号",
    "tech_score": 1-10,
    "competition_score": 1-10,
    "profit_score": 1-10,
    "barrier_score": 1-10,
    "urgency_score": 1-10,
    "overall_score": 1-10,
    "recommendation": "强烈推荐/推荐/可考虑/不推荐(非我司技术方向)",
    "reason": "从科技公司角度的推荐理由(100字内)",
    "tech_keywords": ["关键词1", "关键词2"],
    "qualification_summary": "资质要求总结(50字内)",
    "risk_factors": ["风险1", "风险2"],
    "suggested_bid_price": "建议报价策略",
    "preparation_checklist": ["准备事项1", "准备事项2"]
}"""


def analyze_package(package: dict, notice_info: dict) -> Optional[dict]:
    """Step 2: 分析单个分包的投标价值"""
    if not DEEPSEEK_API_KEY:
        return None

    parts = [
        "## 公告背景",
        f"项目名称: {notice_info.get('title', 'N/A')}",
        f"招标人: {notice_info.get('bid_org', 'N/A')}",
        f"项目编号: {notice_info.get('code', 'N/A')}",
        "",
        "## 分包信息",
    ]
    for k, v in package.items():
        parts.append(f"- {k}: {v}")

    user_prompt = "\n".join(parts)

    raw = _call_deepseek(ANALYZE_PACKAGE_SYSTEM, user_prompt, temperature=0.3, max_tokens=2048)
    if not raw:
        return None

    result = _parse_json_response(raw)
    if result:
        # 确保基本字段
        result.setdefault("overall_score", 0)
        result.setdefault("recommendation", "可考虑")
        result.setdefault("reason", "")
    return result


def analyze_packages_batch(packages: List[dict], notice_info: dict, batch_size: int = 5) -> List[dict]:
    """批量分析分包（分批调用DeepSeek以控制成本）"""
    results = []
    for i, pkg in enumerate(packages):
        logger.info(f"  📦 分析分包 [{i+1}/{len(packages)}]: {pkg.get('package_no', '?')} - {pkg.get('package_name', '?')[:30]}")
        analysis = analyze_package(pkg, notice_info)
        if analysis:
            # 合并原始包信息和分析结果
            merged = {**pkg, **analysis}
            results.append(merged)
        else:
            # 即使AI失败也保留原始数据
            results.append({**pkg, "overall_score": 0, "recommendation": "未分析", "reason": "AI分析失败"})
    return results


# ============================================================
# 流水线 Step 3: 综合推荐
# ============================================================

RECOMMEND_SYSTEM = """你是一个科技公司招投标策略总顾问。客户公司专注于**科技创新**（电力信息化、数字化、AI、物联网、智能电网等）。

基于分包分析结果，给出最终投标策略。**核心原则：只推荐技术相关的标包，明确告知哪些不值得投。**

重要：如果所有标包技术评分都 < 4，应诚实地建议"此项目所有分包均为传统施工/劳务，不符合我司科技战略，建议放弃"。

输出严格JSON:
{
    "summary": "综合建议(150字)，站在科技公司角度",
    "top_picks": ["包号1", "包号2"],
    "top_picks_reason": "推荐这些包的技术理由(100字)",
    "skip_picks": ["应跳过的包号"],
    "skip_reason": "不推荐的理由(80字)",
    "risk_summary": "风险提示(100字)",
    "action_items": ["立即行动1", "立即行动2", "立即行动3"],
    "bid_strategy": "投标策略(150字)，明确投哪个、放弃哪个、为什么",
    "tech_opportunity_level": "高/中/低/无"
}"""


def generate_recommendations(analyzed_packages: List[dict], notice_info: dict) -> dict:
    """Step 3: 综合所有分包分析，生成最终推荐"""
    if not analyzed_packages or not DEEPSEEK_API_KEY:
        return {
            "summary": "暂无足够数据进行综合推荐",
            "top_picks": [],
            "top_picks_reason": "",
            "risk_summary": "",
            "action_items": [],
            "bid_strategy": "",
        }

    # 先按评分排序
    ranked = sorted(analyzed_packages, key=lambda x: x.get("overall_score", 0), reverse=True)

    # 构建输入
    parts = [
        f"## 项目: {notice_info.get('title', 'N/A')}",
        f"招标人: {notice_info.get('bid_org', 'N/A')}",
        "",
        "## 分包分析结果 (按评分排序)",
    ]
    for i, pkg in enumerate(ranked[:10]):
        parts.append(
            f"{i+1}. 包{pkg.get('package_no','?')} {pkg.get('package_name','?')} | "
            f"评分:{pkg.get('overall_score',0)} | "
            f"推荐:{pkg.get('recommendation','?')} | "
            f"理由:{pkg.get('reason','')[:80]}"
        )

    user_prompt = "\n".join(parts)

    raw = _call_deepseek(RECOMMEND_SYSTEM, user_prompt, temperature=0.4, max_tokens=2048)
    result = _parse_json_response(raw) if raw else {}

    # 如果AI没返回top_picks，自己算
    if not result.get("top_picks"):
        result["top_picks"] = [
            p.get("package_no", "")
            for p in ranked[:3]
            if p.get("overall_score", 0) >= 5
        ]
        result["top_picks_reason"] = "基于评分自动排序推荐"

    # 附加完整排序列表
    result["ranked_packages"] = ranked

    return result


# ============================================================
# 主入口: 完整分析流水线
# ============================================================

def run_full_analysis(notice_info: dict, file_contents: list = None) -> dict:
    """
    对一条招标公告运行完整分析流水线

    Returns:
        {
            "notice_id": "...",
            "packages": [...],
            "recommendations": {...},
            "analyzed_at": "..."
        }
    """
    if not DEEPSEEK_API_KEY:
        return {"error": "DeepSeek API不可用", "notice_id": notice_info.get("notice_id", "")}

    notice_id = notice_info.get("notice_id", "")
    logger.info(f"🚀 开始完整分析: {notice_info.get('title', 'N/A')[:60]}")

    # Step 1: 提取分包
    packages = extract_packages(notice_info, file_contents or [])
    if not packages:
        logger.info("  未提取到分包，尝试从标题直接分析")
        # 即使没有分包，也创建一个"整体项目"虚拟包
        packages = [{
            "package_no": "整体",
            "package_name": notice_info.get("title", "未知项目"),
            "procurement_type": notice_info.get("pur_type_name", "未明确"),
            "scope_description": notice_info.get("prj_introduce", "无")[:50],
            "tech_description": "",
            "budget_amount": "未明确",
            "max_price": "未明确",
            "qualification_requirements": "见公告正文",
            "accept_agent": "未说明",
            "delivery_period": "",
            "delivery_location": "",
        }]

    # Step 2: 分析每个分包
    analyzed = analyze_packages_batch(packages, notice_info)

    # Step 3: 生成推荐
    recommendations = generate_recommendations(analyzed, notice_info)

    result = {
        "notice_id": notice_id,
        "packages": analyzed,
        "recommendations": recommendations,
        "analyzed_at": datetime.now().isoformat(),
    }

    logger.info(f"✅ 分析完成: {len(analyzed)}个分包, 推荐{len(recommendations.get('top_picks',[]))}个")
    return result


def analyze_announcement_enhanced(notice_info: dict, file_contents: list = None) -> dict:
    """
    增强版分析: 先用原有分析判断是否科技项目, 如果是则运行完整分包分析
    """
    from .analyzer import DeepSeekAnalyzer

    # 第一轮: 快速判断
    analyzer = DeepSeekAnalyzer()
    basic = analyzer.analyze_announcement(notice_info, file_contents)

    if not basic.get("is_tech_innovation"):
        basic["packages"] = []
        basic["recommendations"] = {}
        return basic

    # 第二轮: 完整分包分析
    full = run_full_analysis(notice_info, file_contents)
    basic["packages"] = full.get("packages", [])
    basic["recommendations"] = full.get("recommendations", {})
    basic["analysis_level"] = "deep"

    return basic
