"""
数据分析 Agent：LangGraph 编排

节点流程：
  extract_metrics    ── GPT-4o Vision 读取截图，识别所有指标数值
          │
  analyze_metrics    ── 对各指标逐一评级，输出诊断报告
          │
  identify_track     ── 判断内容赛道，给出行业基准参考
          │
  generate_advice    ── 按优先级生成改进建议 + 综合评分
          │
         END
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.core.llm_client import get_llm, is_llm_configured

from .state import DataAnalysisState

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════
#  行业基准参考（用于辅助 LLM 给出准确评级）
# ════════════════════════════════════════════════

INDUSTRY_BENCHMARKS = """
【各平台指标行业参考基准】

抖音（短视频）：
  完播率：<15% 差 | 15–30% 一般 | 30–50% 良好 | >50% 优秀
  点击率（封面/推荐页）：<3% 差 | 3–6% 一般 | 6–10% 良好 | >10% 优秀
  互动率（点赞+评论+收藏/播放）：<2% 差 | 2–5% 一般 | 5–10% 良好 | >10% 优秀
  涨粉率（新粉/播放）：<0.1% 差 | 0.1–0.5% 一般 | 0.5–2% 良好 | >2% 优秀
  分享率：<0.5% 差 | 0.5–1.5% 一般 | >1.5% 优秀

哔哩哔哩（中长视频）：
  完播率：<20% 差 | 20–40% 一般 | 40–60% 良好 | >60% 优秀
  点击率：<2% 差 | 2–5% 一般 | 5–8% 良好 | >8% 优秀
  互动率（三连/播放）：<1% 差 | 1–3% 一般 | 3–6% 良好 | >6% 优秀
  涨粉率：<0.05% 差 | 0.05–0.3% 一般 | 0.3–1% 良好 | >1% 优秀

小红书（图文/视频）：
  阅读→点赞率：<2% 差 | 2–5% 一般 | 5–10% 良好 | >10% 优秀
  收藏率：<1% 差 | 1–3% 一般 | 3–8% 良好 | >8% 优秀
  评论率：<0.2% 差 | 0.2–1% 一般 | 1–3% 良好 | >3% 优秀
  涨粉率：<0.3% 差 | 0.3–1% 一般 | 1–3% 良好 | >3% 优秀

视频号（微信生态）：
  完播率：<20% 差 | 20–40% 一般 | 40–60% 良好 | >60% 优秀
  分享率（是核心传播指标）：<1% 差 | 1–3% 一般 | 3–6% 良好 | >6% 优秀
