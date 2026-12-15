"""Shared account identity, evidence cleanup and verified Web binding operations."""
import asyncio
import inspect
import re
import secrets
import time

import aiohttp
from quart import current_app

from .auth_service import verify_password
from .account_lifecycle_service import require_active_user, require_web_actor
from .cf_client import cf_request, CFUnavailable
from .crawler import Crawler
from . import member_credentials

BINDING_FIELDS = {
    "cf": ("cf_handle", "codeforces"), "codeforces": ("cf_handle", "codeforces"),
    "luogu": ("luogu_id", "luogu"), "atcoder": ("atcoder_handle", "atcoder"),
    "nowcoder": ("nowcoder_id", "nowcoder"), "cjlu": ("cjlu_username", "cjlu"),
}
LABELS = {"codeforces": "Codeforces", "luogu": "洛谷", "atcoder": "AtCoder", "nowcoder": "牛客", "cjlu": "校 OJ"}

# 允许网页自助核验归属的平台（验证码写在公开资料的可读字段里）。
SELF_SERVICE_PLATFORMS = {"codeforces", "atcoder"}
# 各平台存放验证码的公开字段（用于提示文案与校验）。
VERIFICATION_FIELDS = {
    "codeforces": "First name（名字）或 Organization（组织）",
    "atcoder": "Affiliation（所属）",
}


def verification_alias(platform):
    """account_bind_verifications 里 codeforces 用短别名 cf。"""
    return "cf" if platform == "codeforces" else platform

class BindingError(Exception):
    def __init__(self, message, code="binding_conflict", status=409):
        super().__init__(message)
        self.code, self.status = code, status


def platform_spec(platform):
    value = BINDING_FIELDS.get(str(platform).strip().lower())
    if not value:
        raise BindingError("不支持的平台。", "invalid_platform", 400)
    field, canonical = value
    return canonical, field, "cf_binding_version" if canonical == "codeforces" else canonical + "_binding_version"


def normalize_account(platform, value):
    platform, _, _ = platform_spec(platform)
    value = str(value or "").strip()
    pattern = r"[1-9][0-9]{0,19}" if platform in {"luogu", "nowcoder"} else r"[A-Za-z0-9_.-]{1,64}"
    if not re.fullmatch(pattern, value):
        raise BindingError("账号格式不正确，请输入账号标识而非网址或密码。", "invalid_account", 400)
    return value


async def row(db, sql, args=()):
    async with db.execute(sql, args) as cursor:
        return await cursor.fetchone()


async def snapshot(db, qq_id, platform):
    await require_active_user(db, qq_id)
    _, field, version = platform_spec(platform)
    user = await row(db, f"SELECT {field} AS account,{version} AS version FROM users WHERE qq_id=?", (qq_id,))
    if not user:
        raise BindingError("当前账号没有关联成员资料。", "member_missing", 404)
    return (user["account"] or "").strip(), int(user["version"] or 0)


async def clear_platform_records(db, qq_id, platform):
    """Only account evidence is cleared; QQ-owned favorites and learning archives stay."""
    for table, owner in (("submissions", "user_qq_id"), ("submission_attempts", "owner_qq_id")):
        await db.execute(f"DELETE FROM {table} WHERE {owner}=? AND platform=?", (qq_id, platform))
    await db.execute("UPDATE random_challenges SET status='abandoned' WHERE qq_id=? AND platform=? AND status='active'", (qq_id, platform))
    await db.execute("DELETE FROM user_platform_sync_state WHERE user_qq_id=? AND platform=?", (qq_id, platform))


async def audit(db, actor, qq_id, platform, action, result="success"):
    await db.execute("INSERT INTO binding_audit(actor_qq_id,target_qq_id,platform,action,result,created_at) VALUES(?,?,?,?,?,?)", (str(actor), str(qq_id), platform, action, result, int(time.time())))


