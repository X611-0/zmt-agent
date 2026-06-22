"""
半自动发布 API

POST /api/publish/tasks              创建发布任务（进入待审核）
GET  /api/publish/tasks              任务列表（可按状态/平台过滤）
GET  /api/publish/tasks/{id}         任务详情
PATCH /api/publish/tasks/{id}        修改草稿/驳回任务内容
DELETE /api/publish/tasks/{id}       删除任务

POST /api/publish/tasks/{id}/approve 人工确认（approved）→ 触发 Agent 预处理
POST /api/publish/tasks/{id}/reject  人工驳回（rejected）
POST /api/publish/tasks/{id}/publish 执行发布（生成 payload，模拟/真实推送）
GET  /api/publish/tasks/{id}/preview 查看发布预览（Markdown）

GET  /api/publish/platforms          支持的平台与规格
"""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.publisher import run_publisher_agent
from app.db.database import get_session
from app.db.models import PublishTask
from app.services import publish_service as svc

router = APIRouter(prefix="/publish", tags=["半自动发布"])


# ── Schemas ───────────────────────────────────────


class TaskCreate(BaseModel):
    title: str                        = Field(...,    description="标题")
    content: str                      = Field(...,    description="正文/脚本")
    platform: str                     = Field(...,    description="目标平台：douyin/bilibili/xiaohongshu/weibo/zhihu")
    content_type: str                 = Field("post", description="post/thread/script/note")
    hashtags: str | None              = Field(None,   description="话题标签，逗号分隔")
    image_prompts: str | None         = Field(None,   description="配图描述，JSON 数组字符串")
    topic: str | None                 = Field(None,   description="关联热点话题")
    source_type: str | None           = Field(None,   description="content_gen/manual/video_analysis")
    source_ref_id: int | None         = Field(None,   description="来源记录 ID")
    scheduled_at: datetime | None     = Field(None,   description="计划发布时间")


class TaskPatch(BaseModel):
    title: str | None                 = None
    content: str | None               = None
    hashtags: str | None              = None
    image_prompts: str | None         = None
    scheduled_at: datetime | None     = None


class ReviewAction(BaseModel):
    note: str | None                  = Field(None, description="审核备注/驳回理由")


class TaskOut(BaseModel):
    id: int
    title: str
    platform: str
    content_type: str
    status: str
    hashtags: str | None
    topic: str | None
    source_type: str | None
    review_note: str | None
    publish_url: str | None
    publish_error: str | None
    scheduled_at: str | None
    reviewed_at: str | None
    published_at: str | None
    created_at: str
    updated_at: str
    warnings: list[str]

    @classmethod
    def from_orm(cls, t: PublishTask, warnings: list[str] | None = None) -> "TaskOut":
        def _fmt(dt: datetime | None) -> str | None:
            return dt.isoformat() if dt else None
        return cls(
            id=t.id,
            title=t.title,
            platform=t.platform,
            content_type=t.content_type,
            status=t.status,
            hashtags=t.hashtags,
            topic=t.topic,
            source_type=t.source_type,
            review_note=t.review_note,
            publish_url=t.publish_url,
            publish_error=t.publish_error,
            scheduled_at=_fmt(t.scheduled_at),
            reviewed_at=_fmt(t.reviewed_at),
            published_at=_fmt(t.published_at),
            created_at=_fmt(t.created_at) or "",
            updated_at=_fmt(t.updated_at) or "",
            warnings=warnings or [],
        )


# ── 任务 CRUD ─────────────────────────────────────


@router.post("/tasks", response_model=TaskOut, summary="创建发布任务（进入待审核队列）")
async def create_task(body: TaskCreate, session: AsyncSession = Depends(get_session)):
    """
    创建一条发布任务，初始状态为 `pending_review`，等待人工确认后才会发布。

    可由前端直接调用，也可在内容生成 Agent 完成后自动调用（source_type=content_gen）。
    """
    task = await svc.create_task(
        session,
        title=body.title,
        content=body.content,
        platform=body.platform,
        content_type=body.content_type,
        hashtags=body.hashtags,
        image_prompts=body.image_prompts,
        topic=body.topic,
        source_type=body.source_type,
        source_ref_id=body.source_ref_id,
        scheduled_at=body.scheduled_at,
    )
    return TaskOut.from_orm(task)


@router.get("/tasks", summary="发布任务列表")
async def list_tasks(
    status: str | None = None,
    platform: str | None = None,
    skip: int = 0,
    limit: int = 20,
    session: AsyncSession = Depends(get_session),
):
    """
    查询任务列表，可按 status（pending_review/approved/published 等）和 platform 过滤。
    """
    tasks = await svc.list_tasks(session, status=status, platform=platform, skip=skip, limit=limit)
    return [TaskOut.from_orm(t) for t in tasks]


