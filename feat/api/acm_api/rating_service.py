# -*- coding: utf-8 -*-
"""平台真实 Rating 同步（Codeforces / AtCoder）。

洛谷没有公开 rating，牛客/校 OJ 也没有，这两类返回空值。
结果按成员+平台缓存，默认 30 分钟内不重复请求。
"""
import re
import time

import aiohttp

CACHE_SECONDS = 1800
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


async def _ensure_table(db):
    await db.execute(
        "CREATE TABLE IF NOT EXISTS platform_ratings ("
        "qq_id TEXT NOT NULL, platform TEXT NOT NULL, rating INTEGER, max_rating INTEGER,"
        " rank TEXT, source TEXT, updated_at INTEGER NOT NULL, PRIMARY KEY(qq_id, platform))"
    )


async def _cached(db, qq_id, platform):
    await _ensure_table(db)
    async with db.execute(
        "SELECT rating, max_rating, rank, source, updated_at FROM platform_ratings"
        " WHERE qq_id=? AND platform=?",
        (str(qq_id), platform),
    ) as cursor:
        row = await cursor.fetchone()
    if not row:
        return None
    if int(time.time()) - int(row["updated_at"]) > CACHE_SECONDS:
        return None
    return {
        "rating": row["rating"],
        "max_rating": row["max_rating"],
        "rank": row["rank"] or "",
        "source": row["source"] or "",
        "updated_at": int(row["updated_at"]),
    }


async def _store(db, qq_id, platform, payload):
    await _ensure_table(db)
    await db.execute(
        "INSERT INTO platform_ratings(qq_id, platform, rating, max_rating, rank, source, updated_at)"
        " VALUES(?,?,?,?,?,?,?)"
        " ON CONFLICT(qq_id, platform) DO UPDATE SET rating=excluded.rating,"
        " max_rating=excluded.max_rating, rank=excluded.rank, source=excluded.source,"
        " updated_at=excluded.updated_at",
        (
            str(qq_id),
            platform,
            payload.get("rating"),
            payload.get("max_rating"),
            payload.get("rank") or "",
            payload.get("source") or "",
            int(time.time()),
        ),
    )
    await db.commit()
    return payload


async def _fetch_cf(session, handle):
    url = "https://codeforces.com/api/user.info?handles=" + handle
    async with session.get(url, headers={"User-Agent": UA}, timeout=20) as response:
        if response.status != 200:
            return None
        data = await response.json(content_type=None)
    if data.get("status") != "OK" or not data.get("result"):
        return None
    user = data["result"][0]
    return {
        "rating": user.get("rating"),
        "max_rating": user.get("maxRating"),
        "rank": user.get("rank") or "",
        "source": "codeforces",
    }


async def _fetch_atcoder(session, handle):
    url = "https://atcoder.jp/users/" + handle
    async with session.get(url, headers={"User-Agent": UA}, timeout=20) as response:
        if response.status != 200:
            return None
        html = await response.text()

    def cell(label):
        match = re.search(
            rf"<th[^>]*>\s*{label}\s*</th>\s*<td[^>]*>(.*?)</td>", html, re.S | re.I
        )
        if not match:
            return ""
        return re.sub(r"<[^>]+>", " ", match.group(1)).strip()

    def number(text):
        digits = re.sub(r"[^0-9]", "", text or "")
        return int(digits) if digits else None

    rating = number(cell("Rating"))
    highest = number(cell("Highest Rating"))
    if rating is None and highest is None:
        return None
    return {
        "rating": rating,
        "max_rating": highest,
        "rank": "",
        "source": "atcoder",
    }


async def fetch_rating(db, qq_id, platform, account, *, force=False):
    """返回 {rating,max_rating,rank,source,updated_at}；不支持的平台返回 None。"""
    if platform not in {"codeforces", "atcoder"} or not account:
        return None
    if not force:
        cached = await _cached(db, qq_id, platform)
        if cached:
            return cached
    fetch = _fetch_cf if platform == "codeforces" else _fetch_atcoder
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        try:
            payload = await fetch(session, account)
        except Exception:
            payload = None
    if not payload:
        return await _cached(db, qq_id, platform)
    return await _store(db, qq_id, platform, payload)
