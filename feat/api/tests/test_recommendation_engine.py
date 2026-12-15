"""Synthetic, deterministic recommendation policy contracts. No network or database."""
import copy
import unittest

from feat.api.acm_api.recommendation import engine as e
from feat.api.acm_api.recommendation.labels import project

NOW = 1800000000


def problem(pid="cf_100A", platform="codeforces", rating=800, tags=("binary_search",)):
    return {"platform": platform, "problem_id": pid, "problem_key": e.key(platform, pid),
            "problem_name": "Synthetic " + pid, "problem_url": {"codeforces": "https://codeforces.com/problemset/problem/100/A",
            "atcoder": "https://atcoder.jp/contests/demo/tasks/" + pid, "luogu": "https://www.luogu.com.cn/problem/" + pid}[platform],
            "problem_rating": rating if platform != "luogu" else None, "native_difficulty": rating if platform == "luogu" else None,
            "algorithm_tags": [{"id": t, "name_zh": t, "source": "ai"} for t in tags],
            "label_source": "effective_tags", "label_status": "auto", "tags": "binary search"}


def solve(row, stamp=NOW - 100):
    return {"platform": row["platform"], "problem_id": row["problem_id"], "submit_time": stamp}


def attempt(row, verdict="WRONG_ANSWER", stamp=NOW - 50, sid="1"):
    return {"platform": row["platform"], "problem_id": row["problem_id"], "verdict": verdict,
            "submitted_at": stamp, "external_submission_id": sid}


