"""发布任务 CRUD 服务"""
from __future__ import annotations

import datetime
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PublishTask

# 合法状态集合
VALID_STATUSES = {
    "draft", "pending_review", "approved",
    "rejected", "publishing", "published", "failed",
}

# 允许的状态流转（from → {to,...}）
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "draft":          {"pending_review"},
    "pending_review": {"approved", "rejected"},
    "approved":       {"publishing", "rejected"},
    "rejected":       {"pending_review"},       # 修改后可重新提交
    "publishing":     {"published", "failed"},
    "published":      set(),
    "failed":         {"pending_review"},
}


async def create_task(
    session: AsyncSession,
    title: str,
    content: str,
    platform: str,
    content_type: str = "post",
    hashtags: str | None = None,
    image_prompts: str | None = None,
    topic: str | None = None,
    source_type: str | None = None,
    source_ref_id: int | None = None,
    scheduled_at: datetime.datetime | None = None,
    status: str = "pending_review",
) -> PublishTask:
    task = PublishTask(
        title=title,
        content=content,
        platform=platform,
        content_type=content_type,
        hashtags=hashtags,
        image_prompts=image_prompts,
        topic=topic,
        source_type=source_type,
        source_ref_id=source_ref_id,
        scheduled_at=scheduled_at,
        status=status,
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return task


async def get_task(session: AsyncSession, task_id: int) -> PublishTask | None:
    return await session.get(PublishTask, task_id)


async def list_tasks(
    session: AsyncSession,
    status: str | None = None,
    platform: str | None = None,
    skip: int = 0,
    limit: int = 20,
) -> Sequence[PublishTask]:
    stmt = select(PublishTask).order_by(PublishTask.created_at.desc())
    if status:
        stmt = stmt.where(PublishTask.status == status)
    if platform:
        stmt = stmt.where(PublishTask.platform == platform)
    stmt = stmt.offset(skip).limit(limit)
    result = await session.execute(stmt)
    return result.scalars().all()


async def transition_status(
    session: AsyncSession,
    task_id: int,
    new_status: str,
    review_note: str | None = None,
    publish_url: str | None = None,
    publish_error: str | None = None,
    publish_payload: str | None = None,
) -> tuple[PublishTask | None, str]:
    """
    状态流转。返回 (task, error_msg)；error_msg 为空表示成功。
    """
    task = await session.get(PublishTask, task_id)
    if task is None:
        return None, "任务不存在"
    if new_status not in VALID_STATUSES:
        return None, f"无效状态: {new_status}"
    allowed = ALLOWED_TRANSITIONS.get(task.status, set())
    if new_status not in allowed:
        return None, f"不允许从 [{task.status}] 流转到 [{new_status}]"

    task.status = new_status
    now = datetime.datetime.now()

    if new_status in ("approved", "rejected"):
        task.reviewed_at = now
        if review_note is not None:
            task.review_note = review_note
    if new_status == "published":
        task.published_at = now
        if publish_url:
            task.publish_url = publish_url
    if new_status == "failed" and publish_error:
        task.publish_error = publish_error
    if publish_payload is not None:
        task.publish_payload = publish_payload

    await session.commit()
    await session.refresh(task)
    return task, ""


async def update_task_content(
    session: AsyncSession,
    task_id: int,
    title: str | None = None,
    content: str | None = None,
    hashtags: str | None = None,
    image_prompts: str | None = None,
    scheduled_at: datetime.datetime | None = None,
) -> PublishTask | None:
    """修改草稿/驳回任务的内容（仅允许在 draft/rejected 状态）"""
    task = await session.get(PublishTask, task_id)
    if task is None:
        return None
    if task.status not in ("draft", "rejected"):
        return None  # 其他状态不可修改
    if title         is not None: task.title         = title
    if content       is not None: task.content       = content
    if hashtags      is not None: task.hashtags      = hashtags
    if image_prompts is not None: task.image_prompts = image_prompts
    if scheduled_at  is not None: task.scheduled_at  = scheduled_at
    await session.commit()
    await session.refresh(task)
    return task


async def delete_task(session: AsyncSession, task_id: int) -> bool:
    task = await session.get(PublishTask, task_id)
    if task is None:
        return False
    await session.delete(task)
    await session.commit()
    return True
