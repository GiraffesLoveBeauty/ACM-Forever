"""Bounded query count; only local metadata, never statement bodies or source code."""
import json
from pathlib import Path

from . import labels
from .engine import DAY, POLICY, digest, recommend


async def rows(db, sql, params=()):
    async with db.execute(sql, params) as cursor:
        return [dict(r) for r in await cursor.fetchall()]


async def initialize(db):
    for sql in Path(__file__).with_name("schema.sql").read_text(encoding="utf-8").split(";"):
        if sql.strip():
            await db.execute(sql)


async def dataset(db, owner, now, *, label_root, override_file=None, provider=None):
    # The indexed catalog already deduplicates CF/Luogu aliases and separates users.
    catalog = await rows(db, "SELECT platform,problem_id,problem_name,problem_url,problem_rating,native_difficulty,tags "
                         "FROM problem_listing WHERE is_public=1 AND platform IN ('codeforces','atcoder','luogu') "
                         "ORDER BY platform,id_key")
    views = provider() if provider is not None else labels.read_views(label_root, override_file)
    labels.project(catalog, views)
    solved = await rows(db, "SELECT platform,problem_id,submit_time FROM submissions WHERE user_qq_id=? ORDER BY platform,problem_id", (owner,))
    attempts = await rows(db, "SELECT platform,problem_id,verdict,external_submission_id,submitted_at FROM submission_attempts "
                          "WHERE owner_qq_id=? AND submitted_at<=? ORDER BY submitted_at,id", (owner, now))
    sync = await rows(db, "SELECT platform,last_status,last_success_at,full_history_at,coverage_through_at "
                      "FROM user_platform_sync_state WHERE user_qq_id=? ORDER BY platform", (owner,))
    feedback = await rows(db, "SELECT problem_key,kind,updated_at,sequence FROM recommendation_feedback WHERE owner_qq_id=? "
                          "ORDER BY sequence", (owner,))
    for f in feedback:
        f["platform"] = f["problem_key"].split(":", 1)[0]
    reviews = await rows(db, "SELECT platform,problem_id,due_at,review_count FROM review_states WHERE owner_qq_id=? "
                         "ORDER BY platform,problem_id", (owner,))
    # Today's batch cannot penalize itself: refreshes with unchanged inputs stay stable.
    start = now // DAY * DAY
    prior = await rows(db, "SELECT payload_json FROM recommendation_batches WHERE owner_qq_id=? AND created_at>=? "
                       "AND created_at<? ORDER BY created_at,id", (owner, start - 7 * DAY, start))
    exposures = sorted({r["problem_key"] for batch in prior for r in json.loads(batch["payload_json"])["items"]})
    return {"catalog": catalog, "solved": solved, "attempts": attempts, "sync": sync,
            "feedback": feedback, "reviews": reviews, "exposures": exposures}


def batch_id(data, owner, epoch, now, options):
    # Invalidate when time crosses a due/cooldown/evidence boundary, even without
    # a database write. Ordinary same-day refreshes still have the same identity.
    temporal = {"due": [r for r in data["reviews"] if 0 < r["due_at"] <= now],
                "feedback": [(f["sequence"], now - f["updated_at"] < 7 * DAY, now - f["updated_at"] <= 14 * DAY) for f in data["feedback"]],
                "solved": [(s["platform"], s["problem_id"], s["submit_time"] <= now,
                            now - s["submit_time"] <= 90 * DAY, now - s["submit_time"] <= 180 * DAY) for s in data["solved"]],
                "failed": [(a["platform"], a["external_submission_id"], now - a["submitted_at"] <= 90 * DAY) for a in data["attempts"]],
                "coverage": [(s["platform"], now - (s["coverage_through_at"] or s["last_success_at"]) <= DAY) for s in data["sync"]]}
    # Include live effective tags, model policy, identity epoch and input evidence.
    # No filesystem path, source filename or API configuration enters this identity.
    return digest({"day": now // DAY, "owner": owner, "epoch": epoch,
                   "options": options, "policy": POLICY, "data": data, "temporal": temporal})


def build_batch(data, owner, now, options, fingerprint):
    result = recommend(**data, owner=owner, now=now, **options)
    result.update(recommendation_id=fingerprint, generated_at=now, expires_at=(now // DAY + 1) * DAY,
                  data_as_of={p: v["data_as_of"] for p, v in result["profile"]["platforms"].items()})
    return json.dumps(result, ensure_ascii=False)


async def batch_payload(db, owner, fingerprint):
    existing = await rows(db, "SELECT payload_json FROM recommendation_batches WHERE id=? AND owner_qq_id=?",
                          (fingerprint, owner))
    return existing[0]["payload_json"] if existing else None


async def save_batch(db, owner, fingerprint, now, payload):
    await db.execute("INSERT INTO recommendation_batches VALUES(?,?,?,?,?)",
                     (fingerprint, owner, now, (now // DAY + 1) * DAY, payload))


async def data_version(db):
    # Only compare versions read from the same connection, before and after the snapshot.
    return (await rows(db, "PRAGMA data_version"))[0]["data_version"]


async def record_feedback(db, owner, batch_id, problem_key, kind, now):
    batch = await rows(db, "SELECT payload_json,expires_at FROM recommendation_batches WHERE id=? AND owner_qq_id=?", (batch_id, owner))
    if not batch:
        raise LookupError("推荐记录不存在或无权访问")
    if batch[0]["expires_at"] <= now:
        raise ValueError("推荐已过期，请重新获取后再反馈")
    if not any(r["problem_key"] == problem_key for r in json.loads(batch[0]["payload_json"])["items"]):
        raise ValueError("反馈题目不属于该推荐批次")
    old = await rows(db, "SELECT kind FROM recommendation_feedback WHERE owner_qq_id=? AND batch_id=? AND problem_key=?", (owner, batch_id, problem_key))
    if old and old[0]["kind"] == kind:
        return {"saved": True, "changed": False}
    await db.execute("INSERT INTO recommendation_feedback VALUES(?,?,?,?,?,(SELECT COALESCE(MAX(sequence),0)+1 FROM recommendation_feedback WHERE owner_qq_id=?)) "
                     "ON CONFLICT(owner_qq_id,batch_id,problem_key) DO UPDATE SET kind=excluded.kind,updated_at=excluded.updated_at,sequence=excluded.sequence",
                     (owner, batch_id, problem_key, kind, now, owner))
    return {"saved": True, "changed": True}
