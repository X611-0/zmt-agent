"""
内容生成 Agent：LangGraph 编排

节点流程：
  fetch_hot_context   ── 从实时热搜中提取与 topic 相关的背景
        │
  rag_recall          ── FAISS 语义检索历史爆款案例
        │
  generate_copy       ── LLM 生成标题 + 正文 + 话题标签（JSON 输出）
        │
  generate_image_prompts ── LLM 生成配图描述列表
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
from app.services import rag_service
from app.services.hotspot_fetcher import fetch_all_platforms

from .state import ContentGenState

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────
#  平台风格配置
# ────────────────────────────────────────────────

PLATFORM_STYLE: dict[str, str] = {
    "weibo":        "简短有力，情绪感强，适合 140 字内；开头直接抛观点或金句。",
    "zhihu":        "深度分析，有数据有逻辑，适合 500–2000 字；用小标题分层。",
    "douyin":       "口播脚本风格，开头 3 秒钩子，节奏感强，总时长约 60 秒（200–300 字）。",
    "xiaohongshu":  "亲切种草，标题带数字或emoji，正文分段短，配合关键词堆砌。",
    "bilibili":     "UP主口语风格，有趣有料，适合 300–500 字口播稿；可加【弹幕引导语】。",
}

CONTENT_TYPE_HINT: dict[str, str] = {
    "post":    "短帖/微博",
    "thread":  "长文/知乎回答",
    "script":  "短视频口播脚本",
    "note":    "图文笔记（小红书风格）",
}

# ────────────────────────────────────────────────
#  节点 1：热点召回
# ────────────────────────────────────────────────


async def node_fetch_hot_context(state: dict[str, Any]) -> dict:
    """从实时热搜中匹配与 topic 相关的条目，拼成背景文本"""
    topic = (state.get("topic") or "").strip()
    if not topic:
        return {"hot_context": "", "error": "topic 不能为空"}

    try:
        lists = await fetch_all_platforms()
    except Exception as e:
        logger.warning(f"热搜拉取失败，跳过热点背景: {e}")
        return {"hot_context": "", "error": ""}

    # 简单关键词匹配（topic 中的任意词）
    keywords = [kw.strip() for kw in re.split(r"[，,\s]+", topic) if kw.strip()]
    matched: list[str] = []
    for pl in lists:
        for item in pl.items[:30]:
            if any(kw in item.title for kw in keywords):
                hot_str = f"（热度 {item.hot_value}）" if item.hot_value else ""
                matched.append(f"[{pl.platform_name}] {item.title}{hot_str}")

    hot_context = "\n".join(matched[:15]) if matched else ""
    return {"hot_context": hot_context, "error": ""}


# ────────────────────────────────────────────────
#  节点 2：RAG 召回
# ────────────────────────────────────────────────


def node_rag_recall(state: dict[str, Any]) -> dict:
    """FAISS 语义检索，召回历史爆款案例作为参考"""
    topic = (state.get("topic") or "").strip()
    account_focus = (state.get("account_focus") or "").strip()
    query = f"{topic} {account_focus}".strip()

    try:
        hits = rag_service.search(query, top_k=5)
    except Exception as e:
        logger.warning(f"RAG 检索失败: {e}")
        hits = []

    return {"rag_cases": hits}


# ────────────────────────────────────────────────
#  节点 3：文案生成（标题 + 正文 + hashtags）
# ────────────────────────────────────────────────

_COPY_SCHEMA = """\
请严格用以下 JSON 格式输出，不要输出任何额外内容：
{
  "title": "标题文本",
  "copy": "正文文案文本",
  "hashtags": ["标签1", "标签2", "标签3"]
}"""


def _build_copy_prompt(state: dict[str, Any]) -> str:
    topic = state.get("topic", "")
    platform = state.get("platform", "weibo")
    account_focus = state.get("account_focus", "")
    content_type = state.get("content_type", "post")
    reference_analysis = state.get("reference_analysis", "")
    hot_context = state.get("hot_context", "")
    rag_cases = state.get("rag_cases") or []

    style_hint = PLATFORM_STYLE.get(platform, "")
    type_hint = CONTENT_TYPE_HINT.get(content_type, content_type)

    rag_text = ""
    if rag_cases:
        parts = []
        for i, c in enumerate(rag_cases[:3], 1):
            parts.append(
                f"案例{i}：《{c.get('title', '')}》\n"
                f"  平台：{c.get('platform', '')}  话题：{c.get('topic', '')}  标签：{c.get('tags', '')}\n"
                f"  热度参考：点赞 {c.get('likes', '-')}  阅读 {c.get('views', '-')}"
            )
        rag_text = "\n".join(parts)

    retry_feedback = state.get("copy_retry_feedback", "")

    prompt = f"""你是一名顶级自媒体内容创作者，擅长结合热点和爆款规律创作高流量内容。

【创作任务】
- 选题关键词：{topic}
- 目标平台：{platform}（{type_hint}）
- 账号定位：{account_focus or "通用"}
- 平台写作风格要求：{style_hint}

