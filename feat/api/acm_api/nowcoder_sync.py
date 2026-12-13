"""Collect the public Nowcoder contest catalog and problem statements."""

import asyncio
import math
import time

import aiohttp
import aiosqlite

from .nowcoder_problem import (
    CATALOG_PAGE_SIZE, parse_catalog_batch, parse_catalog_page, parse_problem_page, problem_id, problem_url,
)
from .problem_bank import record_problem_failure, save_metadata_batch, save_problem


CATALOG_URL = "https://ac.nowcoder.com/acm/problem/list"
REQUEST_INTERVAL = 1.5
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def sync_options(data):
    scope = data.get("scope", "problems")
    if scope not in ("problems", "platform"):
        raise ValueError("牛客支持按题号采集（problems）或拉取整个题库（platform）")
    if set(data) - {"platform", "scope", "problem_ids", "language", "refresh", "batch_size"}:
        raise ValueError("牛客采集不接受比赛、题数上限或时间筛选参数")
    language = data.get("language", "zh-CN")
    if language != "zh-CN":
        raise ValueError("牛客仅支持 zh-CN 题面")
    refresh = data.get("refresh", False)
    if type(refresh) is not bool:
        raise ValueError("refresh 必须为布尔值")
    options = {
        "platform": "nowcoder", "scope": scope, "contest_id": None,
        "language": language, "refresh": refresh,
    }
    if scope == "platform":
        if "problem_ids" in data or refresh:
            raise ValueError("牛客全量采集只补齐缺失题面，请按题号刷新已有题面")
        batch_size = data.get("batch_size", 100)
        if type(batch_size) is not int or not 1 <= batch_size <= 100:
            raise ValueError("batch_size 必须为 1–100 的整数")
        return {**options, "batch_size": batch_size}
    if "batch_size" in data:
        raise ValueError("batch_size 仅用于全量采集")
    ids = data.get("problem_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise ValueError("problem_ids 必须包含 1–100 个牛客题号")
    return {**options, "problem_ids": sorted({problem_id(pid) for pid in ids}, key=int)}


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

    async def _catalog(self, db, http, task):
        result = task["result"]
        result.update(catalog_pages=0, catalog_complete=False)
        progress = task["progress"]
        progress.update(phase="metadata", catalog_page=0, metadata_done=0)
        catalog = {}
        page = 1
        while True:
            raw = await self.download(http, CATALOG_URL, params={"page": page, "pageSize": CATALOG_PAGE_SIZE})
            rows, last_page, total = parse_catalog_batch(raw, page)
            if page > 1 and total != progress["metadata_total"]:
                raise ValueError("牛客目录题目总数发生变化，请重新拉取以核对完整目录")
            for row in rows:
                pid = row["problem_id"]
                if pid in catalog:
                    raise ValueError(f"牛客目录第 {page} 页出现跨页重复题号 NC{pid}，目录不完整，请重新拉取")
            await save_metadata_batch(db, rows)
            catalog.update((row["problem_id"], row) for row in rows)
            result.update(catalog_pages=page, metadata_count=len(catalog), discovered_count=len(catalog))
            progress.update(catalog_page=page, catalog_pages=last_page, metadata_done=len(catalog), metadata_total=total)
            if page == last_page:
                if len(catalog) != total:
                    raise ValueError("牛客目录实际题数与声明总数不符，请重新拉取以核对完整目录")
                result["catalog_complete"] = True
                return list(catalog.values())
            page += 1

    async def _selected_ids(self, db, options):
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
        return [pid for pid in requested if pid not in saved]

    async def collect(self, db, http, options, task):
        result = task["result"]
        try:
            if options["scope"] == "platform":
                from .problem_sync import _scheduled_pending

                items = await self._catalog(db, http, task)
                pending = await _scheduled_pending(db, "nowcoder", items)
                selected = [item["problem_id"] for item in pending]
            else:
                result["discovered_count"] = len(options["problem_ids"])
                selected = await self._selected_ids(db, options)
            await self._statements(db, http, options, task, selected)
        except (NowcoderAccessLimited, ValueError, aiohttp.ClientError, OSError, asyncio.TimeoutError, aiosqlite.Error) as error:
            result["error"] = str(error)[:500] or "牛客请求超时"
            if isinstance(error, NowcoderAccessLimited):
                result.update(access_limited=True, retry_after=error.retry_after)
            task["status"] = "partial" if result["metadata_count"] or result["success_count"] else "failed"

    async def _lookup_metadata(self, http, item):
        pid = item["problem_id"]
        raw = await self.download(http, CATALOG_URL, params={"keyword": "NC" + pid})
        row = next((row for row in parse_catalog_page(raw) if row["problem_id"] == pid), None)
        if row is None:
            return False
        item.update(problem_rating=row["problem_rating"], tags=row["tags"])
        item["nowcoder"].update(row["nowcoder"])
        return True

    async def _statements(self, db, http, options, task, selected):
        result = task["result"]
        batch_size = options.get("batch_size", 100)
        result.update(
            scope_count=result["discovered_count"], selected_count=len(selected),
            skipped_count=result["discovered_count"] - len(selected), remaining_count=len(selected),
            batch_count=math.ceil(len(selected) / batch_size),
        )
        progress = task["progress"] = {"phase": "statements", "done": 0, "total": len(selected)}
        for position, pid in enumerate(selected):
            progress.update(problem_id=pid, batch=position // batch_size + 1)
            try:
                raw = await self.download(http, problem_url(pid))
                item, content = parse_problem_page(raw, pid)
                # The full catalog is already in SQLite. Only individual requests need a lookup.
                looked_up = options["scope"] == "problems" and await self._lookup_metadata(http, item)
                await save_problem(db, item, content)
            except (ValueError, aiohttp.ClientError, OSError, asyncio.TimeoutError, aiosqlite.Error) as error:
                await record_problem_failure(db, "nowcoder", pid, error)
                result["failure_count"] += 1
                if len(result["failures"]) < 100:
                    result["failures"].append({"problem_id": pid, "error": str(error)[:500] or "牛客请求超时"})
                else:
                    result["failure_details_truncated"] = True
            else:
                result["metadata_count"] += int(looked_up)
                result["success_count"] += 1
                result["sample_count"] += len(content["samples"])
            progress["done"] += 1
            result["remaining_count"] -= 1
            if progress["done"] % batch_size == 0 or progress["done"] == len(selected):
                result["completed_batches"] += 1
        if result["failure_count"]:
            task["status"] = "partial" if result["success_count"] else "failed"
        else:
            task["status"] = "completed"
