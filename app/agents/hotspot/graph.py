"""
热点追踪子 Agent：LangGraph 编排
流程：拉取多平台热搜 -> 分析并生成追热点建议
"""
from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.core.llm_client import get_llm, is_llm_configured
from app.services.hotspot_fetcher import (
    PlatformHotList,
    fetch_all_platforms,
)

from .state import HotspotAgentState


# ---------- 节点：拉取热搜 ----------


async def node_fetch_hotlist(state: dict[str, Any]) -> dict:
    """拉取多平台热搜，写入 state.hot_lists"""
    platforms = state.get("platforms") or [
        "weibo",
        "zhihu",
        "baidu",
        "douyin",
        "bilibili",
    ]
    try:
        lists = await fetch_all_platforms(platforms=platforms)
        return {"hot_lists": lists, "error": ""}
    except Exception as e:
        return {"hot_lists": [], "error": str(e)}


# ---------- 节点：分析并生成追热点建议 ----------


def _format_hotlist_for_prompt(hot_lists: list[PlatformHotList]) -> str:
    """把热搜列表格式化成给 LLM 的文本"""
    parts = []
    for pl in hot_lists:
        if not pl.items:
            parts.append(f"【{pl.platform_name}】暂无数据\n")
            continue
        lines = [f"  {i.rank}. {i.title}" + (f" (热度: {i.hot_value})" if i.hot_value else "") for i in pl.items[:20]]
        parts.append(f"【{pl.platform_name}】\n" + "\n".join(lines) + "\n")
    return "\n".join(parts)


def _fallback_suggestions(hot_lists: list[PlatformHotList], account_focus: str, track: str) -> str:
    """无 LLM 时的简单规则建议"""
    lines = [
        "【追热点建议】",
        "1. 优先关注各平台 Top5 热搜，时效性最强。",
        "2. 同一事件多平台同时上榜时，可做跨平台整合内容。",
        "3. 结合自身领域选题：选择与账号定位相关的话题切入，避免硬蹭。",
        "4. 建议在热点出现 2–6 小时内发布，过晚流量会明显下降。",
    ]
    if track:
        lines.append(f"5. 您所在赛道为「{track}」，可重点筛选与该赛道相关的热搜。")
    if account_focus:
        lines.append(f"{'6' if track else '5'}. 您的账号定位为「{account_focus}」，可重点筛选与该领域相关的热搜。")
    lines.append("\n当前各平台 Top3 供参考：")
    for pl in hot_lists[:3]:
        if pl.items:
            top3 = ", ".join([it.title for it in pl.items[:3]])
            lines.append(f"  - {pl.platform_name}: {top3}")
    return "\n".join(lines)


async def node_analyze_and_suggest(state: dict[str, Any]) -> dict:
    """根据热搜列表生成追热点建议；有 OpenAI 则用 LLM，否则规则兜底"""
    hot_lists = state.get("hot_lists") or []
    account_focus = (state.get("account_focus") or "").strip()
    track = (state.get("track") or "").strip()
    text = _format_hotlist_for_prompt(hot_lists)

    if is_llm_configured():
        try:
            llm = get_llm(temperature=0.3)
            prompt = f"""你是一名自媒体运营专家。请根据以下多平台实时热搜，写一段「追热点建议」。
要求：
1. 指出当前最值得跟进的 3～5 个热点（可跨平台）。
2. 每个热点用 1～2 句话说明为什么值得追、适合什么类型账号。
3. 给出发布时机或内容形式上的简要建议。
4. 若用户提供了账号领域/定位或所在赛道，请优先推荐与其领域相关的话题。

多平台热搜数据：
{text}
"""
            if track:
                prompt += f"\n用户所在赛道：{track}\n"
            if account_focus:
                prompt += f"\n用户账号定位/领域：{account_focus}\n"
            msg = await llm.ainvoke([HumanMessage(content=prompt)])
            suggestions = msg.content if hasattr(msg, "content") else str(msg)
            return {"suggestions": suggestions, "error": ""}
        except Exception as e:
            return {"suggestions": _fallback_suggestions(hot_lists, account_focus, track), "error": str(e)}

    return {"suggestions": _fallback_suggestions(hot_lists, account_focus, track), "error": ""}


# ---------- 图构建 ----------


def create_hotspot_agent():
    """构建热点追踪 LangGraph，返回编译后的图。"""
    graph = StateGraph(HotspotAgentState)

    graph.add_node("fetch_hotlist", node_fetch_hotlist)
    graph.add_node("analyze_and_suggest", node_analyze_and_suggest)

    graph.set_entry_point("fetch_hotlist")
    graph.add_edge("fetch_hotlist", "analyze_and_suggest")
    graph.add_edge("analyze_and_suggest", END)

    return graph.compile()


async def run_hotspot_agent(
    platforms: list[str] | None = None,
    account_focus: str = "",
    track: str = "",
) -> dict:
    """
    运行热点追踪 Agent，返回包含 hot_lists 与 suggestions 的最终状态。
    """
    initial: HotspotAgentState = {
        "platforms": platforms or ["weibo", "zhihu", "baidu", "douyin", "bilibili"],
        "account_focus": account_focus or "",
        "track": track or "",
    }
    app = create_hotspot_agent()
    if hasattr(app, "ainvoke"):
        final = await app.ainvoke(initial)
    else:
        final = await asyncio.to_thread(app.invoke, initial)

    hot_lists = final.get("hot_lists") or []
    return {
        "hot_lists": [
            pl.model_dump() if hasattr(pl, "model_dump") else pl for pl in hot_lists
        ],
        "suggestions": final.get("suggestions") or "",
        "error": final.get("error") or "",
    }