"""
    if hot_context:
        prompt += f"【当前相关热搜背景】\n{hot_context}\n\n"

    if rag_text:
        prompt += f"【历史爆款案例参考（请学习其选题角度和写作结构，不要照抄）】\n{rag_text}\n\n"
    if reference_analysis:
        prompt += f"【爆款拆解原因参考（请结合这些原因强化你的生成）】\n{reference_analysis}\n\n"
    if retry_feedback:
        prompt += f"【⚠️ 上一版问题反馈（请务必修正）】\n{retry_feedback}\n\n"

    prompt += f"""【输出要求】
{_COPY_SCHEMA}

注意：
1. 标题要有吸引力，可用数字、反问、悬念等技巧。
2. 正文严格按平台风格创作，不要超出字数范围。
3. hashtags 返回 3–6 个，不含 # 符号。
"""
    return prompt


def _parse_json_output(text: str) -> dict:
    """从 LLM 输出中稳健提取 JSON，兼容 markdown 代码块"""
    text = text.strip()
    # 去掉 ```json ... ``` 包裹
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if match:
        text = match.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # 尝试提取第一个 { ... }
        brace_match = re.search(r"\{[\s\S]+\}", text)
        if brace_match:
            try:
                return json.loads(brace_match.group())
            except Exception:
                pass
    return {}


def _fallback_copy(state: dict[str, Any]) -> dict:
    """无 LLM 时的规则兜底"""
    topic = state.get("topic", "未知选题")
    platform = state.get("platform", "weibo")
    rag_cases = state.get("rag_cases") or []

    title = f"关于「{topic}」你不得不知道的事"
    if rag_cases:
        ref_title = rag_cases[0].get("title", "")
        copy = (
            f"# {title}\n\n"
            f"当前热点聚焦在「{topic}」，参考爆款案例《{ref_title}》的思路，"
            f"建议从用户痛点切入，提供真实案例 + 行动建议，引发共鸣。\n\n"
            f"（未配置 OPENAI_API_KEY，此为规则兜底文案，请配置 LLM 后重试）"
        )
    else:
        copy = (
            f"# {title}\n\n"
            f"围绕「{topic}」展开创作，结合当前热点切入，"
            f"从受众视角出发，提供有价值的观点或实用信息。\n\n"
            f"（未配置 OPENAI_API_KEY，此为规则兜底文案）"
        )
    hashtags = [topic, platform, "自媒体运营", "热点"]
    return {"title": title, "copy": copy, "hashtags": hashtags}


async def node_generate_copy(state: dict[str, Any]) -> dict:
    """调用 LLM 生成标题 + 正文 + hashtags；无 LLM 则规则兜底"""
    if not is_llm_configured():
        return _fallback_copy(state)

    prompt = _build_copy_prompt(state)
    try:
        llm = get_llm(temperature=0.7)
        msg = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = msg.content if hasattr(msg, "content") else str(msg)
        parsed = _parse_json_output(raw)
        return {
            "title": parsed.get("title", ""),
            "copy": parsed.get("copy", raw),
            "hashtags": parsed.get("hashtags", []),
            "error": "",
        }
    except Exception as e:
        fallback = _fallback_copy(state)
        fallback["error"] = str(e)
        return fallback


# ────────────────────────────────────────────────
#  节点 4：配图描述生成
# ────────────────────────────────────────────────


def _build_image_prompt_prompt(state: dict[str, Any]) -> str:
    title = state.get("title", "")
    copy = state.get("copy", "")
    platform = state.get("platform", "weibo")
    content_type = state.get("content_type", "post")

    # 不同平台所需配图数量
    img_count_map = {
        "xiaohongshu": 4, "weibo": 2, "zhihu": 2,
        "douyin": 1, "bilibili": 1,
    }
    count = img_count_map.get(platform, 2)
    if content_type == "script":
        count = 1  # 脚本只需封面

    return f"""根据以下自媒体内容，生成 {count} 张配图的文字描述（中文），用于指导 AI 绘图工具生成配图。

标题：{title}
正文摘要：{copy[:300]}
目标平台：{platform}

