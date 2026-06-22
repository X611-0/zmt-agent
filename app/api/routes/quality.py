"""质量检测 API"""
from __future__ import annotations

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.agents.quality_check import run_quality_check_agent, run_quality_rewrite_agent
from app.services.image_utils import image_bytes_to_data_url

router = APIRouter(prefix="/quality", tags=["质量检测"])

ALLOWED_CONTENT_TYPES = {
    "image/jpeg", "image/jpg", "image/png",
    "image/webp", "image/gif", "image/bmp",
}
MAX_FILE_SIZE = 10 * 1024 * 1024


class QualityCheckRequest(BaseModel):
    text: str = Field(default="", description="文案脚本（可选）")
    image_url: str = Field(default="", description="图片 URL（可选）")
    content_type_hint: str = Field(default="", description="内容类型提示（可选）")


class QualityCheckResponse(BaseModel):
    quality_report: str
    strengths: list[str]
    weaknesses: list[str]
    suggestions: list[str]
    score: int
    error: str


class QualityRewriteRequest(BaseModel):
    original_text: str = Field(..., description="原始文案")
    quality_report: str = Field(default="", description="质量报告（可选）")
    strengths: list[str] = Field(default_factory=list, description="优点（可选）")
    weaknesses: list[str] = Field(default_factory=list, description="不足（可选）")
    suggestions: list[str] = Field(default_factory=list, description="改进建议（可选）")
    platform_hint: str = Field(default="", description="平台提示（可选）")
    content_type_hint: str = Field(default="", description="内容类型提示（可选）")


class QualityRewriteResponse(BaseModel):
    rewritten_text: str
    error: str


@router.post("/check", response_model=QualityCheckResponse, summary="质量检测（文案或图片 URL）")
async def quality_check(body: QualityCheckRequest):
    if not body.text.strip() and not body.image_url.strip():
        raise HTTPException(status_code=400, detail="请至少提供文案 text 或 image_url")

    image_data_url = ""
    image_filename = ""

    if body.image_url.strip():
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(body.image_url.strip())
                resp.raise_for_status()
                raw_bytes = resp.content
            image_filename = body.image_url.split("/")[-1].split("?")[0] or "quality.jpg"
            image_data_url = image_bytes_to_data_url(raw_bytes, image_filename)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"图片 URL 处理失败: {e}")

    result = await run_quality_check_agent(
        text=body.text,
        image_data_url=image_data_url,
        image_filename=image_filename,
        content_type_hint=body.content_type_hint,
    )
    return QualityCheckResponse(**result)


@router.post("/upload", response_model=QualityCheckResponse, summary="质量检测（上传图片，可附带文案）")
async def quality_check_upload(
    file: UploadFile = File(..., description="封面图/图片（JPG/PNG/WebP，<=10MB）"),
    text: str = Form(default="", description="文案脚本（可选）"),
    content_type_hint: str = Form(default="", description="内容类型提示（可选）"),
):
    ct = (file.content_type or "").lower()
    filename = file.filename or "quality.jpg"
    if ct and ct not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail=f"不支持的文件类型: {ct}")

    raw_bytes = await file.read()
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="上传文件为空")
    if len(raw_bytes) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="图片文件不能超过 10MB")

    try:
        data_url = image_bytes_to_data_url(raw_bytes, filename)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"图片处理失败: {e}")

    result = await run_quality_check_agent(
        text=text,
        image_data_url=data_url,
        image_filename=filename,
        content_type_hint=content_type_hint,
    )
    return QualityCheckResponse(**result)


@router.post("/rewrite", response_model=QualityRewriteResponse, summary="一键改稿（基于质量检测结果）")
async def quality_rewrite(body: QualityRewriteRequest):
    result = await run_quality_rewrite_agent(
        original_text=body.original_text,
        quality_report=body.quality_report,
        strengths=body.strengths,
        weaknesses=body.weaknesses,
        suggestions=body.suggestions,
        platform_hint=body.platform_hint,
        content_type_hint=body.content_type_hint,
    )
    return QualityRewriteResponse(**result)