"""

# ── 赛道改进方向知识库 ─────────────────────────
TRACK_ADVICE_MAP: dict[str, str] = {
    "科技数码": "强调「最新」「独家」「测评」，封面突出产品图，完播率低说明内容冗长——建议剪掉铺垫直接进干货，前5秒给出结论。",
    "美食探店": "食物特写 + 门店环境是点击率关键；低完播往往因节奏慢，BGM+字幕同步能有效提升；探店结尾加「这家店值不值」投票引导评论。",
    "情感": "情绪共鸣是核心，评论互动要回复前100条塑造氛围；低涨粉说明「共情」不够或结尾缺「关注引导」；建议每期结尾留开放性问题。",
    "知识教程": "完播率低常因信息量大，建议拆成系列；「学到了」「转发收藏」型内容收藏率高，主动引导「收藏防迷路」话术有效。",
    "娱乐搞笑": "完播+分享是核心，需要强「笑点」密度；低点击通常封面不够有趣，建议加大字报或表情夸张的人物截图。",
    "生活日常": "涨粉慢因人设不够鲜明，建议强化「个人标签」（地域/职业/性格）；完播低因内容稀疏，建议精剪或增加字幕+配乐。",
    "健身运动": "动作演示清晰度决定完播，分屏对比效果好；低互动可加「跟练打卡」评论区挑战；涨粉需要「专业感」输出系列课程。",
    "财经投资": "合规是底线，避免具体数字推荐；低完播因术语门槛，建议用「类比法」降低理解难度；涨粉靠「独到观点」而非跟风。",
    "母婴育儿": "真实感是信任基础，避免过度精修；低互动可加「宝妈互助」评论引导；收藏高但涨粉慢说明内容「工具化」，需加强人设表达。",
    "游戏": "精彩时刻剪辑是点击率关键；低完播因无聊片段多，建议用「BGM节拍剪辑法」；涨粉需要固定人设（话唠型/安静型/教学型）。",
}


# ════════════════════════════════════════════════
#  工具函数
# ════════════════════════════════════════════════

def _parse_json_safe(text: str) -> dict:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except Exception:
        brace = re.search(r"\{[\s\S]+\}", text)
        if brace:
            try:
                return json.loads(brace.group())
            except Exception:
                pass
    return {}


def _get_llm(temperature: float = 0.3, vision: bool = False):
    """获取 LLM 实例（统一入口的薄封装，保留本地函数签名兼容旧代码）"""
    return get_llm(vision=vision, temperature=temperature, max_tokens=4096)


# ════════════════════════════════════════════════
#  节点 1：Vision 图像解析 —— 识别截图中的所有数据指标
# ════════════════════════════════════════════════

_EXTRACT_PROMPT = """\
你是一名专业的自媒体数据分析师。请仔细观察这张数据截图，提取其中所有能看到的数据指标。

要求：
1. 识别截图中的平台信息（抖音/B站/小红书/视频号/微博等）。
2. 提取所有数值指标，包括但不限于：
   - 播放量/阅读量/曝光量
   - 完播率（若有，极重要）
   - 点击率 / 封面点击率
   - 点赞数/点赞率
   - 评论数/评论率
   - 收藏数/收藏率
   - 分享数/分享率
   - 涨粉数/涨粉率
   - 主页访问量
   - 平均播放时长 / 平均观看时长
   - 流量来源分布（推荐流量/粉丝/搜索等）
   - 其他任何可见数字
3. 若图中有视频标题、封面、内容描述，也一并记录。
4. 若看不清某些数字，请注明"模糊"。

