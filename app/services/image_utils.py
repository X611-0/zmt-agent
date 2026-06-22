"""
图片处理工具：把上传的图片文件转成 OpenAI Vision API 需要的 Base64 Data URL
"""
from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image


# 支持的 MIME 映射
_MIME_MAP = {
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".webp": "image/webp",
    ".gif":  "image/gif",
    ".bmp":  "image/bmp",
}

MAX_SIDE = 2048      # 超出则等比缩放，节省 token
MAX_BYTES = 4 * 1024 * 1024  # 4 MB，超出压缩


def _resize_if_needed(img: Image.Image) -> Image.Image:
    w, h = img.size
    if max(w, h) <= MAX_SIDE:
        return img
    scale = MAX_SIDE / max(w, h)
    return img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def image_bytes_to_data_url(raw_bytes: bytes, filename: str = "image.jpg") -> str:
    """
    将图片原始字节转换为 Base64 Data URL。
    自动等比缩放过大的图片以节省 token。
    """
    ext = Path(filename).suffix.lower() or ".jpg"
    mime = _MIME_MAP.get(ext, "image/jpeg")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img = _resize_if_needed(img)

        buf = io.BytesIO()
        fmt = "JPEG" if mime == "image/jpeg" else ext.lstrip(".").upper()
        # RGBA → RGB（JPEG 不支持透明通道）
        if fmt == "JPEG" and img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(buf, format=fmt, quality=85)
        compressed = buf.getvalue()
    except Exception:
        compressed = raw_bytes  # 若 Pillow 解析失败，直接用原始字节

    b64 = base64.b64encode(compressed).decode("utf-8")
    return f"data:{mime};base64,{b64}"