class PolicyTests(unittest.TestCase):
    def run_plan(self, catalog=None, **kw):
        args = dict(catalog=catalog or [problem()], solved=[], attempts=[], sync=[], feedback=[], reviews=[], exposures=[], owner="12345678", now=NOW)
        args.update(kw)
        return e.recommend(**args)

    def test_cold_start_is_explicit_and_has_no_fabricated_weakness(self):
        result = self.run_plan()
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["profile"]["tags"], [])
        self.assertEqual(result["profile"]["platforms"]["codeforces"]["basis"], "self_assessment")
        self.assertEqual(result["items"][0]["bucket"], "consolidation")
        self.assertEqual(result["real_api_calls"], 0)

    def test_ac_alias_is_excluded_even_when_timestamp_unknown(self):
        row = problem()
        solved = solve(row, 0); solved["problem_id"] = "100-A"
        self.assertEqual(self.run_plan([row], solved=[solved])["items"], [])

    def test_successful_attempt_excludes_even_without_solved_row(self):
        self.assertEqual(self.run_plan(attempts=[attempt(problem(), "OK")])["items"], [])

    def test_future_success_is_not_used(self):
        self.assertEqual(len(self.run_plan(solved=[solve(problem(), NOW + 10)])["items"]), 1)

    def test_unknown_compile_and_testing_are_not_learning_failures(self):
        for verdict in ("TESTING", "COMPILATION_ERROR", "UNKNOWN", None):
            with self.subTest(verdict=verdict):
                result = self.run_plan(attempts=[attempt(problem(), verdict)])
                self.assertEqual(result["profile"]["unresolved_count"], 0)

    def test_failed_unsolved_problem_is_upsolve(self):
        result = self.run_plan(attempts=[attempt(problem())])
        self.assertEqual(result["items"][0]["bucket"], "upsolve")

    def test_one_multitag_problem_does_not_prove_all_tags_weak(self):
        row = problem(tags=("binary_search", "enumeration"))
        result = self.run_plan([row], attempts=[attempt(row), attempt(row)])
        self.assertTrue(all(t["status"] == "observed" for t in result["profile"]["tags"]))
        self.assertTrue(all(t["unresolved"] == 1 for t in result["profile"]["tags"]))

    def test_weakness_uses_distinct_unresolved_problems(self):
        catalog = [problem("cf_100" + letter) for letter in "ABC"]
        result = self.run_plan(catalog, attempts=[attempt(catalog[0]), attempt(catalog[1], sid="2")])
        self.assertEqual(result["profile"]["tags"][0]["status"], "needs_practice")
        row = next(i for i in result["items"] if i["problem_id"] == "cf_100C")
        self.assertEqual(row["bucket"], "weakness")

    def test_recent_distinct_successes_establish_platform_target(self):
        catalog = [problem("cf_100" + c, rating=1400) for c in "ABCDEF"]
        result = self.run_plan(catalog, solved=[solve(r) for r in catalog[:5]])
        p = result["profile"]["platforms"]["codeforces"]
        self.assertEqual((p["target"], p["rated_solved"], p["confidence"]), (1400, 5, "medium"))

    def test_platform_scales_are_independent(self):
        rows = [problem(), problem("abc_a", "atcoder", 200), problem("P1001", "luogu", 1)]
        result = self.run_plan(rows, platform="luogu")
        self.assertTrue(all(r["platform"] == "luogu" for r in result["items"]))
        self.assertEqual(result["profile"]["platforms"]["luogu"]["target"], 1)

    def test_atcoder_zero_is_valid_but_luogu_zero_is_unknown(self):
        self.assertEqual(e.difficulty(problem("abc_a", "atcoder", 0)), 0)
        self.assertIsNone(e.difficulty(problem("P1001", "luogu", 0)))

    def test_far_difficulty_never_fills_shortfall(self):
        result = self.run_plan([problem(rating=3000)])
        self.assertEqual(result["items"], [])
        self.assertTrue(result["warnings"])

    def test_only_explicit_due_review_may_recommend_solved(self):
        row = problem()
        review = {"platform": "codeforces", "problem_id": "100A", "due_at": NOW - 1, "review_count": 1}
        result = self.run_plan(solved=[solve(row)], reviews=[review])
        self.assertEqual(result["items"][0]["bucket"], "review")
        review["due_at"] = NOW + 1
        self.assertEqual(self.run_plan(solved=[solve(row)], reviews=[review])["items"], [])

    def test_skip_and_hard_cooldowns_expire(self):
        row = problem()
        for kind in ("skip", "too_hard"):
            f = {"problem_key": row["problem_key"], "platform": row["platform"], "kind": kind, "updated_at": NOW - 1}
            self.assertEqual(self.run_plan(feedback=[f])["items"], [])
            f["updated_at"] = NOW - 8 * e.DAY
            self.assertEqual(len(self.run_plan(feedback=[f])["items"]), 1)

    def test_feedback_shifts_target_but_is_capped(self):
        feedback = [{"problem_key": "codeforces:" + str(i), "platform": "codeforces", "kind": "too_easy", "updated_at": NOW} for i in range(20)]
        result = self.run_plan(feedback=feedback)
        self.assertEqual(result["profile"]["platforms"]["codeforces"]["target"], 1000)

    def test_latest_feedback_replaces_skip(self):
        row = problem()
        feedback = [{"problem_key": row["problem_key"], "platform": "codeforces", "kind": kind, "updated_at": NOW - 1} for kind in ("skip", "useful")]
        self.assertEqual(len(self.run_plan(feedback=feedback)["items"]), 1)

    def test_malformed_untrusted_and_conflicting_candidates_are_excluded(self):
        for url in ("javascript:alert(1)", "https://evil.invalid/a", "https://user@codeforces.com/x"):
            row = problem(); row["problem_url"] = url
            self.assertEqual(self.run_plan([row])["items"], [])
        row = problem(); row["label_status"] = "needs_review"
        self.assertEqual(self.run_plan([row])["items"], [])

    def test_diversity_returns_fewer_rather_than_five_same_tag(self):
        result = self.run_plan([problem("cf_100" + c) for c in "ABCDEFG"])
        self.assertEqual(len(result["items"]), 2)

    def test_unknown_difficulty_has_no_challenge_claim(self):
        row = self.run_plan([problem(rating=None)])["items"][0]
        self.assertFalse(row["difficulty_known"])
        self.assertNotEqual(row["bucket"], "challenge")

    def test_new_challenge_introduces_at_most_one_new_tag(self):
        row = problem(rating=1000, tags=("binary_search", "enumeration"))
        self.assertEqual(self.run_plan([row])["items"], [])
        row["algorithm_tags"] = row["algorithm_tags"][:1]
        self.assertEqual(self.run_plan([row])["items"][0]["bucket"], "challenge")

    def test_sync_coverage_is_not_inferred_from_missing_attempts(self):
        result = self.run_plan()
        self.assertEqual(result["profile"]["platforms"]["codeforces"]["coverage"], "partial_or_unknown")
        self.assertTrue(any("覆盖不完整" in r for r in result["items"][0]["reasons"]))

    def test_same_inputs_stable_without_mutation(self):
        rows = [problem("cf_100" + c, tags=(t,)) for c, t in zip("ABCD", ("binary_search", "enumeration", "simulation", "sorting"))]
        before = copy.deepcopy(rows)
        self.assertEqual(self.run_plan(rows), self.run_plan(rows))
        self.assertEqual(rows, before)

    def test_existing_scoring_breakdown_is_explainable(self):
        row = self.run_plan()["items"][0]
        self.assertGreaterEqual(row["score"], 0)
        self.assertLessEqual(row["score"], 100)
        self.assertEqual(set(row["breakdown"]), {"difficulty", "training_need", "review", "continuity", "novelty"})


class LabelProjectionTests(unittest.TestCase):
    def test_cf_exact_mapping_reuses_existing_vocabulary(self):
        row = problem()
        project([row], [])
        self.assertEqual(row["algorithm_tags"][0]["id"], "binary_search")

    def test_empty_manual_effective_set_does_not_restore_raw_tags(self):
        row = problem()
        view = {"problem_key": "codeforces:100:A", "platform": "codeforces", "effective_tags": [], "review_status": "corrected"}
        project([row], [view])
        self.assertEqual(row["algorithm_tags"], [])
        self.assertEqual(row["label_source"], "effective_tags")

    def test_manual_tag_and_status_propagate(self):
        row = problem()
        view = {"problem_key": "codeforces:100:A", "platform": "codeforces", "effective_tags": [{"id": "enumeration", "name_zh": "枚举", "source": "manual_add"}], "review_status": "needs_review"}
        project([row], [view])
        self.assertEqual(row["algorithm_tags"][0]["source"], "manual_add")
        self.assertEqual(row["label_status"], "needs_review")

    def test_provisional_tags_do_not_enter_mastery(self):
        row = problem("demo_a", "atcoder")
        view = {"problem_key": "atcoder:demo:demo_a", "platform": "atcoder", "effective_tags": [{"id": "pending_dp", "name_zh": "待细化"}], "review_status": "auto"}
        project([row], [view])
        self.assertEqual(row["algorithm_tags"], [])
