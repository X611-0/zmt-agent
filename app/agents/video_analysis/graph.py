"""
爆款拆解 Agent：LangGraph 编排（视频 + 图文）

节点流程：
  fetch_source_info  ── 自动识别并抓取视频/图文元数据
          │
  analyze_viral      ── LLM 分析爆款原因（选题/钩子/节奏/情绪/互动设计等维度）
          │
  generate_script    ── LLM 生成借鉴脚本（结合账号定位与目标平台风格）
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
from app.services.video_fetcher import (
    fetch_article_info,
    fetch_video_info,
    is_probably_video_url,
)

from .state import VideoAnalysisState

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════
#  平台写作风格（借鉴脚本用）
# ════════════════════════════════════════════════

PLATFORM_STYLE: dict[str, str] = {
    "douyin":       "短视频口播脚本，开头 3 秒必须有强钩子，节奏紧凑，60–90 秒内，口语化，结尾引导互动。",
    "bilibili":     "UP 主口播稿，可适当加弹幕引导，有深度有趣味，3–10 分钟，结构清晰。",
    "xiaohongshu":  "图文笔记，标题+正文分段，亲切种草语气，搭配场景描述与配图建议。",
    "weibo":        "短帖，140 字内，情绪鲜明，开头金句或悬念，结尾互动问题。",
    "zhihu":        "深度长文，有数据有逻辑，小标题分层，适合问答/专栏。",
    "kuaishou":     "快手口播，接地气、情绪浓，开头直接痛点，时长 30–60 秒。",
    "youtube":      "中文 YouTube 视频脚本，开头抛问题，中间有起伏，结尾 CTA。",
}


# ════════════════════════════════════════════════
#  工具函数
# ════════════════════════════════════════════════

def _format_source_for_prompt(info: dict[str, Any], source_kind: str) -> str:
    """把统一 source_info 格式化为 LLM 可读文本"""
    parts: list[str] = []
    if source_kind == "video":
        parts.append(f"内容类型：视频")
        parts.append(f"标题：{info.get('title', '')}")
        parts.append(
            f"平台：{info.get('platform', '')}  时长：{info.get('duration', 0)}s  发布：{info.get('upload_date', '')}"
        )
        parts.append(f"作者/UP主：{info.get('uploader', '')}")
    else:
        parts.append(f"内容类型：图文")
        parts.append(f"标题：{info.get('title', '')}")
        parts.append(f"平台：{info.get('platform', '')}  发布：{info.get('publish_date', '')}")
        parts.append(f"作者：{info.get('author', '')}")

    stats: list[str] = []
    if info.get("view_count") is not None: stats.append(f"播放 {info['view_count']:,}")
    if info.get("like_count") is not None: stats.append(f"点赞 {info['like_count']:,}")
    if info.get("comment_count") is not None: stats.append(f"评论 {info['comment_count']:,}")
    if info.get("repost_count") is not None: stats.append(f"转发/收藏 {info['repost_count']:,}")
    if stats:
        parts.append("互动数据：" + "  |  ".join(stats))

    tags = info.get("tags") or []
    if tags:
        parts.append(f"标签：{', '.join(tags[:10])}")
    categories = info.get("categories") or []
    if categories:
        parts.append(f"分类：{', '.join(categories)}")
    description = info.get("description") or ""
    if description:
        parts.append(f"\n内容简介：\n{description[:600]}")
    chapters = info.get("chapters") or []
    if chapters:
        parts.append(f"\n章节结构：\n" + "\n".join(f"  - {c}" for c in chapters))
    subtitles = info.get("subtitles") or ""
    if subtitles:
        parts.append(f"\n字幕/文案（节选 1500 字）：\n{subtitles[:1500]}")
    content_text = info.get("content_text") or ""
    if content_text:
        parts.append(f"\n正文（节选 1500 字）：\n{content_text[:1500]}")
    top_comments = info.get("top_comments") or []
    if top_comments:
        comment_lines = [
            f"  [{c.get('likes', 0)}赞] {c.get('author', '')}：{str(c.get('text', ''))[:100]}"
            for c in top_comments[:10]
        ]
        parts.append(f"\n热门评论（Top{len(comment_lines)}）：\n" + "\n".join(comment_lines))

    return "\n".join(parts)


def _parse_json_safe(text: str) -> dict:
    """健壮提取 JSON，兼容 markdown 代码块"""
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


# ════════════════════════════════════════════════
#  节点 1：抓取视频信息
# ════════════════════════════════════════════════


async def node_fetch_video_info(state: dict[str, Any]) -> dict:
    url = (state.get("source_url") or state.get("video_url") or "").strip()
    if not url:
        return {"error": "source_url 不能为空"}

    requested_kind = (state.get("source_kind") or "auto").strip().lower()
    if requested_kind not in {"auto", "video", "article"}:
        requested_kind = "auto"

    source_kind = requested_kind
    if source_kind == "auto":
        source_kind = "video" if is_probably_video_url(url) else "article"

    if source_kind == "video":
        info = await fetch_video_info(url)
        if info.error:
            # 自动模式时，视频抓取失败就尝试图文抓取兜底
            if requested_kind == "auto":
                article = await fetch_article_info(url)
                if not article.error:
                    return {
                        "source_kind": "article",
                        "source_info": article.model_dump(),
                        "error": "",
                    }
            return {"source_kind": "video", "source_info": info.model_dump(), "error": f"视频信息获取失败: {info.error}"}
        return {"source_kind": "video", "source_info": info.model_dump(), "error": ""}

    article = await fetch_article_info(url)
    if article.error:
        return {"source_kind": "article", "source_info": article.model_dump(), "error": f"图文信息获取失败: {article.error}"}
    return {"source_kind": "article", "source_info": article.model_dump(), "error": ""}


# ════════════════════════════════════════════════
#  节点 2：爆款原因分析
# ════════════════════════════════════════════════

_ANALYSIS_SCHEMA = """\
请用以下 JSON 格式输出，不要输出额外内容：
{
  "key_points": ["爆点1", "爆点2", "爆点3"],
  "analysis": "Markdown 格式的完整分析报告"
}"""

_ANALYSIS_DIMENSIONS = """\
请从以下维度进行分析（每个维度 2–4 句，有数据有论据）：
1. 【选题与话题性】  为什么这个话题会引发广泛关注？踩中了哪些大众痛点或好奇心？
2. 【标题/封面钩子】 标题或开头几秒用了什么技巧吸引点击？（悬念/数字/反常识/情绪等）
3. 【内容结构与节奏】 内容如何展开？有没有起伏设计？信息密度是否合理？
4. 【情绪与共鸣设计】 激发了观众哪种情绪（愤怒/感动/惊喜/认同）？通过什么手法实现？
5. 【互动引导设计】  评论区有哪些高赞评论？内容是否故意留了"槽点"或"共鸣点"促进互动？
6. 【发布时机与平台算法】 发布时间、标签选择是否有利于推流？
7. 【总结：核心爆点关键词】 用 3–5 个词概括这条内容为什么火。"""


def _build_analysis_prompt(info: dict[str, Any], source_kind: str) -> str:
    source_text = _format_source_for_prompt(info, source_kind)
    kind_cn = "视频" if source_kind == "video" else "图文"
    return f"""你是一名顶级自媒体内容分析师，专注于研究爆款内容的底层逻辑。

