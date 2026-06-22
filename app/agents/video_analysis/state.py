"""
爆款拆解 Agent 状态定义（视频 + 图文）

输入：
  source_url      视频/图文链接
  source_kind     auto/video/article
  target_platform 想发布的目标平台（影响借鉴脚本风格）
  account_focus  账号定位（可选，让脚本更贴合自身定位）

中间过程：
  source_info     抓取到的原始内容信息

输出：
  analysis       爆款原因分析报告（结构化 Markdown）
  script         借鉴脚本（完整口播/图文稿）
  script_outline 脚本结构大纲（列表）
  key_points     核心爆点关键词列表
  error          异常信息
"""
from typing import TypedDict

class VideoAnalysisState(TypedDict, total=False):
    # ---------- 输入 ----------
    source_url: str
    source_kind: str          # auto/video/article
    target_platform: str       # 借鉴脚本目标平台
    account_focus: str         # 账号定位

    # ---------- 中间 ----------
    source_info: dict          # 统一信息结构

    # ---------- 输出 ----------
    analysis: str              # 爆款原因分析（Markdown）
    script: str                # 完整借鉴脚本
    script_outline: list[str]  # 脚本结构大纲
    key_points: list[str]      # 核心爆点关键词

    error: str
