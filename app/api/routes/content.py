"""
内容生成 API

POST /api/content/generate   运行内容生成 Agent（热点召回 + RAG + 文案 + 配图描述）
POST /api/content/generate-images  根据配图描述生成实际图片
GET  /api/content/platforms  返回支持的平台与内容类型枚举
"""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agents.content_gen import run_content_gen_agent
from app.services.image_gen import generate_images

router = APIRouter(prefix="/content", tags=["内容生成"])


# ── Schema ──────────────────────────────────────


class ContentGenRequest(BaseModel):
    topic: str = Field(..., description="选题关键词，如「AI 取代打工人」")
    platform: str = Field(
        default="weibo",
        description="目标平台：weibo / zhihu / douyin / xiaohongshu / bilibili",
    )
    account_focus: str = Field(default="", description="账号定位/领域，如「职场成长」")
    content_type: str = Field(
        default="post",
        description="内容形式：post（短帖）/ thread（长文）/ script（口播脚本）/ note（图文笔记）",
    )
    reference_analysis: str = Field(
        default="",
        description="可选：来自爆款拆解的原因总结，用于强化内容生成",
    )


class ContentGenResponse(BaseModel):
    title: str
    copy: str
    image_prompts: list[str]
    hashtags: list[str]
    hot_context: str
    rag_cases: list[dict]
    error: str


# ── 接口 ─────────────────────────────────────────


@router.post("/generate", response_model=ContentGenResponse, summary="生成文案 + 配图描述")
async def generate_content(body: ContentGenRequest):
    """
    完整内容生成流程：

    1. 从实时热搜中召回与 topic 相关的背景
    2. FAISS 语义检索历史爆款案例（RAG）
    3. LLM 生成标题 + 正文 + hashtags
    4. LLM 生成配图描述列表

    未配置 OPENAI_API_KEY 时文案与配图描述均有规则兜底，可直接测试。
    """
    result = await run_content_gen_agent(
        topic=body.topic,
        platform=body.platform,
        account_focus=body.account_focus,
        content_type=body.content_type,
        reference_analysis=body.reference_analysis,
    )
    return ContentGenResponse(**result)


class GenerateImagesRequest(BaseModel):
    prompts: list[str] = Field(..., description="图片描述列表")
    size: str = Field(default="1024x1024", description="图片尺寸：256x256, 512x512, 1024x1024")


class ImageResult(BaseModel):
    success: bool
    url: str
    revised_prompt: str
    error: str


class GenerateImagesResponse(BaseModel):
    images: list[ImageResult]
    error: str


@router.post("/generate-images", response_model=GenerateImagesResponse, summary="根据描述生成图片")
async def generate_images_api(body: GenerateImagesRequest):
    """
    根据配图描述生成实际图片。
    
    需要在 .env 中配置：
    - IMAGE_API_KEY: 图片生成 API 密钥
    - IMAGE_API_BASE: API 地址（可选，默认 OpenAI）
    - IMAGE_MODEL: 模型名称（可选，默认 dall-e-3）
    
    支持的图片生成服务：
    - OpenAI DALL-E
    - 通义万相（阿里云）
    - 智谱 GLM-4V
    - 其他兼容 OpenAI 接口的服务
    """
    try:
        results = await generate_images(body.prompts, body.size)
        images = [ImageResult(**r) for r in results]
        has_error = any(not img.success for img in images)
        return GenerateImagesResponse(
            images=images,
            error="" if not has_error else "部分图片生成失败"
        )
    except Exception as e:
        # 兜底：避免前端只看到 HTTP 500
        return GenerateImagesResponse(images=[], error=f"图片生成接口异常：{e}")


@router.get("/platforms", summary="查看支持的平台与内容类型")
async def get_platforms():
    return {
        "platforms": {
            "weibo":       "微博短帖，140 字内，情绪感强",
            "zhihu":       "知乎长文，深度分析，500–2000 字",
            "douyin":      "抖音口播脚本，60 秒内，钩子开头",
            "xiaohongshu": "小红书图文笔记，种草风格，分段短",
            "bilibili":    "B站 UP 主口播稿，有趣有料，300–500 字",
        },
        "content_types": {
            "post":   "短帖/微博",
            "thread": "长文/知乎回答",
            "script": "短视频口播脚本",
            "note":   "图文笔记（小红书风格）",
        },
    }
