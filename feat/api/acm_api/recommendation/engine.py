"""Pure ranking policy. Scores are training heuristics, not ability probabilities."""
import hashlib
import json
import math
import re
from statistics import median
from urllib.parse import urlsplit

from ..problem_tracker import problem_id_key
from ..training_logic import score_candidate

POLICY = "rules-v1"
DAY = 86400
# Separate native scales. Luogu 0 is unclassified, not beginner difficulty.
SCALES = {"codeforces": (800, 3800, 200), "atcoder": (0, 4000, 200), "luogu": (1, 7, 1)}
DEFAULTS = {"beginner": {"codeforces": 800, "atcoder": 200, "luogu": 1},
            "intermediate": {"codeforces": 1200, "atcoder": 800, "luogu": 3},
            "advanced": {"codeforces": 1800, "atcoder": 1600, "luogu": 5}}
AC = {"OK", "AC", "ACCEPTED"}
FAIL = {"WRONG_ANSWER", "WA", "TIME_LIMIT_EXCEEDED", "TLE", "MEMORY_LIMIT_EXCEEDED", "MLE",
        "RUNTIME_ERROR", "RE", "PRESENTATION_ERROR", "PARTIAL"}
FEEDBACK = {"too_hard", "too_easy", "skip", "useful"}
BUCKETS = {"consolidation": "巩固训练", "weakness": "薄弱项训练", "upsolve": "补题练习", "challenge": "进阶尝试", "review": "到期复习"}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def key(platform, pid):
    return platform + ":" + problem_id_key(platform, pid)


def difficulty(row):
    raw = row.get("native_difficulty") if row["platform"] == "luogu" else row.get("problem_rating")
    try:
        value = float(raw)
    except (ValueError, TypeError, OverflowError):
        return None
    low, high, _ = SCALES[row["platform"]]
    return value if math.isfinite(value) and low <= value <= high else None


def trusted_url(platform, value):
    hosts = {"codeforces": {"codeforces.com", "www.codeforces.com"},
             "atcoder": {"atcoder.jp"}, "luogu": {"www.luogu.com.cn", "www.luogu.com", "luogu.com.cn"}}
    try:
        url = urlsplit(value or "")
        return (url.scheme in {"https", "http"} and url.hostname in hosts[platform]
                and not url.username and not url.password and url.port in {None, 443, 80}
                and not re.search(r"[\x00-\x20\\]", value))
    except (ValueError, TypeError):
        return False


