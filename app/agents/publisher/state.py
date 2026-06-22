"""
半自动发布 Agent 状态定义

半自动流程说明：
  系统生成内容 → 写入 DB（pending_review）→ 人工在接口/前端预览
  → 点「确认发布」(approve) → Agent 执行平台适配 → 输出发布 payload
  → (可选) 实际调用平台 API / Webhook 推送

State 用于 LangGraph 内部流转，不是持久化的任务状态。
"""
from typing import TypedDict


class PublishAgentState(TypedDict, total=False):
    # ---------- 输入 ----------
    task_id: int              # DB 中的 PublishTask.id
    title: str
    content: str
    platform: str             # douyin/bilibili/xiaohongshu/weibo/zhihu
    content_type: str         # post/thread/script/note
    hashtags: str             # 逗号分隔
    image_prompts: str        # JSON 字符串
    topic: str
    scheduled_at: str         # ISO 格式，可为空

    # ---------- 中间 ----------
    adapted_content: str      # 平台适配后的正文（字数/格式规范化）
    adapted_title: str        # 平台适配后的标题
    adapted_hashtags: list[str]
    checklist: list[str]      # 预检查结果（格式/字数/违禁词等）
    warnings: list[str]       # 警告列表（不阻断发布，但需人工知悉）

    # ---------- 输出 ----------
    publish_payload: dict     # 最终结构化发布数据，供前端/平台 API 使用
    preview_text: str         # 人类可读的发布预览（Markdown）
    error: str
