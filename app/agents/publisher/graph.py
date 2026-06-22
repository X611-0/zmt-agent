"""
半自动发布 Agent：LangGraph 编排

节点流程：
  precheck         ── 格式/字数/违禁词预检，输出 checklist + warnings
       │
  adapt_content    ── LLM 对正文做平台规范化适配（字数裁剪/标签格式/表情补充等）
       │
  build_payload    ── 组装最终发布 payload（JSON）+ 人类可读预览
       │
      END

"人工审核"不在 LangGraph 内部——它是 DB 状态机的一个等待节点：
  create_task() → status=pending_review → 用户调用 /approve → 再触发本 Agent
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

from .state import PublishAgentState

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════
#  平台规格表
# ════════════════════════════════════════════════

PLATFORM_SPEC: dict[str, dict] = {
    "douyin": {
        "name":          "抖音",
        "max_title":     55,
        "max_content":   2200,
        "hashtag_fmt":   "#{tag}",
        "max_hashtags":  10,
        "notes":         "标题不超过55字；正文含话题标签；开头强钩子；结尾加互动引导。",
    },
    "bilibili": {
        "name":          "哔哩哔哩",
        "max_title":     80,
        "max_content":   None,   # 无限制
        "hashtag_fmt":   "#{tag}",
        "max_hashtags":  5,
        "notes":         "标题不超过80字；分区/标签要准确；简介写清楚视频亮点。",
    },
    "xiaohongshu": {
        "name":          "小红书",
        "max_title":     20,
        "max_content":   1000,
        "hashtag_fmt":   "#{tag}",
        "max_hashtags":  30,
        "notes":         "标题20字内含关键词；正文分段，每段不超过4行；大量话题标签；结尾引导收藏+关注。",
    },
    "weibo": {
        "name":          "微博",
        "max_title":     None,
        "max_content":   2000,
        "hashtag_fmt":   "#{tag}#",
        "max_hashtags":  10,
        "notes":         "正文在200字以内效果更好；话题#Tag#格式；@相关大V可扩大传播。",
    },
    "zhihu": {
        "name":          "知乎",
        "max_title":     100,
        "max_content":   None,
        "hashtag_fmt":   None,   # 知乎不用 hashtag
        "max_hashtags":  0,
        "notes":         "回答/文章要有完整论点；引用数据/案例；结尾点题。",
    },
}

# 常见违禁词（示例，实际应接平台 API 审核或扩充）
_BANNED_PATTERNS = [
    r"发财",r"暴富",r"一夜暴利",r"私信我",r"加[我微]?信",
    r"微信号",r"代购",r"刷单",r"兼职.*日入",r"低价.*发票",
]


# ════════════════════════════════════════════════
#  节点 1：预检查
# ════════════════════════════════════════════════


def node_precheck(state: dict[str, Any]) -> dict:
    """格式/字数/违禁词预检，生成 checklist 和 warnings"""
    platform    = state.get("platform", "douyin")
    title       = state.get("title", "")
    content     = state.get("content", "")
    hashtags_str = state.get("hashtags", "")
    spec        = PLATFORM_SPEC.get(platform, PLATFORM_SPEC["douyin"])

    checklist: list[str] = []
    warnings:  list[str] = []

    # 字数检查
    if spec["max_title"] and len(title) > spec["max_title"]:
        warnings.append(f"⚠️ 标题超出 {spec['name']} 限制（{len(title)}/{spec['max_title']}字），将自动截断")
    else:
        checklist.append(f"✅ 标题字数合规（{len(title)}字）")

    if spec["max_content"] and len(content) > spec["max_content"]:
        warnings.append(f"⚠️ 正文超出 {spec['name']} 限制（{len(content)}/{spec['max_content']}字），将自动截断")
    else:
        checklist.append(f"✅ 正文字数合规（{len(content)}字）")

    # 话题标签数量
    tags = [t.strip() for t in hashtags_str.split(",") if t.strip()]
    max_ht = spec.get("max_hashtags", 10)
    if max_ht and len(tags) > max_ht:
        warnings.append(f"⚠️ 话题标签超出 {spec['name']} 上限（{len(tags)}/{max_ht}个），将截取前{max_ht}个")
    elif tags:
        checklist.append(f"✅ 话题标签数量合规（{len(tags)}个）")

    # 违禁词扫描
    full_text = title + " " + content
    found_banned = []
    for pattern in _BANNED_PATTERNS:
        if re.search(pattern, full_text):
            found_banned.append(pattern.replace(r".*", "…").replace(r"[我微]?", ""))
    if found_banned:
        warnings.append(f"🚨 检测到疑似违禁词：{', '.join(found_banned)}，请人工核查")
    else:
        checklist.append("✅ 违禁词扫描通过")

    # 基础内容完整性
    if not title.strip():
        warnings.append("🚨 标题为空，请填写标题")
    if not content.strip():
        warnings.append("🚨 正文为空，请填写内容")
    if title and content:
        checklist.append("✅ 标题和正文均不为空")

    return {"checklist": checklist, "warnings": warnings, "error": ""}


# ════════════════════════════════════════════════
#  节点 2：平台适配（LLM 规范化）
# ════════════════════════════════════════════════


def _truncate(text: str, max_len: int | None) -> str:
    if max_len and len(text) > max_len:
        return text[: max_len - 1] + "…"
    return text


def _format_hashtags(tags: list[str], platform: str) -> list[str]:
    spec   = PLATFORM_SPEC.get(platform, {})
    fmt    = spec.get("hashtag_fmt")
    max_ht = spec.get("max_hashtags", 10) or 10
    tags   = tags[:max_ht]
    if not fmt:
        return []
    return [fmt.replace("{tag}", t) for t in tags]


async def node_adapt_content(state: dict[str, Any]) -> dict:
    """
    平台规范化适配：
    - 截断超长标题/正文
    - 用 LLM 润色适配平台风格（有 Key 时）；无 LLM 时仅做机械截断
    - 规范化 hashtag 格式
    """
    platform     = state.get("platform", "douyin")
    title        = state.get("title", "")
    content      = state.get("content", "")
    hashtags_str = state.get("hashtags", "")
    spec         = PLATFORM_SPEC.get(platform, PLATFORM_SPEC["douyin"])

    tags     = [t.strip() for t in hashtags_str.split(",") if t.strip()]
    adapted_hashtags = _format_hashtags(tags, platform)

    if is_llm_configured():
        # LLM 适配
        spec_notes = spec["notes"]
        max_c  = spec["max_content"] or 5000
        max_t  = spec["max_title"]   or 100

        prompt = f"""你是一名自媒体运营专家，负责将以下内容适配到「{spec['name']}」平台发布规范。