async def apply_binding(db, qq_id, platform, account, *, expected=None, actor=None, identity=None):
    """Caller owns a write transaction. All Web/Bot writers use the same cleanup."""
    await require_active_user(db, qq_id)
    if identity is not None:
        await require_web_actor(db, identity)
    canonical, field, _ = platform_spec(platform)
    previous = await snapshot(db, qq_id, canonical)
    if expected is not None and previous != expected:
        raise BindingError("绑定已变化，请刷新后重新操作。", "binding_changed")
    if previous[0].casefold() != (account or "").casefold():
        await db.execute(f"UPDATE users SET {field}=? WHERE qq_id=?", (account or None, qq_id))
        await clear_platform_records(db, qq_id, canonical)
        await db.execute("DELETE FROM binding_provenance WHERE qq_id=? AND platform=?", (qq_id, canonical))
    await db.execute("DELETE FROM account_bind_verifications WHERE qq_id=? AND platform IN (?,?)", (qq_id, canonical, "cf" if canonical == "codeforces" else canonical))
    await audit(db, actor or qq_id, qq_id, canonical, "unbind" if not account else "replace" if previous[0] else "bind")


async def reserve(db, qq_id, platform, action, *, identity=None):
    now = int(time.time()); gap = {"verification": 30, "confirm": 3, "unbind": 3, "sync": 60, "credential": 3}[action]
    await db.execute("BEGIN IMMEDIATE")
    await require_active_user(db, qq_id)
    if identity is not None:
        await require_web_actor(db, identity)
    state = await row(db, "SELECT * FROM binding_rate_limits WHERE qq_id=? AND platform=? AND action=?", (qq_id, platform, action))
    fresh = not state or now - state["window_start"] >= 900
    if state and (now - state["last_at"] < gap or not fresh and state["attempts"] >= 15):
        await db.rollback()
        raise BindingError("操作过于频繁，请稍后重试。", "rate_limited", 429)
    await db.execute("INSERT INTO binding_rate_limits VALUES(?,?,?,?,?,?) ON CONFLICT(qq_id,platform,action) DO UPDATE SET window_start=excluded.window_start,attempts=excluded.attempts,last_at=excluded.last_at", (qq_id, platform, action, now if fresh else state["window_start"], 1 if fresh else state["attempts"] + 1, now))
    await db.commit()


async def require_password(db, qq_id, data, account):
    if data.get("confirmed") is not True or data.get("current_account") != account:
        raise BindingError("请确认当前平台账号及清理影响。", "confirmation_required", 400)
    web = await row(db, "SELECT password_hash,is_active FROM web_accounts WHERE qq_id=?", (qq_id,))
    password = data.get("password")
    if not web or not web["is_active"] or not isinstance(password, str) or len(password) > 256 or not verify_password(password, web["password_hash"]):
        raise BindingError("当前登录密码不正确。", "invalid_password", 403)


async def validate_account(platform, account):
    """Account validation is shared with the bot; network calls hold no write lock."""
    alias = "cf" if platform == "codeforces" else platform
    engine = getattr(current_app, "sync_engine", None)
    config = engine._crawler_config() if engine else {}
    gate = current_app.config.setdefault("BINDING_NETWORK_GATE", asyncio.Semaphore(4))
    async with gate, asyncio.timeout(20), aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        valid, message = await Crawler.validate_account(session, alias, account, config)
    if not valid:
        raise BindingError(message, "upstream_unavailable" if "不可用" in message else "account_not_found", 503 if "不可用" in message else 400)
    return normalize_account(platform, message)


async def _atcoder_affiliation(session, handle):
    """读取 AtCoder 公开主页的 Affiliation 字段；404 返回 None。"""
    import urllib.parse

    url = "https://atcoder.jp/users/" + urllib.parse.quote(handle, safe="")
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
    }
    async with session.get(url, headers=headers, timeout=15) as response:
        if response.status == 404:
            return None
        response.raise_for_status()
        html = await response.text()
    match = re.search(r"<th[^>]*>\s*Affiliation\s*</th>\s*<td[^>]*>(.*?)</td>", html, re.S | re.I)
    if not match:
        return ""
    return re.sub(r"<[^>]+>", " ", match.group(1))


