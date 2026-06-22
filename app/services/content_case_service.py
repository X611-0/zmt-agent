"""文案/案例 CRUD 服务"""
from __future__ import annotations

from typing import Sequence

from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ContentCase


def _build_embed_text(title: str, content: str, topic: str | None, tags: str | None) -> str:
    """拼合向量化用文本，字段越丰富检索越准"""
    parts = [f"标题：{title}", f"内容：{content}"]
    if topic:
        parts.append(f"话题：{topic}")
    if tags:
        parts.append(f"标签：{tags}")
    return " | ".join(parts)


async def create_case(
    session: AsyncSession,
    title: str,
    content: str,
    platform: str | None = None,
    topic: str | None = None,
    tags: str | None = None,
    source_url: str | None = None,
    likes: int | None = None,
    views: int | None = None,
) -> ContentCase:
    """新增一条文案/案例，并自动生成 embed_text"""
    embed_text = _build_embed_text(title, content, topic, tags)
    case = ContentCase(
        title=title,
        content=content,
        platform=platform,
        topic=topic,
        tags=tags,
        source_url=source_url,
        likes=likes,
        views=views,
        embed_text=embed_text,
    )
    session.add(case)
    await session.commit()
    await session.refresh(case)
    return case


async def batch_create_cases(
    session: AsyncSession,
    items: list[dict],
) -> list[ContentCase]:
    """批量新增文案/案例"""
    cases = []
    for item in items:
        title = item["title"]
        content = item["content"]
        topic = item.get("topic")
        tags = item.get("tags")
        embed_text = _build_embed_text(title, content, topic, tags)
        cases.append(
            ContentCase(
                title=title,
                content=content,
                platform=item.get("platform"),
                topic=topic,
                tags=tags,
                source_url=item.get("source_url"),
                likes=item.get("likes"),
                views=item.get("views"),
                embed_text=embed_text,
            )
        )
    session.add_all(cases)
    await session.commit()
    for c in cases:
        await session.refresh(c)
    return cases


async def get_case(session: AsyncSession, case_id: int) -> ContentCase | None:
    return await session.get(ContentCase, case_id)


async def list_cases(
    session: AsyncSession,
    platform: str | None = None,
    topic: str | None = None,
    tags: str | None = None,
    keyword: str | None = None,
    skip: int = 0,
    limit: int = 20,
) -> Sequence[ContentCase]:
    """
    列出文案案例，支持按平台/话题/标签/关键词过滤。
    keyword 会同时匹配 title 和 content。
    """
    stmt = select(ContentCase).order_by(ContentCase.created_at.desc())
    if platform:
        stmt = stmt.where(ContentCase.platform == platform)
    if topic:
        stmt = stmt.where(ContentCase.topic.contains(topic))
    if tags:
        stmt = stmt.where(ContentCase.tags.contains(tags))
    if keyword:
        stmt = stmt.where(
            or_(
                ContentCase.title.contains(keyword),
                ContentCase.content.contains(keyword),
            )
        )
    stmt = stmt.offset(skip).limit(limit)
    result = await session.execute(stmt)
    return result.scalars().all()


async def delete_case(session: AsyncSession, case_id: int) -> bool:
    case = await session.get(ContentCase, case_id)
    if case is None:
        return False
    await session.delete(case)
    await session.commit()
    return True


async def update_embed_text(session: AsyncSession, case: ContentCase) -> None:
    """重新生成并更新某条记录的 embed_text（更新内容后调用）"""
    case.embed_text = _build_embed_text(case.title, case.content, case.topic, case.tags)
    await session.commit()
