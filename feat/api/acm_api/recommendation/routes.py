"""Session-owned recommendation endpoints. No external API or background task."""
import json
import logging
import os
import re
import sqlite3
import time
from pathlib import Path

from quart import Blueprint, current_app, jsonify, request

from ..backend_api import get_db, member_required
from ..account_lifecycle_service import AccountLifecycleError, require_web_actor
from . import repository
from .engine import DAY, DEFAULTS, FEEDBACK, SCALES, profile

recommendation_api = Blueprint("recommendation_api", __name__, url_prefix="/api")
LOG = logging.getLogger("acm_api")
MAX_SNAPSHOT_ATTEMPTS = 3


@recommendation_api.errorhandler(AccountLifecycleError)
async def actor_error(error):
    return jsonify(message=str(error), code=error.code), error.status


def options(args):
    platform = args.get("platform", "all")
    level = args.get("level", "beginner")
    raw = args.get("limit", "5")
    if platform not in {"all", *SCALES} or level not in DEFAULTS or not re.fullmatch(r"[0-9]{1,2}", raw) or not 1 <= int(raw) <= 10:
        raise ValueError("请选择支持的平台、自评等级及 1–10 道题")
    return {"platform": platform, "level": level, "limit": int(raw)}


def sources():
    root = (current_app.config.get("RECOMMENDATION_TAG_ROOT") or os.getenv("TAG_DATA_ROOT")
            or Path(current_app.config["DB_PATH"]).parent / "labels")
    root = Path(root)
    if not root.is_absolute():
        root = repository.labels.ROOT / root
    override = current_app.config.get("RECOMMENDATION_OVERRIDE_FILE")
    if override and not Path(override).is_absolute():
        override = repository.labels.ROOT / override
    return {"label_root": root, "override_file": override,
            "provider": current_app.extensions.get("recommendation_label_provider")}


@recommendation_api.get("/me/recommendations")
@member_required
async def recommendations():
    try:
        selected = options(request.args)
    except ValueError as error:
        return jsonify(message=str(error)), 400
    db = await get_db()
    identity = request.web_identity
    owner = identity["qq_id"]
    try:
        for _ in range(MAX_SNAPSHOT_ATTEMPTS):
            now = int(time.time())
            version = await repository.data_version(db)
            await db.execute("BEGIN")
            data = await repository.dataset(db, owner, now, **sources())
            await db.rollback()  # Release the read snapshot before computing the batch.
            fingerprint = repository.batch_id(data, owner, identity["account_epoch"], now, selected)
            existing = await repository.batch_payload(db, owner, fingerprint)
            payload = existing or repository.build_batch(data, owner, now, selected, fingerprint)

            await db.execute("BEGIN IMMEDIATE")
            await require_web_actor(db, identity)
            if (await repository.data_version(db) != version or int(time.time()) // DAY != now // DAY):
                # AC records or feedback may have changed while computing the batch.
                await db.rollback()
                continue
            if existing is None:
                await repository.save_batch(db, owner, fingerprint, now, payload)
                await db.commit()
            else:
                await db.rollback()
            return jsonify(json.loads(payload))
        return jsonify(message="题库或做题记录正在更新，请稍后重新获取推荐。"), 503
    except sqlite3.OperationalError as error:
        await db.rollback()
        if getattr(error, "sqlite_errorcode", 0) & 0xff not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
            raise
        return jsonify(message="数据库正忙，请稍后重新获取推荐。"), 503
    except (ValueError, OSError, KeyError, TypeError, ImportError):
        await db.rollback()
        LOG.warning("推荐数据或有效标签读取失败；未使用旧标签降级", exc_info=False)
        return jsonify(message="题库或有效标签数据需要核验，暂时无法生成推荐。"), 503
    finally:
        await db.close()


@recommendation_api.get("/me/recommendation-profile")
@member_required
async def recommendation_profile():
    try:
        selected = options(request.args)
    except ValueError as error:
        return jsonify(message=str(error)), 400
    db = await get_db()
    try:
        await db.execute("BEGIN")
        now = int(time.time())
        data = await repository.dataset(db, request.web_identity["qq_id"], now, **sources())
        result, _, _ = profile(data["catalog"], data["solved"], data["attempts"], data["sync"], data["feedback"], now, selected["level"])
        return jsonify(result)
    except (ValueError, OSError, KeyError, TypeError, ImportError):
        return jsonify(message="画像数据需要核验。"), 503
    finally:
        await db.rollback()
        await db.close()


@recommendation_api.post("/me/recommendations/feedback")
@member_required
async def feedback():
    body = await request.get_json(silent=True)
    if (not isinstance(body, dict) or set(body) != {"recommendation_id", "problem_key", "kind"}
            or not isinstance(body.get("recommendation_id"), str) or not re.fullmatch(r"[a-f0-9]{64}", body["recommendation_id"])
            or not isinstance(body.get("problem_key"), str) or len(body["problem_key"]) > 200
            or not isinstance(body.get("kind"), str) or body["kind"] not in FEEDBACK):
        return jsonify(message="反馈格式无效，请选择太难、太简单、暂时跳过或适合我。"), 400
    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity)
        result = await repository.record_feedback(db, request.web_identity["qq_id"], body["recommendation_id"], body["problem_key"], body["kind"], int(time.time()))
        await db.commit()
        return jsonify(result)
    except LookupError as error:
        await db.rollback()
        return jsonify(message=str(error)), 404
    except ValueError as error:
        await db.rollback()
        return jsonify(message=str(error)), 400
    finally:
        await db.close()
