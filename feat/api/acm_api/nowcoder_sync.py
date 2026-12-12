"""Collect selected public Nowcoder contest problems into the shared problem bank."""

import asyncio
import math
import time

import aiohttp
import aiosqlite

from .nowcoder_problem import parse_catalog_page, parse_problem_page, problem_id, problem_url
from .problem_bank import record_problem_failure, save_problem


CATALOG_URL = "https://ac.nowcoder.com/acm/problem/list"
REQUEST_INTERVAL = 1.5
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def sync_options(data):
    if data.get("scope", "problems") != "problems":
        raise ValueError("牛客仅支持按题号采集（scope=problems）")
    if set(data) - {"platform", "scope", "problem_ids", "language", "refresh"}:
        raise ValueError("牛客按题号采集不接受比赛、批次或时间筛选参数")
    ids = data.get("problem_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise ValueError("problem_ids 必须包含 1–100 个牛客题号")
    language = data.get("language", "zh-CN")
    if language != "zh-CN":
        raise ValueError("牛客仅支持 zh-CN 题面")
    refresh = data.get("refresh", False)
    if type(refresh) is not bool:
        raise ValueError("refresh 必须为布尔值")
    return {
        "platform": "nowcoder", "scope": "problems", "contest_id": None,
        "problem_ids": sorted({problem_id(pid) for pid in ids}, key=int),
        "language": language, "refresh": refresh,
    }


class NowcoderAccessLimited(RuntimeError):
    def __init__(self, message, retry_after):
        super().__init__(message)
        self.retry_after = retry_after


class NowcoderSync:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._next_request_at = 0.0
        self._cooldown_until = 0.0

    async def download(self, http, url, *, params=None):
        async with self._lock:
            remaining = math.ceil(self._cooldown_until - time.monotonic())
            if remaining > 0:
                raise NowcoderAccessLimited("牛客请求处于冷却期，本次未发送请求", remaining)
            await asyncio.sleep(max(0, self._next_request_at - time.monotonic()))
            try:
                async with http.get(url, params=params, allow_redirects=False) as response:
                    if response.status in (403, 429):
                        delay = 300 if response.status == 403 else 60
                        retry = response.headers.get("Retry-After", "").strip()
                        if retry.isascii() and retry.isdigit() and len(retry) <= 10:
                            delay = max(delay, min(int(retry), 86400))
                        self._cooldown_until = time.monotonic() + delay
                        raise NowcoderAccessLimited(
                            f"牛客原站返回 HTTP {response.status}，已停止本次采集", delay,
                        )
                    if 300 <= response.status < 400:
                        raise ValueError("牛客公开页面发生重定向，请核对题目是否公开")
                    if response.status == 404:
                        raise ValueError("牛客原站返回 HTTP 404，题目或目录不存在")
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                            raise ValueError("牛客页面超过采集大小上限")
                        data.extend(chunk)
                    return bytes(data)
            finally:
                self._next_request_at = time.monotonic() + REQUEST_INTERVAL

    async def collect(self, db, http, options, task):
        requested = options["problem_ids"]
        saved = set()
        if not options["refresh"]:
            placeholders = ",".join("?" for _ in requested)
            async with db.execute(
                "SELECT problem_id FROM crawler_problems WHERE platform='nowcoder' "
                f"AND problem_id IN ({placeholders}) "
                "AND (COALESCE(length(statement_html),0)>0 OR COALESCE(length(statement_text),0)>0 "
                "OR COALESCE(length(statement_pdf),0)>0)",
                requested,
            ) as cursor:
                saved = {row[0] for row in await cursor.fetchall()}
        selected = [pid for pid in requested if pid not in saved]
        result = task["result"]
        result.update(
            discovered_count=len(requested), scope_count=len(requested), selected_count=len(selected),
            skipped_count=len(saved), remaining_count=len(selected), batch_count=int(bool(selected)),
        )
        progress = task["progress"] = {"phase": "statements", "done": 0, "total": len(selected)}
        for pid in selected:
            progress["problem_id"] = pid
            try:
                raw = await self.download(http, problem_url(pid))
                item, content = parse_problem_page(raw, pid)
                listing = parse_catalog_page(
                    await self.download(http, CATALOG_URL, params={"keyword": "NC" + pid}),
                )
                catalog_item = next((row for row in listing if row["problem_id"] == pid), None)
                if catalog_item is not None:
                    item.update(
                        problem_rating=catalog_item.get("problem_rating"), tags=catalog_item.get("tags", []),
                        nowcoder={**item.get("nowcoder", {}), **catalog_item.get("nowcoder", {})},
                    )
                await save_problem(db, item, content)
            except NowcoderAccessLimited as error:
                result.update(error=str(error), access_limited=True, retry_after=error.retry_after)
                task["status"] = "partial" if result["success_count"] else "failed"
                return
            except (ValueError, aiohttp.ClientError, OSError, asyncio.TimeoutError, aiosqlite.Error) as error:
                await record_problem_failure(db, "nowcoder", pid, error)
                result["failure_count"] += 1
                result["failures"].append({"problem_id": pid, "error": str(error)[:500]})
            else:
                result["metadata_count"] += int(catalog_item is not None)
                result["success_count"] += 1
                result["sample_count"] += len(content["samples"])
            progress["done"] += 1
            result["remaining_count"] -= 1
        result["completed_batches"] = result["batch_count"]
        if result["failure_count"]:
            task["status"] = "partial" if result["success_count"] else "failed"
        else:
            task["status"] = "completed"