请以纯文本结构化输出，格式如：
【平台】xxx
【视频标题】xxx（若有）
【指标数据】
- 播放量：xxx
- 完播率：xx%
- 点击率：xx%
...
【流量来源】（若有）
- 推荐：xx%
- 粉丝：xx%
...
"""


async def node_extract_metrics(state: dict[str, Any]) -> dict:
    """用 GPT-4o Vision 读取截图，识别所有指标"""
    image_data_url = state.get("image_data_url", "")
    platform_hint  = state.get("platform_hint", "")
    track_hint     = state.get("track_hint", "")

    if not image_data_url:
        return {"error": "未提供图片数据"}

    settings = get_settings()
    if not is_llm_configured():
        return {
            "raw_metrics": "（未配置 OPENAI_API_KEY，无法读取图片，请配置后重试）",
            "parsed_metrics": {},
            "platform": platform_hint or "未知",
            "error": "",
        }

    extra_hint = ""
    if platform_hint:
        extra_hint += f"\n（用户提示：平台为{platform_hint}）"
    if track_hint:
        extra_hint += f"\n（用户提示：内容赛道为{track_hint}）"

    prompt_text = _EXTRACT_PROMPT + extra_hint

    try:
        llm = _get_llm(temperature=0.1, vision=True)
        msg = await llm.ainvoke([
            HumanMessage(content=[
                {"type": "text",      "text": prompt_text},
                {"type": "image_url", "image_url": {"url": image_data_url, "detail": "high"}},
            ])
        ])
        raw = msg.content if hasattr(msg, "content") else str(msg)

        # 从原始文本中提取平台
        platform = platform_hint or ""
        if not platform:
            for p in ("抖音", "哔哩哔哩", "B站", "bilibili", "小红书", "视频号", "微博", "快手", "YouTube"):
                if p.lower() in raw.lower():
                    platform = p
                    break

        # 简单结构化解析（后续节点可精化）
        parsed: dict[str, str] = {}
        for line in raw.splitlines():
            m = re.match(r"[-•]\s*(.+?)[:：]\s*(.+)", line)
            if m:
                key, val = m.group(1).strip(), m.group(2).strip()
                parsed[key] = val

        return {
            "raw_metrics":    raw,
            "parsed_metrics": parsed,
            "platform":       platform or "未知",
            "error": "",
        }
    except Exception as e:
        return {"raw_metrics": "", "parsed_metrics": {}, "platform": platform_hint or "未知", "error": str(e)}


# ════════════════════════════════════════════════
#  节点 2：指标诊断 —— 对每项指标评级并生成报告
# ════════════════════════════════════════════════

_METRIC_ANALYSIS_SCHEMA = """\
请用以下 JSON 格式输出：
{
  "track": "识别到的内容赛道，如：科技数码/美食探店/情感/知识教程等",
  "score": 综合流量健康评分（整数 0-100）,
  "metric_report": "Markdown 格式的指标诊断报告"
}
"""


async def node_analyze_metrics(state: dict[str, Any]) -> dict:
    """对各指标逐一评级，识别赛道，生成诊断报告"""
    if state.get("error"):
        return {}

    raw_metrics = state.get("raw_metrics", "")
    platform    = state.get("platform", "未知")
    track_hint  = state.get("track_hint", "")

    settings = get_settings()
    if not is_llm_configured():
        track = track_hint or "通用"
        return {
            "track": track,
            "score": 0,
            "metric_report": f"（未配置 OPENAI_API_KEY，无法生成诊断报告）\n\n识别到的原始数据：\n{raw_metrics}",
        }

    retry_feedback = state.get("analysis_retry_feedback", "")

    prompt = f"""你是一名资深自媒体数据运营专家。请根据以下从截图中识别到的数据，对该条内容进行指标诊断。

【平台】{platform}
【用户提示赛道】{track_hint or "未指定，请从数据/标题中推断"}

【识别到的数据指标】
{raw_metrics}

【行业基准参考】
{INDUSTRY_BENCHMARKS}
"""

    if retry_feedback:
        prompt += f"\n【⚠️ 上一版问题反馈（请务必修正）】\n{retry_feedback}\n"

    prompt += f"""【分析任务】
1. 首先判断内容所属赛道（科技/美食/情感/知识/娱乐/生活/健身/财经/母婴/游戏等）。
2. 对每一项可见指标：
   - 给出「优秀/良好/一般/较差/极差」的评级（对比行业基准）
   - 用 1–2 句话解释该指标意味着什么问题
3. 找出「最需要改进的核心短板」（1–2 项）。
4. 给出综合流量健康评分（0–100，100 分为该平台该赛道顶级水平）。

{_METRIC_ANALYSIS_SCHEMA}

