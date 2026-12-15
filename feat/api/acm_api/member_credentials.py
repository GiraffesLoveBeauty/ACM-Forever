# -*- coding: utf-8 -*-
"""成员自备的平台凭据（目前仅洛谷 Cookie）。

洛谷的记录列表接口需要登录态才能返回提交时间与难度；服务器级 Cookie 只能
覆盖一个账号，所以允许成员为绑定的平台自行保存 Cookie，同步时优先使用。

凭据只做存储与掩码展示，任何接口都不会回传原文。
"""
import time

import aiosqlite

CREDENTIAL_PLATFORMS = {"luogu"}
MAX_SECRET_LENGTH = 4096


def normalize_secret(value):
    """把浏览器里复制的 Cookie 收敛成单行文本。"""
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text[:MAX_SECRET_LENGTH]


def looks_like_luogu_cookie(text):
    return "__client_id" in text and "_uid" in text


async def get_secret(db: aiosqlite.Connection, qq_id, platform):
    async with db.execute(
        "SELECT secret FROM member_platform_credentials WHERE qq_id=? AND platform=?",
        (str(qq_id), platform),
    ) as cursor:
        row = await cursor.fetchone()
    return (row["secret"] or "") if row else ""


async def set_secret(db: aiosqlite.Connection, qq_id, platform, secret):
    await db.execute(
        "INSERT INTO member_platform_credentials(qq_id, platform, secret, updated_at)"
        " VALUES(?,?,?,?)"
        " ON CONFLICT(qq_id, platform) DO UPDATE SET"
        " secret=excluded.secret, updated_at=excluded.updated_at",
        (str(qq_id), platform, secret, int(time.time())),
    )


async def clear_secret(db: aiosqlite.Connection, qq_id, platform):
    await db.execute(
        "DELETE FROM member_platform_credentials WHERE qq_id=? AND platform=?",
        (str(qq_id), platform),
    )


async def secret_updated_at(db: aiosqlite.Connection, qq_id, platform):
    async with db.execute(
        "SELECT updated_at FROM member_platform_credentials WHERE qq_id=? AND platform=?",
        (str(qq_id), platform),
    ) as cursor:
        row = await cursor.fetchone()
    return int(row["updated_at"]) if row else 0
