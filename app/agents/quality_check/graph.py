"""质量检测 Agent：支持文案与封面图质量评估"""
from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.agents.quality_check.state import QualityCheckState
from app.core.llm_client import get_llm, is_llm_configured


def _get_llm(vision: bool = False):
    """获取 LLM 实例（统一入口的薄封装，保留本地函数签名兼容旧代码）"""
    return get_llm(vision=vision, temperature=0.3)


_OUTPUT_SCHEMA = """\
请严格输出 JSON，不要输出其他内容，格式如下：
{
  "quality_report": "整体质量分析（100-220字）",
  "strengths": ["优点1", "优点2", "优点3"],
  "weaknesses": ["不足1", "不足2", "不足3"],
  "suggestions": ["改进建议1", "改进建议2", "改进建议3", "改进建议4"],
  "score": 0
}
其中 score 为 0-100 的整数。
"""


def _build_prompt(text: str, content_type_hint: str) -> str:
    hint = content_type_hint.strip() or "自动识别"
    body = text.strip() or "（用户未提供文案，仅评估图片内容）"
    return f"""你是资深自媒体内容总监，请对用户内容进行质量检测。

要求：
1) 先识别内容类型（短视频口播、图文笔记、标题封面等）。
2) 从“吸引力、信息密度、情绪价值、结构清晰度、平台适配性”五个维度综合判断。
3) 输出优点、不足和可执行改进建议（可直接改稿）。
4) 语言务实，避免空话。

用户提示内容类型：{hint}
用户文案：
{body}

{_OUTPUT_SCHEMA}
"""


def _parse_json_from_llm_output(raw: Any) -> dict[str, Any]:
    """兼容模型返回的多种格式，尽量提取 JSON 对象。"""
    raw_text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("模型返回为空，无法解析 JSON")

    # 1) 直接尝试
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except Exception:
        pass

    # 2) 解析 ```json ... ``` 代码块
    code_block = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, flags=re.IGNORECASE)
    if code_block:
        candidate = code_block.group(1).strip()
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except Exception:
            pass

    # 3) 从文本中截取首个 JSON 对象
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except Exception:
            pass

    raise ValueError(f"无法从模型输出解析 JSON：{text[:200]}")


async def node_quality_check(state: QualityCheckState) -> dict[str, Any]:
    if not is_llm_configured():
        return {
            "quality_report": "未配置 OPENAI_API_KEY，无法调用大模型进行质量检测。",
            "strengths": [],
            "weaknesses": [],
            "suggestions": [],
            "score": 0,
            "error": "",
            "raw_result": {},
        }

    text = state.get("text", "")
    image_data_url = state.get("image_data_url", "")
    content_type_hint = state.get("content_type_hint", "")
    prompt = _build_prompt(text, content_type_hint)

    try:
        if image_data_url:
            llm = _get_llm(vision=True)
            msg = await llm.ainvoke([
                HumanMessage(content=[
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_data_url, "detail": "high"}},
                ])
            ])
        else:
            llm = _get_llm(vision=False)
            msg = await llm.ainvoke(prompt)

        raw = msg.content if hasattr(msg, "content") else str(msg)
        data = _parse_json_from_llm_output(raw)

        score = data.get("score", 0)
        try:
            score = int(score)
        except Exception:
            score = 0
        score = max(0, min(100, score))

        return {
            "quality_report": str(data.get("quality_report", "")).strip(),
            "strengths": data.get("strengths", []) or [],
            "weaknesses": data.get("weaknesses", []) or [],
            "suggestions": data.get("suggestions", []) or [],
            "score": score,
            "error": "",
            "raw_result": data,
        }
    except Exception as e:
        return {
            "quality_report": "",
            "strengths": [],
            "weaknesses": [],
            "suggestions": [],
            "score": 0,
            "error": str(e),
            "raw_result": {},
        }


def build_quality_check_graph():
    g = StateGraph(QualityCheckState)
    g.add_node("quality_check", node_quality_check)
    g.set_entry_point("quality_check")
    g.add_edge("quality_check", END)
    return g.compile()


quality_check_graph = build_quality_check_graph()


async def run_quality_check_agent(
    text: str = "",
    image_data_url: str = "",
    image_filename: str = "",
    content_type_hint: str = "",
) -> dict[str, Any]:
    state: QualityCheckState = {
        "text": text,
        "image_data_url": image_data_url,
        "image_filename": image_filename,
        "content_type_hint": content_type_hint,
        "quality_report": "",
        "strengths": [],
        "weaknesses": [],
        "suggestions": [],
        "score": 0,
        "error": "",
        "raw_result": {},
    }
    out = await quality_check_graph.ainvoke(state)
    return {
        "quality_report": out.get("quality_report", ""),
        "strengths": out.get("strengths", []) or [],
        "weaknesses": out.get("weaknesses", []) or [],
        "suggestions": out.get("suggestions", []) or [],
        "score": out.get("score", 0),
        "error": out.get("error", ""),
    }


async def run_quality_rewrite_agent(
    original_text: str,
    quality_report: str = "",
    strengths: list[str] | None = None,
    weaknesses: list[str] | None = None,
    suggestions: list[str] | None = None,
    platform_hint: str = "",
    content_type_hint: str = "",
) -> dict[str, Any]:
    """根据质量检测结果一键改稿。"""
    if not is_llm_configured():
        return {"rewritten_text": "", "error": "未配置 OPENAI_API_KEY，无法改稿。"}

    if not original_text.strip():
        return {"rewritten_text": "", "error": "original_text 不能为空。"}

    strengths = strengths or []
    weaknesses = weaknesses or []
    suggestions = suggestions or []

    prompt = f"""你是资深中文内容编辑，请根据“质量检测结果”对文案进行一键改稿。

要求：
1) 保留原文核心观点，不要跑题。
2) 修复不足并落实建议，增强开头吸引力和结构清晰度。
3) 输出适合发布的完整版本，语言自然，不要解释过程。
4) 输出 JSON：
{{
  "rewritten_text": "改稿后的完整文案"
}}

平台提示：{platform_hint or "未指定"}
内容类型提示：{content_type_hint or "未指定"}

原始文案：
{original_text}

质量报告：
{quality_report or "无"}

优点：
{chr(10).join(f"- {x}" for x in strengths) if strengths else "- 无"}

不足：
{chr(10).join(f"- {x}" for x in weaknesses) if weaknesses else "- 无"}

改进建议：
{chr(10).join(f"- {x}" for x in suggestions) if suggestions else "- 无"}
"""
    try:
        llm = _get_llm(vision=False)
        msg = await llm.ainvoke(prompt)
        raw = msg.content if hasattr(msg, "content") else str(msg)
        data = _parse_json_from_llm_output(raw)
        rewritten = str(data.get("rewritten_text", "")).strip()
        return {"rewritten_text": rewritten, "error": ""}
    except Exception as e:
        return {"rewritten_text": "", "error": str(e)}
