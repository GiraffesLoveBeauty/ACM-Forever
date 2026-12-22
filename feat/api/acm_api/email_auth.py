"""QQ mailbox verification. Only the server decides the recipient and account role."""
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from . import email_policy as policy
from .email_policy import row

import aiohttp
from quart import current_app

from .account_lifecycle_service import AccountLifecycleError, user_lifecycle, web_account, web_account_available
from .account_registration_service import register_again
from .auth_service import validate_password
from .web_account_service import insert_web_account, prepare_password, valid_qq

PURPOSES = {"register": "注册账号", "bind": "绑定邮箱", "reset": "重置密码"}
LOG = logging.getLogger("acm_api")
DEFAULT_SENDER = "ACM Forever <noreply@mail.cjluacmpanle.top>"


async def initialize(app, db):
    key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("RESEND_FROM", "").strip() or DEFAULT_SENDER
    enabled = os.getenv("ACM_PUBLIC_REGISTRATION", "").lower() in ("true", "1", "yes")
    app.config.update(RESEND_API_KEY=key, RESEND_FROM=sender)
    await db.execute("""CREATE TABLE IF NOT EXISTS email_codes(
        id INTEGER PRIMARY KEY, qq_id TEXT NOT NULL, purpose TEXT NOT NULL,
        ip TEXT NOT NULL, issued INTEGER NOT NULL, digest TEXT, attempts INTEGER DEFAULT 0,
        ready INTEGER DEFAULT 0, epoch INTEGER NOT NULL, version INTEGER NOT NULL)""")
    for field in ("qq_id", "ip", "issued"):
        await db.execute(f"CREATE INDEX IF NOT EXISTS email_codes_{field} ON email_codes({field},issued)")
    await policy.initialize(app, db, enabled)


async def deadline(db, account):
    if account and account["email_epoch"] != account["account_epoch"]:
        return await policy.deadline(db)


async def check_enabled(db, purpose):
    config = current_app.config
    if not isinstance(purpose, str) or purpose not in PURPOSES:
        raise AccountLifecycleError("INVALID_PURPOSE", "验证码用途无效。", 400)
    if purpose == "register" and not (await policy.settings(db))["registration"]:
        raise AccountLifecycleError("REGISTRATION_CLOSED", "暂未开放注册。", 403)
    if not config["RESEND_API_KEY"] or not config["RESEND_FROM"]:
        raise AccountLifecycleError("MAIL_DISABLED", "邮件服务暂不可用，请联系管理员。", 503)


async def deliver(qq, purpose, code):
    action = PURPOSES[purpose]
    config = current_app.config
    payload = {"from": config["RESEND_FROM"], "to": [f"{qq}@qq.com"],
               "subject": f"【ACM Forever】{action}验证码",
               "text": f"你正在{action}，验证码为 {code}，5 分钟内有效。请勿向他人透露。\n如非本人操作，请忽略本邮件。"}
    headers = {"Authorization": "Bearer " + config["RESEND_API_KEY"]}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as client:
        async with client.post("https://api.resend.com/emails", json=payload, headers=headers,
                               allow_redirects=False) as response:
            if response.status != 200 or not (await response.json()).get("id"):
                LOG.warning("Resend delivery failed (HTTP %s)", response.status)
                return False
            return True


def digest(qq, purpose, issued, code):
    key = current_app.secret_key
    return hmac.new(key.encode() if isinstance(key, str) else key,
                    f"email:{qq}:{purpose}:{issued}:{code}".encode(), hashlib.sha256).hexdigest()


async def send_code(db, qq, purpose, ip, token):
    await check_enabled(db, purpose)
    if not valid_qq(qq):
        raise AccountLifecycleError("INVALID_QQ", "请输入 4–12 位有效 QQ 号。", 400)
    await policy.challenge(db, token, ip, purpose)
    await db.execute("BEGIN IMMEDIATE")
    await check_enabled(db, purpose)
    now = int(time.time())
    cooldown = await policy.reserve(db, qq, purpose, ip, token, now)
    user = await user_lifecycle(db, qq)
    account = await web_account(db, qq)
    code = f"{secrets.randbelow(1000000):06d}"
    await db.execute("UPDATE email_codes SET digest=NULL WHERE qq_id=? AND purpose=?", (qq, purpose))
    cursor = await db.execute(
        "INSERT INTO email_codes(qq_id,purpose,ip,issued,digest,epoch,version) VALUES(?,?,?,?,?,?,?)",
        (qq, purpose, ip, now, digest(qq, purpose, now, code),
         user["account_epoch"] if user else 0, account["credential_version"] if account else 0))
    await db.commit()
    try:
        sent = await deliver(qq, purpose, code)
    except (aiohttp.ClientError, TimeoutError, ValueError, AttributeError):
        sent = False
    await policy.count(db, policy.day_id(now), "accepted" if sent else "failed")
    if not sent:
        await db.commit()
        raise AccountLifecycleError("MAIL_FAILED", "邮件发送失败，请稍后重试或联系管理员。", 503)
    await db.execute("UPDATE email_codes SET ready=1 WHERE id=? AND issued=?", (cursor.lastrowid, now))
    await db.commit()
    return cooldown


