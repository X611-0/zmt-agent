"""
内容生成 Agent 状态定义

输入：
  topic          用户指定的选题/关键词
  platform       目标发布平台（影响文案风格）
  account_focus  账号定位（可选）
  content_type   内容形式：post/thread/script/note
  reference_analysis  可选：来自爆款拆解的原因总结（用于增强生成）

中间过程：
  hot_context    热点背景（从热搜中提取的相关条目）
  rag_cases      RAG 召回的历史爆款案例

输出：
  copy           生成的文案正文
  title          生成的标题
  image_prompts  配图描述列表（可送 DALL-E / SD 生成图片）
  hashtags       话题标签列表
  error          运行异常信息
"""
from typing import TypedDict


class ContentGenState(TypedDict, total=False):
    # ---------- 输入 ----------
    topic: str               # 选题关键词，如"AI取代打工人"
    platform: str            # 目标平台：weibo / zhihu / douyin / xiaohongshu / bilibili
    account_focus: str       # 账号领域/定位，如"职场成长"
    content_type: str        # post（短帖）/ thread（长文）/ script（口播脚本）/ note（图文）
    reference_analysis: str  # 爆款拆解原因（可选）

    # ---------- 中间 ----------
    hot_context: str         # 与选题相关的热搜背景文本
    rag_cases: list[dict]    # RAG 召回的历史案例列表

    # ---------- 输出 ----------
    title: str               # 标题
    copy: str                # 正文文案
    image_prompts: list[str] # 每张配图的描述（中文）
    hashtags: list[str]      # 话题标签

    # ── 内部控制 ──
    copy_retry_count: int     # 文案生成重试计数（反思闭环用）

    error: str
