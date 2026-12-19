"""Kr T香蕉3 8K: one paid POST, durable task ID and validated download."""

import asyncio
import json
import re
from urllib.parse import quote

import httpx

from app.services.ai_client.banana_images import MAX_IMAGE_BYTES, input_part, validate_result
from app.services.ai_client.exceptions import AIClientException
from app.services.ai_client.krapi_gemini_client import KrapiGeminiClient
from app.services.ai_route_catalog import KR_BANANA_8K
from app.services.api_limiter import api_limiter
from app.services.file_service import FileService

_API = "krapi_banana_8k"
_TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")


class KrBananaPendingError(AIClientException):
    """Only a known task may be polled again after a transient interruption."""


def _error(message, **kwargs):
    return AIClientException(message, api_name=_API, **kwargs)


async def _bounded_read(response, limit):
    data = bytearray()
    async for chunk in response.aiter_bytes():
        if len(data) + len(chunk) > limit:
            raise _error("Kr API 返回内容超出大小限制")
        data.extend(chunk)
    return bytes(data)


async def _download(url):
    target = httpx.URL(url)
    if target.scheme != "https" or target.host != "pic.krapi.cn" or target.port or target.userinfo:
        raise _error("Kr API 返回了不受支持的图片地址")
    # Use the transport directly: no redirects, API headers, cookies or signed URL in client logs.
    request = httpx.Request(
        "GET",
        target,
        headers={"Accept-Encoding": "identity"},
        extensions={"timeout": httpx.Timeout(75, connect=15).as_dict()},
    )
    async with httpx.AsyncHTTPTransport(retries=0) as transport:
        response = await transport.handle_async_request(request)
        try:
            if response.status_code != 200:
                raise _error("Kr API 图片下载失败", status_code=response.status_code)
            return await _bounded_read(response, MAX_IMAGE_BYTES)
        finally:
            await response.aclose()


class KrapiBanana8KClient(KrapiGeminiClient):
    async def _request_json(self, method, endpoint, *, payload=None, checkpoint=None):
        # Kr returns a small image.task envelope, not an inline 8K image.
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60, connect=15), follow_redirects=False
        ) as client:
            if method == "POST" and checkpoint:
                checkpoint({"status": "submitting", "provider": "krapi"})
            async with client.stream(
                method, self.base_url + endpoint, headers=self.headers, json=payload
            ) as response:
                code = response.status_code
                if method == "GET" and (code in {408, 429} or code >= 500):
                    raise KrBananaPendingError(
                        "Kr API 任务暂时无法查询", api_name=_API, status_code=code
                    )
                if code != 200:
                    raise _error(f"Kr API 8K 请求失败：HTTP {code}", status_code=code)
                body = json.loads(await _bounded_read(response, 2 * 1024 * 1024))
                if not isinstance(body, dict):
                    raise _error("Kr API 返回无效任务信息")
                return body

    async def _get_image_task(self, task_id):
        return await self._request_json("GET", f"/v1/images/tasks/{quote(task_id, safe='')}")

    async def _poll_result(self, task_id, initial):
        try:
            async with asyncio.timeout(360):
                return await self._poll_image_task(task_id, initial_response=initial)
        except KrBananaPendingError:
            raise
        except (httpx.RequestError, TimeoutError):
            raise KrBananaPendingError("Kr API 任务查询中断，等待恢复", api_name=_API) from None
        except AIClientException as exc:
            # Poll responses can contain signed URLs; never attach them to task errors.
            raise _error("Kr API 8K 任务失败或缺少结果", status_code=exc.status_code) from None

    async def generate(
        self,
        images,
        prompt,
        resolution,
        *,
        transparent=False,
        aspect_ratio=None,
        state=None,
        checkpoint=None,
    ):
        if state and state.get("status") == "completed" and state.get("resultRef"):
            return state["resultRef"]
        task_id = None
        if state:
            if state.get("provider") == "krapi" and state.get("status") == "polling":
                task_id = state.get("taskId")
            if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
                raise _error("Kr API 上次提交结果无法确认，未自动重发")
        self._ensure_credentials()
        if resolution != "8K" or not prompt.strip() or not 1 <= len(images) <= 2:
            raise ValueError("Kr API 8K 参数无效")
        config = {"imageSize": resolution}
        if aspect_ratio and aspect_ratio not in {"auto", "original"}:
            if aspect_ratio not in self.SUPPORTED_ASPECT_RATIOS:
                raise ValueError("Kr API 不支持所选图片比例")
            config["aspectRatio"] = aspect_ratio
        if transparent:
            config["background"] = "TRANSPARENT"

        async def run():
            initial = None
            job = task_id
            if not job:
                parts = await asyncio.to_thread(lambda: [input_part(image) for image in images])
                payload = {
                    "contents": [{"role": "user", "parts": [{"text": prompt}, *parts]}],
                    "generationConfig": {
                        "responseModalities": ["TEXT", "IMAGE"],
                        "imageConfig": config,
                    },
                }
                endpoint = self._build_endpoint(KR_BANANA_8K["api_model"])
                async with api_limiter.slot("krapi_gemini", timeout_seconds=30):
                    initial = await self._request_json(
                        "POST", endpoint, payload=payload, checkpoint=checkpoint
                    )
                    if self._is_image_task_response(initial):
                        job = initial.get("task_id") or initial["id"]
                        if not isinstance(job, str) or not _TASK_ID.fullmatch(job):
                            raise _error("Kr API 返回无效任务号，未自动重发")
                        if checkpoint:
                            checkpoint({"status": "polling", "provider": "krapi", "taskId": job})
                del payload, parts
            result = await self._poll_result(job, initial) if job else initial
            urls = self._task_result_urls(result)
            if not urls:
                raise _error("Kr API 8K 未返回可下载图片")
            async with asyncio.timeout(90):
                raw = await _download(urls[0])
            raw, ext, width, height = await asyncio.to_thread(
                validate_result,
                raw,
                resolution,
                transparent,
                api_name=_API,
                label="Kr API",
            )
            ref = await FileService().save_upload_file(
                raw,
                f"kr_banana_8k.{ext}",
                "results",
                validate_dimensions=False,
                validate_file_size=False,
            )
            if checkpoint:
                checkpoint(
                    {
                        "status": "completed",
                        "provider": "krapi",
                        "resultRef": ref,
                        "width": width,
                        "height": height,
                    }
                )
            return ref

        try:
            return await api_limiter.run(_API, run, timeout_seconds=90, lease_seconds=660)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, json.JSONDecodeError):
            raise _error("Kr API 8K 连接或响应异常，未自动重发") from None