【原始内容】
标题：{title}
正文：{content}

【{spec['name']} 平台规范】
{spec_notes}
- 标题最大字数：{max_t}
- 正文最大字数：{max_c}

【任务】
1. 若标题超出 {max_t} 字，请精简到限制以内，保留核心吸引力。
2. 若正文超出 {max_c} 字，请在保证完整性的前提下合理删减冗余内容。
3. 根据平台特性适当微调风格（加 emoji/分段/互动引导等），改动幅度不要过大。
4. 输出 JSON：
{{
  "adapted_title": "适配后的标题",
  "adapted_content": "适配后的正文"
}}
只输出 JSON，不要额外说明。"""

        try:
            llm = get_llm(temperature=0.3)
            msg = await llm.ainvoke([HumanMessage(content=prompt)])
            raw = msg.content if hasattr(msg, "content") else str(msg)
            # 提取 JSON
            m = re.search(r"```(?:json)?\s*([\s\S]+?)```", raw)
            if m:
                raw = m.group(1)
            parsed = json.loads(raw.strip())
            adapted_title   = parsed.get("adapted_title",   title)
            adapted_content = parsed.get("adapted_content", content)
        except Exception as e:
            logger.warning(f"LLM 适配失败，退回机械截断: {e}")
            adapted_title   = _truncate(title,   spec["max_title"])
            adapted_content = _truncate(content, spec["max_content"])
    else:
        adapted_title   = _truncate(title,   spec["max_title"])
        adapted_content = _truncate(content, spec["max_content"])

    return {
        "adapted_title":    adapted_title,
        "adapted_content":  adapted_content,
        "adapted_hashtags": adapted_hashtags,
        "error": "",
    }


# ════════════════════════════════════════════════
#  节点 3：组装发布 Payload + 预览
# ════════════════════════════════════════════════


def node_build_payload(state: dict[str, Any]) -> dict:
    """组装最终发布 payload（JSON）和人类可读预览"""
    platform         = state.get("platform", "douyin")
    content_type     = state.get("content_type", "post")
    topic            = state.get("topic", "")
    scheduled_at     = state.get("scheduled_at", "")
    adapted_title    = state.get("adapted_title",    state.get("title", ""))
    adapted_content  = state.get("adapted_content",  state.get("content", ""))
    adapted_hashtags = state.get("adapted_hashtags", [])
    image_prompts_str = state.get("image_prompts", "")
    checklist        = state.get("checklist", [])
    warnings         = state.get("warnings",  [])
    task_id          = state.get("task_id")
    spec             = PLATFORM_SPEC.get(platform, PLATFORM_SPEC["douyin"])

    # image_prompts 反序列化
    try:
        image_prompts = json.loads(image_prompts_str) if image_prompts_str else []
    except Exception:
        image_prompts = [image_prompts_str] if image_prompts_str else []

    # 组装 payload
    payload: dict[str, Any] = {
        "platform":      platform,
        "platform_name": spec["name"],
        "content_type":  content_type,
        "title":         adapted_title,
        "content":       adapted_content,
        "hashtags":      adapted_hashtags,
        "image_prompts": image_prompts,
        "topic":         topic,
        "scheduled_at":  scheduled_at or None,
        "task_id":       task_id,
    }

    # 人类可读预览
    hashtag_text = " ".join(adapted_hashtags)
    preview_lines = [
        f"## 📤 发布预览 · {spec['name']}",
        f"**类型**：{content_type}",
        "",
        f"### 标题",
        f"> {adapted_title}",
        "",
        f"### 正文",
        adapted_content,
        "",
    ]
    if hashtag_text:
        preview_lines += [f"### 话题标签", hashtag_text, ""]
    if image_prompts:
        preview_lines += [f"### 配图描述（{len(image_prompts)} 张）"]
        for i, p in enumerate(image_prompts, 1):
            preview_lines.append(f"  {i}. {p}")
        preview_lines.append("")
    if scheduled_at:
        preview_lines.append(f"⏰ **计划发布时间**：{scheduled_at}")
    if warnings:
        preview_lines += ["", "### ⚠️ 注意事项"] + warnings
    if checklist:
        preview_lines += ["", "### ✅ 预检通过"] + checklist

    return {
        "publish_payload": payload,
        "preview_text":    "\n".join(preview_lines),
        "error": "",
    }


# ════════════════════════════════════════════════
#  图构建
# ════════════════════════════════════════════════


def create_publisher_agent():
    """构建半自动发布 LangGraph，返回编译后的图。"""
    graph = StateGraph(PublishAgentState)

    graph.add_node("precheck",       node_precheck)
    graph.add_node("adapt_content",  node_adapt_content)
    graph.add_node("build_payload",  node_build_payload)

    graph.set_entry_point("precheck")
    graph.add_edge("precheck",      "adapt_content")
    graph.add_edge("adapt_content", "build_payload")
    graph.add_edge("build_payload", END)

    return graph.compile()


async def run_publisher_agent(
    task_id: int,
    title: str,
    content: str,
    platform: str,
    content_type: str = "post",
    hashtags: str = "",
    image_prompts: str = "",
    topic: str = "",
    scheduled_at: str = "",
) -> dict:
    """
    运行发布 Agent，组装并返回发布 payload。

    返回字段：
        adapted_title     str
        adapted_content   str
        adapted_hashtags  list[str]
        checklist         list[str]
        warnings          list[str]
        publish_payload   dict
        preview_text      str   （Markdown 格式的发布预览）
        error             str
    """
    initial: PublishAgentState = {
        "task_id":       task_id,
        "title":         title,
        "content":       content,
        "platform":      platform,
        "content_type":  content_type,
        "hashtags":      hashtags,
        "image_prompts": image_prompts,
        "topic":         topic,
        "scheduled_at":  scheduled_at,
    }
    app = create_publisher_agent()
    if hasattr(app, "ainvoke"):
        final = await app.ainvoke(initial)
    else:
        final = await asyncio.to_thread(app.invoke, initial)

    return {
        "adapted_title":    final.get("adapted_title")    or title,
        "adapted_content":  final.get("adapted_content")  or content,
        "adapted_hashtags": final.get("adapted_hashtags") or [],
        "checklist":        final.get("checklist")        or [],
        "warnings":         final.get("warnings")         or [],
        "publish_payload":  final.get("publish_payload")  or {},
        "preview_text":     final.get("preview_text")     or "",
        "error":            final.get("error")            or "",
    }
