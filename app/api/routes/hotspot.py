"""热点追踪相关 API"""
from fastapi import APIRouter, Query

from app.agents.hotspot import run_hotspot_agent
from app.services.hotspot_fetcher import fetch_all_platforms, fetch_platform_hotlist

router = APIRouter(prefix="/hotspot", tags=["热点追踪"])


@router.get("/list")
async def get_hotspot_list(
    platforms: str | None = Query(
        default=None,
        description="平台，逗号分隔：weibo,zhihu,baidu,douyin,bilibili；不传则全部",
    ),
):
    """仅拉取多平台热搜列表，不做分析。"""
    platform_list = [p.strip() for p in (platforms or "").split(",") if p.strip()]
    if not platform_list:
        platform_list = ["weibo", "zhihu", "baidu", "douyin", "bilibili"]
    lists = await fetch_all_platforms(platforms=platform_list)
    return {
        "platforms": [pl.platform for pl in lists],
        "data": [pl.model_dump() for pl in lists],
    }


@router.get("/suggest")
async def get_hotspot_suggestions(
    platforms: str | None = Query(
        default=None,
        description="平台，逗号分隔；不传则全部",
    ),
    account_focus: str = Query(default="", description="账号领域/定位，便于生成更贴合建议"),
    track: str = Query(default="", description="所在赛道，如科技数码、美食探店等"),
):
    """运行热点追踪 Agent：拉取热搜 + 生成追热点建议。"""
    platform_list = [p.strip() for p in (platforms or "").split(",") if p.strip()]
    result = await run_hotspot_agent(
        platforms=platform_list or None,
        account_focus=account_focus or "",
        track=track or "",
    )
    return result


@router.get("/list/{platform}")
async def get_single_platform(platform: str):
    """拉取单个平台热搜。"""
    pl = await fetch_platform_hotlist(platform)
    return pl.model_dump()
