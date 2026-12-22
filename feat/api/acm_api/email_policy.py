"""Persistent mail policy, Beijing-day counters and Turnstile validation."""
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

import aiohttp
from quart import current_app

from .web_account_service import valid_qq
from .account_lifecycle_service import AccountLifecycleError, require_web_actor

DEFAULTS = dict(cooldown=60, qq_day=5, ip_hour=20, ip_day=50, site_day=100)
MAXIMUM = dict(cooldown=3600, qq_day=1000, ip_hour=10000, ip_day=100000, site_day=1000000)
BEIJING = timezone(timedelta(hours=8))


async def row(db, sql, *args):
    async with db.execute(sql, args) as cursor:
        return await cursor.fetchone()


def month_later(now):
    import calendar
    local = datetime.fromtimestamp(now, BEIJING)
    year, month = local.year + local.month // 12, local.month % 12 + 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    return int(local.replace(year=year, month=month, day=day).timestamp())


def ready(config):
    return bool(config["RESEND_API_KEY"] and config["RESEND_FROM"] and config["TURNSTILE_SITE_KEY"]
                and config["TURNSTILE_SECRET_KEY"] and config["TURNSTILE_HOSTNAMES"])


async def initialize(app, db, enabled):
    app.config.update(
        TURNSTILE_SITE_KEY=os.getenv("TURNSTILE_SITE_KEY", "").strip(),
        TURNSTILE_SECRET_KEY=os.getenv("TURNSTILE_SECRET_KEY", "").strip(),
        TURNSTILE_HOSTNAMES={h.strip().lower() for h in os.getenv(
            "TURNSTILE_HOSTNAMES", "acm.cjluacmpanle.top").split(",") if h.strip()})
    await db.execute("INSERT OR IGNORE INTO email_settings VALUES(1,?)",
                     (json.dumps(dict(DEFAULTS, registration=enabled)),))
    config = await settings(db)
    if config["registration"] and ready(app.config):
        try:
            await start_window(db)
        except AccountLifecycleError as error:
            if error.code != "UNBINDABLE_ACCOUNTS":
                raise
            app.logger.warning("已关闭公开注册：%s", error)
            config["registration"] = False
            await db.execute("UPDATE email_settings SET value=? WHERE id=1", (json.dumps(config),))
    await db.commit()


async def start_window(db):
    if await deadline(db) is not None:
        return
    async with db.execute(
        "SELECT a.qq_id FROM web_accounts a JOIN users u USING(qq_id) "
        "WHERE a.is_active=1 AND u.account_state='active'"
    ) as cursor:
        async for account in cursor:
            if not valid_qq(account["qq_id"]):
                raise AccountLifecycleError(
                    "UNBINDABLE_ACCOUNTS",
                    "存在无法绑定邮箱的启用账号。请在账号管理中核查非 4–12 位半角数字或以 0 开头的 QQ，"
                    "为用户核实并开通正确账号，停用旧账号后重试。", 409)
    await db.execute("INSERT INTO email_policy VALUES(1,?)", (month_later(time.time()),))


async def settings(db):
    record = await row(db, "SELECT value FROM email_settings WHERE id=1")
    return json.loads(record["value"])


async def deadline(db):
    record = await row(db, "SELECT deadline FROM email_policy WHERE id=1")
    return record["deadline"] if record else None


async def update(db, identity, data):
    await db.execute("BEGIN IMMEDIATE")
    await require_web_actor(db, identity, roles={"root"})
    if (not isinstance(data, dict) or set(data) != set(DEFAULTS) | {"registration"}
            or type(data["registration"]) is not bool
            or any(type(data[k]) is not int or not 1 <= data[k] <= limit for k, limit in MAXIMUM.items())):
        raise AccountLifecycleError("INVALID_SETTINGS", "请检查各项限额，必须为有效范围内的整数。", 400)
    if data["registration"]:
        if not ready(current_app.config):
            raise AccountLifecycleError("MAIL_DISABLED", "请先配置 Resend 和 Turnstile。", 400)
        await start_window(db)
    await db.execute("UPDATE email_settings SET value=? WHERE id=1", (json.dumps(data),))
    await db.commit()


def day_id(now):
    return (int(now) + 28800) // 86400


