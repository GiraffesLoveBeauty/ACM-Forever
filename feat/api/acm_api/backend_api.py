# -*- coding: utf-8 -*-
"""WebUI 后台 API（移植自 astrbot_plugin_acm_helper/backend/api.py）"""
import hashlib
import hmac
import inspect
import json
import os
import re
import secrets
import sqlite3
import time
import struct
from collections import defaultdict, deque
from functools import wraps
from pathlib import Path

import aiohttp
import aiosqlite

from quart import Blueprint, Response, current_app, jsonify, request, session

import logging

from .web_account_service import prepare_password, insert_web_account, creation_state, AccountCreationError, valid_qq
from .event_log import remember_identity
from .auth_service import (
    generate_temporary_password,
    hash_password,
    resolve_client_ip,
    temporary_password_expiry,
    validate_password,
    verify_password,
)
from .reporting import valid_contest_report_time
from .cf_client import cf_request
from .luogu_problem import attach_classifications, canonical_problem_id as luogu_problem_id, load_taxonomy, native_filter
from .problem_sync import sync_options
from .problem_bank import problem_bank_status
from .problem_listing import ListingConnection, listing_query, NEWEST_ORDER, listing_page, listing_tags, listing_version
from .atcoder_difficulty import attach_difficulty_metadata, difficulty_metadata
from . import problem_schedule
from .problem_tracker import attempt_problem_metadata, contest_tracker, problem_id_aliases, tracker_options
from .database import connect_db
from .account_lifecycle_service import (
    AccountLifecycleError, require_active_user, require_web_actor,
    protect_last_root, web_account, web_account_available, user_lifecycle,
)
from .account_registration_service import register_again
from . import binding_service
from . import rating_service, member_profile_service, email_auth, email_policy
from .binding_service import clear_platform_records as _clear_platform_records

LOG = logging.getLogger("acm_api")
api = Blueprint("api", __name__)


@api.errorhandler(AccountLifecycleError)
async def lifecycle_error_response(error):
    return jsonify({"success": False, "code": error.code, "message": str(error)}), error.status


_LOGIN_ATTEMPTS = defaultdict(deque)
_LOGIN_WINDOW_SECONDS = 300
_LOGIN_MAX_FAILURES = 5
_LOGIN_IP_MAX_FAILURES = 100
_ACCOUNT_FIELDS = (
    ("cf", "cf_handle", "Codeforces"),
    ("luogu", "luogu_id", "洛谷"),
    ("nowcoder", "nowcoder_id", "牛客"),
    ("atcoder", "atcoder_handle", "AtCoder"),
    ("cjlu", "cjlu_username", "校OJ"),
)


def _client_key():
    config = current_app.config.get("PLUGIN_CONFIG", {})
    trusted = config.get("webui_trusted_proxies", [])
    if isinstance(trusted, str):
        trusted = [item.strip() for item in trusted.replace("，", ",").split(",") if item.strip()]
    return resolve_client_ip(
        request.remote_addr,
        request.headers.get("X-Forwarded-For", ""),
        trusted,
    )


def _temporary_password_ttl_hours():
    value = current_app.config.get("PLUGIN_CONFIG", {}).get("webui_temporary_password_ttl_hours", 72)
    try:
        hours = int(value)
    except (TypeError, ValueError):
        hours = 72
    return hours if 1 <= hours <= 720 else 72


def _temporary_password_expiry(now=None):
    now = int(time.time()) if now is None else int(now)
    return temporary_password_expiry(now, _temporary_password_ttl_hours())


def _configured_password():
    config = current_app.config.get("PLUGIN_CONFIG", {})
    return (
        config.get("webui_admin_password_hash")
        or os.environ.get("ACM_WEBUI_ADMIN_PASSWORD_HASH")
        or config.get("webui_admin_password")
        or os.environ.get("ACM_WEBUI_ADMIN_PASSWORD")
        or ""
    ).strip()


def _legacy_login_enabled():
    value = current_app.config.get("PLUGIN_CONFIG", {}).get("webui_legacy_admin_login", True)
    return value if isinstance(value, bool) else str(value).strip().lower() not in {"false", "0", "off", "no"}


def _verify_password(password, configured):
    if configured.startswith("pbkdf2_sha256$"):
        return verify_password(password, configured)
    # Backward compatibility for existing deployments; new deployments should use a hash.
    return hmac.compare_digest(password, configured)


def _csrf_valid():
    token = request.headers.get("X-CSRF-Token", "")
    expected = session.get("webui_csrf", "")
    return bool(token and expected and hmac.compare_digest(token, expected))


def _field(data, key, limit=128):
    value = data.get(key, "")
    if not isinstance(value, (str, int)):
        return ""
    return str(value).strip()[:limit]


def _valid_qq(value):
    return value.isdigit() and 4 <= len(value) <= 12


def _avatar_format(data):
    """Accept small PNG/JPEG/WebP images and reject malformed or huge dimensions."""
    width = height = 0
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 33 and data[-12:] == b"\x00\x00\x00\x00IEND\xaeB`\x82":
        width, height = struct.unpack(">II", data[16:24])
        extension = "png"
    elif data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
        extension = "jpg"
        offset = 2
        while offset + 9 < len(data):
            if data[offset] != 0xFF:
                offset += 1
                continue
            marker = data[offset + 1]
            offset += 2
            if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
                continue
            if offset + 2 > len(data):
                break
            segment_length = int.from_bytes(data[offset:offset + 2], "big")
            if segment_length < 2 or offset + segment_length > len(data):
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                height, width = struct.unpack(">HH", data[offset + 3:offset + 7])
                break
            offset += segment_length
    elif len(data) >= 20 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        # WebP is a RIFF container. Extended images can contain VP8X plus
        # additional chunks (and chunk padding), so do not assume that the
        # first chunk is the only image chunk or that its payload ends at EOF.
        riff_end = int.from_bytes(data[4:8], "little") + 8
        if riff_end < 12 or riff_end > len(data):
            return None
        offset = 12
        while offset + 8 <= riff_end:
            chunk = data[offset:offset + 4]
            chunk_size = int.from_bytes(data[offset + 4:offset + 8], "little")
            chunk_start = offset + 8
            chunk_end = chunk_start + chunk_size
            if chunk_end > riff_end:
                return None
            if chunk == b"VP8X" and chunk_size >= 10:
                width = 1 + int.from_bytes(data[chunk_start + 4:chunk_start + 7], "little")
                height = 1 + int.from_bytes(data[chunk_start + 7:chunk_start + 10], "little")
            elif chunk == b"VP8 " and chunk_size >= 10 and data[chunk_start + 3:chunk_start + 6] == b"\x9d\x01\x2a":
                width = int.from_bytes(data[chunk_start + 6:chunk_start + 8], "little") & 0x3FFF
                height = int.from_bytes(data[chunk_start + 8:chunk_start + 10], "little") & 0x3FFF
            elif chunk == b"VP8L" and chunk_size >= 5 and data[chunk_start] == 0x2F:
                width = 1 + data[chunk_start + 1] + ((data[chunk_start + 2] & 0x3F) << 8)
                height = 1 + ((data[chunk_start + 2] >> 6) & 0x03) + (data[chunk_start + 3] << 2) + ((data[chunk_start + 4] & 0x0F) << 10)
            if width and height:
                break
            offset = chunk_end + (chunk_size & 1)
        extension = "webp"
    else:
        return None
    if not width or not height or width > 4096 or height > 4096 or width * height > 16_000_000:
        return None
    return extension


def _managed_avatar_file(avatar_url):
    match = re.fullmatch(r"/uploads/avatars/([a-f0-9]{32}\.(?:png|jpg|webp))", str(avatar_url or ""))
    return match.group(1) if match else None


def _remove_avatar_file(upload_dir, filename):
    if not filename:
        return
    try:
        (upload_dir / filename).unlink(missing_ok=True)
    except OSError:
        LOG.warning("Could not remove replaced avatar file %s", filename, exc_info=True)


def _changed_account_platforms(account_values, existing=None):
    """返回因本次 WebUI 保存而需要重建做题记录的平台。"""
    changed = []
    for platform, field, label in _ACCOUNT_FIELDS:
        account = str(account_values.get(field) or "").strip()
        old_account = str(existing[field] or "").strip() if existing else ""
        account_values[field] = account or None
        if old_account.casefold() != account.casefold():
            changed.append(("codeforces" if platform == "cf" else platform, label, bool(account)))
    return changed


def _admin_binding_confirmation(data, existing, changed):
    if not changed:
        return None
    expected = data.get("expected_bindings")
    versions = data.get("binding_versions")
    if data.get("confirm_bindings") is not True or not isinstance(expected, dict) or not isinstance(versions, dict):
        return jsonify({"success": False, "code": "confirmation_required", "message": "修改 OJ 绑定前请确认数据清理影响，并提交当前绑定及版本。"}), 400
    for platform, _, _ in changed:
        _, field, version = binding_service.platform_spec(platform)
        original = (existing[field] or "").strip() if existing else ""
        generation = int(existing[version]) if existing else 0
        if expected.get(field) != original or type(versions.get(platform)) is not int or versions[platform] != generation:
            return jsonify({"success": False, "code": "binding_changed", "message": "成员绑定已变化，请刷新资料后重新确认。"}), 409
    return None


async def get_db():
    db_path = current_app.config.get("DB_PATH")
    if not db_path:
        raise ConnectionError("DB path not configured.")
    db = await aiosqlite.connect(db_path, factory=ListingConnection)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA synchronous=NORMAL")
    await db.execute("PRAGMA busy_timeout=5000")
    await db.execute("PRAGMA foreign_keys=ON")
    return db


def _admin_configured():
    config = current_app.config.get("PLUGIN_CONFIG", {})
    username = config.get("webui_admin_username") or os.environ.get("ACM_WEBUI_ADMIN_USERNAME")
    return bool(username and _configured_password() and current_app.secret_key)


async def _session_identity():
    """Resolve the current identity from the database on every protected request."""
    if session.get("webui_legacy"):
        if _legacy_login_enabled() and _admin_configured():
            return remember_identity({"qq_id": None, "role": "root", "must_change_password": False, "legacy": True})
        session.clear()
        return None
    if not session.get("webui_authenticated"):
        return None
    qq_id = str(session.get("webui_qq_id", ""))
    if not _valid_qq(qq_id):
        session.clear()
        return None
    try:
        db = await get_db()
        try:
            account = await web_account(db, qq_id)
            due = await email_auth.deadline(db, account)
        finally:
            await db.close()
    except Exception:
        LOG.exception("验证 Web 会话时读取账号失败。")
        return None
    if (not web_account_available(account)
            or (due and time.time() >= due)
            or account["credential_version"] != session.get("webui_credential_version")
            or account["account_epoch"] != session.get("webui_account_epoch", 1)):
        session.clear()
        return None
    return remember_identity({
        "qq_id": qq_id,
        "email_binding_deadline": due,
        "email_bound": account["email_epoch"] == account["account_epoch"],
        "role": account["role"],
        "must_change_password": bool(account["must_change_password"]),
        "credential_version": int(account["credential_version"]),
        "account_epoch": int(account["account_epoch"]),
        "legacy": False,
    })


async def _login_required_response(allow_password_change=False):
    identity = await _session_identity()
    if identity is None:
        return None, (jsonify({"success": False, "message": "请先登录。"}), 401)
    if identity["must_change_password"] and not allow_password_change:
        return None, (jsonify({"success": False, "message": "首次登录请先修改密码。", "must_change_password": True}), 428)
    return identity, None


def _rate_limit_keys(ip_key, account_key):
    return (f"ip:{ip_key}", f"account:{account_key}")


def _login_rate_limited(keys, now):
    for key in keys:
        attempts = _LOGIN_ATTEMPTS[key]
        while attempts and now - attempts[0] > _LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        limit = _LOGIN_IP_MAX_FAILURES if key.startswith("ip:") else _LOGIN_MAX_FAILURES
        if len(attempts) >= limit:
            return True
    return False


def _record_login_failure(keys, now):
    for key in keys:
        _LOGIN_ATTEMPTS[key].append(now)
    if len(_LOGIN_ATTEMPTS) > 10_000:
        cutoff = now - _LOGIN_WINDOW_SECONDS
        for key in [key for key, attempts in _LOGIN_ATTEMPTS.items() if not attempts or attempts[-1] <= cutoff]:
            _LOGIN_ATTEMPTS.pop(key, None)


def _clear_login_failures(keys):
    for key in keys:
        _LOGIN_ATTEMPTS.pop(key, None)


def admin_required(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        identity, error = await _login_required_response()
        if error:
            return error
        if identity["role"] not in {"admin", "root"}:
            return jsonify({"success": False, "message": "此操作仅限 Web 管理员。"}), 403
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not _csrf_valid():
            return jsonify({"success": False, "message": "CSRF 校验失败。"}), 403
        request.web_identity = identity
        return await func(*args, **kwargs)
    return wrapper


def member_required(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        identity, error = await _login_required_response()
        if error:
            return error
        if not _valid_qq(str(identity.get("qq_id") or "")):
            return jsonify({"success": False, "message": "当前会话没有绑定成员 QQ。"}), 403
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not _csrf_valid():
            return jsonify({"success": False, "message": "CSRF 校验失败。"}), 403
        request.web_identity = identity
        return await func(*args, **kwargs)
    return wrapper


def _webui_is_root():
    return session.get("webui_role") == "root" or bool(session.get("webui_legacy"))


def _root_required_response():
    if not _webui_is_root():
        return jsonify({"success": False, "message": "此操作仅限 root。"}), 403
    return None


def _admin_snapshot():
    config = current_app.config.get("PLUGIN_CONFIG", {})
    provider = config.get("_admin_config_provider")
    snapshot = provider() if callable(provider) else {"root": [], "admins": []}
    return {
        "root": {str(value).strip() for value in snapshot.get("root", [])},
        "admins": {str(value).strip() for value in snapshot.get("admins", [])},
    }


@api.get("/auth/email-options")
async def email_options():
    config = current_app.config
    db = await get_db()
    try:
        options = await email_policy.settings(db)
        ready = email_policy.ready(config)
        return jsonify(registration=ready and options["registration"], mail=ready,
                       site_key=config["TURNSTILE_SITE_KEY"] if ready else "")
    finally:
        await db.close()


@api.route("/admin/email", methods=["GET", "POST"])
@admin_required
async def admin_email():
    db = await get_db()
    try:
        if request.method == "POST":
            await email_policy.update(db, request.web_identity, await request.get_json(silent=True))
        return jsonify(await email_policy.dashboard(db, request.web_identity))
    finally:
        await db.close()


@api.post("/auth/send-code")
async def send_email_code():
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, message="请求数据格式错误。"), 400
    qq = data.get("qq_id")
    if data.get("purpose") == "bind" and not qq:
        identity, error = await _login_required_response()
        if error:
            return error
        if not _csrf_valid():
            return jsonify(success=False, message="CSRF 校验失败。"), 403
        qq = identity["qq_id"]
    db = await get_db()
    try:
        cooldown = await email_auth.send_code(db, qq, data.get("purpose"), _client_key(), data.get("turnstile_token"))
        return jsonify(success=True, cooldown=cooldown)
    finally:
        await db.close()


@api.post("/auth/bind-email")
@member_required
async def bind_email():
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, message="请求数据格式错误。"), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity)
        qq = request.web_identity["qq_id"]
        await email_auth.verify(db, qq, "bind", data.get("code"))
        await email_auth.mark_bound(db, qq)
        await db.commit()
        return jsonify(success=True)
    finally:
        await db.close()


@api.post("/auth/register")
@api.post("/auth/reset-password")
async def public_account():
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, message="请求数据格式错误。"), 400
    purpose = "register" if request.path.endswith("/register") else "reset"
    db = await get_db()
    try:
        await email_auth.finish(db, data, purpose)
        _clear_login_failures((f"account:{data['qq_id']}",))
        return jsonify(success=True), 201 if purpose == "register" else 200
    except AccountCreationError as exc:
        return jsonify(success=False, code=exc.code, message=str(exc)), exc.status
    finally:
        await db.close()


