"""Real HTTP handlers with synthetic records and a disposable SQLite database."""
import asyncio
import json
import sqlite3
import time
import unittest
from contextlib import closing
from unittest.mock import patch

import aiosqlite
import test_api_contract as contract
from feat.api.acm_api.database import connect_db
from feat.api.acm_api.problem_listing import ListingConnection
from feat.api.acm_api.recommendation import engine, repository
from feat.api.acm_api.account_closure_service import PRIVATE_TABLES


class RecommendationAPITests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp_base = contract.ApiContractTests.asyncSetUp
    asyncTearDown_base = contract.ApiContractTests.asyncTearDown
    account_login = contract.ApiContractTests.account_login

    async def asyncSetUp(self):
        await self.asyncSetUp_base()
        # Requests use ASGI directly, without starting any background crawler.
        self.client = self.app.test_client()
        self.headers = await self.account_login(self.client, role="member")
        self.app.config["RECOMMENDATION_TAG_ROOT"] = self.db_path.parent / "missing-labels"
        self.app.extensions["recommendation_label_provider"] = lambda: []
        guard = patch("socket.socket.connect", side_effect=AssertionError("NO NETWORK"))
        guard.start(); self.addCleanup(guard.stop)
        for index, tag in enumerate(("binary search", "brute force", "sortings", "strings", "dsu")):
            await self.sql("INSERT INTO recommendations(platform,problem_id,problem_name,problem_rating,problem_url,tags) VALUES('codeforces',?,?,?,?,?)",
                           (f"cf_100{chr(65+index)}", f"Synthetic {index}", "800", f"https://codeforces.com/problemset/problem/100/{chr(65+index)}", tag))

    async def asyncTearDown(self):
        await self.asyncTearDown_base()

    async def sql(self, sql, args=()):
        db = await aiosqlite.connect(self.db_path, factory=ListingConnection)
        try:
            cursor = await db.execute(sql, args)
            result = await cursor.fetchall()
            await db.commit()
            return result
        finally:
            await db.close()

    async def plan(self, query="", *, client=None):
        response = await (client or self.client).get("/api/me/recommendations" + query)
        self.assertEqual(response.status_code, 200, await response.get_json())
        return await response.get_json()

    async def respond(self, plan, kind="skip", item=None, client=None, headers=None, **extra):
        return await (client or self.client).post("/api/me/recommendations/feedback", headers=self.headers if headers is None else headers,
                 json={"recommendation_id": plan["recommendation_id"], "problem_key": (item or plan["items"][0])["problem_key"], "kind": kind, **extra})

    async def test_member_can_get_explained_five_without_network(self):
        result = await self.plan()
        self.assertEqual(result["returned"], 5)
        self.assertEqual(len({r["problem_key"] for r in result["items"]}), 5)
        self.assertTrue(all(r["reasons"] and r["breakdown"] for r in result["items"]))
        self.assertEqual(result["real_api_calls"], 0)

    async def test_default_label_path_is_beside_database_not_working_directory(self):
        self.app.config.pop("RECOMMENDATION_TAG_ROOT")
        self.app.extensions.pop("recommendation_label_provider")
        with patch.dict("os.environ", {"TAG_DATA_ROOT": ""}):
            result = await self.plan()
        self.assertEqual(result["returned"], 5)
        self.assertTrue(all(row["label_source"] == "source_mapping" for row in result["items"]))

    async def test_refresh_is_stable_and_one_batch_persists(self):
        first = await self.plan(); second = await self.plan()
        self.assertEqual(first, second)
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_batches"))[0][0], 1)
        self.assertEqual(json.loads((await self.sql("SELECT payload_json FROM recommendation_batches"))[0][0]), first)

    async def test_latest_ac_invalidates_batch_and_alias_is_excluded(self):
        first = await self.plan()
        row = first["items"][0]
        await self.sql("INSERT INTO submissions(user_qq_id,platform,problem_id,submit_time) VALUES('12345678','codeforces',?,?)", (row["problem_id"].replace("cf_", ""), int(time.time())))
        second = await self.plan()
        self.assertNotEqual(first["recommendation_id"], second["recommendation_id"])
        self.assertNotIn(row["problem_key"], [r["problem_key"] for r in second["items"]])

    async def test_other_member_records_do_not_affect_my_profile(self):
        await self.sql("INSERT INTO submissions(user_qq_id,platform,problem_id,submit_time) VALUES('99999999','codeforces','cf_100A',1)")
        plan = await self.plan("?owner_qq_id=99999999&qq_id=99999999")
        self.assertEqual(plan["profile"]["solved_count"], 0)
        self.assertIn(engine.key("codeforces", "100A"), [r["problem_key"] for r in plan["items"]])

    async def test_feedback_is_idempotent_and_skip_changes_next_batch(self):
        first = await self.plan()
        response = await self.respond(first)
        self.assertEqual(response.status_code, 200)
        self.assertTrue((await response.get_json())["changed"])
        self.assertFalse((await (await self.respond(first)).get_json())["changed"])
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_feedback"))[0][0], 1)
        next_plan = await self.plan()
        self.assertNotEqual(first["recommendation_id"], next_plan["recommendation_id"])
        self.assertNotIn(first["items"][0]["problem_key"], [r["problem_key"] for r in next_plan["items"]])

    async def test_feedback_requires_csrf_and_session(self):
        plan = await self.plan()
        self.assertEqual((await self.respond(plan, headers={})).status_code, 403)
        anon = self.app.test_client()
        self.assertEqual((await anon.get("/api/me/recommendations")).status_code, 401)
        self.assertEqual((await self.respond(plan, client=anon)).status_code, 401)

    async def test_rejects_invalid_options_and_feedback(self):
        for query in ("?platform=evil", "?limit=0", "?limit=100", "?limit=x", "?level=evil"):
            self.assertEqual((await self.client.get("/api/me/recommendations" + query)).status_code, 400)
        plan = await self.plan()
        for kind in ("invalid", [], None):
            self.assertEqual((await self.respond(plan, kind)).status_code, 400)
        self.assertEqual((await self.respond(plan, owner_qq_id="99999999")).status_code, 400)
        self.assertEqual((await self.respond(plan, item={"problem_key": "codeforces:not-in-batch"})).status_code, 400)

    async def test_batch_ownership_cannot_be_forged(self):
        plan = await self.plan()
        await self.sql("UPDATE recommendation_batches SET owner_qq_id='99999999'")
        self.assertEqual((await self.respond(plan)).status_code, 404)

    async def test_expired_batch_rejects_feedback(self):
        plan = await self.plan()
        await self.sql("UPDATE recommendation_batches SET expires_at=1")
        self.assertEqual((await self.respond(plan)).status_code, 400)

    async def test_live_manual_empty_tags_replace_source_tags_and_invalidate(self):
        first = await self.plan()
        self.app.extensions["recommendation_label_provider"] = lambda: [{"problem_key": "codeforces:100:A", "platform": "codeforces", "effective_tags": [], "review_status": "corrected"}]
        second = await self.plan()
        row = next(r for r in second["items"] if r["problem_id"] == "cf_100A")
        self.assertEqual(row["algorithm_tags"], [])
        self.assertEqual(row["label_source"], "effective_tags")
        self.assertNotEqual(first["recommendation_id"], second["recommendation_id"])

    async def test_corrupt_effective_labels_fail_closed(self):
        def broken(): raise ValueError("synthetic-corruption")
        self.app.extensions["recommendation_label_provider"] = broken
        response = await self.client.get("/api/me/recommendations")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("synthetic-corruption", await response.get_data(as_text=True))
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_batches"))[0][0], 0)

    async def test_profile_query_is_read_only(self):
        response = await self.client.get("/api/me/recommendation-profile")
        self.assertEqual(response.status_code, 200)
        self.assertIn("platforms", await response.get_json())
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_batches"))[0][0], 0)

    async def test_additive_schema_is_idempotent_and_private_data_is_registered_for_closure(self):
        plan = await self.plan(); await self.respond(plan)
        db = await connect_db(self.db_path)
        try:
            self.assertEqual((await repository.rows(db, "SELECT COUNT(*) n FROM recommendation_feedback"))[0]["n"], 1)
        finally:
            await db.close()
        for table in ("recommendation_feedback", "recommendation_batches"):
            self.assertEqual(PRIVATE_TABLES[table], "owner_qq_id")

    async def test_new_policy_invalidates_stored_snapshot(self):
        first = await self.plan()
        with patch.object(repository, "POLICY", "rules-test-v2"):
            second = await self.plan()
        self.assertNotEqual(first["recommendation_id"], second["recommendation_id"])

    async def test_same_second_feedback_uses_operation_order(self):
        first = await self.plan()
        item = first["items"][0]
        with patch("feat.api.acm_api.recommendation.routes.time.time", return_value=int(time.time())):
            await self.respond(first, "too_hard")
            second = await self.plan()
            # A different item produces a second batch while keeping the first auditable.
            await self.respond(second, "too_easy")
            await self.respond(first, "useful", item=item)
        data = await self.plan()
        self.assertIn(item["problem_key"], [r["problem_key"] for r in data["items"]])

    async def test_due_time_crossing_invalidates_snapshot_without_db_write(self):
        now = int(time.time())
        await self.sql("INSERT INTO submissions(user_qq_id,platform,problem_id,submit_time) VALUES('12345678','codeforces','100A',?)", (now - 10,))
        await self.sql("INSERT INTO review_states(owner_qq_id,platform,problem_id,due_at) VALUES('12345678','codeforces','100A',?)", (now + 20,))
        with patch("feat.api.acm_api.recommendation.routes.time.time", return_value=now):
            first = await self.plan()
        with patch("feat.api.acm_api.recommendation.routes.time.time", return_value=now + 21):
            second = await self.plan()
        self.assertNotEqual(first["recommendation_id"], second["recommendation_id"])
        self.assertTrue(any(r["bucket"] == "review" and r["problem_id"] == "cf_100A" for r in second["items"]))

    async def test_multiple_connections_reuse_same_batch(self):
        other_client = self.app.test_client()
        async with self.client.session_transaction() as original_session:
            identity = dict(original_session)
        async with other_client.session_transaction() as other_session:
            other_session.update(identity)
        first, second = await asyncio.gather(self.plan(), self.plan(client=other_client))
        self.assertEqual(first, second)
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_batches"))[0][0], 1)

    async def test_label_read_allows_independent_write_and_reloads_changed_ac_data(self):
        calls = []

        def labels_with_concurrent_ac():
            calls.append(True)
            if len(calls) == 1:
                with closing(sqlite3.connect(self.db_path, timeout=0, factory=ListingConnection)) as writer:
                    writer.execute("BEGIN IMMEDIATE")
                    writer.execute(
                        "INSERT INTO submissions(user_qq_id,platform,problem_id,submit_time) "
                        "VALUES('12345678','codeforces','100A',0)"
                    )
                    writer.commit()
            return []

        self.app.extensions["recommendation_label_provider"] = labels_with_concurrent_ac
        plan = await self.plan()
        self.assertEqual(len(calls), 2)
        self.assertNotIn("cf_100A", [row["problem_id"] for row in plan["items"]])
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_batches"))[0][0], 1)

    async def test_auth_is_rechecked_after_read_before_saving_batch(self):
        def labels_after_credential_change():
            with closing(sqlite3.connect(self.db_path, timeout=0)) as writer:
                writer.execute("UPDATE web_accounts SET credential_version=credential_version+1 WHERE qq_id='12345678'")
                writer.commit()
            return []

        self.app.extensions["recommendation_label_provider"] = labels_after_credential_change
        response = await self.client.get("/api/me/recommendations")
        self.assertEqual(response.status_code, 401, await response.get_json())
        self.assertEqual((await self.sql("SELECT COUNT(*) FROM recommendation_batches"))[0][0], 0)