def profile(catalog, solved, attempts, sync, feedback, now, level="beginner"):
    by_key = {row["problem_key"]: row for row in catalog}
    successes, failed, observed = {}, {}, set()
    for row in solved:
        if row["platform"] not in SCALES or row["submit_time"] > now:
            continue
        k = key(row["platform"], row["problem_id"])
        successes[k] = max(successes.get(k, 0), row["submit_time"])
        observed.add(k)
    # Deduplicate re-imported submission IDs; compile/testing/unknown verdicts are not failures.
    seen = set()
    for row in attempts:
        if row["platform"] not in SCALES or row["submitted_at"] > now:
            continue
        k = key(row["platform"], row["problem_id"])
        stamp = row["submitted_at"]
        verdict = str(row.get("verdict") or "").upper().strip()
        token = (row["platform"], row.get("external_submission_id") or (k, stamp, verdict))
        if token in seen:
            continue
        seen.add(token)
        if verdict in AC:
            successes[k] = max(successes.get(k, 0), stamp)
            observed.add(k)
        elif verdict in FAIL:
            observed.add(k)
            if now - stamp <= 90 * DAY:
                failed[k] = failed.get(k, 0) + 1
    stats, platforms = {}, {}
    for k in observed:
        row = by_key.get(k)
        if not row or row.get("label_status") == "needs_review":
            continue
        for tag in row["algorithm_tags"]:
            item = stats.setdefault(tag["id"], {"id": tag["id"], "name_zh": tag["name_zh"], "solved": 0, "unresolved": 0, "last_seen": 0})
            recent_success = k in successes and (successes[k] == 0 or now - successes[k] <= 180 * DAY)
            item["solved"] += int(recent_success)
            # One unresolved multi-tag problem is weak evidence, irrespective of retry volume.
            item["unresolved"] += int(k not in successes and k in failed)
            item["last_seen"] = max(item["last_seen"], successes.get(k, 0))
    for item in stats.values():
        n = item["solved"] + item["unresolved"]
        item.update(mastery_score=round(item["solved"] / (n + 2), 3),
                    confidence="medium" if n >= 5 else "low",
                    status="needs_practice" if item["unresolved"] >= 2 else "observed")
    for platform, (low, high, step) in SCALES.items():
        recent = sorted(((stamp, difficulty(by_key[k])) for k, stamp in successes.items()
                         if k in by_key and by_key[k]["platform"] == platform and stamp > 0
                         and 0 <= now - stamp <= 90 * DAY and difficulty(by_key[k]) is not None), reverse=True)[:30]
        target = median(v for _, v in recent) if recent else DEFAULTS[level][platform]
        # Feedback applies to distinct recently rated problems, capped to one native step.
        latest_feedback = {f["problem_key"]: f for f in feedback}
        votes = {f["problem_key"]: (1 if f["kind"] == "too_easy" else -1)
                 for f in latest_feedback.values() if f["platform"] == platform and f["kind"] in {"too_easy", "too_hard"}
                 and 0 <= now - f["updated_at"] <= 14 * DAY}
        if votes:
            target += max(-1, min(1, sum(votes.values()) / 3)) * step
        state = next((s for s in sync if s["platform"] == platform), {})
        full = bool(state.get("full_history_at"))
        through = state.get("coverage_through_at") or state.get("last_success_at") or 0
        complete = full and 0 <= now - through <= DAY and state.get("last_status") in {"success", "ok"}
        platforms[platform] = {"target": round(max(low, min(high, target))), "step": step,
                               "rated_solved": len(recent), "confidence": "medium" if len(recent) >= 5 else "low",
                               "basis": "recent_solved" if recent else "self_assessment",
                               "coverage": "complete_recent" if complete else "partial_or_unknown",
                               "data_as_of": through or None}
    return {"platforms": platforms, "tags": sorted(stats.values(), key=lambda x: x["id"]),
            "solved_count": len(successes), "unresolved_count": sum(k not in successes for k in failed),
            "note": "掌握分是训练参考，不是正确率。缺失记录不视为失败；多标签失败仅作弱证据。"}, successes, failed


