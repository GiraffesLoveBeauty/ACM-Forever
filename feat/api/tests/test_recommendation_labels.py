"""Exercise the existing persistent label manager with isolated synthetic data."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from feat.api.acm_api.recommendation import labels
from feat.api.tools.package_recommendation_resources import package, SOURCE


class PersistentLabelBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "labels"
        if str(labels.MODULE) not in sys.path:
            sys.path.insert(0, str(labels.MODULE))
        from problem_processing.repository import Repository
        from problem_processing.adapter import normalize
        from label_pipeline import TAXONOMY
        self.repo = Repository(self.root)
        self.problem = normalize({"problem_key": "atcoder:offline:offline_a", "platform": "atcoder",
                                  "contest_id": "offline", "problem_id": "offline_a", "original_title": "Synthetic only",
                                  "original_statement": "Print the sum of the given positive integers."})
        self.repo.import_records([self.problem], [{"problem_key": self.problem["problem_key"], "platform": "atcoder",
            "taxonomy_version": TAXONOMY["version"], "content_hash": self.problem["content_hash"],
            "specific_tag_ids": ["enumeration"], "provisional_tag_ids": [], "api_call_status": "success", "model": "offline-fixture"}])
        guard = patch("socket.socket.connect", side_effect=AssertionError("NO NETWORK"))
        guard.start(); self.addCleanup(guard.stop)

    def hashes(self):
        return {p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.rglob("*") if p.is_file()}

    def test_reads_existing_batch_query_without_writing(self):
        before = self.hashes()
        views = labels.read_views(self.root)
        self.assertEqual(views[0]["effective_tags"][0]["id"], "enumeration")
        self.assertEqual(self.hashes(), before)

    def test_internal_manual_deletion_and_reset_are_respected(self):
        self.repo.manager().change(self.problem["problem_key"], "remove", ["enumeration"])
        self.assertEqual(labels.read_views(self.root)[0]["effective_tags"], [])
        self.repo.manager().change(self.problem["problem_key"], "reset")
        self.assertEqual(labels.read_views(self.root)[0]["effective_tags"][0]["id"], "enumeration")

    def test_external_website_journal_takes_precedence(self):
        from tag_management.service import TagManager
        external = self.root.parent / "local_tag_management/overrides.jsonl"
        manager = TagManager(self.repo.current() / "auto_tags.jsonl", external)
        manager.change(self.problem["problem_key"], "remove", ["enumeration"])
        self.assertEqual(labels.read_views(self.root)[0]["effective_tags"], [])
        self.assertEqual(self.repo.manager().get_effective_tags(self.problem["problem_key"])["effective_tags"][0]["id"], "enumeration")

    def test_orphaned_manual_history_is_not_silently_ignored(self):
        unknown = self.root.parent / "unknown"
        override = self.root.parent / "other-overrides.jsonl"
        override.write_text("synthetic-nonempty", encoding="utf-8")
        with self.assertRaises(ValueError): labels.read_views(unknown, override)

    def test_changed_automatic_content_marks_retained_manual_tags_for_review(self):
        self.repo.manager().change(self.problem["problem_key"], "add", ["binary_search"])
        changed = {"problem_key": self.problem["problem_key"], "platform": "atcoder", "contest_id": "offline",
                   "problem_id": "offline_a", "original_title": "Synthetic only", "original_statement": "Print a different integer value."}
        self.repo.import_records([changed])
        view = labels.read_views(self.root)[0]
        self.assertEqual(view["review_status"], "needs_review")
        self.assertIn("binary_search", [t["id"] for t in view["effective_tags"]])

    def test_deployment_bundle_contains_only_reviewed_source_and_exact_assets(self):
        target = self.root.parent / "bundle"
        files = package(target)
        self.assertTrue(files)
        for relative in files:
            self.assertTrue(relative.endswith('.py') or relative in {
                'tag_taxonomy_v0.3.json', 'cf_mapping_v0.3.json', 'ai_annotation_prompt_v0.3.md'})
            self.assertEqual((target / relative).read_bytes(), (SOURCE / relative).read_bytes())
            self.assertFalse(any(p in {'data', 'outputs', 'cache', 'manual_labels', 'tests'} for p in Path(relative).parts))

    def test_deployment_packaging_refuses_to_overwrite(self):
        target = self.root.parent / "existing"
        target.mkdir()
        with self.assertRaises(FileExistsError): package(target)

    def test_feat_only_checkout_reads_real_effective_labels_from_bundled_library(self):
        checkout = self.root.parent / "deployment"
        api = checkout / "feat/api/acm_api"
        api.mkdir(parents=True)
        # Only source/assets; this mimics the flattened deployment without experiments/.
        original = labels.MODULE.parents[2] / "feat/api/acm_api"
        for file in original.iterdir():
            if file.is_file() and file.suffix in {'.py', '.json'}:
                shutil.copyfile(file, api / file.name)
        shutil.copytree(original / "recommendation", api / "recommendation", ignore=shutil.ignore_patterns('__pycache__', 'label_runtime'))
        package(api / "recommendation/label_runtime")
        env = dict(os.environ, PYTHONPATH=str(checkout))
        code = ('import sys,socket,json; socket.socket.connect=lambda *a: (_ for _ in ()).throw(AssertionError("NO NETWORK")); '
                'sys.modules["openai"]=sys.modules["httpx"]=None; '
                'from feat.api.acm_api.recommendation import labels; '
                'assert labels.MODULE.name=="label_runtime"; '
                'views=labels.read_views(sys.argv[1]); '
                'from problem_processing.adapter import normalize; '
                'normalize(json.loads(sys.argv[2])); '
                'print(json.dumps(views[0]["specific_tag_ids"]))')
        output = subprocess.check_output([sys.executable, '-B', '-X', 'utf8', '-c', code, str(self.root),
                                          json.dumps(self.problem)], cwd=checkout, env=env)
        self.assertEqual(json.loads(output), ['enumeration'])