metric_report 用 Markdown 输出，用表情符号区分评级（🔴差/🟡一般/🟢良好/⭐优秀）。
"""

    try:
        llm = _get_llm(temperature=0.2)
        msg = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = msg.content if hasattr(msg, "content") else str(msg)
        parsed = _parse_json_safe(raw)

        if parsed.get("metric_report"):
            return {
                "track":         parsed.get("track", track_hint or "通用"),
                "score":         int(parsed.get("score", 50)),
                "metric_report": parsed.get("metric_report", raw),
                "error": "",
            }
        return {"track": track_hint or "通用", "score": 50, "metric_report": raw, "error": ""}

    except Exception as e:
        return {"track": track_hint or "通用", "score": 0, "metric_report": raw_metrics, "error": str(e)}


# ════════════════════════════════════════════════
#  节点 3：改进建议生成
# ════════════════════════════════════════════════

async def node_generate_advice(state: dict[str, Any]) -> dict:
    """根据诊断报告与赛道，生成分优先级的改进建议"""
    if state.get("error") and not state.get("metric_report"):
        return {}

    metric_report = state.get("metric_report", "")
    track         = state.get("track", "通用")
    platform      = state.get("platform", "未知")
    score         = state.get("score", 50)
    raw_metrics   = state.get("raw_metrics", "")
    track_hint    = state.get("track_hint", "")

    # 赛道专属知识
    track_key = next((k for k in TRACK_ADVICE_MAP if k in track), None)
    track_knowledge = TRACK_ADVICE_MAP.get(track_key or track, "")

    if not is_llm_configured():
        advice_lines = [
            f"## 📊 综合评分：{score}/100",
            f"**平台**：{platform}  **赛道**：{track}",
            "",
            "## 🔧 改进建议（规则兜底，配置 LLM 后获取深度建议）",
            "",
            "**🔴 优先改进（本周行动）**",
            "1. 对照行业基准，找出最低于均值的指标优先优化",
            "2. 完播率低：检查视频前 5 秒是否有强钩子，去掉无效开场白",
            "3. 点击率低：测试 3 版不同封面+标题的 A/B 对比",
            "",
            "**🟡 中期优化（本月行动）**",
            "4. 互动率低：结尾加互动引导语，回复前 20 条评论塑造评论区氛围",
            "5. 涨粉率低：强化人设标签，每期结尾固定「关注理由」",
            "",
            "**🟢 长期建设**",
            "6. 分析流量来源，若推荐流量低则优化标题/标签关键词",
            "7. 建立选题库，追热点周期控制在热点出现 2–6 小时内发布",
        ]
        if track_knowledge:
            advice_lines += ["", f"**{track} 赛道专属建议**", track_knowledge]
        return {"suggestions": "\n".join(advice_lines)}

    prompt = f"""你是一名自媒体增长顾问，擅长为创作者提供精准、可执行的数据改进方案。

【平台】{platform}
【内容赛道】{track}
【综合评分】{score}/100

【指标诊断报告】
{metric_report}

【{track} 赛道专属知识】
{track_knowledge or "（通用赛道，参考行业通用建议）"}

【任务】
根据以上诊断，生成分优先级的改进建议，要求：
1. **🔴 立即行动（本周）**：针对最严重短板，给 2–3 条具体、可立即执行的操作（如"封面换成…"、"把前 X 秒的 YYY 改成 ZZZ"）。
2. **🟡 短期优化（本月）**：2–3 条需要持续执行的改进策略。
3. **🟢 长期建设（季度）**：1–2 条系统性提升建议。
4. **{track} 赛道专属技巧**：结合赛道特点给 2 条有针对性的独家建议。
5. 最后给一句「本期数据最大亮点」（若有表现好的指标，说出来鼓励一下）。