def recommend(catalog, solved, attempts, sync, feedback, reviews, exposures, *, owner, now, platform="all", level="beginner", limit=5):
    user, successes, failed = profile(catalog, solved, attempts, sync, feedback, now, level)
    weak = {t["id"] for t in user["tags"] if t["status"] == "needs_practice"}
    known = {t["id"] for t in user["tags"] if t["solved"]}
    due = {key(r["platform"], r["problem_id"]) for r in reviews
           if r["platform"] in SCALES and 0 < r["due_at"] <= now}
    # Callers pass feedback in chronological order: the newest explicit choice wins.
    latest = {f["problem_key"]: f for f in feedback}
    pools = {name: [] for name in BUCKETS}
    for row in catalog:
        p, k = row["platform"], row["problem_key"]
        if platform != "all" and p != platform:
            continue
        if row.get("label_status") == "needs_review" or not trusted_url(p, row.get("problem_url")):
            continue
        f = latest.get(k, {})
        if f.get("kind") in {"skip", "too_hard"} and 0 <= now - f["updated_at"] < 7 * DAY:
            continue
        is_review = k in successes and k in due
        if k in successes and not is_review:
            continue
        rating = difficulty(row)
        target, step = user["platforms"][p]["target"], SCALES[p][2]
        # Unknown difficulty may fill a gap, but must not be presented as a calibrated challenge.
        if rating is not None and not is_review and abs(rating - target) > 2 * step:
            continue
        ids = [t["id"] for t in row["algorithm_tags"]]
        new_tags = set(ids) - known
        if rating is not None and rating > target and not is_review and k not in failed:
            if rating > target + step or len(new_tags) > 1:
                continue
        challenge = rating is not None and 0 < rating - target <= step and len(new_tags) <= 1
        bucket = ("review" if is_review else "upsolve" if k in failed else "weakness" if weak.intersection(ids)
                  else "challenge" if challenge else "consolidation")
        # Reuse existing distance scoring after scaling one native step to 200 points.
        base = score_candidate({"problem_rating": (rating / step + 1) * 200 if rating is not None else None,
                                "tags": ids, "recently_challenged": k in exposures},
                               (target / step + 1) * 200, weak, ids if k in due else ())
        b = base["breakdown"]
        components = {"difficulty": b["difficulty"], "training_need": float(bucket in {"weakness", "upsolve"}),
                      "review": float(is_review), "continuity": len(set(ids) & known) / max(1, len(ids)),
                      "novelty": b["novelty"]}
        score = round(100 * sum(components[n] * w for n, w in
                               (("difficulty", .4), ("training_need", .25), ("review", .15), ("continuity", .1), ("novelty", .1))), 1)
        reasons = (["难度资料不足，无法确认是否适合当前水平"] if rating is None else
                   [f"{p} 平台难度 {rating:g}，当前参考难度 {target}"])
        if bucket == "review": reasons.append("已完成题目的复习时间已到；本题明确作为复习推荐")
        if bucket == "upsolve": reasons.append("近 90 天有失败记录，当前未采集到 AC，适合补题")
        if bucket == "weakness": reasons.append("相关标签在多道未解决题中出现，建议加强练习")
        if bucket == "challenge": reasons.append("比参考难度略高，最多引入一个新的主要算法标签")
        if k in exposures: reasons.append("近期曾推荐过，已降低优先级")
        if user["platforms"][p]["coverage"] != "complete_recent": reasons.append("做题记录覆盖不完整，可能包含已经完成但尚未同步的题")
        item = {n: row[n] for n in ("problem_key", "platform", "problem_id", "problem_name", "problem_url", "problem_rating", "native_difficulty", "algorithm_tags", "label_source")}
        item.update(bucket=bucket, bucket_label=BUCKETS[bucket], score=score, breakdown=components,
                    reasons=reasons, difficulty_known=rating is not None,
                    tie=digest([owner, now // DAY, k]))
        pools[bucket].append(item)
    # Need-based slots include upsolving; solved reviews occupy consolidation slots only.
    groups = [("review", "consolidation"), ("review", "consolidation"), ("weakness", "upsolve"), ("weakness", "upsolve"), ("challenge",)]
    selected, used, categories, platforms = [], set(), {}, {}
    def pick(names, diversify=True):
        candidates = [r for n in names for r in pools[n] if r["problem_key"] not in used]
        if diversify:
            candidates = [r for r in candidates if not r["algorithm_tags"] or categories.get(r["algorithm_tags"][0]["id"], 0) < 2]
        if not candidates:
            return False
        item = max(candidates, key=lambda r: (r["difficulty_known"], r["score"] - 5 * platforms.get(r["platform"], 0), r["tie"]))
        used.add(item["problem_key"])
        platforms[item["platform"]] = platforms.get(item["platform"], 0) + 1
        if item["algorithm_tags"]:
            tag = item["algorithm_tags"][0]["id"]; categories[tag] = categories.get(tag, 0) + 1
        selected.append({n: v for n, v in item.items() if n != "tie"})
        return True
    for group in groups[:limit]:
        pick(group)
    while len(selected) < limit and pick(tuple(pools)):
        pass
    return {"policy_version": POLICY, "items": selected, "profile": user, "requested": limit,
            "returned": len(selected), "warnings": (["符合难度和多样性条件的题目不足，未强行补满。"] if len(selected) < limit else []),
            "real_api_calls": 0}
