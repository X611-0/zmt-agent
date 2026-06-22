"""
统一 LLM 客户端工厂

所有 Agent 通过此模块获取 ChatOpenAI 实例，确保：
- 超时 / 重试策略统一
- API Key / Base URL / Model 配置统一来源
- 支持文本模型与视觉模型的切换
- 无 API Key 时抛出明确异常，由调用方走规则兜底
"""
from __future__ import annotations

from functools import lru_cache

from langchain_openai import ChatOpenAI

from app.core.config import get_settings


class LLMNotConfiguredError(RuntimeError):
    """未配置 OPENAI_API_KEY 时抛出，调用方应捕获并走规则兜底"""


@lru_cache(maxsize=4)
def get_llm(
    *,
    vision: bool = False,
    temperature: float = 0.3,
    max_tokens: int | None = None,
) -> ChatOpenAI:
    """
    获取统一配置的 ChatOpenAI 实例。

    Args:
        vision: True 则使用视觉模型（OPENAI_MODEL_VISION），否则用文本模型
        temperature: 0.0–2.0，生成温度
        max_tokens: 最大输出 token 数，None 则使用模型默认值

    Returns:
        已配置的 ChatOpenAI 实例

    Raises:
        LLMNotConfiguredError: 未配置 OPENAI_API_KEY
    """
    settings = get_settings()

    if not settings.OPENAI_API_KEY:
        raise LLMNotConfiguredError("OPENAI_API_KEY 未配置，请在 .env 中设置后重启服务")

    model = settings.OPENAI_MODEL_VISION if vision else settings.OPENAI_MODEL_TEXT

    kwargs: dict = {
        "model": model,
        "api_key": settings.OPENAI_API_KEY,
        "base_url": settings.OPENAI_API_BASE or None,
        "temperature": temperature,
        "max_retries": 2,
        "request_timeout": 120.0,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    return ChatOpenAI(**kwargs)


def is_llm_configured() -> bool:
    """检查 LLM 是否已配置，供调用方快速判断是否需要走规则兜底"""
    return bool(get_settings().OPENAI_API_KEY)