@api.route("/auth/login", methods=["POST"])
async def api_auth_login():
    now = time.monotonic()
    now_epoch = int(time.time())
    if not current_app.secret_key:
        return jsonify({"success": False, "message": "WebUI 尚未配置安全密钥。"}), 503
    data = await request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    qq_id = str(data.get("qq_id", "")).strip()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    legacy_username = str(data.get("username", ""))
    account_key = qq_id if qq_id else f"legacy:{legacy_username[:128]}"
    rate_keys = _rate_limit_keys(_client_key(), account_key)
    if _login_rate_limited(rate_keys, now):
        return jsonify({"success": False, "message": "登录尝试过于频繁，请稍后再试。"}), 429
    account = None
    login_name = ""
    temporary_password_expired = False
    if _valid_qq(qq_id):
        db = await get_db()
        try:
            account = await web_account(db, qq_id)
            if (account and account["is_active"] and account["must_change_password"]
                    and account["temporary_password_expires_at"]
                    and int(account["temporary_password_expires_at"]) <= now_epoch):
                temporary_password_expired = True
                account = None
            elif web_account_available(account, now_epoch) and verify_password(password, account["password_hash"]):
                # PBKDF2 runs before the lock. A reset/closure while it runs must
                # not mint a session or update last_login_at for the old identity.
                await db.execute("BEGIN IMMEDIATE")
                current = await web_account(db, qq_id)
                if (not web_account_available(current)
                        or current["password_hash"] != account["password_hash"]
                        or current["credential_version"] != account["credential_version"]
                        or current["account_epoch"] != account["account_epoch"]):
                    await db.rollback()
                    account = None
                else:
                    due = await email_auth.deadline(db, current)
                    if data.get("email_code") and current["email_epoch"] != current["account_epoch"]:
                        await email_auth.verify(db, qq_id, "bind", data["email_code"])
                        await email_auth.mark_bound(db, qq_id)
                        # Old cookies must stay invalid after overdue recovery.
                        await db.execute("UPDATE web_accounts SET credential_version=credential_version+1 WHERE qq_id=?", (qq_id,))
                        current = await web_account(db, qq_id)
                    elif due and time.time() >= due:
                        await db.rollback()
                        return jsonify({"success": False, "code": "EMAIL_BINDING_REQUIRED",
                                        "message": "邮箱绑定期限已过，请验证 QQ 邮箱后登录。"}), 403
                    async with db.execute("SELECT name FROM users WHERE qq_id=?", (qq_id,)) as cursor:
                        member = await cursor.fetchone()
                        login_name = member["name"] if member else ""
                    await db.execute("UPDATE web_accounts SET last_login_at=?,updated_at=? WHERE qq_id=?", (int(time.time()), int(time.time()), qq_id))
                    await db.commit()
                    account = current
            else:
                account = None
        finally:
            await db.close()
    config = current_app.config.get("PLUGIN_CONFIG", {})
    configured_username = str(config.get("webui_admin_username") or os.environ.get("ACM_WEBUI_ADMIN_USERNAME") or "")
    legacy_login = bool(
        not account and not temporary_password_expired and _legacy_login_enabled() and _admin_configured()
        and hmac.compare_digest(legacy_username, configured_username)
        and _verify_password(password, _configured_password())
    )
    if not account and not legacy_login:
        _record_login_failure(rate_keys, now)
        message = "临时密码已过期，请联系管理员重新发放。" if temporary_password_expired else "QQ号或密码错误。"
        return jsonify({"success": False, "message": message}), 401
    _clear_login_failures(rate_keys)
    session.clear()
    if legacy_login:
        session["webui_legacy"] = True
        session["webui_role"] = "root"
        session["webui_qq_id"] = None
        role = "root"
        must_change_password = False
    else:
        session["webui_authenticated"] = True
        session["webui_qq_id"] = qq_id
        session["webui_role"] = account["role"]
        session["webui_credential_version"] = int(account["credential_version"])
        session["webui_account_epoch"] = int(account["account_epoch"])
        role = account["role"]
        must_change_password = bool(account["must_change_password"])
    session["webui_csrf"] = secrets.token_urlsafe(32)
    session.permanent = True
    remember_identity({"qq_id": None if legacy_login else qq_id, "role": role, "legacy": legacy_login}, login_name)
    return jsonify({"success": True, "csrf_token": session["webui_csrf"], "root": role == "root", "role": role, "qq_id": qq_id or None, "must_change_password": must_change_password})


@api.route("/auth/logout", methods=["POST"])
async def api_auth_logout():
    if session.get("webui_authenticated") or session.get("webui_legacy"):
        if not _csrf_valid():
            return jsonify({"success": False, "message": "CSRF 校验失败。"}), 403
    session.clear()
    return jsonify({"success": True})


@api.route("/auth/me", methods=["GET"])
async def api_auth_me():
    identity = await _session_identity()
    if not identity:
        return jsonify({"authenticated": False, "csrf_token": None, "root": False, "role": None, "qq_id": None, "must_change_password": False, "avatar_url": None})
    avatar_url = None
    if identity.get("qq_id"):
        db = await get_db()
        try:
            async with db.execute("SELECT avatar_url FROM users WHERE qq_id=?", (identity["qq_id"],)) as cursor:
                user = await cursor.fetchone()
            avatar_url = user["avatar_url"] if user else None
        finally:
            await db.close()
    return jsonify({
        "email_bound": identity.get("email_bound"),
        "email_binding_deadline": identity.get("email_binding_deadline"),
        "authenticated": True,
        "csrf_token": session.get("webui_csrf"),
        "root": identity["role"] == "root",
        "role": identity["role"],
        "qq_id": identity["qq_id"],
        "must_change_password": identity["must_change_password"],
        "avatar_url": avatar_url,
        "account_epoch": identity.get("account_epoch"),
        "account_closure_enabled": current_app.config.get("ACCOUNT_CLOSURE_ENABLED", False),
        "training_tasks_enabled": current_app.config.get("TRAINING_TASKS_ENABLED", False),
    })


@api.route("/auth/change-password", methods=["POST"])
async def api_auth_change_password():
    identity = await _session_identity()
    if identity is None:
        return jsonify({"success": False, "message": "请先登录。"}), 401
    if not _csrf_valid():
        return jsonify({"success": False, "message": "CSRF 校验失败。"}), 403
    if identity["legacy"]:
        return jsonify({"success": False, "message": "请先由现有 Web 管理员创建并验证 QQ Web 管理员账号。"}), 409
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    old_password = str(data.get("old_password", ""))
    new_password = str(data.get("new_password", ""))
    if not old_password or len(old_password) > 128:
        return jsonify({"success": False, "message": "当前密码错误。"}), 400
    validation_error = validate_password(new_password)
    if validation_error:
        return jsonify({"success": False, "message": validation_error}), 400
    db = await get_db()
    try:
        candidate = await web_account(db, identity["qq_id"])
        if not web_account_available(candidate) or not verify_password(old_password, candidate["password_hash"]):
            return jsonify({"success": False, "message": "当前密码错误。"}), 400
        password_hash = hash_password(new_password)
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, identity)
        async with db.execute(
            "SELECT password_hash,credential_version,is_active FROM web_accounts WHERE qq_id=?",
            (identity["qq_id"],),
        ) as cursor:
            account = await cursor.fetchone()
        if not account or not account["is_active"] or account["password_hash"] != candidate["password_hash"]:
            await db.rollback()
            return jsonify({"success": False, "message": "当前密码错误。"}), 400
        new_version = int(account["credential_version"]) + 1
        now = int(time.time())
        await db.execute(
            "UPDATE web_accounts SET password_hash=?,must_change_password=0,temporary_password_expires_at=NULL,credential_version=?,updated_at=? WHERE qq_id=?",
            (password_hash, new_version, now, identity["qq_id"]),
        )
        await db.commit()
        session["webui_credential_version"] = new_version
        session["webui_role"] = identity["role"]
        return jsonify({"success": True, "must_change_password": False})
    except AccountLifecycleError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        LOG.exception("修改 Web 账号密码失败，QQ=%s", identity["qq_id"])
        return jsonify({"success": False, "message": "修改密码失败，请稍后重试。"}), 500
    finally:
        await db.close()


def _check_web_account_snapshot(data, user, account):
    """New maintenance clients pin the target generation; legacy callers remain compatible."""
    for key, current in (("expected_account_epoch", user["account_epoch"]),
                         ("expected_credential_version", account["credential_version"])):
        if key not in data:
            continue
        if type(data[key]) is not int:
            raise AccountLifecycleError("INVALID_SNAPSHOT", "账号版本参数必须为整数。", 400)
        if data[key] != current:
            raise AccountLifecycleError("ACCOUNT_CHANGED", "账号状态或版本已变化，请刷新后重新选择。", 409)


@api.route("/admin/web-accounts", methods=["GET", "POST"])
@admin_required
async def api_web_accounts():
    db = await get_db()
    try:
        if request.method == "GET":
            async with db.execute(
                "SELECT a.qq_id,a.role,a.must_change_password,a.is_active,a.created_at,a.updated_at,a.last_login_at,"
                "a.temporary_password_expires_at,a.credential_version,u.name,u.real_name,u.status,u.school,u.account_state,u.account_epoch,u.closed_at "
                "FROM web_accounts a JOIN users u ON u.qq_id=a.qq_id ORDER BY a.created_at DESC"
            ) as cursor:
                items = [dict(row) for row in await cursor.fetchall()]
            for item in items:
                if item["account_state"] == "closed":
                    qq_id = item["qq_id"]
                    item["account_key"] = hmac.new(str(current_app.secret_key).encode(), ("closed:" + qq_id).encode(), hashlib.sha256).hexdigest()[:24]
                    edge = 1 if len(qq_id) < 6 else 2
                    item["display_qq_id"] = qq_id[:edge] + "****" + qq_id[-edge:]
                    item["qq_id"] = None
            return jsonify(items)

        data = await request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
        qq_id = _field(data, "qq_id", 13)
        initial_password = str(data.get("initial_password", ""))
        name = _field(data, "name", 100)
        status = _field(data, "status", 64) or None
        school = _field(data, "school", 128) or None
        role = str(data.get("role", "member")).strip().lower()
        actor = await _session_identity()
        if not valid_qq(qq_id):
            return jsonify({"success": False, "message": "QQ号必须为首位非零的 4–12 位半角数字。"}), 400
        if role not in {"member", "admin", "root"}:
            return jsonify({"success": False, "message": "角色必须为 member、admin 或 root。"}), 400
        if role != "member" and (not actor or actor["role"] != "root"):
            return jsonify({"success": False, "message": "只有 Web root 可以创建管理员账号。"}), 403
        if (error := validate_password(initial_password)):
            return jsonify({"success": False, "message": error}), 400
        now = int(time.time())
        creation_snapshot = await user_lifecycle(db, qq_id)
        password_hash = await prepare_password(initial_password)
        temporary_password_expires_at = _temporary_password_expiry(now) if role == "member" else None
        await db.execute("BEGIN IMMEDIATE")
        actor = await require_web_actor(db, request.web_identity, roles={"root"} if role != "member" else {"admin", "root"})
        current = await user_lifecycle(db, qq_id)
        if (dict(current) if current else None) != (dict(creation_snapshot) if creation_snapshot else None):
            raise AccountLifecycleError("ACCOUNT_CHANGED", "账号状态已变化，请重新创建。")
        if current and current["account_state"] == "closed":
            await register_again(
                db, qq_id, creation_snapshot, name=name, status=status, school=school,
                password_hash=password_hash, role=role, now=now,
                temporary_password_expires_at=temporary_password_expires_at,
            )
            await db.commit()
            _clear_login_failures((f"account:{qq_id}",))
            return jsonify({"success": True, "qq_id": qq_id, "role": role,
                            "must_change_password": True, "new_generation": True,
                            "message": "已用该 QQ 创建全新账号；旧账号的数据及权限不会继承。"}), 201
        await require_active_user(db, qq_id, allow_missing=True)
        async with db.execute("SELECT qq_id FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            member = await cursor.fetchone()
        if not member and not name:
            await db.rollback()
            return jsonify({"success": False, "message": "新成员必须填写昵称。"}), 400
        async with db.execute("SELECT 1 FROM web_accounts WHERE qq_id=?", (qq_id,)) as cursor:
            existing_account = await cursor.fetchone()
        if existing_account:
            await db.rollback()
            return jsonify({"success": False, "message": "该 QQ 已有 Web 账号。"}), 409
        if not member:
            await db.execute(
                "INSERT INTO users(qq_id,name,status,school) VALUES(?,?,?,?)",
                (qq_id, name, status, school),
            )
        await insert_web_account(db, qq_id, password_hash, role=role, now=now, expires_at=temporary_password_expires_at)
        await db.commit()
        _clear_login_failures((f"account:{qq_id}",))
        message = "成员资料与 Web 账号已创建。" if not member else "Web 账号已绑定到现有成员资料。"
        return jsonify({"success": True, "qq_id": qq_id, "role": role, "must_change_password": True, "message": message}), 201
    except AccountCreationError as exc:
        await db.rollback()
        return jsonify({"success": False, "code": exc.code, "message": str(exc)}), exc.status
    except sqlite3.IntegrityError:
        await db.rollback()
        return jsonify({"success": False, "message": "账号创建冲突，请确认成员 QQ 号唯一。"}), 409
    except AccountLifecycleError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        LOG.exception("创建 Web 账号失败。")
        return jsonify({"success": False, "message": "创建 Web 账号失败，请稍后重试。"}), 500
    finally:
        await db.close()


@api.route("/admin/web-account-candidates", methods=["GET"])
@admin_required
async def api_web_account_candidates():
    search = str(request.args.get("search", "")).strip()[:80]
    include_issued = str(request.args.get("include_issued", "")).strip().lower() in {"1", "true", "yes"}
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = max(1, min(100, int(request.args.get("page_size", 20))))
    except (TypeError, ValueError):
        page_size = 20

    conditions = ["u.account_state='active'"]
    params = []
    if not include_issued:
        conditions.append("a.qq_id IS NULL")
    if search:
        conditions.append("(u.qq_id LIKE ? OR lower(COALESCE(u.name,'')) LIKE ? OR lower(COALESCE(u.school,'')) LIKE ?)")
        pattern = f"%{search.lower()}%"
        params.extend((f"%{search}%", pattern, pattern))
    where = " WHERE " + " AND ".join(conditions) if conditions else ""

    db = await get_db()
    try:
        async with db.execute(
            "SELECT COUNT(*) FROM users u LEFT JOIN web_accounts a ON a.qq_id=u.qq_id" + where,
            tuple(params),
        ) as cursor:
            total = int((await cursor.fetchone())[0])
        async with db.execute(
            "SELECT u.qq_id,u.name,u.school,u.status,a.role,a.is_active,a.must_change_password,"
            "a.temporary_password_expires_at "
            "FROM users u LEFT JOIN web_accounts a ON a.qq_id=u.qq_id" + where +
            " ORDER BY u.name COLLATE NOCASE,u.qq_id LIMIT ? OFFSET ?",
            tuple(params + [page_size, (page - 1) * page_size]),
        ) as cursor:
            items = []
            for row in await cursor.fetchall():
                item = dict(row)
                item["has_web_account"] = item["role"] is not None
                if item["is_active"] is not None:
                    item["is_active"] = bool(item["is_active"])
                if item["must_change_password"] is not None:
                    item["must_change_password"] = bool(item["must_change_password"])
                items.append(item)
        return jsonify({"items": items, "total": total, "page": page, "page_size": page_size})
    finally:
        await db.close()


@api.route("/admin/web-accounts/batch", methods=["POST"])
@admin_required
async def api_batch_create_web_accounts():
    data = await request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"qq_ids"} or not isinstance(data["qq_ids"], list):
        return jsonify({"success": False, "message": "请求仅接受 qq_ids 数组。"}), 400
    qq_ids = data["qq_ids"]
    if not 1 <= len(qq_ids) <= 20:
        return jsonify({"success": False, "message": "每批须选择 1–20 位成员。"}), 400

    skipped = []
    unique_ids = []
    seen = set()
    for value in qq_ids:
        qq_id = value.strip() if isinstance(value, str) else ""
        if not valid_qq(qq_id):
            skipped.append({"qq_id": qq_id[:12], "reason": "invalid_qq"})
        elif qq_id in seen:
            skipped.append({"qq_id": qq_id, "reason": "duplicate_in_request"})
        else:
            seen.add(qq_id)
            unique_ids.append(qq_id)

    if not unique_ids:
        return jsonify({"created": [], "skipped": skipped})

    eligible = []
    db = await get_db()
    try:
        for qq_id in unique_ids:
            async with db.execute(
                "SELECT u.qq_id,u.name,u.account_state,a.qq_id AS account_qq_id FROM users u "
                "LEFT JOIN web_accounts a ON a.qq_id=u.qq_id WHERE u.qq_id=?",
                (qq_id,),
            ) as cursor:
                row = await cursor.fetchone()
            if not row:
                skipped.append({"qq_id": qq_id, "reason": "member_not_found"})
            elif row["account_state"] != "active":
                skipped.append({"qq_id": qq_id, "reason": "account_closed"})
            elif row["account_qq_id"]:
                skipped.append({"qq_id": qq_id, "reason": "already_exists"})
            else:
                eligible.append({"qq_id": qq_id, "name": row["name"]})
    finally:
        await db.close()

    used_passwords = set()
    for item in eligible:
        temporary_password = generate_temporary_password(used_passwords)
        item["temporary_password"] = temporary_password
        try:
            item["password_hash"] = await prepare_password(temporary_password)
        except AccountCreationError as exc:
            return jsonify({"success": False, "code": exc.code, "message": str(exc)}), exc.status

    created = []
    if eligible:
        now = int(time.time())
        expires_at = _temporary_password_expiry(now)
        db = await get_db()
        try:
            await db.execute("BEGIN IMMEDIATE")
            await require_web_actor(db, request.web_identity, roles={"admin", "root"})
            for item in eligible:
                async with db.execute(
                    "SELECT account_state FROM users WHERE qq_id=?", (item["qq_id"],)
                ) as cursor:
                    member_exists = await cursor.fetchone()
                if not member_exists:
                    skipped.append({"qq_id": item["qq_id"], "reason": "member_not_found"})
                    continue
                if member_exists["account_state"] != "active":
                    skipped.append({"qq_id": item["qq_id"], "reason": "account_closed"})
                    continue
                async with db.execute(
                    "SELECT 1 FROM web_accounts WHERE qq_id=?", (item["qq_id"],)
                ) as cursor:
                    account_exists = await cursor.fetchone()
                if account_exists:
                    skipped.append({"qq_id": item["qq_id"], "reason": "already_exists"})
                    continue
                state, _, _ = await creation_state(db, item["qq_id"])
                if state != "create_web_account_only":
                    skipped.append({"qq_id": item["qq_id"], "reason": state})
                    continue
                await insert_web_account(db, item["qq_id"], item["password_hash"], now=now, expires_at=expires_at)
                created.append({
                    "qq_id": item["qq_id"],
                    "name": item["name"],
                    "temporary_password": item["temporary_password"],
                    "expires_at": expires_at,
                })
            await db.commit()
        except AccountLifecycleError:
            await db.rollback()
            raise
        except Exception:
            await db.rollback()
            LOG.exception("批量创建 Web 成员账号失败，数量=%s", len(eligible))
            return jsonify({"success": False, "message": "批量创建失败；本批未发放，请重试。"}), 500
        finally:
            await db.close()

        for item in created:
            _clear_login_failures((f"account:{item['qq_id']}",))

    LOG.info("批量 Web 临时账号发放完成：成功 %s，跳过 %s。", len(created), len(skipped))
    return jsonify({"created": created, "skipped": skipped})


