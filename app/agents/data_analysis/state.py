"""
数据分析 Agent 状态定义

输入：
  image_data_url   图片 Base64 Data URL（OpenAI Vision 格式）
  image_filename   原始文件名（辅助判断平台）
  platform_hint    用户手动指定平台（可选，否则从图片推断）
  track_hint       用户手动指定赛道（可选，否则从图片推断）

中间过程：
  raw_metrics      从图片中识别出的原始指标文本
  parsed_metrics   结构化后的各项指标数值/评级

输出：
  platform         识别到的平台（抖音/B站/小红书/视频号等）
  track            内容赛道（科技/美食/情感/知识/娱乐等）
  metric_report    各指标诊断报告（Markdown）
  suggestions      改进建议（按优先级分点）
  score            综合流量健康评分（0–100）
  error            异常信息
"""
from typing import TypedDict


class DataAnalysisState(TypedDict, total=False):
    # ---------- 输入 ----------
    image_data_url: str       # Base64 Data URL
    image_filename: str
    platform_hint: str        # 用户指定平台（可空）
    track_hint: str           # 用户指定赛道（可空）

    # ---------- 中间 ----------
    raw_metrics: str          # Vision 识别出的原始文本（表格/数据截图内容）
    parsed_metrics: dict      # 结构化指标，如 {"完播率": "34%", "点击率": "8.2%"}

    # ---------- 输出 ----------
    platform: str             # 识别到的平台
    track: str                # 内容赛道
    metric_report: str        # 各指标逐一诊断（Markdown）
    suggestions: str          # 改进建议
    score: int                # 综合流量健康评分 0–100

    # ── 内部控制 ──
    analysis_retry_count: int  # 指标诊断重试计数（反思闭环用）

    error: str