以下是一条爆款{kind_cn}的详细信息：
────────────────────────────────
{source_text}
────────────────────────────────

{_ANALYSIS_DIMENSIONS}

输出格式：
{_ANALYSIS_SCHEMA}

analysis 字段请使用 Markdown（带 ## 标题分层），内容详尽专业。
"""


def _fallback_analysis(info: VideoInfo) -> dict:
    """无 LLM 时的规则兜底分析"""
    key_points = []
    title = str(info.get("title") or "")
    view_count = info.get("view_count")
    like_count = info.get("like_count")
    tags = info.get("tags") or []
    if title:
        key_points.append(f"标题关键词: {title[:20]}")
    if view_count and view_count > 100000:
        key_points.append("百万播放量级，流量池大")
    if like_count and view_count:
        ratio = like_count / max(view_count, 1)
        if ratio > 0.05:
            key_points.append(f"高点赞率 {ratio:.1%}，内容质量强")
    if tags:
        key_points.append(f"标签精准: {', '.join(tags[:3])}")

    analysis = f"""## 视频基本信息
- **标题**：{title}
- **平台**：{info.get('platform', '-')} | **时长**：{info.get('duration', 0)}s
- **播放量**：{view_count or '-'} | **点赞**：{like_count or '-'}

## 初步爆款判断
（未配置 OPENAI_API_KEY，以下为规则分析，配置 LLM 后可获得深度分析）

