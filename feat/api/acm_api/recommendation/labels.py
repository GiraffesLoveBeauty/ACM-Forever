"""Read existing effective-label rules; never rewrites predictions or journals."""
import json
import sys
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from .engine import key
from ..problem_tags import problem_tags

ROOT = Path(__file__).resolve().parents[4]
SOURCE_MODULE = ROOT / "experiments/tags/ACM_Forever_Chinese_Tags_V0.3"
MODULE = SOURCE_MODULE if SOURCE_MODULE.is_dir() else Path(__file__).parent / "label_runtime"


@lru_cache(maxsize=1)
def vocabulary():
    taxonomy = json.loads((MODULE / "tag_taxonomy_v0.3.json").read_text(encoding="utf-8"))
    mapping = json.loads((MODULE / "cf_mapping_v0.3.json").read_text(encoding="utf-8"))
    tags = {t["id"]: t for t in taxonomy["tags"] if t["tag_kind"] == "specific"}
    return tags, mapping["exact"]


def read_views(root, override_file=None):
    root = Path(root)
    override = Path(override_file) if override_file else root.parent / "local_tag_management/overrides.jsonl"
    if not (root / "catalog/current.json").exists():
        if any(p.exists() and p.stat().st_size for p in (override, root / "manual/overrides.jsonl")):
            raise ValueError("人工标签存在但自动标签目录缺失")
        return []
    # The experimental library currently uses top-level imports. Reuse its public
    # batch query instead of reimplementing manual add/remove/reset semantics.
    module_path = str(MODULE)
    if module_path not in sys.path:
        sys.path.insert(0, module_path)
    from problem_processing.repository import Repository
    from tag_management.service import TagManager
    repo = Repository(root)
    folder = repo.current()
    problems, _ = repo.snapshot(folder)
    manager = TagManager(folder / "auto_tags.jsonl", override) if override.exists() else repo.manager(folder)
    return manager.get_effective_tags_many(list(problems))


def project(catalog, views):
    tags, cf_exact = vocabulary()
    names = {t["name_zh"]: tid for tid, t in tags.items()}
    index = {}
    for view in views:
        platform = view["platform"]
        if platform not in {"codeforces", "atcoder", "luogu"}:
            continue
        pid = view.get("problem_id")
        source_key = view["problem_key"]
        if not pid:
            parts = source_key.split(":")
            pid = "cf_" + parts[1] + parts[2] if platform == "codeforces" and len(parts) == 3 else parts[-1]
            if platform == "atcoder":
                path = urlsplit(view.get("source_url") or "").path
                if "/tasks/" in path:
                    pid = path.split("/tasks/", 1)[1].strip("/")
        identity = key(platform, pid)
        if identity in index and index[identity] != view:
            raise ValueError("多个持久标签身份对应同一题目，需先核验")
        index[identity] = view
    for row in catalog:
        row["problem_key"] = key(row["platform"], row["problem_id"])
        view = index.get(row["problem_key"])
        if view is not None:
            # Explicitly empty overrides remain empty; never fall back to raw tags.
            selected = [dict(t) for t in view["effective_tags"] if t["id"] in tags]
            row.update(algorithm_tags=selected, label_source="effective_tags",
                       label_status=view["review_status"], source_problem_key=view["problem_key"])
        else:
            selected = {}
            for raw in problem_tags(row.get("tags")):
                tid = cf_exact.get(raw.casefold(), {}).get("tag_id") if row["platform"] == "codeforces" else None
                tid = tid or (raw if raw in tags else names.get(raw))
                if tid in tags:
                    selected[tid] = {"id": tid, "name_zh": tags[tid]["name_zh"], "source": "cf_rule_mapping" if row["platform"] == "codeforces" else "source_tag"}
            row.update(algorithm_tags=list(selected.values()), label_source="source_mapping", label_status="auto")
    return catalog
