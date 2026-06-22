"""
图片生成服务
支持 OpenAI DALL-E 兼容接口（如 DALL-E、通义万相、智谱 GLM-4V 等）
"""
from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import httpx
from app.core.config import get_settings


def _dashscope_size(size: str) -> str:
    """将 1024x1024 转为 DashScope 常见的 1024*1024。"""
    s = (size or "").strip()
    if "x" in s:
        return s.replace("x", "*")
    return s or "1024*1024"


def _dashscope_base_from_any(api_base: str) -> str:
    """
    从可能带路径的 base_url（如 .../compatible-mode/v1）提取 DashScope API 根域名。
    """
    s = (api_base or "").strip() or "https://dashscope.aliyuncs.com"
    try:
        u = urlparse(s)
        if u.scheme and u.netloc:
            return f"{u.scheme}://{u.netloc}"
    except Exception:
        pass
    return "https://dashscope.aliyuncs.com"


async def _generate_image_dashscope_wanx(
    *,
    api_key: str,
    api_base: str,
    model: str,
    prompt: str,
    size: str,
) -> dict:
    """
    DashScope 通义万相（wanx-*) 官方 REST API 调用（异步任务轮询）。
    返回结构与 generate_image 保持一致。
    """
    base = _dashscope_base_from_any(api_base)
    submit_url = f"{base.rstrip('/')}/api/v1/services/aigc/text2image/image-synthesis"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        # 启用异步模式（否则可能返回“does not support synchronous calls”）
        "X-DashScope-Async": "enable",
    }

    payload = {
        "model": model,
        "input": {"prompt": prompt},
        "parameters": {
            "size": _dashscope_size(size),
            "n": 1,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(submit_url, headers=headers, json=payload)
            if resp.status_code != 200:
                return {
                    "success": False,
                    "url": "",
                    "revised_prompt": "",
                    "error": f"图片生成失败 ({resp.status_code}): {resp.text}",
                }

            data = resp.json()
            task_id = (
                data.get("output", {}).get("task_id")
                or data.get("task_id")
                or ""
            )
            if not task_id:
                # 有些实现可能直接返回 results
                results = data.get("output", {}).get("results") or data.get("results") or []
                if results and isinstance(results, list):
                    url = (results[0] or {}).get("url", "")
                    if url:
                        return {"success": True, "url": url, "revised_prompt": prompt, "error": ""}
                return {"success": False, "url": "", "revised_prompt": "", "error": "API 返回缺少 task_id / results"}

            # 轮询任务结果
            poll_url = f"{base.rstrip('/')}/api/v1/tasks/{task_id}"
            delay = 1.0
            for _ in range(10):  # ~1+2+4+... 上限约 1 分钟内
                await asyncio.sleep(delay)
                delay = min(delay * 1.8, 6.0)

                poll = await client.get(poll_url, headers=headers)
                if poll.status_code != 200:
                    continue
                j = poll.json()
                status = (j.get("output", {}).get("task_status") or j.get("task_status") or "").lower()
                if status in ("succeeded", "success", "completed"):
                    results = j.get("output", {}).get("results") or j.get("results") or []
                    if results and isinstance(results, list):
                        url = (results[0] or {}).get("url", "")
                        if url:
                            return {"success": True, "url": url, "revised_prompt": prompt, "error": ""}
                    return {"success": False, "url": "", "revised_prompt": "", "error": "任务完成但未返回图片 URL"}
                if status in ("failed", "error", "cancelled"):
                    msg = j.get("message") or j.get("output", {}).get("message") or poll.text
                    return {"success": False, "url": "", "revised_prompt": "", "error": f"任务失败: {msg}"}

            return {"success": False, "url": "", "revised_prompt": "", "error": "图片生成超时，请稍后重试"}
    except httpx.TimeoutException:
        return {"success": False, "url": "", "revised_prompt": "", "error": "图片生成超时，请稍后重试"}
    except Exception as e:
        return {"success": False, "url": "", "revised_prompt": "", "error": f"图片生成异常: {str(e)}"}


async def generate_image(prompt: str, size: str = "1024x1024") -> dict:
    """
    根据文字描述生成图片
    
    Args:
        prompt: 图片描述文字
        size: 图片尺寸，可选 256x256, 512x512, 1024x1024
    
    Returns:
        {
            "success": bool,
            "url": str,  # 图片 URL
            "revised_prompt": str,  # AI 优化后的提示词
            "error": str
        }
    """
    settings = get_settings()
    
    # 使用新的配置获取方法，自动复用千问的 API Key
    api_key = settings.get_image_api_key()
    api_base = settings.get_image_api_base()
    model = settings.IMAGE_MODEL or "wanx-v1"
    
    if not api_key:
        return {
            "success": False,
            "url": "",
            "revised_prompt": "",
            "error": "未配置 API Key，请在 .env 中设置 OPENAI_API_KEY"
        }
    
    try:
        # DashScope 通义万相不支持 OpenAI compatible 的 /images/generations
        if "dashscope.aliyuncs.com" in api_base and model.lower().startswith("wanx"):
            return await _generate_image_dashscope_wanx(
                api_key=api_key,
                api_base=api_base,
                model=model,
                prompt=prompt,
                size=size,
            )

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{api_base.rstrip('/')}/images/generations",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "prompt": prompt,
                    "n": 1,
                    "size": size,
                    "response_format": "url",
                },
            )
            
            if response.status_code != 200:
                error_detail = response.text
                try:
                    error_json = response.json()
                    if "error" in error_json:
                        error_detail = error_json["error"].get("message", error_detail)
                except Exception:
                    pass
                return {
                    "success": False,
                    "url": "",
                    "revised_prompt": "",
                    "error": f"图片生成失败 ({response.status_code}): {error_detail}"
                }
            
            data = response.json()
            if data.get("data") and len(data["data"]) > 0:
                img_data = data["data"][0]
                return {
                    "success": True,
                    "url": img_data.get("url", ""),
                    "revised_prompt": img_data.get("revised_prompt", prompt),
                    "error": ""
                }
            else:
                return {
                    "success": False,
                    "url": "",
                    "revised_prompt": "",
                    "error": "API 返回数据格式异常"
                }
                
    except httpx.TimeoutException:
        return {
            "success": False,
            "url": "",
            "revised_prompt": "",
            "error": "图片生成超时，请稍后重试"
        }
    except Exception as e:
        return {
            "success": False,
            "url": "",
            "revised_prompt": "",
            "error": f"图片生成异常: {str(e)}"
        }


async def generate_images(prompts: list[str], size: str = "1024x1024") -> list[dict]:
    """
    批量生成图片
    
    Args:
        prompts: 图片描述文字列表
        size: 图片尺寸
    
    Returns:
        图片生成结果列表
    """
    results = []
    for prompt in prompts:
        result = await generate_image(prompt, size)
        results.append(result)
    return results
