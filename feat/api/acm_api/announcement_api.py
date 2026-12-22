"""Public announcements and administrator writes. Event times use Beijing time."""
import json
import time
from datetime import datetime

from quart import Blueprint, jsonify, request

from .account_lifecycle_service import require_web_actor
from .backend_api import admin_required, get_db

announcement_api = Blueprint("announcement_api", __name__)


def field(data, key, limit, label, optional=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit or (not optional and not value.strip()):
        raise ValueError(f"请检查{label}，最多 {limit} 字。")
    return value.strip()


def validate(data):
    category = data.get("category")
    if category not in ("训练", "赛事", "社区", "系统"):
        raise ValueError("请选择公告分类。")
    events = data.get("events", [])
    if not isinstance(events, list) or len(events) > 12:
        raise ValueError("每条公告最多添加 12 项日程。")
    cleaned = []
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("日程格式有误。")
        when = field(event, "at", 16, "日程时间")
        try:
            parsed = datetime.strptime(when, "%Y-%m-%dT%H:%M")
            if parsed.isoformat(timespec="minutes") != when:
                raise ValueError
        except ValueError:
            raise ValueError("请填写有效的日程日期和时间。") from None
        cleaned.append({"at": when, "label": field(event, "label", 40, "日程名称")})
    return (field(data, "title", 100, "标题"), category, field(data, "publisher", 30, "发布方"),
            field(data, "summary", 150, "摘要", optional=True), field(data, "body", 20000, "正文"),
            json.dumps(sorted(cleaned, key=lambda item: item["at"]), ensure_ascii=False))


@announcement_api.get("/announcements")
async def listing():
    db = await get_db()
    try:
        rows = await db.execute_fetchall(
            "SELECT id,title,category,publisher,summary,events,created_at,pinned,version "
            "FROM announcements ORDER BY pinned DESC,id DESC"
        )
        return jsonify([dict(row, events=json.loads(row["events"]), pinned=bool(row["pinned"])) for row in rows])
    finally:
        await db.close()


@announcement_api.get("/announcements/<int:item_id>")
async def detail(item_id):
    db = await get_db()
    try:
        async with db.execute("SELECT * FROM announcements WHERE id=?", (item_id,)) as cursor:
            row = await cursor.fetchone()
        if not row:
            return jsonify(message="公告不存在或已删除。"), 404
        return jsonify(dict(row, events=json.loads(row["events"]), pinned=bool(row["pinned"])))
    finally:
        await db.close()


@announcement_api.post("/announcements")
@announcement_api.route("/announcements/<int:item_id>", methods=["PUT", "PATCH", "DELETE"])
@admin_required
async def save(item_id=None):
    data = await request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(message="请求必须为 JSON 对象。"), 400
    pinned = data.get("pinned", False)
    if not isinstance(pinned, bool) or (request.method == "PATCH" and "pinned" not in data):
        return jsonify(message="请指定置顶状态。"), 400
    if request.method in ("POST", "PUT"):
        try:
            values = validate(data)
        except ValueError as error:
            return jsonify(message=str(error)), 400

    db = await get_db()
    try:
        await db.execute("BEGIN IMMEDIATE")
        await require_web_actor(db, request.web_identity, roles={"admin", "root"})
        if item_id is not None:
            async with db.execute("SELECT version FROM announcements WHERE id=?", (item_id,)) as cursor:
                row = await cursor.fetchone()
            if not row:
                return jsonify(message="公告不存在或已删除。"), 404
            if type(data.get("version")) is not int or data["version"] != row["version"]:
                return jsonify(message="公告已变更，请刷新后重试。"), 409
        if request.method == "DELETE":
            await db.execute("DELETE FROM announcements WHERE id=?", (item_id,))
        else:
            if pinned:
                async with db.execute("SELECT id,version FROM announcements WHERE pinned=1") as cursor:
                    current = await cursor.fetchone()
                expected = data.get("expected_pin")
                if expected is not None and (
                    not isinstance(expected, dict)
                    or any(type(expected.get(key)) is not int for key in ("id", "version"))
                ):
                    return jsonify(message="置顶版本格式有误。"), 400
                if expected != (dict(current) if current else None):
                    return jsonify(message="置顶公告已变更，列表已刷新，请重新确认。"), 409
                await db.execute("UPDATE announcements SET pinned=0,version=version+1 WHERE pinned=1 AND id<>?",
                                 (item_id or 0,))
            if item_id is None:
                cursor = await db.execute(
                    "INSERT INTO announcements(title,category,publisher,summary,body,events,pinned,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (*values, pinned, int(time.time())))
                item_id = cursor.lastrowid
            elif request.method == "PUT":
                await db.execute(
                    "UPDATE announcements SET title=?,category=?,publisher=?,summary=?,body=?,events=?,"
                    "pinned=?,version=version+1 WHERE id=?", (*values, pinned, item_id))
            else:
                await db.execute("UPDATE announcements SET pinned=?,version=version+1 WHERE id=?", (pinned, item_id))
        await db.commit()
        return jsonify(id=item_id), 201 if request.method == "POST" else 200
    finally:
        await db.close()
