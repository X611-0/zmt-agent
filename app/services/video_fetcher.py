"""
视频信息抓取服务（基于 yt-dlp）

支持平台（yt-dlp 原生支持）：
  YouTube、哔哩哔哩、抖音、微博视频、西瓜视频、优酷、爱奇艺等 1000+ 平台

抓取内容：
  - 基础元数据：标题、描述、时长、发布时间、UP/作者
  - 互动数据：播放量、点赞、评论数、收藏数
  - 字幕/自动字幕（优先中文，回退英文）
  - 章节信息（若有）
  - 热门评论（前 20 条）
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from typing import Any

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# ── 数据模型 ──────────────────────────────────────


class VideoComment(BaseModel):
    author: str = ""
    text: str = ""
    likes: int = 0


class VideoInfo(BaseModel):
    url: str
    platform: str = Field(default="unknown", description="平台标识")
    video_id: str = ""
    title: str = ""
    description: str = ""
    duration: int = Field(default=0, description="时长（秒）")
    upload_date: str = ""
    uploader: str = ""
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    repost_count: int | None = None
    tags: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    chapters: list[str] = Field(default_factory=list, description="视频章节标题")
    subtitles: str = Field(default="", description="字幕全文（合并后）")
    top_comments: list[VideoComment] = Field(default_factory=list)
    thumbnail: str = ""
    error: str = ""


class ArticleInfo(BaseModel):
    """图文/文章链接信息"""
    url: str
    platform: str = Field(default="unknown", description="平台标识")
    title: str = ""
    description: str = ""
    author: str = ""
    publish_date: str = ""
    content_text: str = Field(default="", description="正文提取（纯文本）")
    tags: list[str] = Field(default_factory=list)
    image_count: int = 0
    error: str = ""


# ── 平台识别 ──────────────────────────────────────


def _detect_platform(url: str) -> str:
    patterns = {
        "bilibili": r"bilibili\.com|b23\.tv",
        "youtube":  r"youtube\.com|youtu\.be",
        "douyin":   r"douyin\.com|iesdouyin\.com",
        "weibo":    r"weibo\.com|weibo\.cn",
        "xigua":    r"ixigua\.com",
        "youku":    r"youku\.com",
        "iqiyi":    r"iqiyi\.com",
        "kuaishou": r"kuaishou\.com|gifshow\.com",
        "xiaohongshu": r"xiaohongshu\.com|xhslink\.com",
    }
    for name, pattern in patterns.items():
        if re.search(pattern, url, re.I):
            return name
    return "other"


def is_probably_video_url(url: str) -> bool:
    """根据域名和路径粗略判断是否视频链接"""
    platform = _detect_platform(url)
    if platform in {"bilibili", "youtube", "douyin", "xigua", "youku", "iqiyi", "kuaishou"}:
        return True
    # 常见视频路径特征
    return bool(re.search(r"/video/|/v/|/watch\?|/play/", url, re.I))


# ── 字幕提取 ──────────────────────────────────────


def _extract_subtitle_text(subs_data: dict | None) -> str:
    """从 yt-dlp subtitles/automatic_captions 中提取纯文本"""
    if not subs_data:
        return ""
    # 优先中文，再英文，再取第一个
    for lang in ("zh-Hans", "zh-Hant", "zh", "zh-CN", "en", list(subs_data.keys())[0] if subs_data else ""):
        if lang in subs_data:
            entries = subs_data[lang]
            # yt-dlp 返回列表，每项含 url/data/ext
            for entry in entries if isinstance(entries, list) else [entries]:
                if isinstance(entry, dict) and entry.get("data"):
                    return _clean_subtitle(entry["data"])
    return ""


def _clean_subtitle(raw: str) -> str:
    """去除 WebVTT/SRT 时间戳，仅保留文本"""
    # 去除 WebVTT 头
    raw = re.sub(r"WEBVTT.*?\n\n", "", raw, flags=re.DOTALL)
    # 去除时间轴行：00:00:00.000 --> 00:00:00.000
    raw = re.sub(r"\d{2}:\d{2}:\d{2}[\.,]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[\.,]\d{3}[^\n]*\n", "", raw)
    # 去除序号行
    raw = re.sub(r"^\d+\s*$", "", raw, flags=re.MULTILINE)
    # 去除 HTML 标签
    raw = re.sub(r"<[^>]+>", "", raw)
    # 合并空行
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip()


# ── 核心抓取 ──────────────────────────────────────


def _fetch_video_info_sync(url: str) -> VideoInfo:
    """同步调用 yt-dlp 抓取视频信息（在线程池中执行）"""
    try:
        import yt_dlp
    except ImportError:
        return VideoInfo(url=url, error="yt-dlp 未安装，请运行: pip install yt-dlp")

    platform = _detect_platform(url)

    # yt-dlp 选项：只提取信息，不下载视频
    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "writesubtitles": False,
        "writeautomaticsub": False,
        "subtitleslangs": ["zh-Hans", "zh-Hant", "zh", "zh-CN", "en"],
        "getcomments": True,
        "extractor_args": {
            # B站获取评论
            "bilibili": {"comment_sort": ["top"]},
        },
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        return VideoInfo(url=url, platform=platform, error=str(e))

    if not info:
        return VideoInfo(url=url, platform=platform, error="无法获取视频信息")

    # ── 字幕 ──
    subs = info.get("subtitles") or {}
    auto_subs = info.get("automatic_captions") or {}
    subtitle_text = _extract_subtitle_text(subs) or _extract_subtitle_text(auto_subs)

    # ── 章节 ──
    chapters = [c.get("title", "") for c in (info.get("chapters") or []) if c.get("title")]

    # ── 热门评论（最多 20 条）──
    raw_comments = info.get("comments") or []
    # yt-dlp 评论按 like_count 降序（部分平台）
    raw_comments = sorted(raw_comments, key=lambda c: c.get("like_count") or 0, reverse=True)
    top_comments = [
        VideoComment(
            author=str(c.get("author") or ""),
            text=str(c.get("text") or ""),
            likes=int(c.get("like_count") or 0),
        )
        for c in raw_comments[:20]
        if c.get("text")
    ]

    # ── 互动数据（兼容不同平台字段）──
    view_count    = info.get("view_count")    or info.get("play_count")
    like_count    = info.get("like_count")    or info.get("upvote_count")
    comment_count = info.get("comment_count")
    repost_count  = info.get("repost_count")  or info.get("share_count")

    return VideoInfo(
        url=url,
        platform=platform,
        video_id=str(info.get("id") or ""),
        title=str(info.get("title") or ""),
        description=str(info.get("description") or "")[:2000],  # 截断超长简介
        duration=int(info.get("duration") or 0),
        upload_date=str(info.get("upload_date") or ""),
        uploader=str(info.get("uploader") or info.get("channel") or ""),
        view_count=int(view_count) if view_count is not None else None,
        like_count=int(like_count) if like_count is not None else None,
        comment_count=int(comment_count) if comment_count is not None else None,
        repost_count=int(repost_count) if repost_count is not None else None,
        tags=list(info.get("tags") or [])[:20],
        categories=list(info.get("categories") or []),
        chapters=chapters,
        subtitles=subtitle_text[:4000],  # 截断超长字幕
        top_comments=top_comments,
        thumbnail=str(info.get("thumbnail") or ""),
    )


async def fetch_video_info(url: str) -> VideoInfo:
    """异步入口：在线程池中执行 yt-dlp（避免阻塞事件循环）"""
    return await asyncio.to_thread(_fetch_video_info_sync, url)


def _strip_html(text: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", text, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


async def fetch_article_info(url: str) -> ArticleInfo:
    """
    抓取图文/文章链接信息（轻量通用版）。
    说明：部分平台（强 JS 渲染）提取可能不完整，会走兜底。
    """
    platform = _detect_platform(url)
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            html_text = resp.text
    except Exception as e:
        return ArticleInfo(url=url, platform=platform, error=f"页面抓取失败: {e}")

    title_match = re.search(r"<title[^>]*>([\s\S]*?)</title>", html_text, re.I)
    title = _strip_html(title_match.group(1)) if title_match else ""
    desc_match = re.search(
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([\s\S]*?)["\']',
        html_text,
        re.I,
    ) or re.search(
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([\s\S]*?)["\']',
        html_text,
        re.I,
    )
    description = _strip_html(desc_match.group(1)) if desc_match else ""

    author_match = re.search(
        r'<meta[^>]+name=["\']author["\'][^>]+content=["\']([\s\S]*?)["\']',
        html_text,
        re.I,
    )
    author = _strip_html(author_match.group(1)) if author_match else ""

    date_match = re.search(
        r'<meta[^>]+(?:property|name)=["\'](?:article:published_time|publishdate|pubdate)["\'][^>]+content=["\']([\s\S]*?)["\']',
        html_text,
        re.I,
    )
    publish_date = _strip_html(date_match.group(1)) if date_match else ""

    # 抽正文（粗提取）
    article_match = re.search(r"<article[^>]*>([\s\S]*?)</article>", html_text, re.I)
    if article_match:
        content_text = _strip_html(article_match.group(1))
    else:
        # 退化到全页文本前 4000 字
        content_text = _strip_html(html_text)
    content_text = content_text[:4000]

    # 标签和图片数量
    tags = re.findall(
        r'<meta[^>]+property=["\']article:tag["\'][^>]+content=["\']([\s\S]*?)["\']',
        html_text,
        re.I,
    )
    tags = [_strip_html(t) for t in tags[:20] if _strip_html(t)]
    image_count = len(re.findall(r"<img\b", html_text, re.I))

    return ArticleInfo(
        url=url,
        platform=platform,
        title=title,
        description=description,
        author=author,
        publish_date=publish_date,
        content_text=content_text,
        tags=tags,
        image_count=image_count,
    )