@api.route("/admin/web-accounts/<qq_id>", methods=["PATCH"])
@admin_required
async def api_update_web_account(qq_id):
    qq_id = str(qq_id).strip()
    if not _valid_qq(qq_id):
        return jsonify({"success": False, "message": "QQ号必须为4-12位数字。"}), 400
    data = await request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        actor = await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        user = await require_active_user(db, qq_id)
        async with db.execute("SELECT role,is_active,credential_version FROM web_accounts WHERE qq_id=?", (qq_id,)) as cursor:
            target = await cursor.fetchone()
        if not target:
            await db.rollback()
            return jsonify({"success": False, "message": "Web 账号不存在。"}), 404
        _check_web_account_snapshot(data, user, target)
        if target["role"] in {"admin", "root"} and (not actor or actor["role"] != "root"):
            await db.rollback()
            return jsonify({"success": False, "message": "只有 Web root 可以修改管理员账号。"}), 403
        role = str(data.get("role", target["role"])).strip().lower()
        active = data.get("is_active", bool(target["is_active"]))
        if role not in {"member", "admin", "root"} or not isinstance(active, bool):
            await db.rollback()
            return jsonify({"success": False, "message": "角色或启用状态无效。"}), 400
        if role != "member" and (not actor or actor["role"] != "root"):
            await db.rollback()
            return jsonify({"success": False, "message": "只有 Web root 可以授予管理员角色。"}), 403
        if active and not target["is_active"] and not valid_qq(qq_id):
            raise AccountLifecycleError("INVALID_QQ", "该账号无法绑定 QQ 邮箱，请核实 QQ 号后重新开户。", 400)
        await protect_last_root(db, qq_id, role=role, is_active=active)
        now = int(time.time())
        await db.execute(
            "UPDATE web_accounts SET role=?,is_active=?,credential_version=credential_version+1,updated_at=? WHERE qq_id=?",
            (role, int(active), now, qq_id),
        )
        await db.commit()
        return jsonify({"success": True, "qq_id": qq_id, "role": role, "is_active": active})
    except AccountLifecycleError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        LOG.exception("更新 Web 账号失败，QQ=%s", qq_id)
        return jsonify({"success": False, "message": "更新 Web 账号失败，请稍后重试。"}), 500
    finally:
        await db.close()


@api.route("/admin/web-accounts/<qq_id>/reset-password", methods=["POST"])
@admin_required
async def api_reset_web_account_password(qq_id):
    qq_id = str(qq_id).strip()
    if not _valid_qq(qq_id):
        return jsonify({"success": False, "message": "QQ号必须为4-12位数字。"}), 400
    data = await request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    initial_password = str(data.get("initial_password", ""))
    if (error := validate_password(initial_password)):
        return jsonify({"success": False, "message": error}), 400
    password_hash = hash_password(initial_password)
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        actor = await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        user = await require_active_user(db, qq_id)
        async with db.execute("SELECT role,credential_version FROM web_accounts WHERE qq_id=?", (qq_id,)) as cursor:
            target = await cursor.fetchone()
        if not target:
            return jsonify({"success": False, "message": "Web 账号不存在。"}), 404
        _check_web_account_snapshot(data, user, target)
        if target["role"] in {"admin", "root"} and (not actor or actor["role"] != "root"):
            return jsonify({"success": False, "message": "只有 Web root 可以重置管理员密码。"}), 403
        now = int(time.time())
        await db.execute(
            "UPDATE web_accounts SET password_hash=?,must_change_password=1,temporary_password_expires_at=?,credential_version=credential_version+1,updated_at=? WHERE qq_id=?",
            (password_hash, _temporary_password_expiry(now) if target["role"] == "member" else None, now, qq_id),
        )
        await db.commit()
        _clear_login_failures((f"account:{qq_id}",))
        return jsonify({"success": True, "qq_id": qq_id, "must_change_password": True})
    finally:
        await db.close()


@api.route("/admin/web-accounts/<qq_id>/reset-temporary-password", methods=["POST"])
@admin_required
async def api_reset_temporary_web_account_password(qq_id):
    qq_id = str(qq_id).strip()
    if not _valid_qq(qq_id):
        return jsonify({"success": False, "message": "QQ号必须为4-12位数字。"}), 400
    data = await request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400

    db = await get_db()
    try:
        user = await require_active_user(db, qq_id)
        async with db.execute(
            "SELECT role,is_active,credential_version,password_hash FROM web_accounts WHERE qq_id=?", (qq_id,)
        ) as cursor:
            target = await cursor.fetchone()
        if not target:
            return jsonify({"success": False, "message": "Web 账号不存在。"}), 404
        _check_web_account_snapshot(data, user, target)
        if target["role"] != "member":
            return jsonify({"success": False, "message": "临时密码重设仅适用于普通成员；管理员密码请由 root 使用设置初始密码维护。"}), 409
        if not target["is_active"]:
            return jsonify({"success": False, "message": "账号已停用，启用后才能重设临时密码。"}), 409
        initial_epoch = int(user["account_epoch"])
        initial_version = int(target["credential_version"])
        previous_hash = target["password_hash"]
    finally:
        await db.close()

    temporary_password = generate_temporary_password()
    while verify_password(temporary_password, previous_hash):
        temporary_password = generate_temporary_password()
    # Bound hashing outside the final write lock and event loop.
    try:
        password_hash = await prepare_password(temporary_password)
    except AccountCreationError as exc:
        return jsonify({"success": False, "code": exc.code, "message": str(exc)}), exc.status
    now = int(time.time())
    expires_at = _temporary_password_expiry(now)
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        user = await require_active_user(db, qq_id, expected_epoch=initial_epoch)
        async with db.execute(
            "SELECT a.role,a.is_active,a.credential_version,u.real_name FROM web_accounts a "
            "JOIN users u ON u.qq_id=a.qq_id WHERE a.qq_id=?", (qq_id,)
        ) as cursor:
            target = await cursor.fetchone()
        if (not target or target["role"] != "member" or not target["is_active"]
                or int(target["credential_version"]) != initial_version):
            await db.rollback()
            return jsonify({"success": False, "code": "ACCOUNT_CHANGED", "message": "账号状态已变化，请刷新后重新选择。"}), 409
        _check_web_account_snapshot(data, user, target)
        await db.execute(
            "UPDATE web_accounts SET password_hash=?,must_change_password=1,temporary_password_expires_at=?,"
            "credential_version=credential_version+1,updated_at=? WHERE qq_id=?",
            (password_hash, expires_at, now, qq_id),
        )
        await db.commit()
        _clear_login_failures((f"account:{qq_id}",))
        response = jsonify({
            "success": True, "qq_id": qq_id, "username": qq_id,
            "real_name": target["real_name"] or "", "account_epoch": initial_epoch,
            "credential_version": initial_version + 1,
            "temporary_password": temporary_password, "expires_at": expires_at,
            "must_change_password": True,
        })
        response.headers["Cache-Control"] = "no-store"
        return response
    except AccountLifecycleError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        LOG.exception("重设 Web 临时密码失败，QQ=%s", qq_id)
        return jsonify({"success": False, "message": "重设临时密码失败，请稍后核对账号状态。"}), 500
    finally:
        await db.close()


@api.route("/admins", methods=["GET", "PUT"])
@admin_required
async def api_admins():
    config = current_app.config.get("PLUGIN_CONFIG", {})
    provider = config.get("_admin_config_provider")
    updater = config.get("_admin_config_updater")
    if request.method == "GET":
        result = provider() if callable(provider) else {"root": [], "admins": []}
        return jsonify({**result, "can_manage": _webui_is_root()})
    root_error = _root_required_response()
    if root_error:
        return root_error
    data = await request.get_json(silent=True) or {}
    admins = data.get("admins")
    if not isinstance(admins, list):
        return jsonify({"success": False, "message": "admins 必须是 QQ 号列表。"}), 400
    normalized = []
    for value in admins:
        qq_id = str(value).strip()
        if not _valid_qq(qq_id):
            return jsonify({"success": False, "message": f"无效的 QQ 号：{qq_id}"}), 400
        if qq_id not in normalized:
            normalized.append(qq_id)
    if not callable(updater):
        return jsonify({"success": False, "message": "管理员配置服务尚未就绪。"}), 503
    result = updater(normalized, request.web_identity)
    if inspect.isawaitable(result):
        result = await result
    LOG.info("WebUI 管理员列表已更新：%s", normalized)
    return jsonify({"success": True, **result})


@api.route("/tasks", methods=["GET"])
@admin_required
async def api_tasks():
    provider = current_app.config.get("PLUGIN_CONFIG", {}).get("_task_provider")
    tasks = provider() if callable(provider) else []
    if inspect.isawaitable(tasks):
        tasks = await tasks
    return jsonify(tasks)


@api.route("/admin/luogu-sync", methods=["GET"])
@admin_required
async def api_admin_luogu_sync():
    """List Luogu accounts disabled after an account-level HTTP 403."""
    db = await get_db()
    try:
        async with db.execute(
            """
            SELECT u.qq_id,u.name,u.status,u.luogu_id,u.account_epoch,
                   s.last_status,s.last_error_code,s.last_error_message,
                   s.last_attempt_at,s.last_success_at,s.updated_at
            FROM users u
            JOIN user_platform_sync_state s
              ON s.user_qq_id=u.qq_id AND s.platform='luogu'
            WHERE u.account_state='active'
              AND TRIM(COALESCE(u.luogu_id,''))<>''
              AND COALESCE(s.sync_enabled,1)=0
            ORDER BY u.name COLLATE NOCASE,u.qq_id
            """
        ) as cursor:
            return jsonify([dict(row) for row in await cursor.fetchall()])
    finally:
        await db.close()