async def count(db, day, event, purpose=None):
    await db.execute("INSERT OR IGNORE INTO email_daily(day) VALUES(?)", (day,))
    extra = f", {purpose}_count={purpose}_count+1" if purpose else ""
    await db.execute(f"UPDATE email_daily SET {event}={event}+1{extra} WHERE day=?", (day,))


async def dashboard(db, identity):
    config = current_app.config
    today = day_id(time.time())
    async with db.execute("SELECT * FROM email_daily WHERE day BETWEEN ? AND ?", (today-6, today)) as cursor:
        records = {r["day"]: dict(r) for r in await cursor.fetchall()}
    history = []
    for day in range(today, today-7, -1):
        date = datetime.fromtimestamp(day * 86400, timezone.utc).date().isoformat()
        history.append(dict(records.get(day, {}), date=date))
    return dict(settings=await settings(db), maximum=MAXIMUM, history=history,
                deadline=await deadline(db), editable=identity["role"] == "root",
                sender=config["RESEND_FROM"], resend=bool(config["RESEND_API_KEY"]),
                turnstile=bool(config["TURNSTILE_SITE_KEY"] and config["TURNSTILE_SECRET_KEY"]
                               and config["TURNSTILE_HOSTNAMES"]))


async def siteverify(token, ip):
    data = {"secret": current_app.config["TURNSTILE_SECRET_KEY"], "response": token}
    if ip and ip != "unknown":
        data["remoteip"] = ip
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as client:
        async with client.post("https://challenges.cloudflare.com/turnstile/v0/siteverify",
                               data=data, allow_redirects=False) as response:
            if response.status == 200:
                return await response.json()


async def challenge(db, token, ip, purpose):
    if not ready(current_app.config):
        raise AccountLifecycleError("MAIL_DISABLED", "邮件或人机验证服务未配置，请联系管理员。", 503)
    if not isinstance(token, str) or not 1 <= len(token) <= 2048:
        raise AccountLifecycleError("TURNSTILE_REQUIRED", "请先完成人机验证。", 400)
    try:
        result = await siteverify(token, ip)
    except (aiohttp.ClientError, TimeoutError, ValueError):
        result = None
    if not isinstance(result, dict):
        raise AccountLifecycleError("TURNSTILE_UNAVAILABLE", "人机验证服务暂不可用，请稍后重试。", 503)
    if (result.get("success") is not True or result.get("action") != "email_" + purpose
            or result.get("hostname") not in current_app.config["TURNSTILE_HOSTNAMES"]):
        await count(db, day_id(time.time()), "rejected")
        await db.commit()
        raise AccountLifecycleError("TURNSTILE_INVALID", "人机验证失败或已过期，请重新验证。", 403)


async def reserve(db, qq, purpose, ip, token, now):
    limits = await settings(db)
    day = day_id(now)
    await db.execute("DELETE FROM email_tokens WHERE expires<=?", (now,))
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    inserted = await db.execute("INSERT OR IGNORE INTO email_tokens VALUES(?,?)", (token_hash, now+360))
    if not inserted.rowcount:
        await count(db, day, "rejected")
        await db.commit()
        raise AccountLifecycleError("TURNSTILE_INVALID", "请重新完成人机验证。", 403)
    await db.execute("DELETE FROM email_codes WHERE issued<=?", (now - 86400,))
    counts = await row(db, "SELECT COUNT(*) AS n, MAX(issued) AS last FROM email_codes WHERE qq_id=?", qq)
    by_ip = await row(db, "SELECT COUNT(*) AS n, COUNT(CASE WHEN issued>? THEN 1 END) AS hourly FROM email_codes WHERE ip=?", now-3600, ip)
    total = await row(db, "SELECT attempts FROM email_daily WHERE day=?", day)
    if (counts["n"] >= limits["qq_day"] or by_ip["hourly"] >= limits["ip_hour"]
            or by_ip["n"] >= limits["ip_day"] or (total and total["attempts"] >= limits["site_day"])
            or (counts["last"] and now - counts["last"] < limits["cooldown"])):
        await count(db, day, "limited")
        await db.commit()
        raise AccountLifecycleError("MAIL_LIMIT", "发送过于频繁或额度已用完，请稍后再试。", 429)
    await count(db, day, "attempts", purpose)
    return limits["cooldown"]
