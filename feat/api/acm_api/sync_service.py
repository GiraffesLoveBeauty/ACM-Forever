# -*- coding: utf-8 -*-
"""数据同步（增量 / 深度 / 全员）与不活跃提醒。"""
import asyncio
import time

from .cjlu_api import fetch_cjlu_submissions
from .constants import LOG, SYNC_USER_CONCURRENCY
from .crawler import Crawler
from .cf_client import binding_key
from .database import isolated_connection
from .binding_guard import BindingGuard, BindingChanged
from .binding_service import platform_spec
from .account_lifecycle_service import AccountLifecycleError, snapshot_epoch, require_active_user
from .sync_policy import (
    SYNC_LUOGU_ACCESS_RESTRICTED,
    SYNC_PAUSED,
    SyncFailure,
    SyncOutcome,
    luogu_retry_delay,
    submission_sync_paused,
    sync_result_is_non_failure,
)


def _sync_platform_label(platform):
    return {
        "codeforces": "Codeforces",
        "luogu": "洛谷",
        "nowcoder": "牛客",
        "atcoder": "AtCoder",
        "cjlu": "校OJ",
    }.get(platform, platform)


class SyncMixin:
    async def _get_platform_sync_state(self, qq_id, platform, legacy_cursor=0, *, user=None):
        self._binding_tokens = getattr(self, "_binding_tokens", {})
        if user is not None:
            _, field, version = platform_spec(platform)
            generation = int(user[version]) if version in user.keys() else 0
            epoch = snapshot_epoch(user)
            self._binding_tokens[(str(qq_id), platform)] = (field, version, str(user[field] or "").strip(), generation, epoch)
        # Each worker owns its transaction; concurrent users never share BEGIN/COMMIT.
        async with isolated_connection(self.db) as connection:
            await connection.execute("BEGIN IMMEDIATE")
            token = self._binding_tokens.get((str(qq_id), platform))
            if not token or len(token) != 5:
                raise BindingChanged("旧同步任务缺少账号版本，需重新排队")
            if token:
                field, version, account, generation, epoch = token
                async with connection.execute(f"SELECT 1 FROM users WHERE account_state='active' AND account_epoch=? AND qq_id=? AND {version}=? AND LOWER(TRIM(COALESCE({field},'')))=LOWER(?)", (epoch, str(qq_id), generation, account)) as cursor:
                    if not await cursor.fetchone():
                        raise BindingChanged("绑定已变化，旧同步任务已取消")
            await connection.execute("INSERT OR IGNORE INTO user_platform_sync_state (user_qq_id,platform,cursor_timestamp,updated_at) VALUES(?,?,?,?)", (str(qq_id), platform, int(legacy_cursor or 0), int(time.time())))
            async with connection.execute("SELECT * FROM user_platform_sync_state WHERE user_qq_id=? AND platform=?", (str(qq_id), platform)) as cursor:
                state = await cursor.fetchone()
            await connection.commit()
            return state

    async def _mark_platform_sync(self, qq_id, platform, status, now, *, success=False, error_code=None, error_message=None, cursor=None, full_history=False, failure=None):
        # Luogu always reads the complete public P-problem AC set, even for a day-range request.
        # This marks snapshot coverage only; it is not acceptance-time evidence.
        if platform == "luogu" and success:
            full_history = True
        async with isolated_connection(self.db) as connection:
            if status == "running":
                # 洛谷尚可能被门禁跳过；直到实际请求有结果才更新尝试时间。
                clause, values = ("last_status=?,updated_at=?", [status, now]) if platform == "luogu" else (
                    "last_attempt_at=?,last_status=?,updated_at=?", [now, status, now])
            elif getattr(failure, "deferred", False):
                clause = "last_status='waiting',last_error_code=CASE WHEN consecutive_failures>0 THEN last_error_code ELSE ? END,last_error_message=CASE WHEN consecutive_failures>0 THEN last_error_message ELSE ? END,next_retry_at=MAX(next_retry_at,?),updated_at=?"
                values = [failure.code, failure.message, now + failure.retry_after, now]
                async with connection.execute("SELECT consecutive_failures FROM user_platform_sync_state WHERE user_qq_id=? AND platform=?", (str(qq_id), platform)) as cursor:
                    previous = await cursor.fetchone()
                failure.consecutive_failures = previous[0] if previous else 0
            elif platform == "luogu" and status == "cancelled":
                # 人工取消不等于原站失败，也不能擦掉已有失败的等待时间。
                clause, values = "last_status=?,updated_at=?", [status, now]
            elif status == "backfill":
                # A bounded backfill succeeds without claiming full-history coverage.
                clause = "last_attempt_at=?,last_success_at=?,last_status=?,last_error_code=NULL,last_error_message=NULL,consecutive_failures=0,next_retry_at=0,updated_at=?"
                values = [now, now, status, now]
            elif status == "disabled":
                # A Luogu 403 is an account-level access restriction, not a
                # reason to cool down or fail every other Luogu account.
                clause = "last_attempt_at=?,last_status=?,last_error_code=?,last_error_message=?,consecutive_failures=consecutive_failures+1,next_retry_at=0,sync_enabled=0,updated_at=?"
                values = [now, status, error_code, error_message, now]
            elif success:
                if platform == "codeforces":
                    async with connection.execute("SELECT coverage_through_at FROM user_platform_sync_state WHERE user_qq_id=? AND platform=?", (str(qq_id), platform)) as state_cursor:
                        state = await state_cursor.fetchone()
                    if state and state["coverage_through_at"]:
                        cursor = state["coverage_through_at"]
                clause = "cursor_timestamp=?,last_attempt_at=?,last_success_at=?,last_status=?,last_error_code=NULL,last_error_message=NULL,consecutive_failures=0,next_retry_at=0,updated_at=?,full_history_at=CASE WHEN ? THEN ? ELSE full_history_at END"
                values = [int(cursor or now), now, now, status, now, full_history, now]
            else:
                error_code = getattr(failure, "code", error_code)
                error_message = getattr(failure, "message", error_message)
                retry_delay = getattr(failure, "retry_after", 0)
                if platform == "luogu" and status == "failed":
                    await connection.execute("BEGIN IMMEDIATE")
                    async with connection.execute("SELECT consecutive_failures FROM user_platform_sync_state WHERE user_qq_id=? AND platform=?", (str(qq_id), platform)) as cursor:
                        previous = await cursor.fetchone()
                    failures = (previous[0] if previous else 0) + 1
                    retry_delay = max(retry_delay, luogu_retry_delay(failures))
                    if isinstance(failure, SyncFailure):
                        failure.retry_after = retry_delay
                        failure.consecutive_failures = failures
                        failure.attention_required |= failures >= 3
                retry_at = now + retry_delay
                clause = "last_attempt_at=?,last_status=?,last_error_code=?,last_error_message=?,consecutive_failures=consecutive_failures+1,next_retry_at=MAX(next_retry_at,?),updated_at=?"
                values = [now, status, error_code, error_message, retry_at, now]
            where = "user_qq_id=? AND platform=?"
            values.extend([str(qq_id), platform])
            token = getattr(self, "_binding_tokens", {}).get((str(qq_id), platform))
            if token:
                if len(token) != 5:
                    return False
                field, version, account, generation, epoch = token
                where += f" AND EXISTS(SELECT 1 FROM users WHERE account_state='active' AND account_epoch=? AND qq_id=? AND {version}=? AND LOWER(TRIM(COALESCE({field},'')))=LOWER(?))"
                values.extend([epoch, str(qq_id), generation, account])
            else:
                return False
            cursor_result = await connection.execute("UPDATE user_platform_sync_state SET " + clause + " WHERE " + where, values)
            await connection.commit()
            if cursor_result.rowcount and platform in {"codeforces", "luogu"}:
                from .training_task_progress import reconcile
                try:
                    await connection.execute("BEGIN IMMEDIATE")
                    await reconcile(connection, qq_id=qq_id)
                    await connection.commit()
                except Exception:
                    await connection.rollback()
                    LOG.exception("训练任务证据聚合失败，将在下次同步时重试")
            return bool(cursor_result.rowcount)

    async def _mark_user_synced(self, user, now):
        # A late all-platform task must not mark a changed (even rebound) user current.
        try:
            epoch = snapshot_epoch(user)
        except AccountLifecycleError:
            return False
        where, values = ["account_state='active'", "account_epoch=?", "qq_id=?"], [epoch, str(user["qq_id"]) ]
        for platform in ("codeforces", "luogu", "nowcoder", "atcoder", "cjlu"):
            _, field, version = platform_spec(platform)
            where.append(f"{version}=? AND LOWER(TRIM(COALESCE({field},'')))=LOWER(?)")
            values.extend([int(user[version]), str(user[field] or "").strip()])
        async with isolated_connection(self.db) as connection:
            result = await connection.execute("UPDATE users SET last_sync_timestamp=? WHERE " + " AND ".join(where), [now] + values)
            await connection.commit()
            return bool(result.rowcount)

    @staticmethod
    def _platform_sync_disabled(platform, state):
        return platform == "luogu" and state is not None and int(state["sync_enabled"] or 0) == 0

    @staticmethod
    def _is_access_restricted_exception(error):
        return getattr(error, "status", None) == 403

    @staticmethod
    def _restricted_outcome(error):
        return SyncOutcome(
            -1,
            status=403,
            error_code="access_restricted",
            message=str(error),
        )

    @staticmethod
    def _is_access_restricted_result(result):
        if isinstance(result, SyncOutcome):
            return result.status == 403 and result.error_code == "access_restricted"
        return (
            isinstance(result, SyncFailure)
            and result.code == "access_restricted"
            and result.http_status == 403
        )

    async def _finalize_platform_result(self, qq_id, platform, result, days, *, full_history=None):
        """Persist one fetch result and normalize account-level Luogu blocks."""
        if platform == "luogu" and self._is_access_restricted_result(result):
            await self._mark_platform_sync(
                qq_id,
                platform,
                "disabled",
                int(time.time()),
                error_code="access_restricted",
                error_message="洛谷用户开启了访问限制（HTTP 403），已停用该用户的洛谷同步",
            )
            return SYNC_LUOGU_ACCESS_RESTRICTED
        if result is not None and result >= 0:
            finished_at = int(time.time())
            if days == 0:
                success_options = {"success": True, "cursor": finished_at}
                if full_history is not None:
                    success_options["full_history"] = full_history
                if not await self._mark_platform_sync(
                    qq_id, platform, "success", finished_at, **success_options
                ):
                    return -4
            else:
                if not await self._mark_platform_sync(
                    qq_id, platform, "backfill", finished_at
                ):
                    return -4
        else:
            await self._mark_platform_sync(
                qq_id,
                platform,
                "failed",
                int(time.time()),
                error_code=getattr(result, "code", "fetch_failed"),
                error_message=getattr(result, "message", "平台抓取失败"),
                failure=result,
            )
        return result
    async def _member_crawler_config(self, platform, user):
        """洛谷优先使用成员自备 Cookie，没有则回退到服务器级配置。"""
        config = self._crawler_config()
        if platform != "luogu":
            return config
        from .member_credentials import get_secret
        try:
            secret = await get_secret(self.db, str(user["qq_id"]), "luogu")
        except Exception:
            secret = ""
        if secret:
            merged = dict(config)
            merged["luogu_cookie"] = secret
            return merged
        return config

    async def _fetch_platform_with_limit(self, platform, fetcher, session, user, start_timestamp):
        platform_config = await self._member_crawler_config(platform, user)

        async def fetch():
            if platform == "codeforces":
                return await fetcher(session, user, start_timestamp, self.db, platform_config)
            async with isolated_connection(self.db) as connection:
                guarded = BindingGuard(connection, user, platform)
                await guarded.check()
                if platform != "luogu":
                    return await fetcher(session, user, start_timestamp, guarded, platform_config)
                from .luogu_client import cooldown_error, load_request_state, save_request_state
                await load_request_state(connection)
                async with connection.execute("SELECT * FROM user_platform_sync_state WHERE user_qq_id=? AND platform='luogu'", (str(user["qq_id"]),)) as cursor:
                    state = await cursor.fetchone()
                now = int(time.time())
                until = state["next_retry_at"] if state else 0
                if state and state["consecutive_failures"]:
                    until = max(until, state["last_attempt_at"] + luogu_retry_delay(state["consecutive_failures"]))
                waiting = cooldown_error()
                if waiting:
                    return SyncFailure(str(waiting), code=waiting.code, retry_after=waiting.retry_after,
                                       cause_http_status=waiting.cause_http_status, deferred=True,
                                       attention_required=waiting.attention_required)
                if until > now:
                    return SyncFailure("洛谷账号正在等待重试，本次未发送请求；" + (state["last_error_message"] or "上次同步失败"),
                                       code="luogu_retry_wait", retry_after=until-now, deferred=True,
                                       attention_required=state["consecutive_failures"] >= 3)
                try:
                    return await fetcher(session, user, start_timestamp, guarded, platform_config)
                finally:
                    await save_request_state(connection)
        semaphore = self._platform_sync_semaphores.get(platform)
        if semaphore is None:
            return await fetch()
        async with semaphore:
            return await fetch()

    async def sync_single_user(self, qq_id: str):
        lock = self._sync_user_locks.setdefault(str(qq_id), asyncio.Lock())
        if lock.locked():
            LOG.info("跳过用户 %s：已有同步任务正在运行。", qq_id)
            return False
        async with lock:
            async with self.db.execute("SELECT * FROM users WHERE account_state='active' AND qq_id = ?", (qq_id,)) as cursor:
                user = await cursor.fetchone()
            if not user:
                return False
            current_sync_time = int(time.time())
            seven_days_ago = current_sync_time - (7 * 24 * 60 * 60)
            legacy_cursor = user["last_sync_timestamp"] or 0
            LOG.info(f"  -> 为用户 {user['name']} 执行平台独立同步...")
            user_new_count = 0
            sync_succeeded = True
            has_paused_platform = False
            has_disabled_platform = False
            session = self._http_session
            for platform, field, fetcher in (
                ("codeforces", "cf_handle", Crawler.fetch_cf_submissions),
                ("luogu", "luogu_id", Crawler.fetch_luogu_submission),
                ("nowcoder", "nowcoder_id", Crawler.fetch_nowcoder_submissions),
                ("atcoder", "atcoder_handle", Crawler.fetch_atcoder_submissions),
                ("cjlu", "cjlu_username", fetch_cjlu_submissions),
            ):
                if not user[field]:
                    continue
                if submission_sync_paused(platform, self._crawler_config()):
                    has_paused_platform = True
                    continue
                state = await self._get_platform_sync_state(qq_id, platform, legacy_cursor, user=user)
                if self._platform_sync_disabled(platform, state):
                    has_disabled_platform = True
                    LOG.info("跳过用户 %s 的洛谷同步：该账号已被管理员停用。", qq_id)
                    continue
                cursor_timestamp = int(state["cursor_timestamp"] or 0)
                # 外部平台偶发延迟或请求异常时，游标可能先推进而漏掉记录。
                # AtCoder 每轮回看 7 天，已有题目由爬虫集合去重，不会重复入库。
                if platform == "codeforces" and not state["full_history_at"]:
                    start_timestamp = 0
                elif platform == "atcoder" and cursor_timestamp:
                    start_timestamp = max(0, cursor_timestamp - 7 * 86400)
                else:
                    start_timestamp = cursor_timestamp or seven_days_ago
                await self._mark_platform_sync(qq_id, platform, "running", current_sync_time)
                try:
                    result = await self._fetch_platform_with_limit(
                        platform, fetcher, session, user, start_timestamp
                    )
                    result = await self._finalize_platform_result(qq_id, platform, result, 0)
                    if result == SYNC_LUOGU_ACCESS_RESTRICTED:
                        has_disabled_platform = True
                    elif result is not None and result >= 0:
                        user_new_count += result
                    elif not sync_result_is_non_failure(result):
                        sync_succeeded = False
                except asyncio.CancelledError:
                    await self._mark_platform_sync(
                        qq_id, platform, "cancelled", int(time.time()),
                        error_code="cancelled", error_message="同步任务已取消",
                    )
                    raise
                except Exception as exc:
                    if platform == "luogu" and self._is_access_restricted_exception(exc):
                        restricted = await self._finalize_platform_result(
                            qq_id, platform, self._restricted_outcome(exc), 0
                        )
                        has_disabled_platform = restricted == SYNC_LUOGU_ACCESS_RESTRICTED
                        continue
                    sync_succeeded = False
                    await self._mark_platform_sync(
                        qq_id, platform, "failed", int(time.time()),
                        error_code="internal", error_message=str(exc)[:500],
                    )
                    LOG.exception("同步用户 %s 的 %s 数据失败", qq_id, field)
            if sync_succeeded:
                if has_paused_platform or has_disabled_platform:
                    if has_disabled_platform:
                        LOG.info("用户 %s 的启用平台已同步；洛谷访问受限账号已跳过，等待管理员重新开启。", qq_id)
                    else:
                        LOG.info("用户 %s 的启用平台已同步；洛谷过题记录同步已暂停，保留原同步时间。", qq_id)
                    return True
                if not await self._mark_user_synced(user, current_sync_time):
                    return False
                if user_new_count > 0:
                    LOG.info(f"    为用户 {user['name']} 同步了 {user_new_count} 条新记录。")
                return True
            LOG.warning("用户 %s 同步未完全成功，保留旧同步时间以便下次重试。", qq_id)
            return False

    async def _sync_user_with_limit(self, qq_id):
        async with self._sync_user_semaphore:
            try:
                return await self.sync_single_user(qq_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                LOG.exception("自动同步用户 %s 时发生未处理异常", qq_id)
                return False

    async def sync_all_users_data(self):
        if self._sync_cycle_lock.locked():
            LOG.info("[智能同步] 已有自动或手动全量同步任务运行，本次跳过。")
            return
        async with self._sync_cycle_lock:
            LOG.info(f"[智能同步] 开始执行 {time.strftime('%H:%M')} 周期的同步任务...")
            async with self.db.execute(
                "SELECT qq_id FROM users WHERE account_state='active' AND (cf_handle IS NOT NULL OR luogu_id IS NOT NULL "
                "OR nowcoder_id IS NOT NULL OR atcoder_handle IS NOT NULL OR cjlu_username IS NOT NULL)"
            ) as cursor:
                user_rows = await cursor.fetchall()
            if not user_rows:
                return
            worker_count = max(1, SYNC_USER_CONCURRENCY)
            for offset in range(0, len(user_rows), worker_count):
                batch = user_rows[offset:offset + worker_count]
                await asyncio.gather(
                    *(self._sync_user_with_limit(user_row["qq_id"]) for user_row in batch),
                    return_exceptions=True,
                )
            LOG.info("[智能同步] 本次周期任务完成。")

    async def sync_single_platform_for_days(self, qq_id: str, platform: str, days: int, *, incremental=False, expected_binding=None):
        """仅同步指定用户的指定平台，不启动浏览器。"""
        lock = self._sync_user_locks.setdefault(str(qq_id), asyncio.Lock())
        if lock.locked():
            LOG.info("跳过用户 %s：已有同步任务正在运行。", qq_id)
            return None
        fetchers = {
            "cf": ("cf_handle", Crawler.fetch_cf_submissions_paginated),
            "codeforces": ("cf_handle", Crawler.fetch_cf_submissions_paginated),
            "luogu": ("luogu_id", Crawler.fetch_luogu_submission),
            "nowcoder": ("nowcoder_id", Crawler.fetch_nowcoder_submissions),
            "atcoder": ("atcoder_handle", Crawler.fetch_atcoder_submissions),
            "cjlu": ("cjlu_username", fetch_cjlu_submissions),
        }
        field_fetcher = fetchers.get(platform)
        if field_fetcher is None:
            return None
        field, fetcher = field_fetcher
        async with lock:
            async with self.db.execute("SELECT * FROM users WHERE account_state='active' AND qq_id = ?", (qq_id,)) as cursor:
                user = await cursor.fetchone()
            if not user:
                return -1
            if not (user[field] or "").strip():
                return -2
            normalized_platform = "codeforces" if platform == "cf" else platform
            if expected_binding is not None:
                _, _, version = platform_spec(normalized_platform)
                if expected_binding.get("account_epoch") != user["account_epoch"] or int(user[version]) != expected_binding["version"] or str(user[field] or "").strip().casefold() != expected_binding["account"].strip().casefold():
                    return -4
            if submission_sync_paused(normalized_platform, self._crawler_config()):
                return SYNC_PAUSED
            start_timestamp = 0 if days == 0 else int(time.time()) - days * 24 * 60 * 60
            state = await self._get_platform_sync_state(qq_id, normalized_platform, user["last_sync_timestamp"] or 0, user=user)
            if self._platform_sync_disabled(normalized_platform, state):
                LOG.info("跳过用户 %s 的洛谷同步：该账号已被管理员停用。", qq_id)
                return SYNC_LUOGU_ACCESS_RESTRICTED
            if incremental and normalized_platform == "codeforces":
                start_timestamp = int(state["cursor_timestamp"] or 0) if (
                    state["full_history_at"] and state["coverage_through_at"]
                    and state["binding_key"] == binding_key(user)
                ) else 0
            elif incremental:
                # Confirmed cursors belong to this binding generation. Revisit
                # recent days for delayed upstream records.
                start_timestamp = max(0, int(state["cursor_timestamp"] or 0) - 7 * 86400) if state["full_history_at"] else 0
            LOG.info("  -> 为用户 %s 执行 %s 平台 [%s] 同步...", user["name"], platform, "增量刷新" if incremental and start_timestamp else "全部历史" if days == 0 else f"近{days}天")
            attempt_at = int(time.time())
            await self._mark_platform_sync(qq_id, normalized_platform, "running", attempt_at)
            session = self._http_session
            try:
                result = await self._fetch_platform_with_limit(
                    normalized_platform, fetcher, session, user, start_timestamp
                )
            except asyncio.CancelledError:
                await self._mark_platform_sync(qq_id, normalized_platform, "cancelled", int(time.time()), error_code="cancelled")
                raise
            except Exception as exc:
                if normalized_platform == "luogu" and self._is_access_restricted_exception(exc):
                    return await self._finalize_platform_result(
                        qq_id, normalized_platform, self._restricted_outcome(exc), days,
                        full_history=True,
                    )
                await self._mark_platform_sync(qq_id, normalized_platform, "failed", int(time.time()), error_code="internal", error_message=str(exc)[:500])
                raise
            return await self._finalize_platform_result(
                qq_id,
                normalized_platform,
                result,
                days,
                full_history=normalized_platform != "codeforces",
            )

    async def sync_single_user_for_days(self, qq_id: str, days: int):
        """同步指定用户的各已绑定平台，返回平台到新增数量的明细。"""
        lock = self._sync_user_locks.setdefault(str(qq_id), asyncio.Lock())
        if lock.locked():
            LOG.info("跳过用户 %s：已有同步任务正在运行。", qq_id)
            return None
        async with lock:
            async with self.db.execute("SELECT * FROM users WHERE account_state='active' AND qq_id = ?", (qq_id,)) as cursor:
                user = await cursor.fetchone()
            if not user:
                return None
            requested_start = 0 if days == 0 else int(time.time()) - days * 24 * 60 * 60
            legacy_cursor = user["last_sync_timestamp"] or 0
            results = {}
            session = self._http_session
            for platform, field, fetcher in (
                ("codeforces", "cf_handle", Crawler.fetch_cf_submissions_paginated),
                ("luogu", "luogu_id", Crawler.fetch_luogu_submission),
                ("nowcoder", "nowcoder_id", Crawler.fetch_nowcoder_submissions),
                ("atcoder", "atcoder_handle", Crawler.fetch_atcoder_submissions),
                ("cjlu", "cjlu_username", fetch_cjlu_submissions),
            ):
                if not (user[field] or "").strip():
                    continue
                if submission_sync_paused(platform, self._crawler_config()):
                    results[platform] = SYNC_PAUSED
                    continue
                state = await self._get_platform_sync_state(qq_id, platform, legacy_cursor, user=user)
                if self._platform_sync_disabled(platform, state):
                    results[platform] = SYNC_LUOGU_ACCESS_RESTRICTED
                    LOG.info("跳过用户 %s 的洛谷同步：该账号已被管理员停用。", qq_id)
                    continue
                cursor_timestamp = int(state["cursor_timestamp"] or 0)
                start_timestamp = requested_start if days else (cursor_timestamp or int(time.time()) - 7 * 86400)
                attempt_at = int(time.time())
                await self._mark_platform_sync(qq_id, platform, "running", attempt_at)
                try:
                    result = await self._fetch_platform_with_limit(
                        platform, fetcher, session, user, start_timestamp
                    )
                    results[platform] = await self._finalize_platform_result(
                        qq_id, platform, result, days
                    )
                except asyncio.CancelledError:
                    await self._mark_platform_sync(
                        qq_id, platform, "cancelled", int(time.time()), error_code="cancelled"
                    )
                    raise
                except Exception as exc:
                    if platform == "luogu" and self._is_access_restricted_exception(exc):
                        results[platform] = await self._finalize_platform_result(
                            qq_id, platform, self._restricted_outcome(exc), days
                        )
                        continue
                    results[platform] = -4
                    await self._mark_platform_sync(
                        qq_id, platform, "failed", int(time.time()),
                        error_code="internal", error_message=str(exc)[:500],
                    )
                    LOG.exception("同步用户 %s 的 %s 数据失败", qq_id, platform)
            if results and all(value >= 0 for value in results.values()) and days == 0:
                await self._mark_user_synced(user, int(time.time()))
            return results

    async def _run_bind_sync_job(self, event, qq_id: str):
        try:
            async with self._sync_cycle_lock:
                result = await self.sync_single_user_for_days(qq_id, 0)
            if not isinstance(result, dict):
                await event.reply(text="⚠️ 账号已保存，但首次同步未能完成，将在后续自动同步时重试。")
                return
            failed = [
                platform for platform, count in result.items()
                if count is None or (count < 0 and not sync_result_is_non_failure(count))
            ]
            if failed:
                await event.reply(
                    text="⚠️ 账号已保存，但以下平台首次同步失败："
                    + "、".join(failed)
                    + "。后续自动同步会继续重试。"
                )
                return
            if SYNC_LUOGU_ACCESS_RESTRICTED in result.values():
                await event.reply(text="ℹ️ 账号已保存，其他平台已同步；洛谷因访问限制已停用，需管理员重新开启。")
            elif SYNC_PAUSED in result.values():
                await event.reply(text="ℹ️ 账号已保存，启用平台已同步；洛谷过题记录同步已暂停，已有记录保留。")
            else:
                await event.reply(text="✅ 账号绑定后的全部历史记录同步已完成。")
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("绑定账号后的首次同步失败: %s", qq_id)
            await event.reply(text="⚠️ 账号已保存，但首次同步失败，将在后续自动同步时重试。")

    async def _run_bind_platform_sync_job(self, event, qq_id: str, platform: str):
        """验证绑定成功后，只重新拉取刚绑定平台的全部历史记录。"""
        sync_platform = "codeforces" if platform == "cf" else platform
        try:
            async with self._sync_cycle_lock:
                count = await self.sync_single_platform_for_days(qq_id, sync_platform, 0)
            if count is None:
                await event.reply(text=f"⚠️ {_sync_platform_label(sync_platform)} 已绑定，但已有同步任务运行，将在后续自动同步时重试。")
            elif count == SYNC_LUOGU_ACCESS_RESTRICTED:
                await event.reply(text=f"ℹ️ {_sync_platform_label(sync_platform)} 已绑定；账号开启了访问限制，已停用该用户同步，请管理员重新开启。")
            elif count == SYNC_PAUSED:
                await event.reply(text=f"ℹ️ {_sync_platform_label(sync_platform)} 已绑定；过题记录同步已暂停，已有记录保留。")
            elif count < 0:
                await event.reply(text=f"⚠️ {_sync_platform_label(sync_platform)} 已绑定，但首次拉取做题记录失败，将在后续自动同步时重试。")
            else:
                await event.reply(text=f"✅ {_sync_platform_label(sync_platform)} 做题记录已更新，本次新增 {count} 条。")
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("验证绑定后的 %s 平台首次同步失败: %s", sync_platform, qq_id)
            await event.reply(text=f"⚠️ {_sync_platform_label(sync_platform)} 已绑定，但首次拉取失败，将在后续自动同步时重试。")

    async def _check_inactive_users(self):
        now = int(time.time())
        async with self.db.execute(
            "SELECT p.qq_id, p.inactive_days, p.last_notified_at, u.name, u.account_epoch, "
            "MAX(s.submit_time) AS last_submit_time "
            "FROM notification_preferences p "
            "JOIN users u ON u.qq_id=p.qq_id "
            "LEFT JOIN submissions s ON s.user_qq_id=p.qq_id "
            "WHERE p.enabled=1 AND u.account_state='active' "
            "GROUP BY p.qq_id, p.inactive_days, p.last_notified_at, u.name, u.account_epoch"
        ) as cursor:
            rows = await cursor.fetchall()
        for row in rows:
            cutoff = now - int(row["inactive_days"]) * 86400
            last = row["last_submit_time"]
            if last and last >= cutoff:
                continue
            if row["last_notified_at"] and now - row["last_notified_at"] < 86400:
                continue
            try:
                async with isolated_connection(self.db) as connection:
                    await require_active_user(connection, row["qq_id"], expected_epoch=row["account_epoch"])
                await self.api.qq.post_private_msg(int(row["qq_id"]), text=f"📚 {row['name']}，你已经 {row['inactive_days']} 天没有新的已同步 AC 记录了，今天也来做一道吧！")
                await self.db.execute("UPDATE notification_preferences SET last_notified_at=? WHERE qq_id=? AND EXISTS(SELECT 1 FROM users WHERE qq_id=? AND account_state='active' AND account_epoch=?)", (now, row["qq_id"], row["qq_id"], row["account_epoch"]))
                await self.db.commit()
            except Exception:
                LOG.exception("发送不活跃提醒失败: %s", row["qq_id"])

    async def _run_sync_platform_job(self, event, qq_id: str, platform: str, days: int, task=None):
        if task:
            task["status"] = "running"
            task["started_at"] = int(time.time())
        try:
            count = await self.sync_single_platform_for_days(qq_id, platform, days)
            if task:
                task["result"] = count
                task["status"] = "completed" if count is not None and (count >= 0 or sync_result_is_non_failure(count)) else "failed"
                task["finished_at"] = int(time.time())
            if count is None:
                await event.reply(text="⚠️ 当前已有该用户的同步任务运行，请稍后再试。")
            elif count == -1:
                await event.reply(text=f"❌ 找不到用户 {qq_id}。")
            elif count == -2:
                await event.reply(text=f"❌ 用户 {qq_id} 尚未绑定 {platform} 账号。")
            elif count == SYNC_LUOGU_ACCESS_RESTRICTED:
                await event.reply(text=f"ℹ️ {_sync_platform_label(platform)} 账号开启了访问限制，已停用该用户同步；请管理员重新开启。")
            elif count == SYNC_PAUSED:
                await event.reply(text=f"ℹ️ {_sync_platform_label(platform)} 过题记录同步已暂停，已有记录保留。")
            elif count < 0:
                await event.reply(text=f"⚠️ {platform} 平台同步失败，请查看日志。")
            else:
                await event.reply(text=f"✅ 用户 {qq_id} 的 {platform} 深度同步完成\n本次新增：{count} 条记录")
        except asyncio.CancelledError:
            if task:
                task["status"] = "cancelled"
                task["finished_at"] = int(time.time())
            raise
        except Exception:
            if task:
                task["status"] = "failed"
                task["finished_at"] = int(time.time())
            LOG.exception("用户 %s 的 %s 平台深度同步失败", qq_id, platform)
            await event.reply(text=f"❌ 用户 {qq_id} 的 {platform} 平台深度同步失败，请查看日志。")

    async def _run_sync_user_job(self, event, qq_id: str, days: int, task=None):
        if task:
            task["status"] = "running"
            task["started_at"] = int(time.time())
        try:
            result = await self.sync_single_user_for_days(qq_id, days)
            if task:
                task["result"] = result
                task["status"] = "completed" if isinstance(result, dict) else "failed"
                task["finished_at"] = int(time.time())
            if not isinstance(result, dict):
                await event.reply(text=f"❌ 用户 {qq_id} 不存在或同步被跳过。")
                return
            failed = any(count < 0 and not sync_result_is_non_failure(count) for count in result.values())
            rows = [
                (
                    name,
                    "洛谷访问受限，已停用，等待管理员重新开启"
                    if count == SYNC_LUOGU_ACCESS_RESTRICTED
                    else "已暂停，保留已有记录"
                    if count == SYNC_PAUSED
                    else "失败"
                    if count < 0
                    else f"新增 {count} 条记录"
                )
                for name, count in result.items()
            ]
            image = await asyncio.to_thread(
                self._generate_table_image,
                f"用户 {qq_id} 同步结果",
                "⚠️ 部分平台失败"
                if failed
                else "ℹ️ 洛谷访问受限，已停用该用户同步"
                if SYNC_LUOGU_ACCESS_RESTRICTED in result.values()
                else "ℹ️ 启用平台同步完成，部分平台已暂停"
                if SYNC_PAUSED in result.values()
                else "✅ 全部平台同步完成",
                ("平台", "结果"),
                rows,
                (360, 970),
            )
            await self._send_image_file(
                event,
                image,
                f"sync_user_{qq_id}.png",
                "❌ 同步结果图片生成失败：字体文件不可用。",
                at_sender=False,
            )
        except asyncio.CancelledError:
            if task:
                task["status"] = "cancelled"
                task["finished_at"] = int(time.time())
            raise
        except Exception:
            if task:
                task["status"] = "failed"
                task["finished_at"] = int(time.time())
            LOG.exception("用户 %s 深度同步失败", qq_id)
            await event.reply(text=f"❌ 用户 {qq_id} 的同步任务失败，请查看日志。")
    async def _run_full_sync_job(self, event, days: int, task=None):
        if task:
            task["status"] = "running"
            task["started_at"] = int(time.time())
        if self._sync_cycle_lock.locked():
            await event.reply(text="⚠️ 当前已有同步任务运行，请稍后再试。")
            return
        async with self._sync_cycle_lock:
            try:
                async with self.db.execute("SELECT qq_id FROM users") as cursor:
                    all_users = await cursor.fetchall()
                total = len(all_users)
                for index, user_row in enumerate(all_users, 1):
                    await self.sync_single_user_for_days(user_row["qq_id"], days)
                    if index % 10 == 0 or index == total:
                        LOG.info("[全员深度同步] 进度 %d/%d", index, total)
                if task:
                    task["status"] = "completed"
                    task["finished_at"] = int(time.time())
                await event.reply(text="✅ 同步完成！正在生成榜单...")
                title = f"深度同步 · 近 {days} 天过题排行榜"
                users_data = await self._query_rank_data(days=days, limit=50)
                if not users_data:
                    await event.reply(text=f"📊 {title}\n\n该条件下暂无过题记录。")
                    return
                await self._send_rank_image(event, title, users_data)
            except asyncio.CancelledError:
                if task:
                    task["status"] = "cancelled"
                    task["finished_at"] = int(time.time())
                raise
            except Exception:
                if task:
                    task["status"] = "failed"
                    task["finished_at"] = int(time.time())
                LOG.exception("全员深度同步失败")
                await event.reply(text="❌ 全员同步失败，请查看日志。")
