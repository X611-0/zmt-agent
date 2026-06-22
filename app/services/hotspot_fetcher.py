"""
多平台热搜抓取服务
支持：微博、知乎、百度、抖音、哔哩哔哩等（依赖第三方聚合 API，可替换为自建爬虫）
"""
from __future__ import annotations

import asyncio
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings


# ---------- 数据模型 ----------


class HotItem(BaseModel):
    """单条热搜"""
    rank: int = Field(description="排名")
    title: str = Field(description="标题")
    hot_value: str | None = Field(default=None, description="热度值，部分平台有")
    url: str | None = Field(default=None, description="链接")
    extra: dict[str, Any] = Field(default_factory=dict, description="平台原始扩展字段")


class PlatformHotList(BaseModel):
    """某平台的热搜列表"""
    platform: str = Field(description="平台标识：weibo/zhihu/baidu/douyin/bilibili")
    platform_name: str = Field(description="平台中文名")
    items: list[HotItem] = Field(default_factory=list, description="热搜列表")
    fetch_time: str | None = Field(default=None, description="抓取时间")


# ---------- 抓取逻辑 ----------

PLATFORM_CONFIG = {
    "weibo": {"name": "微博", "url_key": "HOTLIST_WEIBO_URL"},
    "zhihu": {"name": "知乎", "url_key": "HOTLIST_ZHIHU_URL"},
    "baidu": {"name": "百度", "url_key": "HOTLIST_BAIDU_URL"},
    "douyin": {"name": "抖音", "url_key": "HOTLIST_DOUYIN_URL"},
    "bilibili": {"name": "哔哩哔哩", "url_key": "HOTLIST_BILIBILI_URL"},
}


def _normalize_item(platform: str, raw: dict[str, Any], rank: int) -> HotItem:
    """将各平台 API 返回格式统一为 HotItem"""
    # 常见字段名：title, name, word, query, title 等
    title = (
        raw.get("title")
        or raw.get("name")
        or raw.get("word")
        or raw.get("query")
        or raw.get("title")
        or str(raw)
    )
    if isinstance(title, dict):
        title = title.get("text", str(title))
    hot_value = raw.get("hot") or raw.get("hotValue") or raw.get("heat") or raw.get("score")
    if hot_value is not None:
        hot_value = str(hot_value)
    url = raw.get("url") or raw.get("link") or raw.get("mobileUrl")
    return HotItem(
        rank=rank,
        title=str(title).strip(),
        hot_value=hot_value,
        url=url,
        extra={k: v for k, v in raw.items() if k not in ("title", "name", "word", "query", "hot", "hotValue", "heat", "score", "url", "link", "mobileUrl")},
    )


def _parse_response(platform: str, data: Any) -> list[HotItem]:
    """解析聚合 API 返回的 JSON，兼容多种结构"""
    items: list[HotItem] = []
    raw_list: list[Any] = []

    if isinstance(data, list):
        raw_list = data
    elif isinstance(data, dict):
        # 常见 key：data, list, result, items
        raw_list = (
            data.get("data")
            or data.get("list")
            or data.get("result")
            or data.get("items")
            or []
        )
        if not isinstance(raw_list, list):
            raw_list = []

    for i, raw in enumerate(raw_list[:50], start=1):  # 最多取 50 条
        if not isinstance(raw, dict):
            continue
        try:
            items.append(_normalize_item(platform, raw, i))
        except Exception:
            continue

    return items


async def fetch_platform_hotlist(platform: str) -> PlatformHotList:
    """拉取单个平台热搜"""
    from datetime import datetime

    config = PLATFORM_CONFIG.get(platform)
    if not config:
        raise ValueError(f"不支持的平台: {platform}，可选: {list(PLATFORM_CONFIG)}")

    settings = get_settings()
    url = getattr(settings, config["url_key"], None)
    if not url:
        return PlatformHotList(
            platform=platform,
            platform_name=config["name"],
            items=[],
            fetch_time=datetime.now().isoformat(),
        )

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
    except Exception as e:
        # 可在此记录日志
        return PlatformHotList(
            platform=platform,
            platform_name=config["name"],
            items=[],
            fetch_time=datetime.now().isoformat(),
        )

    items = _parse_response(platform, data)
    return PlatformHotList(
        platform=platform,
        platform_name=config["name"],
        items=items,
        fetch_time=datetime.now().isoformat(),
    )


async def fetch_all_platforms(
    platforms: list[str] | None = None,
) -> list[PlatformHotList]:
    """并发拉取多平台热搜；不传 platforms 则拉取全部支持平台"""
    if platforms is None:
        platforms = list(PLATFORM_CONFIG)
    tasks = [fetch_platform_hotlist(p) for p in platforms]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    out: list[PlatformHotList] = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            p = platforms[i]
            cfg = PLATFORM_CONFIG.get(p, {})
            out.append(
                PlatformHotList(
                    platform=p,
                    platform_name=cfg.get("name", p),
                    items=[],
                    fetch_time=None,
                )
            )
        else:
            out.append(r)
    return out