@router.get("/tasks/{task_id}", response_model=TaskOut, summary="任务详情")
async def get_task(task_id: int, session: AsyncSession = Depends(get_session)):
    task = await svc.get_task(session, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return TaskOut.from_orm(task)


@router.patch("/tasks/{task_id}", response_model=TaskOut, summary="修改草稿/驳回任务")
async def patch_task(
    task_id: int,
    body: TaskPatch,
    session: AsyncSession = Depends(get_session),
):
    """仅 `draft` 或 `rejected` 状态的任务允许修改内容。"""
    task = await svc.update_task_content(
        session,
        task_id,
        title=body.title,
        content=body.content,
        hashtags=body.hashtags,
        image_prompts=body.image_prompts,
        scheduled_at=body.scheduled_at,
    )
    if not task:
        raise HTTPException(400, "任务不存在，或当前状态不允许修改（只有 draft/rejected 可修改）")
    return TaskOut.from_orm(task)


@router.delete("/tasks/{task_id}", summary="删除任务")
async def delete_task(task_id: int, session: AsyncSession = Depends(get_session)):
    ok = await svc.delete_task(session, task_id)
    if not ok:
        raise HTTPException(404, "任务不存在")
    return {"deleted": task_id}


# ── 审核动作 ──────────────────────────────────────


@router.post("/tasks/{task_id}/approve", summary="人工确认发布 → 触发平台适配预处理")
async def approve_task(
    task_id: int,
    body: ReviewAction,
    session: AsyncSession = Depends(get_session),
):
    """
    人工点击「确认发布」：

    1. 状态 pending_review → approved
    2. 自动触发发布 Agent（预检 + 平台适配 + 组装 payload）
    3. 返回发布预览和 payload，供前端展示最终确认页
    """
    task, err = await svc.transition_status(
        session, task_id, "approved", review_note=body.note
    )
    if err:
        raise HTTPException(400, err)

    # 触发发布 Agent 预处理
    result = await run_publisher_agent(
        task_id=task.id,
        title=task.title,
        content=task.content,
        platform=task.platform,
        content_type=task.content_type,
        hashtags=task.hashtags or "",
        image_prompts=task.image_prompts or "",
        topic=task.topic or "",
        scheduled_at=task.scheduled_at.isoformat() if task.scheduled_at else "",
    )

    # 把 payload 写回 DB
    payload_str = json.dumps(result["publish_payload"], ensure_ascii=False)
    await svc.transition_status(
        session, task_id, "publishing",
        publish_payload=payload_str,
    )

    return {
        "task_id":       task_id,
        "status":        "publishing",
        "preview_text":  result["preview_text"],
        "checklist":     result["checklist"],
        "warnings":      result["warnings"],
        "publish_payload": result["publish_payload"],
    }


@router.post("/tasks/{task_id}/reject", summary="人工驳回任务")
async def reject_task(
    task_id: int,
    body: ReviewAction,
    session: AsyncSession = Depends(get_session),
):
    """驳回后任务状态变为 `rejected`，可修改内容后重新提交。"""
    task, err = await svc.transition_status(
        session, task_id, "rejected", review_note=body.note
    )
    if err:
        raise HTTPException(400, err)
    return {"task_id": task_id, "status": "rejected", "note": body.note}


@router.post("/tasks/{task_id}/publish", summary="执行最终发布（模拟/真实）")
async def publish_task(
    task_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    从 `publishing` 状态执行最终发布。

    当前版本：输出 publish_payload（标准化发布数据包），
    并将状态标记为 `published`。

    **对接真实平台**：在此节点调用各平台官方 API / Webhook 即可，
    例如抖音开放平台视频发布接口、小红书创作者 API 等。
    失败时状态流转到 `failed`，并记录 publish_error。
    """
    task = await svc.get_task(session, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.status != "publishing":
        raise HTTPException(400, f"当前状态 [{task.status}] 不允许发布，需先审核通过")

    try:
        # ── 真实发布逻辑占位 ──────────────────────────
        # 此处可插入各平台 API 调用，例如：
        #   if task.platform == "douyin":
        #       url = await douyin_api.publish(payload)
        #   elif task.platform == "bilibili":
        #       url = await bilibili_api.upload(payload)
        #
        # 当前版本：模拟成功，返回 payload 供前端/人工手动发布
        payload = json.loads(task.publish_payload or "{}")
        simulate_url = f"https://{task.platform}.com/draft/{task_id}"

        task, err = await svc.transition_status(
            session, task_id, "published",
            publish_url=simulate_url,
        )
        return {
            "task_id":        task_id,
            "status":         "published",
            "publish_url":    simulate_url,
            "publish_payload": payload,
            "message":        "发布成功（当前为模拟模式，请将 publish_payload 对接到目标平台 API）",
        }
    except Exception as e:
        await svc.transition_status(session, task_id, "failed", publish_error=str(e))
        raise HTTPException(500, f"发布失败: {e}")


@router.get("/tasks/{task_id}/preview", summary="查看发布预览（Markdown）")
async def get_preview(task_id: int, session: AsyncSession = Depends(get_session)):
    """
    查看某个任务 Agent 生成的发布预览文本（标题、正文、话题标签、配图描述、预检结果）。
    任务需已通过审核（publishing/published 状态）才有 preview 数据。
    """
    task = await svc.get_task(session, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    payload = json.loads(task.publish_payload or "{}")
    return {
        "task_id":  task_id,
        "status":   task.status,
        "platform": task.platform,
        "payload":  payload,
    }


# ── 平台规格 ─────────────────────────────────────


@router.get("/platforms", summary="支持的发布平台与规格")
async def get_platforms():
    from app.agents.publisher.graph import PLATFORM_SPEC
    return {
        k: {
            "name":         v["name"],
            "max_title":    v["max_title"],
            "max_content":  v["max_content"],
            "max_hashtags": v["max_hashtags"],
            "notes":        v["notes"],
        }
        for k, v in PLATFORM_SPEC.items()
    }
