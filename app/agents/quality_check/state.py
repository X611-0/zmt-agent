"""质量检测 Agent 状态定义"""
from __future__ import annotations

from typing import Any, TypedDict


class QualityCheckState(TypedDict):
    text: str
    image_data_url: str
    image_filename: str
    content_type_hint: str
    quality_report: str
    strengths: list[str]
    weaknesses: list[str]
    suggestions: list[str]
    score: int
    error: str
    raw_result: dict[str, Any]
