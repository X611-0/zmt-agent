"""
数据分析 API

POST /api/analysis/upload      上传图片并运行完整分析（multipart/form-data）
POST /api/analysis/url         传图片 URL 运行分析（JSON）
GET  /api/analysis/tracks      支持的赛道列表
"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.agents.data_analysis import run_data_analysis_agent
from app.services.image_utils import image_bytes_to_data_url

router = APIRouter(prefix="/analysis", tags=["数据分析"])

# 支持的图片类型
ALLOWED_CONTENT_TYPES = {
    "image/jpeg", "image/jpg", "image/png",
    "image/webp", "image/gif", "image/bmp",
}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


# ── Schema ────────────────────────────────────


class AnalysisResponse(BaseModel):
    platform: str
    track: str
    raw_metrics: str
    parsed_metrics: dict
    metric_report: str
    suggestions: str
    score: int
    error: str


class AnalyzeByUrlRequest(BaseModel):
    image_url: str = Field(..., description="图片 URL（公网可访问）")
    platform_hint: str = Field(default="", description="平台提示：抖音/B站/小红书/视频号等")
    track_hint: str = Field(default="", description="赛道提示：科技/美食/情感/知识/娱乐等")


# ── 接口 ──────────────────────────────────────


@router.post(
    "/upload",
    response_model=AnalysisResponse,
    summary="上传数据截图进行智能分析",
)
async def analyze_by_upload(
    file: UploadFile = File(..., description="数据截图（JPG/PNG/WebP，≤10MB）"),
    platform_hint: str = Form(default="", description="平台提示：抖音/B站/小红书/视频号等（可选）"),
    track_hint: str = Form(default="", description="赛道提示：科技/美食/情感/知识等（可选）"),
):
    """
    上传一张数据后台截图，自动完成：

    1. **图像识别**：GPT-4o Vision 读取截图中所有指标数值（完播率/点击率/涨粉率等）
    2. **指标诊断**：逐项与行业基准对比，给出 🔴🟡🟢 评级并解释问题
    3. **赛道识别**：自动判断内容赛道（科技/美食/情感等）
    4. **改进建议**：按优先级输出立即行动/短期/长期三层建议 + 赛道专属技巧

    支持平台截图：抖音创作中心、B站UP主助手、小红书专业号、视频号助手等
    """
    # 校验文件类型
    ct = (file.content_type or "").lower()
    filename = file.filename or "screenshot.jpg"
    if ct and ct not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"不支持的文件类型: {ct}，请上传 JPG/PNG/WebP 格式图片",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="图片文件不能超过 10MB")
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="上传的文件为空")

    try:
        data_url = image_bytes_to_data_url(raw_bytes, filename)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"图片处理失败: {e}")

    result = await run_data_analysis_agent(
        image_data_url=data_url,
        image_filename=filename,
        platform_hint=platform_hint,
        track_hint=track_hint,
    )
    return AnalysisResponse(**result)


@router.post(
    "/url",
    response_model=AnalysisResponse,
    summary="通过图片 URL 进行分析（适合测试）",
)
async def analyze_by_url(body: AnalyzeByUrlRequest):
    """
    传入图片 URL（需公网可访问）进行分析，其余逻辑与上传接口完全一致。
    适合快速测试，或前端已有图片 CDN URL 的场景。
    """
    import httpx

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(body.image_url)
            resp.raise_for_status()
            raw_bytes = resp.content
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"图片下载失败: {e}")

    filename = body.image_url.split("/")[-1].split("?")[0] or "screenshot.jpg"
    try:
        data_url = image_bytes_to_data_url(raw_bytes, filename)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"图片处理失败: {e}")

    result = await run_data_analysis_agent(
        image_data_url=data_url,
        image_filename=filename,
        platform_hint=body.platform_hint,
        track_hint=body.track_hint,
    )
    return AnalysisResponse(**result)


@router.get("/tracks", summary="支持的内容赛道列表")
async def get_tracks():
    return {
        "tracks": [
            "科技数码", "美食探店", "情感", "知识教程",
            "娱乐搞笑", "生活日常", "健身运动", "财经投资",
            "母婴育儿", "游戏", "旅行", "时尚穿搭", "宠物",
        ],
        "platforms": ["抖音", "哔哩哔哩", "小红书", "视频号", "微博", "快手"],
        "note": "platform_hint 和 track_hint 均为可选，不填时 AI 自动从截图中识别",
    }