基于互动数据，该内容在「{info.get('platform', '-')}」平台表现{"突出" if (view_count or 0) > 100000 else "良好"}。
标题「{title[:50]}」具备一定的点击吸引力。

## 建议参考方向
1. 研究其标题结构，分析是否使用了数字/反问/悬念等技巧
2. 观察评论区高赞评论，找出观众最有共鸣的点
3. 注意其发布时间与话题标签选择
"""
    return {"key_points": key_points, "analysis": analysis}


async def node_analyze_viral(state: dict[str, Any]) -> dict:
    """分析爆款原因，生成结构化报告"""
    if state.get("error"):
        return {}

    info: dict[str, Any] = state.get("source_info") or {}
    source_kind = state.get("source_kind", "video")
    if not info:
        return {"error": "缺少内容信息"}

    if not is_llm_configured():
        result = _fallback_analysis(info)
        return {"analysis": result["analysis"], "key_points": result["key_points"]}

    prompt = _build_analysis_prompt(info, source_kind)
    try:
        llm = get_llm(temperature=0.3)
        msg = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = msg.content if hasattr(msg, "content") else str(msg)
        parsed = _parse_json_safe(raw)

        if parsed.get("analysis"):
            return {
                "analysis":   parsed.get("analysis", raw),
                "key_points": parsed.get("key_points", []),
                "error": "",
            }
        # JSON 解析失败，原文当 analysis
        return {"analysis": raw, "key_points": [], "error": ""}

    except Exception as e:
        result = _fallback_analysis(info)
        return {"analysis": result["analysis"], "key_points": result["key_points"], "error": str(e)}


# ════════════════════════════════════════════════
#  节点 3：借鉴脚本生成
# ════════════════════════════════════════════════

_SCRIPT_SCHEMA = """\
请用以下 JSON 格式输出：
{
  "script_outline": ["第一部分：xxx", "第二部分：xxx", "..."],
  "script": "完整脚本全文（Markdown 格式，带分段标注）"
}"""


def _build_script_prompt(state: dict[str, Any]) -> str:
    info: dict[str, Any] = state.get("source_info") or {}
    analysis: str   = state.get("analysis", "")
    key_points: list = state.get("key_points", [])
    target_platform: str = state.get("target_platform", "douyin")
    account_focus: str   = state.get("account_focus", "")

    style = PLATFORM_STYLE.get(target_platform, PLATFORM_STYLE["douyin"])
    kp_text = "、".join(key_points) if key_points else "参见上方分析"

    # 视频摘要（给脚本生成足够上下文）
    ref_summary = (
        f"《{info.get('title', '')}》- {info.get('platform', '')}，"
        f"时长{info.get('duration', 0)}s，播放{info.get('view_count') or '未知'}"
    )
    if info.get("subtitles"):
        ref_summary += f"\n字幕节选：{str(info.get('subtitles'))[:800]}"
    if info.get("content_text"):
        ref_summary += f"\n正文节选：{str(info.get('content_text'))[:800]}"

    return f"""你是一名顶级自媒体内容创作者，擅长借鉴爆款视频的核心思路并创作原创脚本。

【参考视频信息】
{ref_summary}

【该视频的核心爆点】
{kp_text}

【爆款原因分析摘要】
{analysis[:1200]}

【创作要求】
- 目标发布平台：{target_platform}
- 平台风格要求：{style}
- 账号定位/领域：{account_focus or "通用，不限定领域"}

【任务】
基于以上分析，以「借鉴爆款结构与爆点，创作完全不同的原创内容」为原则，
围绕同一话题或可迁移的选题角度，为上述账号创作一份完整脚本。

要求：
1. 不得直接抄袭原视频文案，必须原创。
2. 严格按目标平台风格。
3. 脚本要有明确的开头钩子、内容展开、结尾 CTA（行动引导）。
4. script_outline 列出 3–6 个段落/分镜标题。
5. script 是完整可朗读/发布的脚本，用 Markdown 分段（## 开头钩子、## 正文、## 结尾 CTA）。