要求：
1. 每条描述 20–50 字，描述画面构图、色调、主体元素。
2. 风格与平台调性一致（小红书清新、抖音醒目、知乎简约）。
3. 避免出现真实人脸或品牌 logo。
4. 严格用 JSON 数组输出，如：["描述1", "描述2"]
"""


async def node_generate_image_prompts(state: dict[str, Any]) -> dict:
    """生成配图描述列表"""
    if not is_llm_configured():
        # 规则兜底：生成通用描述
        topic = state.get("topic", "")
        fallback_prompts = [
            f"以「{topic}」为主题的简洁信息图，白底，蓝色系配色，现代扁平风格",
            f"与「{topic}」相关的场景插画，温暖色调，无文字，营造氛围感",
        ]
        return {"image_prompts": fallback_prompts[:2]}

    prompt = _build_image_prompt_prompt(state)
    try:
        llm = get_llm(temperature=0.6)
        msg = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = msg.content if hasattr(msg, "content") else str(msg)

        # 提取 JSON 数组
        arr_match = re.search(r"\[[\s\S]+?\]", raw)
        if arr_match:
            try:
                prompts = json.loads(arr_match.group())
                if isinstance(prompts, list):
                    return {"image_prompts": [str(p) for p in prompts], "error": ""}
            except Exception:
                pass
        # 兜底：按行分割
        lines = [l.strip().lstrip("0123456789.-、。") for l in raw.splitlines() if l.strip()]
        return {"image_prompts": lines[:4], "error": ""}
    except Exception as e:
        return {
            "image_prompts": [f"与「{state.get('topic', '')}」主题相关的配图"],
            "error": str(e),
        }


# ────────────────────────────────────────────────
#  自检节点：验证文案质量（反思闭环）
# ────────────────────────────────────────────────

_MAX_COPY_RETRIES = 3
_MIN_COPY_LENGTH = 30     # 正文最少字符数
_MIN_TITLE_LENGTH = 4     # 标题最少字符数


def _node_validate_copy(state: dict[str, Any]) -> dict:
    """
    验证 generate_copy 的输出质量。
    若质量不合格且未超过重试上限，标记 needs_retry 让图回到 generate_copy。
    """
    retry_count = state.get("copy_retry_count", 0)
    title = (state.get("title") or "").strip()
    copy = (state.get("copy") or "").strip()
    hashtags = state.get("hashtags") or []
    error = state.get("error", "")

    # 若已有 LLM 错误且重试次数已满，直接放行（使用兜底内容）
    if error and retry_count >= _MAX_COPY_RETRIES:
        return {"needs_retry": False}

    # 检查内容质量
    issues: list[str] = []
    if len(title) < _MIN_TITLE_LENGTH:
        issues.append(f"标题过短（{len(title)}<{_MIN_TITLE_LENGTH}字）")
    if len(copy) < _MIN_COPY_LENGTH:
        issues.append(f"正文过短（{len(copy)}<{_MIN_COPY_LENGTH}字）")
    if not hashtags or len(hashtags) == 0:
        issues.append("缺少话题标签")

    if issues and retry_count < _MAX_COPY_RETRIES:
        logger.warning(
            f"文案质量不合格（第{retry_count + 1}次），触发重试。问题：{'; '.join(issues)}"
        )
        return {
            "needs_retry": True,
            "copy_retry_count": retry_count + 1,
            "copy_retry_feedback": f"上次输出存在问题：{'；'.join(issues)}。请改进后重新输出完整 JSON。",
        }

    if issues:
        logger.warning(f"文案质量不合格但已达最大重试次数({_MAX_COPY_RETRIES})，使用当前结果")

    return {"needs_retry": False}


# ────────────────────────────────────────────────
#  图构建
# ────────────────────────────────────────────────


def create_content_gen_agent():
    """构建内容生成 LangGraph（含反思闭环），返回编译后的图。"""
    graph = StateGraph(ContentGenState)

    graph.add_node("fetch_hot_context",      node_fetch_hot_context)
    graph.add_node("rag_recall",             node_rag_recall)
    graph.add_node("generate_copy",          node_generate_copy)
    graph.add_node("validate_copy",          _node_validate_copy)
    graph.add_node("generate_image_prompts", node_generate_image_prompts)

    graph.set_entry_point("fetch_hot_context")
    graph.add_edge("fetch_hot_context",      "rag_recall")
    graph.add_edge("rag_recall",             "generate_copy")
    graph.add_edge("generate_copy",          "validate_copy")

    # 条件边：验证通过 → 生成配图；验证失败 → 重新生成文案（最多 3 次）
    graph.add_conditional_edges(
        "validate_copy",
        lambda s: "generate_copy" if s.get("needs_retry") else "generate_image_prompts",
        {
            "generate_copy":          "generate_copy",
            "generate_image_prompts": "generate_image_prompts",
        },
    )
    graph.add_edge("generate_image_prompts", END)

    return graph.compile()


async def run_content_gen_agent(
    topic: str,
    platform: str = "weibo",
    account_focus: str = "",
    content_type: str = "post",
    reference_analysis: str = "",
) -> dict:
    """
    运行内容生成 Agent。

    返回字段：
        title          str
        copy           str
        image_prompts  list[str]
        hashtags       list[str]
        hot_context    str
        rag_cases      list[dict]
        error          str
    """
    initial: ContentGenState = {
        "topic":         topic,
        "platform":      platform,
        "account_focus": account_focus,
        "content_type":  content_type,
        "reference_analysis": reference_analysis,
    }
    app = create_content_gen_agent()
    if hasattr(app, "ainvoke"):
        final = await app.ainvoke(initial)
    else:
        final = await asyncio.to_thread(app.invoke, initial)

    return {
        "title":         final.get("title") or "",
        "copy":          final.get("copy") or "",
        "image_prompts": final.get("image_prompts") or [],
        "hashtags":      final.get("hashtags") or [],
        "hot_context":   final.get("hot_context") or "",
        "rag_cases":     final.get("rag_cases") or [],
        "error":         final.get("error") or "",
    }
