"""热点追踪 Agent 状态定义（LangGraph 用 TypedDict 便于合并）"""
from typing import TypedDict

from app.services.hotspot_fetcher import PlatformHotList


class HotspotAgentState(TypedDict, total=False):
    """热点追踪子 Agent 的图状态"""

    platforms: list[str]
    hot_lists: list[PlatformHotList]
    suggestions: str
    account_focus: str
    track: str
    error: str