格式：Markdown，分段清晰，每条建议简洁有力（1–3 句话）。
"""

    try:
        llm = _get_llm(temperature=0.5)
        msg = await llm.ainvoke([HumanMessage(content=prompt)])
        suggestions = msg.content if hasattr(msg, "content") else str(msg)
        return {"suggestions": suggestions, "error": ""}
    except Exception as e:
        return {
            "suggestions": f"建议生成失败（{e}），请参考上方指标诊断报告进行改进。",
            "error": str(e),
        }


# ════════════════════════════════════════════════
#  自检节点：验证诊断报告质量（反思闭环）
# ════════════════════════════════════════════════

_MAX_ANALYSIS_RETRIES = 3
_MIN_REPORT_LENGTH = 80  # 诊断报告最少字符数


def _node_validate_analysis(state: dict[str, Any]) -> dict:
    """
    验证 analyze_metrics 的输出质量。
    若报告过短或评分为 0 且未达重试上限，触发重试。
    """
    retry_count = state.get("analysis_retry_count", 0)
    metric_report = (state.get("metric_report") or "").strip()
    score = state.get("score", 0)
    track = state.get("track", "")
    error = state.get("error", "")

    # 若已有 LLM 错误且重试次数已满，放行
    if error and retry_count >= _MAX_ANALYSIS_RETRIES:
        return {"needs_retry": False}

    issues: list[str] = []
    if len(metric_report) < _MIN_REPORT_LENGTH:
        issues.append(f"诊断报告过短（{len(metric_report)}<{_MIN_REPORT_LENGTH}字）")
    if not track or track == "通用":
        issues.append("未识别到具体内容赛道")
    if score == 0 and retry_count < _MAX_ANALYSIS_RETRIES:
        issues.append("综合评分为 0，可能解析异常")

    if issues and retry_count < _MAX_ANALYSIS_RETRIES:
        logger.warning(
            f"诊断报告质量不合格（第{retry_count + 1}次），触发重试。问题：{'; '.join(issues)}"
        )
        return {
            "needs_retry": True,
            "analysis_retry_count": retry_count + 1,
            "analysis_retry_feedback": (
                f"上次诊断存在问题：{'；'.join(issues)}。"
                f"请严格按 JSON 格式输出完整的指标诊断报告，逐个指标给出评级与分析。"
            ),
        }

    if issues:
        logger.warning(f"诊断报告质量不合格但已达最大重试次数({_MAX_ANALYSIS_RETRIES})，使用当前结果")

    return {"needs_retry": False}


# ════════════════════════════════════════════════
#  图构建
# ════════════════════════════════════════════════


def create_data_analysis_agent():
    """构建数据分析 LangGraph（含反思闭环），返回编译后的图。"""
    graph = StateGraph(DataAnalysisState)

    graph.add_node("extract_metrics",    node_extract_metrics)
    graph.add_node("analyze_metrics",    node_analyze_metrics)
    graph.add_node("validate_analysis",  _node_validate_analysis)
    graph.add_node("generate_advice",    node_generate_advice)

    graph.set_entry_point("extract_metrics")
    graph.add_edge("extract_metrics", "analyze_metrics")
    graph.add_edge("analyze_metrics", "validate_analysis")

    # 条件边：验证通过 → 生成建议；验证失败 → 重新诊断（最多 3 次）
    graph.add_conditional_edges(
        "validate_analysis",
        lambda s: "analyze_metrics" if s.get("needs_retry") else "generate_advice",
        {
            "analyze_metrics": "analyze_metrics",
            "generate_advice": "generate_advice",
        },
    )
    graph.add_edge("generate_advice", END)

    return graph.compile()


async def run_data_analysis_agent(
    image_data_url: str,
    image_filename: str = "screenshot.jpg",
    platform_hint: str = "",
    track_hint: str = "",
) -> dict:
    """
    运行数据分析 Agent。

    返回字段：
        platform        str  – 识别到的平台
        track           str  – 内容赛道
        raw_metrics     str  – Vision 识别到的原始指标文本
        parsed_metrics  dict – 结构化指标
        metric_report   str  – 各指标诊断（Markdown）
        suggestions     str  – 改进建议（Markdown）
        score           int  – 综合流量健康评分 0–100
        error           str  – 异常信息
    """
    initial: DataAnalysisState = {
        "image_data_url": image_data_url,
        "image_filename":  image_filename,
        "platform_hint":   platform_hint,
        "track_hint":      track_hint,
    }
    app = create_data_analysis_agent()
    if hasattr(app, "ainvoke"):
        final = await app.ainvoke(initial)
    else:
        final = await asyncio.to_thread(app.invoke, initial)

    return {
        "platform":       final.get("platform") or platform_hint or "未知",
        "track":          final.get("track") or track_hint or "未知",
        "raw_metrics":    final.get("raw_metrics") or "",
        "parsed_metrics": final.get("parsed_metrics") or {},
        "metric_report":  final.get("metric_report") or "",
        "suggestions":    final.get("suggestions") or "",
        "score":          final.get("score") or 0,
        "error":          final.get("error") or "",
    }