{_SCRIPT_SCHEMA}
"""


def _fallback_script(state: dict[str, Any]) -> dict:
    info: dict[str, Any] = state.get("source_info") or {}
    target_platform  = state.get("target_platform", "douyin")
    account_focus    = state.get("account_focus", "")
    key_points: list = state.get("key_points", [])

    topic = str(info.get("title")) if info else "该话题"
    kp    = "、".join(key_points[:3]) if key_points else "待分析"
    outline = ["开头钩子（3秒吸引注意）", "核心内容展开（1-3个要点）", "结尾互动引导"]
    script = f"""## 开头钩子（3秒）
你知道「{topic[:30]}」背后隐藏了什么秘密吗？（悬念钩子）

## 核心内容
[基于爆点「{kp}」展开，结合账号定位「{account_focus or "通用"}」创作]

1. 第一个核心观点 + 案例/数据支撑
2. 第二个核心观点 + 与受众的共鸣点
3. 实用建议或反转性结论

## 结尾 CTA
如果你也有类似经历，评论区告诉我！觉得有用的话点个赞，我会持续更新{account_focus or "这类内容"}。

---
（未配置 OPENAI_API_KEY，此为脚本框架，配置 LLM 后可生成完整脚本）
"""
    return {"script_outline": outline, "script": script}


async def node_generate_script(state: dict[str, Any]) -> dict:
    """根据爆款分析生成借鉴脚本"""
    if state.get("error") and not state.get("analysis"):
        return {}

    if not is_llm_configured():
        result = _fallback_script(state)
        return {"script_outline": result["script_outline"], "script": result["script"]}

    prompt = _build_script_prompt(state)
    try:
        llm = get_llm(temperature=0.75)
        msg = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = msg.content if hasattr(msg, "content") else str(msg)
        parsed = _parse_json_safe(raw)

        if parsed.get("script"):
            return {
                "script_outline": parsed.get("script_outline", []),
                "script":         parsed.get("script", raw),
                "error": "",
            }
        return {"script_outline": [], "script": raw, "error": ""}

    except Exception as e:
        result = _fallback_script(state)
        return {"script_outline": result["script_outline"], "script": result["script"], "error": str(e)}


# ════════════════════════════════════════════════
#  图构建
# ════════════════════════════════════════════════


def create_video_analysis_agent():
    """构建爆款拆解 LangGraph，返回编译后的图。"""
    graph = StateGraph(VideoAnalysisState)

    graph.add_node("fetch_video_info",  node_fetch_video_info)
    graph.add_node("analyze_viral",     node_analyze_viral)
    graph.add_node("generate_script",   node_generate_script)

    graph.set_entry_point("fetch_video_info")
    graph.add_edge("fetch_video_info", "analyze_viral")
    graph.add_edge("analyze_viral",    "generate_script")
    graph.add_edge("generate_script",  END)

    return graph.compile()


async def run_video_analysis_agent(
    source_url: str,
    target_platform: str = "douyin",
    account_focus: str = "",
    source_kind: str = "auto",
) -> dict:
    """
    运行爆款拆解 Agent（支持视频 + 图文）。

    返回字段：
        source_kind     str   – 内容类型：video/article
        source_info     dict  – 元数据（视频或图文）
        analysis        str   – 爆款原因分析（Markdown）
        key_points      list  – 核心爆点关键词
        script_outline  list  – 脚本大纲
        script          str   – 完整借鉴脚本
        error           str   – 异常信息
    """
    initial: VideoAnalysisState = {
        "source_url":       source_url,
        "source_kind":      source_kind,
        "target_platform": target_platform,
        "account_focus":   account_focus,
    }
    app = create_video_analysis_agent()
    if hasattr(app, "ainvoke"):
        final = await app.ainvoke(initial)
    else:
        final = await asyncio.to_thread(app.invoke, initial)

    raw_info = final.get("source_info")
    info_dict = {}
    if raw_info is not None:
        info_dict = raw_info.model_dump() if hasattr(raw_info, "model_dump") else dict(raw_info)

    return {
        "source_kind":    final.get("source_kind") or source_kind,
        "source_info":    info_dict,
        "video_info":     info_dict,  # 兼容旧前端字段
        "analysis":       final.get("analysis") or "",
        "key_points":     final.get("key_points") or [],
        "script_outline": final.get("script_outline") or [],
        "script":         final.get("script") or "",
        "error":          final.get("error") or "",
    }