async def verify_ownership(platform, account, code):
    # CF 走官方 API；AtCoder 读用户主页里可自由编辑的 Affiliation 字段。
    if platform not in SELF_SERVICE_PLATFORMS:
        raise BindingError("该平台的网页归属验证尚未开放，请联系管理员。", "verification_unavailable", 503)
    engine = getattr(current_app, "sync_engine", None)
    config = engine._crawler_config() if engine else {}
    gate = current_app.config.setdefault("BINDING_NETWORK_GATE", asyncio.Semaphore(4))
    if platform == "atcoder":
        async with gate, asyncio.timeout(20), aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            affiliation = await _atcoder_affiliation(session, account)
        if affiliation is None:
            raise BindingError("无法确认目标账号，请重新申请验证。", "account_not_found", 400)
        return code.casefold() in affiliation.casefold()
    async with gate, asyncio.timeout(20), aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        users = await cf_request(session, "user.info", {"handles": account}, config)
    if not isinstance(users, list) or not users or str(users[0].get("handle", "")).casefold() != account.casefold():
        raise BindingError("无法确认目标账号，请重新申请验证。", "account_not_found", 400)
    return any(code.casefold() in str(users[0].get(field) or "").casefold() for field in ("firstName", "lastName", "organization"))


async def create_verification(db, qq_id, platform, data, *, identity=None):
    platform, field, _ = platform_spec(platform)
    if platform not in SELF_SERVICE_PLATFORMS:
        raise BindingError("该平台暂仅支持查看绑定，请联系管理员修改。", "verification_unavailable", 503)
    alias = verification_alias(platform)
    account = normalize_account(platform, data.get("account"))
    await reserve(db, qq_id, platform, "verification", identity=identity)
    previous = await snapshot(db, qq_id, platform)
    if previous[0].casefold() == account.casefold():
        # Imported identities still need the member's proof of ownership. Match
        # both account and generation so stale provenance cannot authorize this.
        imported = await row(db, "SELECT 1 FROM binding_provenance WHERE qq_id=? AND platform=? AND binding_version=? AND account_canonical=? AND source='admin_import' AND owner_verified_at IS NULL", (qq_id, platform, previous[1], account.casefold()))
        if not imported:
            raise BindingError("该账号已绑定，无需重复验证。", "already_bound")
    owner = await row(db, f"SELECT qq_id FROM users WHERE LOWER(TRIM({field}))=LOWER(?) AND qq_id<>?", (account, qq_id))
    if owner:
        raise BindingError("该 OJ 账号已绑定给其他成员。", "account_occupied")
    identifier, code, now = secrets.token_hex(16), "ACM" + secrets.token_hex(8), int(time.time())
    await db.execute("BEGIN IMMEDIATE")
    await require_active_user(db, qq_id)
    if identity is not None:
        await require_web_actor(db, identity)
    if await snapshot(db, qq_id, platform) != previous:
        raise BindingError("绑定已变化，请重新申请。", "binding_changed")
    await db.execute("DELETE FROM account_bind_verifications WHERE qq_id=? AND platform=?", (qq_id, alias))
    await db.execute("INSERT INTO account_bind_verifications(qq_id,platform,account,verification_code,created_at,expires_at,verification_id,expected_binding,binding_version,validated_at) VALUES(?,?,?,?,?,?,?,?,?,0)", (qq_id, alias, account, code, now, now + 600, identifier, previous[0], previous[1]))
    await db.commit()
    try:
        account = await validate_account(platform, account)
    except BaseException:
        await db.execute("DELETE FROM account_bind_verifications WHERE qq_id=? AND verification_id=?", (qq_id, identifier)); await db.commit()
        raise
    await db.execute("BEGIN IMMEDIATE")
    await require_active_user(db, qq_id)
    if identity is not None:
        await require_web_actor(db, identity)
    pending = await row(db, "SELECT verification_id FROM account_bind_verifications WHERE qq_id=? AND platform=?", (qq_id, alias))
    if not pending or pending["verification_id"] != identifier or await snapshot(db, qq_id, platform) != previous:
        raise BindingError("验证已被新操作替代，请重新申请。", "verification_changed")
    await db.execute("UPDATE account_bind_verifications SET account=?,validated_at=? WHERE qq_id=? AND verification_id=?", (account, int(time.time()), qq_id, identifier))
    await db.commit()
    return {"verification_id": identifier, "account": account, "code": code, "expires_at": now + 600,
            "field": VERIFICATION_FIELDS.get(platform, "公开资料"),
            "instructions": f"将验证码保存到 {LABELS.get(platform, platform)} 设置中的 "
                            f"{VERIFICATION_FIELDS.get(platform, '公开资料')}，保存后点击确认验证。"
                            "不需要提供 OJ 密码。"}


