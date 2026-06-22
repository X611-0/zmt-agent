"""
ORM 模型定义：
- ContentCase   文案/案例表（RAG 知识库核心）
- HotspotRecord 热点历史表（定时落库）
- PublishTask   半自动发布任务表
"""
from __future__ import annotations

import datetime

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class ContentCase(Base):
    """
    文案/案例库表

    字段设计原则：
    - 必填：title（标题）+ content（正文/摘要）
    - 可选但重要：platform（平台）、topic（关联话题）、tags（标签）
    - 运营指标：likes、views（用于衡量爆款程度）
    - RAG 字段：embed_text（待向量化的拼合文本，由服务层写入）
    """

    __tablename__ = "content_case"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, comment="标题")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="正文/摘要")
    platform: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="来源平台：weibo/zhihu/douyin/bilibili/other"
    )
    topic: Mapped[str | None] = mapped_column(
        String(256), nullable=True, comment="关联热点话题"
    )
    tags: Mapped[str | None] = mapped_column(
        String(512), nullable=True, comment="逗号分隔的标签，如：情感,职场"
    )
    source_url: Mapped[str | None] = mapped_column(
        String(1024), nullable=True, comment="原始链接"
    )
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="点赞数")
    views: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="播放/阅读量")
    # 用于 RAG 向量化的拼合文本（由服务层自动生成并写入）
    embed_text: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="向量化用文本（自动生成）"
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="入库时间"
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class HotspotRecord(Base):
    """多平台热搜历史记录表（定时落库用）"""

    __tablename__ = "hotspot_record"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(64), nullable=False, comment="平台标识")
    rank: Mapped[int] = mapped_column(Integer, nullable=False, comment="排名")
    title: Mapped[str] = mapped_column(String(512), nullable=False, comment="热搜标题")
    hot_value: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="热度值")
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True, comment="链接")
    recorded_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="抓取时间"
    )


class PublishTask(Base):
    """
    半自动发布任务表

    状态流转：
      draft（草稿） → pending_review（待人工审核）
        → approved（人工确认）→ publishing（发布中）→ published（已发布）
        → rejected（人工驳回，可修改后重新提交）
        → failed（发布失败，含错误信息）

    半自动逻辑：
      - 系统生成内容后写入 draft，自动流转到 pending_review
      - 用户在接口/前端看到预览，点「确认发布」→ approved
      - 后端检测到 approved 后执行实际发布动作（当前版本输出发布 payload，可接各平台 API）
    """

    __tablename__ = "publish_task"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # ── 内容字段 ──
    title: Mapped[str] = mapped_column(String(512), nullable=False, comment="标题")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="正文/脚本")
    platform: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="目标平台：douyin/bilibili/xiaohongshu/weibo/zhihu"
    )
    content_type: Mapped[str] = mapped_column(
        String(32), default="post", comment="内容形式：post/thread/script/note"
    )
    hashtags: Mapped[str | None] = mapped_column(
        String(512), nullable=True, comment="话题标签，逗号分隔"
    )
    image_prompts: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="配图描述，JSON 字符串"
    )
    topic: Mapped[str | None] = mapped_column(
        String(256), nullable=True, comment="关联热点话题"
    )

    # ── 来源溯源 ──
    source_type: Mapped[str | None] = mapped_column(
        String(32), nullable=True,
        comment="内容来源：content_gen（AI生成）/ manual（手动填写）/ video_analysis（视频拆解）"
    )
    source_ref_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="来源记录 ID（如 content_case.id）"
    )

    # ── 状态与审核 ──
    status: Mapped[str] = mapped_column(
        String(32), default="pending_review",
        comment="状态：draft/pending_review/approved/rejected/publishing/published/failed"
    )
    review_note: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="人工审核备注（审核意见/驳回理由）"
    )

    # ── 平台适配后的发布 payload ──
    publish_payload: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="平台适配后的完整发布数据（JSON），供前端/发布脚本使用"
    )
    publish_url: Mapped[str | None] = mapped_column(
        String(1024), nullable=True, comment="发布成功后的链接"
    )
    publish_error: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="发布失败原因"
    )

    # ── 时间戳 ──
    scheduled_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime, nullable=True, comment="计划发布时间（可选，为空则立即发布）"
    )
    reviewed_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime, nullable=True, comment="审核时间"
    )
    published_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime, nullable=True, comment="实际发布时间"
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

