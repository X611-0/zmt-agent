"""
爆款拆解 API（支持视频 + 图文）

POST /api/video/analyze          运行完整爆款拆解 Agent
GET  /api/video/info             仅抓取视频元数据（不走 LLM）
GET  /api/video/article_info     仅抓取图文元数据（不走 LLM）
GET  /api/video/platforms        支持的目标平台列表
"""
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.agents.video_analysis import run_video_analysis_agent
from app.services.video_fetcher import fetch_article_info, fetch_video_info

router = APIRouter(prefix="/video", tags=["爆款拆解"])


# ── Schema ────────────────────────────────────


class VideoAnalyzeRequest(BaseModel):
    source_url: str = Field(..., description="内容链接（支持视频或图文）")
    source_kind: str = Field(
        default="auto",
        description="内容类型：auto/video/article；默认 auto 自动识别",
    )
    target_platform: str = Field(
        default="douyin",
        description="借鉴脚本的目标发布平台：douyin/bilibili/xiaohongshu/weibo/zhihu/youtube",
    )
    account_focus: str = Field(
        default="",
        description="账号定位/领域，如「职场成长」「美食探店」，让脚本更贴合",
    )


class VideoAnalyzeResponse(BaseModel):
    source_kind: str
    source_info: dict
    video_info: dict
    analysis: str
    key_points: list[str]
    script_outline: list[str]
    script: str
    error: str


# ── 接口 ──────────────────────────────────────


@router.post("/analyze", response_model=VideoAnalyzeResponse, summary="爆款拆解（视频/图文分析 + 借鉴脚本）")
async def analyze_video(body: VideoAnalyzeRequest):
    """
    完整爆款拆解流程：

    1. **信息抓取**：
       - 视频：yt-dlp 获取标题/简介/字幕/评论/互动数据
       - 图文：抓取标题/摘要/正文片段/标签等
    2. **爆款原因分析**：从选题、钩子、节奏、情绪、互动设计等 6 个维度深度分析
    3. **借鉴脚本生成**：结合账号定位与目标平台风格，生成完全原创的借鉴脚本

    支持平台：B站、抖音、YouTube、微博视频、西瓜视频、快手、小红书图文链接、知乎文章等

    未配置 `OPENAI_API_KEY` 时分析与脚本均有规则兜底。
    """
    result = await run_video_analysis_agent(
        source_url=body.source_url,
        source_kind=body.source_kind,
        target_platform=body.target_platform,
        account_focus=body.account_focus,
    )
    return VideoAnalyzeResponse(**result)


@router.get("/info", summary="仅抓取视频元数据（不走 LLM）")
async def get_video_info(
    url: str = Query(..., description="视频链接"),
):
    """
    快速获取视频基础信息：标题、时长、互动数据、字幕摘要、热门评论等。
    不调用 LLM，速度更快，适合预览或数据收集。
    """
    info = await fetch_video_info(url)
    return info.model_dump()


@router.get("/article_info", summary="仅抓取图文元数据（不走 LLM）")
async def get_article_info(
    url: str = Query(..., description="图文/文章链接"),
):
    info = await fetch_article_info(url)
    return info.model_dump()


@router.get("/platforms", summary="支持的目标平台与爆款来源说明")
async def get_platforms():
    return {
        "supported_target_platforms": {
            "douyin":       "短视频口播脚本，60–90s，强钩子开头",
            "bilibili":     "UP 主口播稿，3–10min，有深度有趣味",
            "xiaohongshu":  "图文笔记，种草语气，分段短",
            "weibo":        "短帖，140 字，情绪感强",
            "zhihu":        "深度长文，数据逻辑，小标题分层",
            "kuaishou":     "快手口播，接地气，30–60s",
            "youtube":      "中文 YouTube 脚本，有起伏，结尾 CTA",
        },
        "supported_source_types": {
            "video": "B站、抖音、YouTube、微博视频、西瓜视频、快手、优酷等",
            "article": "小红书图文、知乎文章、公众号落地页、博客文章等",
        },
        "note": "source_kind=auto 时自动识别；视频优先走 yt-dlp，图文走页面抓取。",
    }