async def verify(db, qq, purpose, code):
    """Called under a write lock. Commit failures so guesses are always charged."""
    await check_enabled(db, purpose)
    challenge = await row(db, "SELECT * FROM email_codes WHERE qq_id=? AND purpose=? ORDER BY id DESC LIMIT 1", qq, purpose)
    if (not challenge or not challenge["ready"] or not challenge["digest"] or
            challenge["issued"] + 300 <= time.time() or challenge["attempts"] >= 5):
        raise AccountLifecycleError("CODE_EXPIRED", "验证码已失效，请重新获取。", 400)
    if (not isinstance(code, str) or not re.fullmatch("[0-9]{6}", code) or
            not hmac.compare_digest(challenge["digest"], digest(qq, purpose, challenge["issued"], code))):
        await db.execute("UPDATE email_codes SET attempts=attempts+1 WHERE id=?", (challenge["id"],))
        await db.commit()
        raise AccountLifecycleError("CODE_INVALID", "验证码错误，请检查后重试。", 400)
    user = await user_lifecycle(db, qq)
    account = await web_account(db, qq)
    if (challenge["epoch"] != (user["account_epoch"] if user else 0) or
            challenge["version"] != (account["credential_version"] if account else 0)):
        raise AccountLifecycleError("ACCOUNT_CHANGED", "账号状态已变化，请重新获取验证码。")
    return challenge["id"]


async def mark_bound(db, qq):
    await db.execute("UPDATE web_accounts SET email_epoch=(SELECT account_epoch FROM users WHERE qq_id=?) WHERE qq_id=?", (qq, qq))
    await db.execute("UPDATE email_codes SET digest=NULL WHERE qq_id=?", (qq,))


async def finish(db, data, purpose):
    await check_enabled(db, purpose)
    qq, password, code = data.get("qq_id"), data.get("password"), data.get("code")
    if not valid_qq(qq):
        raise AccountLifecycleError("INVALID_QQ", "QQ 号格式错误。", 400)
    if error := validate_password(password):
        raise AccountLifecycleError("INVALID_PASSWORD", error, 400)
    name = data.get("name")
    if purpose == "register" and (not isinstance(name, str) or not 1 <= len(name.strip()) <= 100):
        raise AccountLifecycleError("INVALID_NAME", "昵称长度须为 1–100 个字符。", 400)
    await db.execute("BEGIN IMMEDIATE")
    challenge_id = await verify(db, qq, purpose, code)
    await db.rollback()
    password_hash = await prepare_password(password)
    await db.execute("BEGIN IMMEDIATE")
    if challenge_id != await verify(db, qq, purpose, code):
        raise AccountLifecycleError("CODE_CHANGED", "请使用最新验证码。", 400)
    user = await user_lifecycle(db, qq)
    account = await web_account(db, qq)
    now = int(time.time())
    if purpose == "reset":
        if not (web_account_available(account) and account["role"] == "member"
                and account["email_epoch"] == account["account_epoch"]):
            raise AccountLifecycleError("RESET_UNAVAILABLE", "仅已绑定邮箱的有效普通成员可自助重置，请联系管理员。")
        await db.execute("UPDATE web_accounts SET password_hash=?,credential_version=credential_version+1,"
                         "temporary_password_expires_at=NULL,updated_at=? WHERE qq_id=?", (password_hash, now, qq))
    elif user and user["account_state"] == "closed":
        await register_again(db, qq, user, name=name.strip(), status=None, school=None, password_hash=password_hash,
                             role="member", now=now, temporary_password_expires_at=None)
    else:
        if account or (user and user["account_state"] != "active"):
            raise AccountLifecycleError("ACCOUNT_EXISTS", "已有账号，请登录或联系管理员。")
        if not user:
            await db.execute("INSERT INTO users(qq_id,name) VALUES(?,?)", (qq, name.strip()))
        await insert_web_account(db, qq, password_hash, now=now, expires_at=None)
    await db.execute("UPDATE web_accounts SET must_change_password=0 WHERE qq_id=?", (qq,))
    await mark_bound(db, qq)
    await db.commit()