async def confirm_verification(db, qq_id, platform, data, *, identity=None):
    platform, _, _ = platform_spec(platform)
    await reserve(db, qq_id, platform, "confirm", identity=identity)
    alias = verification_alias(platform)
    pending = await row(db, "SELECT * FROM account_bind_verifications WHERE qq_id=? AND platform=?", (qq_id, alias))
    if not pending or not pending["validated_at"] or not pending["verification_id"] or pending["verification_id"] != data.get("verification_id") or pending["expires_at"] <= int(time.time()):
        raise BindingError("验证已过期或被替换，请重新申请。", "verification_expired")
    expected = (pending["expected_binding"] or "", pending["binding_version"])
    if await snapshot(db, qq_id, platform) != expected:
        raise BindingError("绑定已变化，请重新申请验证。", "binding_changed")
    if expected[0]:
        await require_password(db, qq_id, data, expected[0])
    if not await verify_ownership(platform, pending["account"], pending["verification_code"]):
        raise BindingError("公开资料中未找到验证码，请保存后稍后重试。", "ownership_unverified", 400)
    await db.execute("BEGIN IMMEDIATE")
    await require_active_user(db, qq_id)
    if identity is not None:
        await require_web_actor(db, identity)
    fresh = await row(db, "SELECT verification_id,expires_at FROM account_bind_verifications WHERE qq_id=? AND platform=?", (qq_id, alias))
    if not fresh or fresh["verification_id"] != pending["verification_id"] or fresh["expires_at"] <= int(time.time()):
        raise BindingError("验证已被替换或过期。", "verification_changed")
    if expected[0]:
        await require_password(db, qq_id, data, expected[0])
    await apply_binding(db, qq_id, platform, pending["account"], expected=expected, identity=identity)
    await record_provenance(db, qq_id, platform, "member_verified", actor=qq_id)
    await db.commit()
    same_account = expected[0].casefold() == pending["account"].casefold()
    return {"success": True, "account": pending["account"], "message": "当前账号归属核验成功。" if same_account else "绑定成功。"}


async def unbind(db, qq_id, platform, data, *, identity=None):
    platform, _, _ = platform_spec(platform)
    await reserve(db, qq_id, platform, "unbind", identity=identity)
    await db.execute("BEGIN IMMEDIATE")
    await require_active_user(db, qq_id)
    if identity is not None:
        await require_web_actor(db, identity)
    previous = await snapshot(db, qq_id, platform)
    if not previous[0]:
        raise BindingError("该平台尚未绑定账号。", "not_bound", 400)
    await require_password(db, qq_id, data, previous[0])
    await apply_binding(db, qq_id, platform, None, expected=previous, identity=identity)
    await db.commit()
    return {"success": True, "message": "已解绑。已清理该平台 AC、提交证据与同步状态，并结束进行中的挑战；收藏与历史学习资料保留。"}