@api.route("/admin/luogu-sync/<qq_id>/enable", methods=["POST"])
@admin_required
async def api_enable_luogu_sync(qq_id):
    """Clear one account-level Luogu block and optionally queue a fresh sync."""
    qq_id = str(qq_id).strip()
    if not _valid_qq(qq_id):
        return jsonify({"success": False, "message": "QQ 号必须为 4–12 位数字。"}), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_active_user(db, qq_id)
        async with db.execute(
            "SELECT luogu_id,account_epoch FROM users WHERE qq_id=? AND account_state='active'",
            (qq_id,),
        ) as cursor:
            user = await cursor.fetchone()
        if not user or not (user["luogu_id"] or "").strip():
            await db.rollback()
            return jsonify({"success": False, "message": "该成员尚未绑定洛谷账号。"}), 400
        now = int(time.time())
        await db.execute(
            """
            INSERT INTO user_platform_sync_state(user_qq_id,platform,sync_enabled,updated_at)
            VALUES(?,?,1,?)
            ON CONFLICT(user_qq_id,platform) DO UPDATE SET
              sync_enabled=1,
              last_status=CASE WHEN user_platform_sync_state.last_success_at>0 THEN 'success' ELSE 'never' END,
              last_error_code=NULL,last_error_message=NULL,
              consecutive_failures=0,next_retry_at=0,updated_at=excluded.updated_at
            """,
            (qq_id, "luogu", now),
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    finally:
        await db.close()

    task_id = None
    submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_account_sync_submitter")
    if callable(submitter):
        try:
            task = submitter(qq_id, ["luogu"], expected_epoch=user["account_epoch"])
            if inspect.isawaitable(task):
                task = await task
            task_id = task.get("id") if task else None
        except TypeError:
            # Keep compatibility with small test/deployment adapters that only
            # accept the historical two positional arguments.
            task = submitter(qq_id, ["luogu"])
            if inspect.isawaitable(task):
                task = await task
            task_id = task.get("id") if task else None
        except Exception:
            LOG.exception("洛谷同步已重新开启，但任务调度失败：%s", qq_id)
    return jsonify({
        "success": True,
        "message": "已重新开启该成员的洛谷同步。" + ("同步任务已排队。" if task_id else "下一轮同步将自动处理。"),
        "task_id": task_id,
    }), 202 if task_id else 200


@api.route("/tasks/<task_id>/cancel", methods=["POST"])
@admin_required
async def api_cancel_task(task_id):
    canceller = current_app.config.get("PLUGIN_CONFIG", {}).get("_task_canceller")
    ok = bool(canceller and canceller(task_id))
    return jsonify({"success": ok, "message": "任务已取消。" if ok else "任务不存在或已结束。"}), (200 if ok else 404)


_SYNC_PLATFORMS = (
    ("codeforces", "Codeforces", "cf_handle"),
    ("luogu", "洛谷", "luogu_id"),
    ("nowcoder", "牛客", "nowcoder_id"),
    ("atcoder", "AtCoder", "atcoder_handle"),
    ("cjlu", "校 OJ", "cjlu_username"),
)
_SYNC_PLATFORM_ALIASES = {"cf": "codeforces", "codeforces": "codeforces", "luogu": "luogu", "nowcoder": "nowcoder", "atcoder": "atcoder", "cjlu": "cjlu"}
_SYNC_STATUS_VALUES = {"never", "running", "waiting", "success", "failed", "cancelled", "paused", "disabled", "unbound"}


def _normalize_sync_platforms(values, *, default=True):
    if values is None:
        return [item[0] for item in _SYNC_PLATFORMS] if default else []
    if isinstance(values, str):
        values = values.replace("，", ",").split(",")
    if not isinstance(values, (list, tuple, set)):
        raise ValueError("platforms 必须是平台名称列表。")
    result = []
    for value in values:
        normalized = _SYNC_PLATFORM_ALIASES.get(str(value).strip().lower())
        if not normalized:
            raise ValueError(f"不支持的平台：{value}")
        if normalized not in result:
            result.append(normalized)
    return result


def _sync_time(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _sync_state_payload(account, state, platform, *, paused=False, active_task=None):
    state = dict(state or {})
    if not str(account or "").strip():
        status = "unbound"
    elif platform == "luogu" and int(state.get("sync_enabled", 1) or 0) == 0:
        status = "disabled"
    elif paused:
        status = "paused"
    elif active_task:
        status = "running"
    else:
        status = str(state.get("last_status") or "never")
        if status not in _SYNC_STATUS_VALUES:
            status = "failed"
        if _sync_time(state.get("next_retry_at")) > int(time.time()) and status in {"failed", "never"}:
            status = "waiting"
    return {
        "platform": platform,
        "account": str(account or ""),
        "bound": bool(str(account or "").strip()),
        "sync_enabled": not (platform == "luogu" and int(state.get("sync_enabled", 1) or 0) == 0),
        "status": status,
        "last_attempt_at": _sync_time(state.get("last_attempt_at")),
        "last_success_at": _sync_time(state.get("last_success_at")),
        "next_retry_at": _sync_time(state.get("next_retry_at")),
        "consecutive_failures": int(state.get("consecutive_failures") or 0),
        "last_error_code": state.get("last_error_code") or "",
        "last_error_message": state.get("last_error_message") or "",
        "cursor_timestamp": _sync_time(state.get("cursor_timestamp")),
        "full_history_at": _sync_time(state.get("full_history_at")),
        "coverage_through_at": _sync_time(state.get("coverage_through_at")),
        "task_id": active_task.get("id") if active_task else None,
        "task_status": active_task.get("status") if active_task else None,
    }


def _sync_overall_status(platforms):
    statuses = {item["status"] for item in platforms.values() if item["bound"]}
    if not statuses:
        return "unbound"
    for status in ("failed", "waiting", "disabled", "running", "paused", "never", "cancelled"):
        if status in statuses:
            return status
    return "success"


async def _load_luogu_gate(db):
    async with db.execute("SELECT value FROM settings WHERE key='luogu_request_gate'") as cursor:
        row = await cursor.fetchone()
    if not row:
        return {"blocked_until": 0, "failures": 0, "cause_http_status": None, "cooldown_seconds": 0}
    try:
        gate = json.loads(row[0])
    except (TypeError, ValueError):
        gate = {}
    blocked_until = float(gate.get("blocked_until") or 0)
    now = time.time()
    return {
        "blocked_until": int(blocked_until) if blocked_until > 0 else 0,
        "failures": int(gate.get("failures") or 0),
        "cause_http_status": gate.get("cause_http_status") if isinstance(gate.get("cause_http_status"), int) else None,
        "cooldown_seconds": max(0, int(blocked_until - now)),
    }


def _active_sync_tasks(tasks):
    active = {}
    for task in tasks or []:
        if task.get("status") not in {"queued", "running"}:
            continue
        qq_id = str(task.get("qq_id") or "")
        platforms = str(task.get("platform") or "").split(",")
        if qq_id and qq_id != "*":
            for platform in platforms:
                normalized = _SYNC_PLATFORM_ALIASES.get(platform.strip().lower())
                if normalized:
                    active[(qq_id, normalized)] = task
        elif qq_id == "*":
            # 全员任务只需要把该任务标记为全局运行；具体成员会在表格中显示为同步中。
            active[("*", "*")] = task
    return active


@api.route("/admin/sync/members", methods=["GET"])
@admin_required
async def api_admin_sync_members():
    """返回成员与各 OJ 的持久化同步状态，供管理后台同步中心使用。"""
    try:
        page = max(1, int(request.args.get("page", 1)))
        page_size = max(1, min(100, int(request.args.get("page_size", 20))))
    except (TypeError, ValueError):
        return jsonify({"success": False, "code": "invalid_pagination", "message": "分页参数必须为整数。"}), 400
    search = str(request.args.get("search", "")).strip()
    platform_filter = str(request.args.get("platform", "")).strip().lower()
    status_filter = str(request.args.get("status", "")).strip().lower()
    school = str(request.args.get("school", "")).strip()
    member_status = str(request.args.get("member_status", "")).strip()
    if len(search) > 100 or len(school) > 128 or len(member_status) > 64:
        return jsonify({"success": False, "code": "invalid_filter", "message": "筛选值过长。"}), 400
    if platform_filter:
        platform_filter = _SYNC_PLATFORM_ALIASES.get(platform_filter, "")
        if not platform_filter:
            return jsonify({"success": False, "code": "invalid_platform", "message": "不支持的平台。"}), 400
    if status_filter and status_filter not in _SYNC_STATUS_VALUES:
        return jsonify({"success": False, "code": "invalid_status", "message": "不支持的同步状态。"}), 400
    db = await get_db()
    try:
        filters, values = ["u.account_state='active'"], []
        if search:
            fields = ("u.qq_id", "u.name", "u.real_name", "u.school", "u.status", "u.cf_handle", "u.luogu_id", "u.nowcoder_id", "u.atcoder_handle", "u.cjlu_username")
            filters.append("(" + " OR ".join(f"LOWER(COALESCE({field},'')) LIKE ?" for field in fields) + ")")
            values.extend([f"%{search.lower()}%"] * len(fields))
        if school:
            filters.append("TRIM(COALESCE(u.school,''))=?")
            values.append(school)
        if member_status == "__empty__":
            filters.append("TRIM(COALESCE(u.status,''))=''")
        elif member_status:
            filters.append("TRIM(COALESCE(u.status,''))=?")
            values.append(member_status)
        where = " WHERE " + " AND ".join(filters)
        async with db.execute(
            "SELECT u.qq_id,u.name,u.real_name,u.school,u.status,u.avatar_url,u.cf_handle,u.luogu_id,u.nowcoder_id,u.atcoder_handle,u.cjlu_username "
            "FROM users u" + where + " ORDER BY u.name COLLATE NOCASE,u.qq_id",
            values,
        ) as cursor:
            members = [dict(row) for row in await cursor.fetchall()]
        total = len(members)
        qq_ids = [member["qq_id"] for member in members]
        states = {}
        if qq_ids:
            placeholders = ",".join("?" for _ in qq_ids)
            async with db.execute(
                f"SELECT * FROM user_platform_sync_state WHERE user_qq_id IN ({placeholders})",
                qq_ids,
            ) as cursor:
                states = {(row["user_qq_id"], row["platform"]): dict(row) for row in await cursor.fetchall()}
        gate = await _load_luogu_gate(db)
        config = getattr(current_app, "sync_engine", None)
        crawler_config = config._crawler_config() if config else {}
        tasks_provider = current_app.config.get("PLUGIN_CONFIG", {}).get("_task_provider")
        tasks = tasks_provider() if callable(tasks_provider) else []
        if inspect.isawaitable(tasks):
            tasks = await tasks
        active_tasks = _active_sync_tasks(tasks)
        items = []
        for member in members:
            platforms = {}
            for platform, _label, field in _SYNC_PLATFORMS:
                active_task = active_tasks.get((member["qq_id"], platform)) or active_tasks.get(("*", "*"))
                paused = platform == "luogu" and crawler_config.get("luogu_user_sync_enabled", True) is not True
                platforms[platform] = _sync_state_payload(member.get(field), states.get((member["qq_id"], platform)), platform, paused=paused, active_task=active_task)
            overall = _sync_overall_status(platforms)
            if platform_filter and platform_filter not in platforms:
                continue
            if status_filter and (platforms[platform_filter]["status"] if platform_filter else overall) != status_filter:
                continue
            items.append({
                "qq_id": member["qq_id"], "name": member.get("name") or "未命名", "real_name": member.get("real_name") or "",
                "school": member.get("school") or "", "member_status": member.get("status") or "", "avatar_url": member.get("avatar_url") or "",
                "sync_status": overall, "platforms": platforms,
            })
        summary = {status: 0 for status in ("success", "running", "waiting", "failed", "disabled", "paused", "never", "unbound", "cancelled")}
        for member in items:
            summary[member["sync_status"]] = summary.get(member["sync_status"], 0) + 1
        total = len(items)
        page = min(page, max(1, (total + page_size - 1) // page_size))
        start = (page - 1) * page_size
        items = items[start:start + page_size]
        return jsonify({
            "generated_at": int(time.time()), "items": items, "total": total, "page": page, "page_size": page_size,
            "summary": summary, "platforms": [{"key": key, "label": label} for key, label, _ in _SYNC_PLATFORMS],
            "global": {"luogu": {**gate, "enabled": crawler_config.get("luogu_user_sync_enabled", True) is True}},
        })
    finally:
        await db.close()


async def _submit_sync_task(submitter, *args, **kwargs):
    if not callable(submitter):
        return None
    result = submitter(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


@api.route("/admin/sync/members/<qq_id>", methods=["POST"])
@admin_required
async def api_admin_sync_member(qq_id):
    if not _valid_qq(qq_id):
        return jsonify({"success": False, "code": "invalid_qq", "message": "QQ 号必须为 4–12 位数字。"}), 400
    data = await request.get_json(silent=True) or {}
    try:
        platforms = _normalize_sync_platforms(data.get("platforms"))
        days = max(0, min(3650, int(data.get("days", 0))))
    except (TypeError, ValueError) as exc:
        return jsonify({"success": False, "code": "invalid_request", "message": str(exc)}), 400
    submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_account_sync_submitter")
    task = await _submit_sync_task(submitter, str(qq_id), platforms, days=days)
    if not task:
        return jsonify({"success": False, "code": "sync_busy", "message": "同步任务未创建，可能已有全员同步或该成员任务正在运行。"}), 409
    return jsonify({"success": True, "task_id": task.get("id"), "message": "同步任务已排队。"}), 202


@api.route("/admin/sync/all", methods=["POST"])
@admin_required
async def api_admin_sync_all():
    data = await request.get_json(silent=True) or {}
    try:
        platforms = _normalize_sync_platforms(data.get("platforms"))
        days = max(0, min(3650, int(data.get("days", 0))))
    except (TypeError, ValueError) as exc:
        return jsonify({"success": False, "code": "invalid_request", "message": str(exc)}), 400
    submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_all_account_sync_submitter")
    task = await _submit_sync_task(submitter, days=days, platforms=platforms)
    if not task:
        return jsonify({"success": False, "code": "sync_busy", "message": "已有全员或其他同步任务正在运行，请稍后再试。"}), 409
    return jsonify({"success": True, "task_id": task.get("id"), "message": "全员同步任务已排队。"}), 202


@api.route("/register", methods=["POST"])
@admin_required
async def api_register_user():
    db = await get_db()
    try:
        data = await request.get_json()
        if not isinstance(data, dict):
            return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
        qq_id_str = _field(data, "qq_id", 12)
        name = _field(data, "name", 100)
        if not _valid_qq(qq_id_str) or not name:
            return jsonify({"success": False, "message": "QQ号必须为4-12位数字，用户名不能为空。"}), 400
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        await require_active_user(db, qq_id_str, allow_missing=True)
        async with db.execute("SELECT * FROM users WHERE qq_id = ?", (qq_id_str,)) as cursor:
            existing_user = await cursor.fetchone()
        account_values = {
            field: _field(data, field) or None
            for _, field, _ in _ACCOUNT_FIELDS
        }
        changed_platforms = _changed_account_platforms(account_values, existing_user)
        confirmation_error = _admin_binding_confirmation(data, existing_user, changed_platforms)
        if confirmation_error:
            await db.rollback()
            for platform, _, _ in changed_platforms:
                await binding_service.audit(db, session.get("webui_qq_id") or "legacy-admin", qq_id_str, platform, "admin_binding_update", "binding_changed" if confirmation_error[1] == 409 else "confirmation_required")
            await db.commit()
            return confirmation_error
        await db.execute(
            "INSERT INTO users (qq_id, name, cf_handle, luogu_id, nowcoder_id, atcoder_handle, cjlu_username, status, school, last_sync_timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(qq_id) DO UPDATE SET name=excluded.name, cf_handle=excluded.cf_handle, "
            "luogu_id=excluded.luogu_id, nowcoder_id=excluded.nowcoder_id, atcoder_handle=excluded.atcoder_handle, "
            "cjlu_username=excluded.cjlu_username, status=excluded.status, school=excluded.school",
            (qq_id_str, name, account_values["cf_handle"],
             account_values["luogu_id"], account_values["nowcoder_id"],
             account_values["atcoder_handle"], account_values["cjlu_username"],
             _field(data, "status", 64) or None,
             _field(data, "school", 128) or None, existing_user["last_sync_timestamp"] if existing_user else 0),
        )
        for platform, _, _ in changed_platforms:
            await _clear_platform_records(db, qq_id_str, platform)
            await binding_service.audit(db, session.get("webui_qq_id") or "legacy-admin", qq_id_str, platform, "admin_binding_update")
        await db.commit()
        message = "注册/更新成功！"
        task_id = None
        status_code = 200
        sync_platforms = [platform for platform, _, has_account in changed_platforms if has_account]
        if sync_platforms:
            submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_account_sync_submitter")
            task = submitter(qq_id_str, sync_platforms) if callable(submitter) else None
            if inspect.isawaitable(task):
                task = await task
            if task:
                task_id = task["id"]
                status_code = 202
                message += " 账号做题记录已进入后台全量同步任务。"
            else:
                message += " 账号已保存，但全量同步任务未能创建，请稍后在任务页发起深度同步。"
        return jsonify({"success": True, "message": message, "task_id": task_id}), status_code
    except sqlite3.IntegrityError as exc:
        await db.rollback()
        if "duplicate account binding" in str(exc):
            return jsonify({"success": False, "message": "该平台账号已绑定给其他成员。"}), 409
        LOG.error(f"[API Error] /register: {exc}", exc_info=True)
        return jsonify({"success": False, "message": "保存账号失败。"}), 400
    except AccountLifecycleError:
        await db.rollback()
        raise
    except Exception as e:
        await db.rollback()
        LOG.error(f"[API Error] /register: {e}", exc_info=True)
        return jsonify({"success": False, "message": "服务器内部错误"}), 500
    finally:
        await db.close()


@api.errorhandler(member_profile_service.ProfileError)
async def member_profile_error(error):
    return jsonify({"success": False, "code": error.code, "message": str(error), **error.details}), error.status


@api.after_request
async def private_member_profiles(response):
    if request.path.startswith("/api/admin/members"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@api.route("/admin/members", methods=["GET"])
@admin_required
async def api_admin_members():
    db = await get_db()
    try:
        return jsonify(await member_profile_service.listing(db, request.args))
    finally:
        await db.close()


@api.route("/admin/members/options", methods=["GET"])
@admin_required
async def api_member_profile_options():
    db = await get_db()
    try:
        config = current_app.config.get("PLUGIN_CONFIG", {})
        return jsonify(await member_profile_service.options(
            db, request.web_identity, secret=current_app.secret_key,
            deployment=str(Path(current_app.config["DB_PATH"]).resolve()),
            legacy_username=config.get("webui_admin_username") or os.environ.get("ACM_WEBUI_ADMIN_USERNAME", "")))
    finally:
        await db.close()


@api.route("/admin/members/<qq_id>", methods=["GET", "PATCH"])
@admin_required
async def api_member_profile(qq_id):
    if not _valid_qq(qq_id):
        return jsonify({"success": False, "code": "invalid_qq", "message": "QQ 号必须为 4–12 位数字。"}), 400
    db = await get_db()
    try:
        if request.method == "GET":
            return jsonify(await member_profile_service.snapshot(db, qq_id))
        data = await request.get_json(silent=True)
        result, status = await member_profile_service.patch(
            db, request.web_identity, qq_id, data,
            current_app.config.get("PLUGIN_CONFIG", {}).get("_account_sync_submitter"))
        return jsonify(result), status
    finally:
        await db.close()


@api.route("/member/<qq_id>", methods=["GET"])
@admin_required
async def api_member_detail(qq_id):
    db = await get_db()
    try:
        qq_id = str(qq_id).strip()
        if not _valid_qq(qq_id):
            return jsonify({"error": "invalid qq_id"}), 400
        await require_active_user(db, qq_id)
        async with db.execute("SELECT * FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            user = await cursor.fetchone()
        if not user:
            return jsonify({"error": "user not found"}), 404
        async with db.execute("SELECT platform, COUNT(*) AS count FROM submissions WHERE user_qq_id=? GROUP BY platform", (qq_id,)) as cursor:
            platform_counts = {row["platform"]: row["count"] for row in await cursor.fetchall()}
        async with db.execute("SELECT platform, problem_id, problem_name, problem_rating, problem_url, tags, submit_time FROM submissions WHERE user_qq_id=? ORDER BY submit_time DESC, id DESC LIMIT 20", (qq_id,)) as cursor:
            recent_ac = [dict(row) for row in await cursor.fetchall()]
        await attach_difficulty_metadata(db, recent_ac)
        async with db.execute("SELECT platform, problem_rating, COUNT(*) AS count FROM submissions WHERE user_qq_id=? GROUP BY platform, problem_rating ORDER BY platform, problem_rating", (qq_id,)) as cursor:
            difficulty = [dict(row) for row in await cursor.fetchall()]
        async with db.execute("SELECT role FROM web_accounts WHERE qq_id=?", (qq_id,)) as cursor:
            web_account = await cursor.fetchone()
        result = {"user": dict(user), "recent_ac": recent_ac, "challenge_rating": user["challenge_rating"] if "challenge_rating" in user.keys() else 1000, "platform_counts": platform_counts, "permissions": {"role": web_account["role"] if web_account else None, "can_manage": _webui_is_root()}, "cf": {"rating": None, "contests": []}, "atcoder": {"rating": None, "contests": []}, "nowcoder": {"contests": []}}
        cf_tags = {}
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if user["cf_handle"]:
                engine = getattr(current_app, "sync_engine", None)
                cf_config = engine._crawler_config() if engine else {}
                try:
                    records = await cf_request(session, "user.rating", {"handle": user["cf_handle"]}, cf_config)
                    result["cf"]["rating"] = records[-1].get("newRating") if records else None
                    result["cf"]["contests"] = [{"name": item.get("contestName"), "rank": item.get("rank"), "rating": item.get("newRating"), "delta": item.get("newRating", 0) - item.get("oldRating", 0), "time": item.get("ratingUpdateTimeSeconds"), "url": f"https://codeforces.com/contest/{item.get('contestId')}" if item.get("contestId") else "https://codeforces.com/"} for item in records[-30:]]
                except Exception:
                    LOG.warning("获取 CF 成员详情失败: %s", user["cf_handle"])
                if any(item["platform"] == "codeforces" for item in recent_ac):
                    try:
                        cf_submissions = await cf_request(session, "user.status", {"handle": user["cf_handle"], "from": 1, "count": 100}, cf_config)
                        for submission in cf_submissions:
                            problem = submission.get("problem") or {}
                            contest_id = problem.get("contestId")
                            problem_index = problem.get("index")
                            tags = problem.get("tags")
                            if contest_id and problem_index and isinstance(tags, list) and tags:
                                cf_tags[f"cf_{contest_id}{problem_index}"] = tags
                    except Exception:
                        LOG.warning("获取 CF 题目标签失败: %s", user["cf_handle"])
            if user["atcoder_handle"]:
                try:
                    async with session.get(f"https://atcoder.jp/users/{user['atcoder_handle']}/history/json") as response:
                        history = await response.json()
                    if history:
                        latest = history[-1]
                        result["atcoder"]["rating"] = latest.get("NewRating", latest.get("newRating"))
                        result["atcoder"]["contests"] = [{"name": item.get("ContestName", item.get("contestName")), "rank": item.get("Rank", item.get("rank")), "rating": item.get("NewRating", item.get("newRating")), "delta": (item.get("NewRating", item.get("newRating", 0)) or 0) - (item.get("OldRating", item.get("oldRating", 0)) or 0), "time": item.get("EndTime", item.get("endTime")), "url": f"https://atcoder.jp/contests/{item.get('ContestScreenName')}" if item.get("ContestScreenName") else "https://atcoder.jp/"} for item in history[-30:]]
                except Exception:
                    LOG.warning("获取 AtCoder 成员详情失败: %s", user["atcoder_handle"])
        for item in recent_ac:
            if item["platform"] != "codeforces":
                continue
            stored_tags = item.get("tags")
            if isinstance(stored_tags, str):
                stored_tags = [tag.strip() for tag in stored_tags.split(",") if tag.strip()]
            elif not isinstance(stored_tags, list):
                stored_tags = []
            item["tags"] = stored_tags or cf_tags.get(item["problem_id"], [])
        result["recent_ac"] = recent_ac
        return jsonify(result)
    finally:
        await db.close()


@api.route("/member/<qq_id>/permissions", methods=["PUT"])
@admin_required
async def api_update_member_permissions(qq_id):
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/stats", methods=["GET"])
@admin_required
async def api_stats():
    db = await get_db()
    try:
        qq_id = str(request.args.get("qq_id", "")).strip()
        if not qq_id:
            return jsonify({"error": "qq_id required"}), 400
        async with db.execute("SELECT * FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            user = await cursor.fetchone()
        if not user:
            return jsonify({"error": "user not found"}), 404
        async with db.execute("SELECT platform, problem_name, problem_rating, problem_url, submit_time FROM submissions WHERE user_qq_id=? ORDER BY submit_time DESC LIMIT 20", (qq_id,)) as cursor:
            recent = [dict(row) for row in await cursor.fetchall()]
        async with db.execute("SELECT platform, problem_rating, COUNT(*) count FROM submissions WHERE user_qq_id=? GROUP BY platform, problem_rating", (qq_id,)) as cursor:
            difficulty = [dict(row) for row in await cursor.fetchall()]
        return jsonify({"user": dict(user), "recent": recent, "difficulty": difficulty, "data_as_of": int(time.time())})
    finally:
        await db.close()


async def _attach_challenge_difficulty(result):
    """Describe the returned score using confirmed local metadata, without changing selection."""
    if not (result.get("success") and result.get("platform") == "atcoder"
            and isinstance(result.get("problem_id"), str) and result["problem_id"]):
        return
    # Providers may reuse result dictionaries. Never carry an old score's source
    # into a new recommendation that no longer matches the local model.
    for field in ("difficulty_source", "difficulty_raw", "difficulty_is_experimental"):
        result.pop(field, None)
    db = await get_db()
    try:
        await attach_difficulty_metadata(db, [result])
    finally:
        await db.close()


@api.route("/challenge/start", methods=["POST"])
@admin_required
async def api_challenge_start():
    data = await request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    provider = current_app.config.get("PLUGIN_CONFIG", {}).get("_challenge_provider")
    if not callable(provider):
        return jsonify({"success": False, "message": "挑战服务尚未就绪。"}), 503
    platform = _field(data, "platform", 32).lower()
    tag = _field(data, "tag", 100)
    difficulty = data.get("difficulty", data.get("rating"))
    owner = _field(data, "owner_qq_id", 32)
    weak_tag = bool(data.get("weak_tag"))
    if weak_tag and not tag and owner:
        weak_db = await get_db()
        try:
            async with weak_db.execute("SELECT platform,problem_id,tags,submit_time AS last_submit,1 AS attempts FROM submissions WHERE user_qq_id=?", (owner,)) as cursor:
                weak_rows = await cursor.fetchall()
            weak = _tag_rows_from_submissions(weak_rows)
            if weak:
                tag = weak[0]["tag"]
        finally:
            await weak_db.close()
    try:
        result = await provider(platform, tag, difficulty, owner_qq_id=owner)
    except TypeError:
        result = await provider(platform, tag, difficulty)
    result.setdefault("source", "weak_tag" if weak_tag and tag else "random")
    result.setdefault("weak_tag", tag if weak_tag else "")
    await _attach_challenge_difficulty(result)
    return jsonify(result), (200 if result.get("success") else 400)


@api.route("/challenge/list", methods=["GET"])
@admin_required
async def api_challenge_list():
    qq_id = str(request.args.get("qq_id", "")).strip()
    db = await get_db()
    try:
        query = "SELECT id,qq_id,platform,problem_id,problem_name,problem_rating,problem_url,tags,challenge_rating,time_limit_minutes,status,created_at,expires_at,completed_at FROM random_challenges"
        params = ()
        if qq_id:
            query += " WHERE qq_id=?"; params = (qq_id,)
        query += " ORDER BY id DESC LIMIT 100"
        async with db.execute(query, params) as cursor: rows = [dict(row) for row in await cursor.fetchall()]
        await attach_difficulty_metadata(db, rows)
        return jsonify(rows)
    finally:
        await db.close()


@api.route("/challenge/rating", methods=["POST"])
@admin_required
async def api_challenge_rating():
    data = await request.get_json() or {}; qq_id = str(data.get("qq_id", "")).strip()
    try: rating = max(800, min(3000, int(data.get("rating", 1000))))
    except (TypeError, ValueError): return jsonify({"success": False, "message": "Rating 必须是整数。"}), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        await require_active_user(db, qq_id)
        await db.execute("UPDATE users SET challenge_rating=? WHERE qq_id=?", (rating, qq_id)); await db.commit()
        return jsonify({"success": True, "rating": rating})
    finally: await db.close()


@api.route("/user", methods=["GET"])
@admin_required
async def api_get_user():
    db = await get_db()
    try:
        qq_id = str(request.args.get("qq_id", "")).strip()
        if not qq_id:
            return jsonify({"error": "qq_id required"}), 400
        await require_active_user(db, qq_id)
        async with db.execute("SELECT qq_id, name, real_name, cf_handle, luogu_id, nowcoder_id, atcoder_handle, cjlu_username, status, school FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            user = await cursor.fetchone()
        if not user:
            return jsonify({"error": "user not found"}), 404
        return jsonify(dict(user))
    finally:
        await db.close()


@api.route("/user", methods=["PUT"])
@admin_required
async def api_update_user():
    db = await get_db()
    try:
        data = await request.get_json() or {}
        qq_id = str(data.get("qq_id", "")).strip()
        if not _valid_qq(qq_id):
            return jsonify({"success": False, "message": "QQ号必须为4-12位数字。"}), 400
        values = [_field(data, key, 64 if key == "status" else 128) for key in ("name", "real_name", "cf_handle", "luogu_id", "nowcoder_id", "atcoder_handle", "cjlu_username", "status", "school")]
        if not values[0]: values[0] = values[2] or qq_id
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        await require_active_user(db, qq_id, allow_missing=False)
        async with db.execute("SELECT * FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            existing = await cursor.fetchone()
            if not existing: return jsonify({"success": False, "message": "用户不存在，请先注册。"}), 404
        if "real_name" not in data:
            values[1] = existing["real_name"]
        account_values = {
            field: values[index] if field in data else existing[field]
            for index, (_, field, _) in enumerate(_ACCOUNT_FIELDS, start=2)
        }
        changed_platforms = _changed_account_platforms(account_values, existing)
        confirmation_error = _admin_binding_confirmation(data, existing, changed_platforms)
        if confirmation_error:
            await db.rollback()
            for platform, _, _ in changed_platforms:
                await binding_service.audit(db, session.get("webui_qq_id") or "legacy-admin", qq_id, platform, "admin_binding_update", "binding_changed" if confirmation_error[1] == 409 else "confirmation_required")
            await db.commit()
            return confirmation_error
        values[2] = account_values["cf_handle"] or ""
        values[3] = account_values["luogu_id"] or ""
        values[4] = account_values["nowcoder_id"] or ""
        values[5] = account_values["atcoder_handle"] or ""
        values[6] = account_values["cjlu_username"] or ""
        await db.execute("UPDATE users SET name=?, real_name=?, cf_handle=?, luogu_id=?, nowcoder_id=?, atcoder_handle=?, cjlu_username=?, status=?, school=? WHERE qq_id=?", tuple(value or None for value in values) + (qq_id,))
        for platform, _, _ in changed_platforms:
            await _clear_platform_records(db, qq_id, platform)
            await binding_service.audit(db, session.get("webui_qq_id") or "legacy-admin", qq_id, platform, "admin_binding_update")
        await db.commit()
        sync_platforms = [platform for platform, _, has_account in changed_platforms if has_account]
        task_id = None
        message = "用户资料已更新。"
        if sync_platforms:
            submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_account_sync_submitter")
            task = submitter(qq_id, sync_platforms) if callable(submitter) else None
            if inspect.isawaitable(task):
                task = await task
            if task:
                task_id = task["id"]
                message += " 已清理旧做题记录，并创建对应平台的全量同步任务。"
            else:
                message += " 已清理旧做题记录，但全量同步任务未能创建，请稍后在任务页发起深度同步。"
        elif changed_platforms:
            message += " 已清理已解绑平台的做题记录。"
        return jsonify({"success": True, "message": message, "task_id": task_id}), (202 if task_id else 200)
    except sqlite3.IntegrityError as exc:
        await db.rollback()
        if "duplicate account binding" in str(exc):
            return jsonify({"success": False, "message": "该平台账号已绑定给其他成员。"}), 409
        LOG.error("[API Error] /user: %s", exc, exc_info=True)
        return jsonify({"success": False, "message": "保存账号失败。"}), 400
    except AccountLifecycleError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        LOG.exception("[API Error] /user")
        return jsonify({"success": False, "message": "服务器内部错误"}), 500
    finally:
        await db.close()


@api.route("/user/real-name", methods=["PUT"])
@admin_required
async def api_update_real_name():
    """只更新排行榜使用的真实姓名，避免覆盖其他用户资料。"""
    db = await get_db()
    try:
        data = await request.get_json(silent=True) or {}
        qq_id = str(data.get("qq_id", "")).strip()
        if not _valid_qq(qq_id):
            return jsonify({"success": False, "message": "QQ号必须为4-12位数字。"}), 400
        real_name = _field(data, "real_name", 128)
        async with db.execute("SELECT 1 FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            if not await cursor.fetchone():
                return jsonify({"success": False, "message": "用户不存在，请先注册。"}), 404
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        await require_active_user(db, qq_id)
        await db.execute("UPDATE users SET real_name=? WHERE qq_id=?", (real_name or None, qq_id))
        await db.commit()
        return jsonify({"success": True, "real_name": real_name or None})
    finally:
        await db.close()


@api.route("/workspace/items", methods=["GET", "POST"])
@admin_required
async def api_workspace_items():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/workspace/items/<int:item_id>", methods=["PATCH", "DELETE"])
@admin_required
async def api_workspace_item(item_id):
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


async def _save_problem_favorite(owner, platform, problem, data):
    if "note_md" in data:
        return jsonify({"success": False, "code": "feature_retired", "message": "笔记编辑已下线。"}), 410
    if not _valid_qq(owner) or type(data.get("is_favorite")) is not bool:
        return jsonify({"success": False, "message": "有效成员 QQ 和布尔 is_favorite 必填。"}), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity)
        await require_active_user(db, owner)
        favorite = int(data["is_favorite"])
        updated_at = int(time.time())
        if platform in {"codeforces", "luogu"}:
            id_filter, aliases = _problem_id_filter(platform, problem[:160])
            await db.execute(
                "UPDATE user_problem_state SET is_favorite=?,updated_at=? "
                "WHERE owner_qq_id=? AND platform=? AND " + id_filter,
                (favorite, updated_at, owner, platform, *aliases),
            )
        await db.execute(
            "INSERT INTO user_problem_state(owner_qq_id,platform,problem_id,is_favorite,updated_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(owner_qq_id,platform,problem_id) DO UPDATE SET "
            "is_favorite=excluded.is_favorite,updated_at=excluded.updated_at",
            (owner, platform[:24], problem[:160], favorite, updated_at),
        )
        await db.commit()
        return jsonify({"success": True})
    finally:
        await db.close()


async def _contest_rows(owner, contest):
    db = await get_db()
    try:
        async with db.execute(
            "SELECT owner_qq_id,contest_id,problem_id,verdict,rating,status,updated_at "
            "FROM contest_problem_reviews WHERE owner_qq_id=? AND contest_id=? ORDER BY problem_id", (owner, contest),
        ) as cursor:
            return jsonify([dict(row) for row in await cursor.fetchall()])
    finally:
        await db.close()


async def _save_contest_state(owner, data):
    if "note_md" in data:
        return jsonify({"success": False, "code": "feature_retired", "message": "赛事笔记编辑已下线。"}), 410
    contest, problem = _field(data, "contest_id", 80), _field(data, "problem_id", 160)
    if not _valid_qq(owner) or not contest or not problem:
        return jsonify({"success": False, "message": "成员 QQ、contest_id 和 problem_id 必填。"}), 400
    fields = {}
    if "status" in data:
        if data["status"] not in ("todo", "unsolved", "queued", "solved", "ignored", "reviewed"):
            return jsonify({"success": False, "message": "无效的赛事复盘状态。"}), 400
        fields["status"] = data["status"]
    if "verdict" in data:
        fields["verdict"] = _field(data, "verdict", 40)
    if "rating" in data:
        try:
            if isinstance(data["rating"], bool):
                raise ValueError()
            fields["rating"] = int(data["rating"]) if data["rating"] is not None else None
        except (TypeError, ValueError):
            return jsonify({"success": False, "message": "rating 必须为整数或 null。"}), 400
    if not fields:
        return jsonify({"success": False, "message": "请提供需要更新的状态或结果字段。"}), 400
    db = await get_db()
    try:
        columns = list(fields)
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity)
        await require_active_user(db, owner)
        await db.execute(
            "INSERT INTO contest_problem_reviews(owner_qq_id,contest_id,problem_id," + ",".join(columns) + ",updated_at) "
            "VALUES(" + ",".join("?" for _ in range(len(columns) + 4)) + ") "
            "ON CONFLICT(owner_qq_id,contest_id,problem_id) DO UPDATE SET " +
            ",".join(column + "=excluded." + column for column in columns) + ",updated_at=excluded.updated_at",
            [owner, contest, problem, *fields.values(), int(time.time())],
        )
        await db.commit()
        return jsonify({"success": True, **fields})
    finally:
        await db.close()


@api.route("/problems", methods=["GET"])
@admin_required
async def api_problems():
    db = await get_db()
    try:
        result = await listing_page(db, _field(request.args, "owner_qq_id", 32), {**request.args, "scope": "all"})
        await attach_classifications(db, result["items"], indexed=True)
        await attach_difficulty_metadata(db, result["items"])
        return jsonify(result)
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        await db.close()


def _problem_id_filter(platform, problem_id):
    case_insensitive = platform == "codeforces"
    if platform == "luogu":
        try:
            problem_id = luogu_problem_id(problem_id)
            case_insensitive = True
        except ValueError:
            pass  # Let unknown historical IDs follow the existing local lookup.
    aliases = problem_id_aliases(platform, problem_id)
    column = "problem_id COLLATE NOCASE" if case_insensitive else "problem_id"
    return column + " IN (" + ",".join("?" for _ in aliases) + ")", aliases


async def _problem_detail(platform, problem_id):
    """Read the saved statement without triggering a remote fetch."""
    db = await get_db()
    try:
        id_filter, aliases = _problem_id_filter(platform, problem_id)
        async with db.execute(
            "SELECT platform,problem_id,contest_id,problem_name,problem_rating,problem_url,tags,metadata_json,"
            "statement_html,statement_text,length(statement_pdf)>0 AS has_pdf,statement_language,samples,statement_fetched_at,last_fetch_status "
            "FROM crawler_problems WHERE platform=? AND " + id_filter +
            " ORDER BY (COALESCE(length(statement_html),0)>0 OR COALESCE(length(statement_text),0)>0 "
            "OR COALESCE(length(statement_pdf),0)>0) DESC,(problem_id=?) DESC,"
            "(problem_id=? COLLATE NOCASE) DESC,statement_fetched_at DESC,problem_id LIMIT 1",
            (platform, *aliases, problem_id, problem_id),
        ) as cursor:
            row = await cursor.fetchone()
        if row:
            detail = dict(row)
            detail["tags"] = json.loads(detail["tags"] or "[]")
            detail["samples"] = json.loads(detail["samples"] or "[]")
        else:
            # Older catalog/submission entries may not have a crawler row yet.
            async with db.execute(
                "SELECT problem_id,problem_name,problem_rating,problem_url,tags FROM ("
                "SELECT problem_id,problem_name,problem_rating,problem_url,tags,0 AS source,0 AS submit_time FROM recommendations "
                "WHERE platform=? AND " + id_filter + " UNION ALL "
                "SELECT problem_id,problem_name,problem_rating,problem_url,tags,1 AS source,submit_time FROM submissions "
                "WHERE platform=? AND " + id_filter + ") ORDER BY source,(problem_id=?) DESC,"
                "(problem_id=? COLLATE NOCASE) DESC,submit_time DESC,problem_id LIMIT 1",
                (platform, *aliases, platform, *aliases, problem_id, problem_id),
            ) as cursor:
                row = await cursor.fetchone()
            if not row:
                # The tracker also includes this account's attempts before the
                # problem is collected or solved. Admin detail uses the same owner.
                row = await attempt_problem_metadata(
                    db, str(session.get("webui_qq_id") or ""), platform, problem_id,
                )
            if not row:
                return jsonify({"success": False, "message": "题库中没有这道题目。"}), 404
            metadata = dict(row)
            detail = {
                **metadata, "platform": platform, "problem_id": metadata.get("problem_id", problem_id),
                "contest_id": metadata.get("contest_id"),
                "tags": [tag.strip() for tag in (metadata["tags"] or "").split(",") if tag.strip()],
                "statement_html": None, "statement_text": None, "statement_language": None,
                "samples": [], "statement_fetched_at": None, "last_fetch_status": "never",
            }
        try:
            native = json.loads(detail.pop("metadata_json", "{}"))
        except (ValueError, TypeError):
            native = {}
        if not isinstance(native, dict):
            native = {}
        if platform == "atcoder":
            provenance = difficulty_metadata(native)
            for key in ("difficulty_source", "difficulty_raw", "difficulty_is_experimental"):
                detail[key] = provenance.get(key)
        if platform == "luogu":
            await attach_classifications(db, [detail])
            detail["statement_markdown"] = native.get("luogu", {}).get("markdown")
            detail["native_limits"] = native.get("luogu", {}).get("limits")
        if platform == "nowcoder":
            metadata = native.get("nowcoder", {})
            detail["native_tags"] = metadata.get("native_tags", [])
            detail["native_limits"] = metadata.get("limits")
        has_pdf = bool(detail.pop("has_pdf", False))
        detail["statement_format"] = "pdf" if has_pdf else "html" if detail["statement_html"] else "text" if detail["statement_text"] else None
        detail["content_available"] = bool(has_pdf or detail["statement_html"] or detail["statement_text"])
        return jsonify(detail)
    finally:
        await db.close()


async def _problem_taxonomy():
    if request.args.get("platform", "luogu") != "luogu":
        return jsonify({"success": False, "message": "本接口仅提供洛谷原生分类字典。"}), 400
    db = await get_db()
    try:
        taxonomy = await load_taxonomy(db)
        return jsonify(taxonomy or {"platform": "luogu", "difficulties": [], "tags": [], "tag_types": [],
                                  "versions": {}, "updated_at": None, "stale": True})
    finally:
        await db.close()


@api.get("/problems/taxonomy")
@admin_required
async def api_problem_taxonomy():
    return await _problem_taxonomy()


@api.get("/me/problems/taxonomy")
@member_required
async def api_me_problem_taxonomy():
    return await _problem_taxonomy()


@api.get("/problems/<platform>/<problem_id>")
@admin_required
async def api_problem_detail(platform, problem_id):
    return await _problem_detail(platform, problem_id)


@api.get("/me/problems/<platform>/<problem_id>")
@member_required
async def api_me_problem_detail(platform, problem_id):
    return await _problem_detail(platform, problem_id)


async def _problem_pdf(platform, problem_id):
    db = await get_db()
    try:
        id_filter, aliases = _problem_id_filter(platform, problem_id)
        async with db.execute(
            "SELECT statement_pdf FROM crawler_problems WHERE platform=? AND " + id_filter +
            " AND length(statement_pdf)>0 ORDER BY (problem_id=?) DESC,"
            "(problem_id=? COLLATE NOCASE) DESC,statement_fetched_at DESC,problem_id LIMIT 1",
            (platform, *aliases, problem_id, problem_id),
        ) as cursor:
            row = await cursor.fetchone()
        if not row or not row["statement_pdf"]:
            return jsonify({"success": False, "message": "这道题目没有已保存的 PDF 题面。"}), 404
        raw = row["statement_pdf"]
        response = Response(raw, mimetype="application/pdf", headers={
            "Content-Disposition": 'inline; filename="statement.pdf"', "Cache-Control": "no-store",
        })
        await response.make_conditional(request, accept_ranges=True, complete_length=len(raw))
        return response
    finally:
        await db.close()


@api.get("/problems/<platform>/<problem_id>/statement.pdf")
@admin_required
async def api_problem_pdf(platform, problem_id):
    return await _problem_pdf(platform, problem_id)


@api.get("/me/problems/<platform>/<problem_id>/statement.pdf")
@member_required
async def api_me_problem_pdf(platform, problem_id):
    return await _problem_pdf(platform, problem_id)


@api.get("/admin/database")
@admin_required
async def api_database_status():
    db = await get_db()
    try:
        return jsonify(await problem_bank_status(db))
    finally:
        await db.close()


@api.get("/admin/database/problems")
@admin_required
async def api_database_problems():
    query_text = _field(request.args, "q", 160)
    platform = _field(request.args, "platform", 24)
    status = _field(request.args, "status", 16) or "all"
    if status not in {"all", "collected", "pending", "failed"}:
        return jsonify({"success": False, "message": "无效的题面采集状态。"}), 400
    try:
        page = max(1, int(request.args.get("page", 1)))
        page_size = max(1, min(100, int(request.args.get("page_size", 20))))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "分页参数必须为整数。"}), 400

    has_content = (
        "(COALESCE(statement_html,'')<>'' OR COALESCE(statement_text,'')<>'' "
        "OR COALESCE(length(statement_pdf),0)>0)"
    )
    conditions = []
    params = []
    if platform:
        conditions.append("platform=?")
        params.append(platform)
    if query_text:
        pattern = f"%{query_text}%"
        search = "problem_id LIKE ? OR problem_name LIKE ? OR contest_id LIKE ?"
        params.extend([pattern, pattern, pattern])
        nowcoder_id = re.fullmatch(r"NC([1-9][0-9]{0,8})", query_text, re.IGNORECASE)
        if nowcoder_id and platform in {"", "nowcoder"}:
            search += " OR (platform='nowcoder' AND problem_id=?)"
            params.append(nowcoder_id[1])
        conditions.append(f"({search})")
    if status == "collected":
        conditions.append(has_content)
    elif status == "pending":
        conditions.extend([f"NOT {has_content}", "last_fetch_status<>'failed'"])
    elif status == "failed":
        conditions.append("last_fetch_status='failed'")
    where = " WHERE " + " AND ".join(conditions) if conditions else ""

    db = await get_db()
    try:
        extra, native_params = await native_filter(db, request.args, platform)
        base = ("SELECT platform,problem_id,contest_id,problem_index,problem_name,problem_rating,"
                "problem_url,tags,statement_language,sample_count,last_fetch_status,"
                f"CASE WHEN {has_content} THEN 1 ELSE 0 END AS content_available,"
                "statement_fetched_at,created_at,updated_at FROM crawler_problems p"
                + (where or " WHERE 1=1") + extra)
        query, params = await listing_query(db, base, params + native_params, request.args, platform)
        async with db.execute("SELECT COUNT(*) FROM (" + query + ") filtered", params) as cursor:
            total = int((await cursor.fetchone())[0])
        page = min(page, max(1, (total + page_size - 1) // page_size))
        async with db.execute(query + NEWEST_ORDER + " LIMIT ? OFFSET ?", params + [page_size, (page - 1) * page_size]) as cursor:
            items = [dict(row) for row in await cursor.fetchall()]
        for item in items:
            try:
                item["tags"] = json.loads(item["tags"] or "[]")
            except (TypeError, ValueError):
                item["tags"] = []
            item["content_available"] = bool(item["content_available"])
        await attach_classifications(db, items, indexed=True)
        await attach_difficulty_metadata(db, items)
        return jsonify({"items": items, "total": total, "returned": len(items), "page": page, "page_size": page_size})
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        await db.close()


@api.post("/admin/database/init")
@admin_required
async def api_initialize_database():
    data = await request.get_json(silent=True)
    if data is not None and data != {}:
        return jsonify({"success": False, "code": "invalid_request", "message": "初始化不接受参数，使用服务器配置的数据库。"}), 400
    db = await connect_db(Path(current_app.config["DB_PATH"]))
    try:
        status = await problem_bank_status(db)
        return jsonify({"success": True, "message": "数据库初始化完成，已有数据已保留。", **status})
    finally:
        await db.close()


@api.route("/admin/problems/schedule", methods=["GET", "PUT"])
@admin_required
async def api_problem_schedule():
    manager = getattr(current_app, "task_manager", None)
    if manager is None:
        return jsonify({"success": False, "message": "题库调度服务未配置"}), 503
    db = await get_db()
    try:
        if request.method == "PUT":
            try:
                await problem_schedule.update(db, await request.get_json(silent=True))
            except ValueError as error:
                return jsonify({"success": False, "message": str(error)}), 400
            manager.wake_problem_schedule()
        return jsonify(await problem_schedule.snapshot(db, getattr(manager.sync_engine, "crawler_config", {})))
    finally:
        await db.close()


@api.post("/admin/problems/sync")
@admin_required
async def api_sync_problems():
    try:
        options = sync_options(await request.get_json(silent=True))
    except ValueError as error:
        return jsonify({"success": False, "code": "invalid_request", "message": str(error)}), 400
    submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_problem_sync_submitter")
    if not callable(submitter):
        return jsonify({"success": False, "code": "unavailable", "message": "题目采集服务未配置。"}), 503
    task = submitter(options)
    if task is None:
        return jsonify({"success": False, "code": "problem_sync_busy", "message": "已有题目采集任务，请等待完成或取消后重试。"}), 409
    return jsonify({"success": True, "status": "queued", "task": task}), 202


@api.route("/problems/<platform>/<problem_id>/state", methods=["PUT"])
@admin_required
async def api_problem_state(platform, problem_id):
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    return await _save_problem_favorite(_field(data, "owner_qq_id", 32), platform, problem_id, data)


@api.route("/submissions/attempts", methods=["GET", "POST"])
@admin_required
async def api_submission_attempts():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/reviews/drafts", methods=["GET", "POST"])
@admin_required
async def api_review_drafts():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/ui/preferences", methods=["GET", "PUT"])
@admin_required
async def api_ui_preferences():
    db = await get_db()
    try:
        async with db.execute("SELECT value FROM settings WHERE key='webui_preferences'") as cursor:
            row = await cursor.fetchone()
        try:
            stored = json.loads(row["value"]) if row else {}
            scale = float(stored.get("font_scale", 1))
            if not .8 <= scale <= 1.5:
                scale = 1.0
        except (TypeError, ValueError, AttributeError):
            scale = 1.0
        if request.method == "PUT":
            data = await request.get_json(silent=True)
            try:
                scale = float(data["font_scale"])
                if not .8 <= scale <= 1.5:
                    raise ValueError()
            except (TypeError, ValueError, KeyError):
                return jsonify({"success": False, "message": "font_scale 必须在 0.8–1.5 之间。"}), 400
            await db.execute("BEGIN IMMEDIATE")
            await require_web_actor(db, request.web_identity, roles={"admin", "root"})
            await db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('webui_preferences',?)", (json.dumps({"font_scale": scale}),))
            await db.commit()
        return jsonify({"font_scale": scale})
    finally:
        await db.close()


@api.route("/settings/contest-report", methods=["GET", "PUT"])
@admin_required
async def api_contest_report_settings():
    db = await get_db()
    try:
        if request.method == "GET":
            async with db.execute("SELECT value FROM settings WHERE key='contest_report_time'") as cursor:
                row = await cursor.fetchone()
            async with db.execute("SELECT value FROM settings WHERE key='notification_group_id'") as cursor:
                group = await cursor.fetchone()
            return jsonify({
                "time": row["value"] if row else "",
                "group_id": group["value"] if group else "",
            })
        data = await request.get_json(silent=True) or {}
        schedule_time = str(data.get("time", "") or "").strip()
        if schedule_time and not valid_contest_report_time(schedule_time):
            return jsonify({"success": False, "message": "时间格式应为 24 小时制 HH:MM，例如 08:30。"}), 400
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        await db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('contest_report_time',?)", (schedule_time,))
        await db.commit()
        updater = current_app.config.get("PLUGIN_CONFIG", {}).get("_contest_report_updater")
        if callable(updater):
            result = updater()
            if inspect.isawaitable(result):
                await result
        async with db.execute("SELECT value FROM settings WHERE key='notification_group_id'") as cursor:
            group = await cursor.fetchone()
        return jsonify({"time": schedule_time, "group_id": group["value"] if group else ""})
    finally:
        await db.close()


def _tag_rows_from_submissions(rows):
    from .training_logic import split_tags, tag_mastery
    return tag_mastery([{**dict(row), "tags": split_tags(row["tags"])} for row in rows])


@api.route("/training/weak-tags", methods=["GET"])
@admin_required
async def api_training_weak_tags():
    owner = _field(request.args, "owner_qq_id", 32)
    platform = _field(request.args, "platform", 24)
    try:
        limit = max(1, min(30, int(request.args.get("limit", 8))))
    except (TypeError, ValueError):
        limit = 8
    if not owner:
        return jsonify({"tags": [], "generated_at": int(time.time())})
    db = await get_db()
    try:
        query = "SELECT s.platform,s.problem_id,s.tags,s.submit_time AS last_submit,COUNT(a.id) AS attempts FROM submissions s LEFT JOIN submission_attempts a ON a.owner_qq_id=s.user_qq_id AND a.platform=s.platform AND a.problem_id=s.problem_id WHERE s.user_qq_id=?"
        params = [owner]
        if platform:
            query += " AND s.platform=?"
            params.append(platform)
        query += " GROUP BY s.platform,s.problem_id,s.tags,s.submit_time"
        async with db.execute(query, tuple(params)) as cursor:
            rows = await cursor.fetchall()
        tags = _tag_rows_from_submissions(rows)[:limit]
        async with db.execute("SELECT platform,problem_id,mistakes FROM review_states WHERE owner_qq_id=?", (owner,)) as cursor:
            reviews = await cursor.fetchall()
        async with db.execute("SELECT platform,problem_id,tags FROM submissions WHERE user_qq_id=?", (owner,)) as cursor:
            problem_tags = {(row["platform"], row["problem_id"]): row["tags"] for row in await cursor.fetchall()}
        mistake_by_tag = {}
        from .training_logic import split_tags
        for review in reviews:
            problem_tag_value = problem_tags.get((review["platform"], review["problem_id"]))
            for item in split_tags(problem_tag_value):
                key = item.casefold()
                if key in {entry["tag"].casefold() for entry in tags}:
                    mistake_by_tag[key] = mistake_by_tag.get(key, 0) + int(review["mistakes"] or 0)
        for item in tags:
            item["review_mistakes"] = mistake_by_tag.get(item["tag"].casefold(), 0)
            if item["review_mistakes"]:
                item["mastery"] = round(max(0.0, item["mastery"] - min(0.35, item["review_mistakes"] * 0.05)), 3)
        tags.sort(key=lambda item: (item["mastery"], -item["review_mistakes"], -item["solved"]))
        return jsonify({"tags": tags, "generated_at": int(time.time())})
    finally:
        await db.close()


@api.route("/review/queue", methods=["GET"])
@admin_required
async def api_review_queue():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/review/feedback", methods=["POST"])
@admin_required
async def api_review_feedback():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410
@api.route("/training/summary", methods=["GET"])
@admin_required
async def api_training_summary():
    owner = _field(request.args, "owner_qq_id", 32)
    db = await get_db()
    try:
        async with db.execute("SELECT DISTINCT date(submit_time,'unixepoch','localtime') AS day FROM submissions WHERE user_qq_id=? AND submit_time>0 ORDER BY day DESC LIMIT 365", (owner,)) as cursor:
            days = [row["day"] for row in await cursor.fetchall()]
        day_set = set(days); streak = 0; day = time.localtime()
        while time.strftime("%Y-%m-%d", day) in day_set:
            streak += 1
            day = time.localtime(time.mktime(day) - 86400)
        return jsonify({"streak_days": streak, "active_days": len(days), "days": days[:90]})
    finally:
        await db.close()


@api.route("/submissions/analytics", methods=["GET"])
@admin_required
async def api_submission_analytics():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/contest/reviews", methods=["GET", "PUT"])
@admin_required
async def api_contest_problem_reviews():
    if request.method == "GET":
        return await _contest_rows(_field(request.args, "owner_qq_id", 32), _field(request.args, "contest_id", 80))
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    return await _save_contest_state(_field(data, "owner_qq_id", 32), data)


@api.route("/study-plan", methods=["GET", "POST", "PATCH", "DELETE"])
@admin_required
async def api_study_plan():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


def _me_qq_id():
    identity = getattr(request, "web_identity", None) or {}
    return str(identity.get("qq_id") or "")


@api.route("/me/profile", methods=["GET", "PUT"])
@member_required
async def api_me_profile():
    qq_id = _me_qq_id()
    if not qq_id:
        return jsonify({"success": False, "message": "当前会话没有成员 QQ 绑定。"}), 403
    db = await get_db()
    try:
        if request.method == "PUT":
            data = await request.get_json(silent=True) or {}
            if not isinstance(data, dict):
                return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
            name = _field(data, "name", 100)
            if not name:
                return jsonify({"success": False, "message": "昵称不能为空。"}), 400
            await db.execute("BEGIN IMMEDIATE")
            await require_web_actor(db, request.web_identity)
            await db.execute("UPDATE users SET name=? WHERE qq_id=?", (name, qq_id))
            await db.commit()
        async with db.execute(
        "SELECT name,status,cf_handle,luogu_id,nowcoder_id,atcoder_handle,cjlu_username,challenge_rating,avatar_url "
            "FROM users WHERE qq_id=?", (qq_id,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return jsonify({"success": False, "message": "成员资料不存在。"}), 404
        async with db.execute("SELECT platform,COUNT(*) AS count FROM submissions WHERE user_qq_id=? GROUP BY platform", (qq_id,)) as cursor:
            platform_counts = {item["platform"]: item["count"] for item in await cursor.fetchall()}
        async with db.execute(
            "SELECT platform,problem_id,problem_name,problem_rating,problem_url,tags,submit_time "
            "FROM submissions WHERE user_qq_id=? ORDER BY submit_time DESC,id DESC LIMIT 20", (qq_id,)
        ) as cursor:
            recent_ac = [dict(item) for item in await cursor.fetchall()]
        await attach_difficulty_metadata(db, recent_ac)
        async with db.execute("SELECT COUNT(*) AS count FROM submissions WHERE user_qq_id=?", (qq_id,)) as cursor:
            total = (await cursor.fetchone())["count"]
        return jsonify({
            "user": dict(row),
            "platform_counts": platform_counts,
            "total_count": total,
            "recent_ac": recent_ac,
            "bindings": await binding_service.bindings_summary(db, qq_id),
        })
    finally:
        await db.close()


_LUOGU_LEVELS = {
    "入门": 1,
    "普及-": 2,
    "普及/提高-": 3,
    "普及+/提高": 4,
    "提高+/省选-": 5,
    "省选/NOI-": 6,
    "NOI/NOI+/CTSC": 7,
}


def _difficulty_level(rating):
    """把数字分值或洛谷中文难度统一换算成 0-7 等级，便于比较。"""
    if not rating:
        return 0
    text = str(rating).strip().replace("−", "-").replace("—", "-")
    if text in _LUOGU_LEVELS:
        return _LUOGU_LEVELS[text]
    try:
        value = int(float(text))
    except (TypeError, ValueError):
        return 0
    if value <= 0:
        return 0
    if value < 1000:
        return 1
    if value < 1300:
        return 2
    if value < 1600:
        return 3
    if value < 1900:
        return 4
    if value < 2200:
        return 5
    if value < 2500:
        return 6
    return 7


@api.route("/me/rating", methods=["GET"])
@member_required
async def api_me_rating():
    """读取当前成员某平台的真实 Rating（CF / AtCoder），带 30 分钟缓存。"""
    qq_id = _me_qq_id()
    if not qq_id:
        return jsonify({"success": False, "message": "当前会话没有成员 QQ 绑定。"}), 403
    canonical, field, _ = binding_service.platform_spec(
        (request.args.get("platform") or "").strip() or "codeforces"
    )
    db = await get_db()
    try:
        async with db.execute(f"SELECT {field} FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            row = await cursor.fetchone()
        account = (row[field] or "").strip() if row else ""
        force = (request.args.get("refresh") or "") in {"1", "true", "yes"}
        data = await rating_service.fetch_rating(db, qq_id, canonical, account, force=force)
        if data is None:
            return jsonify({
                "success": True,
                "platform": canonical,
                "supported": canonical in {"codeforces", "atcoder"},
                "rating": None,
                "max_rating": None,
                "rank": "",
            })
        return jsonify({"success": True, "platform": canonical, "supported": True, **data})
    finally:
        await db.close()


@api.route("/me/heatmap", methods=["GET"])
@member_required
async def api_me_heatmap():
    """按天聚合某平台的 AC 记录，供个人中心「做题墙」使用。"""
    qq_id = _me_qq_id()
    if not qq_id:
        return jsonify({"success": False, "message": "当前会话没有成员 QQ 绑定。"}), 403
    platform = (request.args.get("platform") or "").strip().lower()
    if platform not in {"codeforces", "luogu", "atcoder", "nowcoder", "cjlu"}:
        return jsonify({"success": False, "message": "未知的平台。"}), 400
    try:
        months = int(request.args.get("months") or 12)
    except (TypeError, ValueError):
        months = 12
    months = max(1, min(months, 24))
    db = await get_db()
    try:
        now = int(time.time())
        since = now - months * 32 * 86400
        async with db.execute(
            "SELECT substr(datetime(submit_time, 'unixepoch', '+8 hours'), 1, 10) AS day,"
            " COUNT(*) AS count, COALESCE(NULLIF(TRIM(problem_rating), ''), '') AS rating"
            " FROM submissions"
            " WHERE user_qq_id=? AND platform=? AND submit_time>=?"
            " GROUP BY day, rating ORDER BY day",
            (qq_id, platform, since),
        ) as cursor:
            rows = await cursor.fetchall()
        days = {}
        for row in rows:
            day = row["day"]
            if not day:
                continue
            entry = days.setdefault(day, {"count": 0, "max_rating": ""})
            entry["count"] += row["count"]
            rating = row["rating"] or ""
            # 难度可能是数字（CF/AtCoder）或中文标签（洛谷），按等级取最高的那个。
            if _difficulty_level(rating) > _difficulty_level(entry["max_rating"]):
                entry["max_rating"] = rating
        async with db.execute(
            "SELECT COUNT(*) AS count FROM submissions"
            " WHERE user_qq_id=? AND platform=? AND submit_time<=0",
            (qq_id, platform),
        ) as cursor:
            undated = (await cursor.fetchone())["count"]
        async with db.execute(
            "SELECT COALESCE(NULLIF(TRIM(problem_rating), ''), '') AS rating, COUNT(*) AS count"
            " FROM submissions WHERE user_qq_id=? AND platform=?"
            " GROUP BY rating ORDER BY count DESC",
            (qq_id, platform),
        ) as cursor:
            difficulty = {row["rating"]: row["count"] for row in await cursor.fetchall()}
        return jsonify({
            "platform": platform,
            "months": months,
            "server_time": now,
            "total": sum(item["count"] for item in days.values()),
            "undated": undated,
            "difficulty": difficulty,
            "days": days,
        })
    finally:
        await db.close()


@api.route("/me/avatar", methods=["POST", "DELETE"])
@member_required
async def api_me_avatar():
    qq_id = _me_qq_id()
    upload_dir = Path(current_app.config["AVATAR_UPLOAD_DIR"])
    db = await get_db()
    new_path = None
    try:
        async with db.execute("SELECT avatar_url FROM users WHERE qq_id=?", (qq_id,)) as cursor:
            user = await cursor.fetchone()
        if not user:
            return jsonify({"success": False, "message": "成员资料不存在。"}), 404
        old_file = _managed_avatar_file(user["avatar_url"])
        if request.method == "DELETE":
            await db.execute("BEGIN IMMEDIATE")
            await require_web_actor(db, request.web_identity)
            await db.execute("UPDATE users SET avatar_url=NULL WHERE qq_id=?", (qq_id,))
            await db.commit()
            _remove_avatar_file(upload_dir, old_file)
            return jsonify({"success": True, "avatar_url": None})

        files = await request.files
        upload = files.get("avatar")
        if upload is None:
            return jsonify({"success": False, "message": "请选择头像图片。"}), 400
        contents = upload.stream.read(2 * 1024 * 1024 + 1)
        if not contents:
            return jsonify({"success": False, "message": "头像文件为空。"}), 400
        if len(contents) > 2 * 1024 * 1024:
            return jsonify({"success": False, "message": "头像图片不能超过 2 MB。"}), 413
        extension = _avatar_format(contents)
        if not extension:
            return jsonify({"success": False, "message": "请上传有效图片，最长边不超过 4096 像素且总像素数不超过 1600 万。"}), 400
        upload_dir.mkdir(parents=True, exist_ok=True)
        filename = secrets.token_hex(16) + "." + extension
        new_path = upload_dir / filename
        new_path.write_bytes(contents)
        avatar_url = "/uploads/avatars/" + filename
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity)
        await db.execute("UPDATE users SET avatar_url=? WHERE qq_id=?", (avatar_url, qq_id))
        await db.commit()
        new_path = None
        _remove_avatar_file(upload_dir, old_file)
        return jsonify({"success": True, "avatar_url": avatar_url})
    except Exception:
        if new_path is not None:
            new_path.unlink(missing_ok=True)
        raise
    finally:
        await db.close()


@api.route("/me/leaderboard", methods=["GET"])
@member_required
async def api_me_leaderboard():
    db = await get_db()
    try:
        days, page, page_size, sort_key, _, platforms = _leaderboard_options(request.args)
        rows, total = await _fetch_leaderboard(db, days, page, page_size, sort_key, "", platforms)
        async with db.execute("SELECT qq_id,name FROM users") as cursor:
            names = {row["qq_id"]: row["name"] for row in await cursor.fetchall()}
        public_rows = [{
            "name": names.get(row["qq_id"], "未命名"),
            "total_count": row["total_count"],
            "cf_count": row["cf_count"],
            "luogu_count": row["luogu_count"],
            "nowcoder_count": row["nowcoder_count"],
            "atcoder_count": row["atcoder_count"],
            "cjlu_count": row["cjlu_count"],
        } for row in rows]
        return jsonify({"rows": public_rows, "total": total, "page": page, "page_size": page_size, "days": days})
    finally:
        await db.close()


@api.route("/me/training/challenges", methods=["GET"])
@member_required
async def api_me_training_challenges():
    qq_id = _me_qq_id()
    if not qq_id:
        return jsonify({"success": False, "message": "当前会话没有成员 QQ 绑定。"}), 403
    db = await get_db()
    try:
        async with db.execute(
            "SELECT id,platform,problem_id,problem_name,problem_rating,problem_url,tags,challenge_rating,time_limit_minutes,status,created_at,expires_at,completed_at "
            "FROM random_challenges WHERE qq_id=? ORDER BY id DESC LIMIT 100", (qq_id,)
        ) as cursor:
            rows = [dict(row) for row in await cursor.fetchall()]
        await attach_difficulty_metadata(db, rows)
        return jsonify(rows)
    finally:
        await db.close()


@api.route("/me/challenge/start", methods=["POST"])
@member_required
async def api_me_challenge_start():
    qq_id = _me_qq_id()
    if not qq_id:
        return jsonify({"success": False, "message": "当前会话没有成员 QQ 绑定。"}), 403
    data = await request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    provider = current_app.config.get("PLUGIN_CONFIG", {}).get("_challenge_provider")
    if not callable(provider):
        return jsonify({"success": False, "message": "挑战服务尚未就绪。"}), 503
    platform = _field(data, "platform", 32).lower()
    tag = _field(data, "tag", 100)
    difficulty = data.get("difficulty", data.get("rating"))
    weak_tag = bool(data.get("weak_tag"))
    if weak_tag and not tag:
        weak_db = await get_db()
        try:
            async with weak_db.execute(
                "SELECT platform,problem_id,tags,submit_time AS last_submit,1 AS attempts FROM submissions WHERE user_qq_id=?",
                (qq_id,),
            ) as cursor:
                weak_rows = await cursor.fetchall()
            weak = _tag_rows_from_submissions(weak_rows)
            if weak:
                tag = weak[0]["tag"]
        finally:
            await weak_db.close()
    try:
        result = await provider(platform, tag, difficulty, owner_qq_id=qq_id)
    except TypeError:
        result = await provider(platform, tag, difficulty)
    result.setdefault("source", "weak_tag" if weak_tag and tag else "random")
    result.setdefault("weak_tag", tag if weak_tag else "")
    await _attach_challenge_difficulty(result)
    return jsonify(result), (200 if result.get("success") else 400)


@api.route("/me/challenge/rating", methods=["PUT"])
@member_required
async def api_me_challenge_rating():
    qq_id = _me_qq_id()
    data = await request.get_json(silent=True) or {}
    try:
        rating = max(800, min(3000, int(data.get("rating", 1000))))
    except (AttributeError, TypeError, ValueError):
        return jsonify({"success": False, "message": "Rating 必须是整数。"}), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity)
        await require_active_user(db, qq_id)
        await db.execute("UPDATE users SET challenge_rating=? WHERE qq_id=?", (rating, qq_id))
        await db.commit()
        return jsonify({"success": True, "rating": rating})
    finally:
        await db.close()


@api.route("/me/training/summary", methods=["GET"])
@member_required
async def api_me_training_summary():
    qq_id = _me_qq_id()
    db = await get_db()
    try:
        async with db.execute("SELECT DISTINCT date(submit_time,'unixepoch','localtime') AS day FROM submissions WHERE user_qq_id=? AND submit_time>0 ORDER BY day DESC LIMIT 365", (qq_id,)) as cursor:
            days = [row["day"] for row in await cursor.fetchall()]
        day_set = set(days)
        streak = 0
        day = time.localtime()
        while time.strftime("%Y-%m-%d", day) in day_set:
            streak += 1
            day = time.localtime(time.mktime(day) - 86400)
        return jsonify({"streak_days": streak, "active_days": len(days), "days": days[:90]})
    finally:
        await db.close()


@api.route("/me/problems", methods=["GET"])
@member_required
async def api_me_problems():
    db = await get_db()
    try:
        result = await listing_page(db, _me_qq_id(), request.args)
        await attach_classifications(db, result["items"], indexed=True)
        await attach_difficulty_metadata(db, result["items"])
        return jsonify(result)
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        await db.close()


@api.route("/me/problems/tags", methods=["GET"])
@member_required
async def api_me_problem_tags():
    platform = _field(request.args, "platform", 24)
    if platform and platform not in {"codeforces", "atcoder", "luogu", "nowcoder", "cjlu"}:
        return jsonify({"success": False, "message": "无效的题目平台。"}), 400
    db = await get_db()
    try:
        # A sync commit between these reads must not pair old tags with a new version.
        await db.execute("BEGIN")
        owner = _me_qq_id()
        tags = await listing_tags(db, owner, platform)
        version = await listing_version(db, owner)
        return jsonify({"tags": tags, "tags_version": version})
    finally:
        await db.close()


@api.route("/me/problems/tracker", methods=["GET"])
@member_required
async def api_me_problem_tracker():
    try:
        options = tracker_options(request.args)
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    db = await get_db()
    try:
        return jsonify(await contest_tracker(db, _me_qq_id(), options))
    finally:
        await db.close()


@api.route("/me/problems/<platform>/<problem_id>/state", methods=["PUT"])
@member_required
async def api_me_problem_state(platform, problem_id):
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    return await _save_problem_favorite(_me_qq_id(), platform, problem_id, data)


@api.route("/me/submissions/attempts", methods=["GET"])
@member_required
async def api_me_submission_attempts():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/submissions/analytics", methods=["GET"])
@member_required
async def api_me_submission_analytics():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/reviews/weak-tags", methods=["GET"])
@member_required
async def api_me_review_weak_tags():
    qq_id = _me_qq_id()
    platform = _field(request.args, "platform", 24)
    try:
        limit = max(1, min(30, int(request.args.get("limit", 8))))
    except (TypeError, ValueError):
        limit = 8
    db = await get_db()
    try:
        query = "SELECT s.platform,s.problem_id,s.tags,s.submit_time AS last_submit,COUNT(a.id) AS attempts FROM submissions s LEFT JOIN submission_attempts a ON a.owner_qq_id=s.user_qq_id AND a.platform=s.platform AND a.problem_id=s.problem_id WHERE s.user_qq_id=?"
        params = [qq_id]
        if platform:
            query += " AND s.platform=?"
            params.append(platform)
        query += " GROUP BY s.platform,s.problem_id,s.tags,s.submit_time"
        async with db.execute(query, tuple(params)) as cursor:
            tags = _tag_rows_from_submissions(await cursor.fetchall())[:limit]
        async with db.execute("SELECT platform,problem_id,mistakes FROM review_states WHERE owner_qq_id=?", (qq_id,)) as cursor:
            reviews = await cursor.fetchall()
        async with db.execute("SELECT platform,problem_id,tags FROM submissions WHERE user_qq_id=?", (qq_id,)) as cursor:
            problem_tags = {(row["platform"], row["problem_id"]): row["tags"] for row in await cursor.fetchall()}
        from .training_logic import split_tags
        selected = {entry["tag"].casefold() for entry in tags}
        mistakes_by_tag = {}
        for review in reviews:
            for value in split_tags(problem_tags.get((review["platform"], review["problem_id"]))):
                key = value.casefold()
                if key in selected:
                    mistakes_by_tag[key] = mistakes_by_tag.get(key, 0) + int(review["mistakes"] or 0)
        for item in tags:
            item["review_mistakes"] = mistakes_by_tag.get(item["tag"].casefold(), 0)
            if item["review_mistakes"]:
                item["mastery"] = round(max(0.0, item["mastery"] - min(0.35, item["review_mistakes"] * 0.05)), 3)
        tags.sort(key=lambda item: (item["mastery"], -item["review_mistakes"], -item["solved"]))
        return jsonify({"tags": tags, "generated_at": int(time.time())})
    finally:
        await db.close()


@api.route("/me/reviews", methods=["GET"])
@member_required
async def api_me_reviews():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/reviews/feedback", methods=["POST"])
@member_required
async def api_me_review_feedback():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/workspace/items", methods=["GET", "POST"])
@member_required
async def api_me_workspace_items():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/workspace/items/<int:item_id>", methods=["PATCH", "DELETE"])
@member_required
async def api_me_workspace_item(item_id):
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/study-plan", methods=["GET", "POST", "PATCH", "DELETE"])
@member_required
async def api_me_study_plan():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


@api.route("/me/contest/reviews", methods=["GET", "PUT"])
@member_required
async def api_me_contest_reviews():
    if request.method == "GET":
        return await _contest_rows(_me_qq_id(), _field(request.args, "contest_id", 80))
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "请求数据格式错误。"}), 400
    return await _save_contest_state(_me_qq_id(), data)


@api.route("/me/reviews/drafts", methods=["GET", "POST"])
@member_required
async def api_me_review_drafts():
    return jsonify({"success": False, "code": "feature_retired", "message": "该 Web 功能已下线，历史资料保留存档。"}), 410


_LEADERBOARD_SORT_COLUMNS = {
    "total_count": "total_count",
    "cf_count": "cf_count",
    "luogu_count": "luogu_count",
    "nowcoder_count": "nowcoder_count",
    "atcoder_count": "atcoder_count",
    "cjlu_count": "cjlu_count",
}
_LEADERBOARD_PLATFORMS = (
    "codeforces",
    "luogu",
    "nowcoder",
    "atcoder",
    "cjlu",
)


def _leaderboard_options(args):
    raw_days = str(args.get("days", "7")).strip().lower()
    if raw_days in {"all", "0", ""}:
        days = None
    else:
        try:
            days = max(1, min(3650, int(raw_days)))
        except (TypeError, ValueError):
            days = 7
    try:
        page = max(1, int(args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = max(5, min(100, int(args.get("page_size", 20))))
    except (TypeError, ValueError):
        page_size = 20
    sort_key = str(args.get("sort", "total_count")).strip()
    if sort_key not in _LEADERBOARD_SORT_COLUMNS:
        sort_key = "total_count"
    search = str(args.get("search", "")).strip()[:80]
    raw_platforms = str(args.get("platforms", "")).strip().lower()
    selected_platforms = tuple(platform for platform in _LEADERBOARD_PLATFORMS if platform in raw_platforms.split(","))
    if not selected_platforms:
        selected_platforms = _LEADERBOARD_PLATFORMS
    return days, page, page_size, sort_key, search, selected_platforms


def _leaderboard_user_filter(search):
    if not search:
        return " WHERE u.account_state='active'", []
    pattern = f"%{search.lower()}%"
    return (
        " WHERE u.account_state='active' AND (lower(COALESCE(NULLIF(u.cf_handle, ''), u.name, u.qq_id)) LIKE ?"
        " OR lower(COALESCE(u.real_name, '')) LIKE ?"
        " OR lower(COALESCE(u.school, '')) LIKE ?"
        " OR u.qq_id LIKE ?)",
        [pattern, pattern, pattern, pattern],
    )


async def _fetch_leaderboard(db, days, page, page_size, sort_key, search, platforms, paginate=True, start_time=None, end_time=None):
    cutoff = start_time if start_time is not None else int(time.time()) - days * 24 * 60 * 60 if days is not None else None
    time_sql = " AND s.submit_time >= ?" if cutoff is not None else ""
    time_values = [cutoff] if cutoff is not None else []
    if end_time is not None:
        time_sql += " AND s.submit_time < ?"
        time_values.append(end_time)
    select_params = []
    platform_counts = []
    for platform, alias in (
        ("codeforces", "cf_count"),
        ("luogu", "luogu_count"),
        ("nowcoder", "nowcoder_count"),
        ("atcoder", "atcoder_count"),
        ("cjlu", "cjlu_count"),
    ):
        platform_counts.append(
            f"COUNT(DISTINCT CASE WHEN s.platform = '{platform}'{time_sql} THEN s.problem_id END) AS {alias}"
        )
        select_params.extend(time_values)
    platform_sql = ", ".join(f"'{platform}'" for platform in platforms)
    total_sql = f"COUNT(DISTINCT CASE WHEN s.platform IN ({platform_sql})" + time_sql + " THEN s.platform || ':' || s.problem_id END) AS total_count"
    select_params.extend(time_values)
    where_sql, where_params = _leaderboard_user_filter(search)
    query = (
        "SELECT u.qq_id, COALESCE(NULLIF(u.cf_handle, ''), u.name, u.qq_id) AS name, "
        "u.real_name, u.status, u.school, u.avatar_url, "
        + ", ".join(platform_counts)
        + ", "
        + total_sql
        + " FROM users u LEFT JOIN submissions s ON u.qq_id = s.user_qq_id"
        + where_sql
        + " GROUP BY u.qq_id, u.name, u.cf_handle, u.real_name, u.status, u.school, u.avatar_url"
        + f" ORDER BY {_LEADERBOARD_SORT_COLUMNS[sort_key]} DESC, name ASC, u.qq_id ASC"
    )
    params = select_params + where_params
    if paginate:
        query += " LIMIT ? OFFSET ?"
        params.extend([page_size, (page - 1) * page_size])
    async with db.execute(query, tuple(params)) as cursor:
        rows = [dict(row) for row in await cursor.fetchall()]

    count_query = "SELECT COUNT(*) FROM users u" + where_sql
    async with db.execute(count_query, tuple(where_params)) as cursor:
        total = int((await cursor.fetchone())[0])
    return rows, total


@api.route("/leaderboard", methods=["GET"])
@admin_required
async def api_get_leaderboard():
    db = await get_db()
    try:
        days, page, page_size, sort_key, search, platforms = _leaderboard_options(request.args)
        rows, total = await _fetch_leaderboard(db, days, page, page_size, sort_key, search, platforms)
        return jsonify({
            "rows": rows,
            "total": total,
            "page": page,
            "page_size": page_size,
            "days": days,
            "sort": sort_key,
            "search": search,
            "platforms": list(platforms),
        })
    except Exception as e:
        LOG.error(f"[API Error] /leaderboard: {e}", exc_info=True)
        return jsonify({"rows": [], "total": 0, "message": "排行榜查询失败。"}), 500
    finally:
        await db.close()


@api.route("/leaderboard/export", methods=["GET"])
@admin_required
async def api_export_leaderboard():
    db = await get_db()
    try:
        days, _, _, sort_key, search, platforms = _leaderboard_options(request.args)
        rows, _ = await _fetch_leaderboard(db, days, 1, 0, sort_key, search, platforms, paginate=False)
        import csv
        from io import StringIO

        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["排名", "成员昵称", "真实姓名", "Codeforces", "洛谷", "牛客", "AtCoder", "校OJ", "总题数", "身份", "学校", "QQ号"])
        for index, row in enumerate(rows, 1):
            writer.writerow([
                index,
                row.get("name") or "未命名",
                row.get("real_name") or "—",
                row.get("cf_count") or 0,
                row.get("luogu_count") or 0,
                row.get("nowcoder_count") or 0,
                row.get("atcoder_count") or 0,
                row.get("cjlu_count") or 0,
                row.get("total_count") or 0,
                row.get("status") or "—",
                row.get("school") or "—",
                row.get("qq_id") or "",
            ])
        label = "all" if days is None else f"{days}d"
        response = Response(output.getvalue().encode("utf-8-sig"), content_type="text/csv; charset=utf-8")
        response.headers["Content-Disposition"] = f'attachment; filename="acm_leaderboard_{label}.csv"'
        return response
    finally:
        await db.close()


async def _member_binding_operation(platform, action):
    db = await get_db()
    qq_id = _me_qq_id()
    try:
        data = await request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"success": False, "message": "请求必须是 JSON 对象。"}), 400
        canonical, _, _ = binding_service.platform_spec(platform)
        if action == "verification":
            result = await binding_service.create_verification(db, qq_id, canonical, data, identity=request.web_identity)
        elif action == "confirm":
            result = await binding_service.confirm_verification(db, qq_id, canonical, data, identity=request.web_identity)
        elif action == "unbind":
            result = await binding_service.unbind(db, qq_id, canonical, data, identity=request.web_identity)
        else:
            await binding_service.reserve(db, qq_id, canonical, "sync", identity=request.web_identity)
            account, _ = await binding_service.snapshot(db, qq_id, canonical)
            if not account:
                raise binding_service.BindingError("请先绑定平台账号。", "not_bound", 400)
            result = {"success": True, "message": ""}
        if action in {"confirm", "sync"}:
            sync_identity = await binding_service.snapshot(db, qq_id, canonical)
            submitter = current_app.config.get("PLUGIN_CONFIG", {}).get("_account_sync_submitter")
            try:
                task = submitter(qq_id, [canonical]) if callable(submitter) else None
                if inspect.isawaitable(task):
                    task = await task
            except Exception:
                LOG.exception("绑定已保存，但同步调度失败")
                task = None
            if not task:
                await binding_service.mark_dispatch_failure(db, qq_id, canonical, sync_identity)
            result.update(task_id=task["id"] if task else None, sync_status="queued" if task else "failed")
            result["message"] = result.get("message", "") + ("同步已排队。" if task else "同步未能排队，可稍后重试；已保存的绑定与数据保持有效。")
        return jsonify(result), (202 if result.get("task_id") else 200)
    except binding_service.BindingError as error:
        await db.rollback()
        await binding_service.audit(db, qq_id, qq_id, str(platform)[:24], action, error.code)
        await db.commit()
        return jsonify({"success": False, "code": error.code, "message": str(error)}), error.status
    except (aiohttp.ClientError, TimeoutError, binding_service.CFUnavailable):
        await db.rollback()
        return jsonify({"success": False, "code": "upstream_unavailable", "message": "平台资料暂时不可用，请稍后重试。"}), 503
    except sqlite3.IntegrityError:
        await db.rollback()
        return jsonify({"success": False, "code": "account_occupied", "message": "该 OJ 账号已被占用，请刷新后重新验证。"}), 409
    finally:
        await db.close()


@api.post("/me/bindings/<platform>/verification")
@member_required
async def api_me_binding_verification(platform):
    return await _member_binding_operation(platform, "verification")


@api.post("/me/bindings/<platform>/confirm")
@member_required
async def api_me_binding_confirm(platform):
    return await _member_binding_operation(platform, "confirm")


@api.delete("/me/bindings/<platform>")
@member_required
async def api_me_binding_delete(platform):
    return await _member_binding_operation(platform, "unbind")


@api.post("/me/bindings/<platform>/sync")
@member_required
async def api_me_binding_sync(platform):
    return await _member_binding_operation(platform, "sync")