async def bindings_summary(db, qq_id):
    user = await row(db, "SELECT * FROM users WHERE qq_id=?", (qq_id,))
    if not user:
        raise BindingError("成员资料不存在。", "member_missing", 404)
    provider = current_app.config.get("PLUGIN_CONFIG", {}).get("_task_provider")
    tasks = provider() if callable(provider) else []
    if inspect.isawaitable(tasks):
        tasks = await tasks
    result = []
    for platform in LABELS:
        _, field, version_field = platform_spec(platform)
        identity = {"account": user[field] or "", "version": int(user[version_field]), "account_epoch": user["account_epoch"]}
        state = await row(db, "SELECT * FROM user_platform_sync_state WHERE user_qq_id=? AND platform=?", (qq_id, platform))
        pending = await row(db, "SELECT account,verification_id,verification_code,expires_at FROM account_bind_verifications WHERE qq_id=? AND platform=? AND validated_at>0 AND expires_at>?", (qq_id, "cf" if platform == "codeforces" else platform, int(time.time())))
        active = next((task for task in tasks if str(task.get("qq_id")) == str(qq_id) and platform in str(task.get("platform", "")).split(",") and task.get("status") in {"queued", "running"} and (task.get("bindings") is None or task["bindings"].get(platform) == identity)), None)
        engine = getattr(current_app, "sync_engine", None)
        lock = getattr(engine, "_sync_user_locks", {}).get(str(qq_id))
        token = getattr(engine, "_binding_tokens", {}).get((str(qq_id), platform))
        live_sync = state and state["last_status"] == "running" and lock and lock.locked() and token and token[3] == identity["version"] and token[2].casefold() == identity["account"].casefold()
        account = user[field] or ""
        restricted = platform == "luogu" and state and int(state["sync_enabled"] or 0) == 0
        status = (
            "disabled"
            if restricted
            else "running"
            if live_sync
            else active["status"]
            if active and account
            else "waiting"
            if state and state["last_status"] == "waiting"
            else "success"
            if state and state["last_status"] in {"success", "backfill"}
            else "failed"
            if state and state["last_status"] not in {"never", "migrated"}
            else "never"
        )
        message = {
            "never": "账号已绑定，尚无成功同步记录。" if account else "尚未绑定 OJ 账号。",
            "queued": "同步已排队。",
            "running": "正在同步，已有记录仍可查看。",
            "success": "同步成功。",
            "waiting": "正在等待重试，已有记录仍可查看。",
            "disabled": "账号开启了访问限制，洛谷同步已停用，请联系管理员重新开启。",
            "failed": "最近同步失败或任务已中断，可重试；有效历史数据保留。",
        }[status]
        if status in {"failed", "waiting"} and platform == "luogu" and state and state["last_error_message"]:
            message = ("正在等待重试；" if status == "waiting" else "") + state["last_error_message"] + "；已有记录保留。"
        result.append({
            "platform": platform,
            "label": LABELS[platform],
            "account": account,
            "binding_status": "pending" if pending else "bound" if account else "unbound",
            "self_service": platform in SELF_SERVICE_PLATFORMS,
            "sync_status": status,
            "sync_enabled": not restricted,
            "last_success_at": state["last_success_at"] if state else 0,
            "next_retry_at": state["next_retry_at"] if state else 0,
            "consecutive_failures": state["consecutive_failures"] if state else 0,
            "attention_required": bool(state and state["consecutive_failures"] >= 3),
            "message": message,
            "verification": {"account": pending["account"], "verification_id": pending["verification_id"], "code": pending["verification_code"], "expires_at": pending["expires_at"]} if pending else None,
        })
    for item in result:
        provenance = await row(db, "SELECT source,owner_verified_at,existence_status FROM binding_provenance WHERE qq_id=? AND platform=? AND binding_version=? AND account_canonical=?", (qq_id, item["platform"], user[platform_spec(item["platform"])[2]], item["account"].casefold()))
        item["provenance"] = dict(provenance) if provenance else None
        item["credential_set"] = bool(await member_credentials.get_secret(db, qq_id, item["platform"]))
    return result

async def record_provenance(db, qq_id, platform, source, *, actor=None, batch_id=None, now=None):
    platform, _, _ = platform_spec(platform)
    account, version = await snapshot(db, qq_id, platform)
    now = int(time.time()) if now is None else now
    await db.execute("INSERT INTO binding_provenance(qq_id,platform,binding_version,account_canonical,source,actor_qq_id,import_batch_id,recorded_at,owner_verified_at,existence_status) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(qq_id,platform) DO UPDATE SET binding_version=excluded.binding_version,account_canonical=excluded.account_canonical,source=excluded.source,actor_qq_id=excluded.actor_qq_id,import_batch_id=excluded.import_batch_id,recorded_at=excluded.recorded_at,owner_verified_at=excluded.owner_verified_at,existence_status=excluded.existence_status", (qq_id, platform, version, account.casefold(), source, str(actor) if actor else None, batch_id, now, now if source == "member_verified" else None, "exists" if source == "member_verified" else "not_checked"))

async def mark_dispatch_failure(db, qq_id, platform, expected):
    _, field, version = platform_spec(platform)
    account, generation = expected
    await db.execute(
        "INSERT INTO user_platform_sync_state(user_qq_id,platform,last_status,last_error_code,last_error_message,last_attempt_at,updated_at) "
        f"SELECT ?,?,'failed','dispatch_failed','同步任务未能排队',?,? FROM users WHERE account_state='active' AND qq_id=? AND {version}=? AND LOWER(TRIM(COALESCE({field},'')))=LOWER(?) "
        "ON CONFLICT(user_qq_id,platform) DO UPDATE SET last_status=excluded.last_status,last_error_code=excluded.last_error_code,last_error_message=excluded.last_error_message,last_attempt_at=excluded.last_attempt_at,updated_at=excluded.updated_at",
        (qq_id, platform, int(time.time()), int(time.time()), qq_id, generation, account),
    )
    await db.commit()
