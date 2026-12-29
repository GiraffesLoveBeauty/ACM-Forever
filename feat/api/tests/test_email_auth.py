import os
from collections import defaultdict, deque
import secrets
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from feat.api.acm_api import backend_api, email_auth, email_policy
from feat.api.acm_api.auth_service import hash_password
from feat.api.acm_api.database import connect_db
from feat.api.app import create_app


class EmailAuthTests(unittest.IsolatedAsyncioTestCase):
    qq = "12345678"
    password = "Example-Password-123!"

    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "mail.db"
        self.enterContext(patch.dict(os.environ, ACM_DATABASE_PATH=str(self.path),
            ACM_WEBUI_SECRET_KEY="test-secret", ACM_PUBLIC_REGISTRATION="true",
            TURNSTILE_SITE_KEY="public", TURNSTILE_SECRET_KEY="private", TURNSTILE_HOSTNAMES="example.org",
            RESEND_API_KEY="test-only", RESEND_FROM="test@example.org",
            ACM_BOOTSTRAP_ROOT_QQ_ID=""))
        self.check = self.enterContext(patch.object(email_policy, "siteverify", side_effect=lambda token, ip: {
            "success": True, "hostname": "example.org", "action": "email_" + token.split(":")[0]}))
        self.deliver = email_auth.deliver
        self.mail = self.enterContext(patch.object(email_auth, "deliver", return_value=True))
        self.app = create_app()
        await self.enterAsyncContext(self.app.test_app())
        self.client = self.app.test_client()
        self.db = await connect_db(self.path)
        self.addAsyncCleanup(self.db.close)

    async def post(self, route, expected=200, **values):
        if route == "send-code":
            values.setdefault("turnstile_token", values["purpose"] + ":" + secrets.token_hex(16))
        response = await self.client.post("/api/auth/" + route, json={"qq_id": self.qq, **values})
        data = await response.get_json()
        self.assertEqual(response.status_code, expected, data)
        return data

    async def send(self, purpose):
        data = await self.post("send-code", purpose=purpose)
        qq, action, code = self.mail.await_args.args
        self.assertEqual((qq, action), (self.qq, purpose))
        self.assertRegex(code, "^[0-9]{6}$")
        self.assertNotIn(code, str(data))
        return code

    async def legacy(self):
        await self.db.execute("INSERT INTO users(qq_id,name) VALUES(?, 'old')", (self.qq,))
        await self.db.execute("INSERT INTO web_accounts(qq_id,password_hash,must_change_password,created_at,updated_at) VALUES(?,?,0,1,1)", (self.qq, hash_password(self.password)))
        await self.db.commit()

    async def me(self):
        return await (await self.client.get("/api/auth/me")).get_json()

    async def test_register_reset(self):
        code = await self.send("register")
        body = dict(name="member", role="root", password=self.password, code=code)
        await self.post("register", 201, **body)
        await self.post("register", 400, **body)
        login = await self.post("login", password=self.password)
        self.assertEqual(login["role"], "member")
        self.assertFalse(login["must_change_password"])
        self.assertIsNone((await self.me())["email_binding_deadline"])
        await self.db.execute("UPDATE email_codes SET issued=issued-61")
        await self.db.commit()
        new = self.password + "new"
        await self.post("reset-password", password=new, code=await self.send("reset"))
        self.assertFalse((await self.me())["authenticated"])
        await self.post("login", 401, password=self.password)
        await self.post("login", password=new)

    async def test_reset_unlocks_only_the_verified_account(self):
        await self.legacy()
        await self.db.execute("UPDATE web_accounts SET email_epoch=1")
        await self.db.commit()
        attempts = defaultdict(deque)
        with patch.object(backend_api, "_LOGIN_ATTEMPTS", attempts):
            for _ in range(backend_api._LOGIN_MAX_FAILURES):
                await self.post("login", 401, password="forgotten")
            await self.post("login", 429, password=self.password)
            ip = next(key for key in attempts if key.startswith("ip:"))
            failures = list(attempts[ip])
            code = await self.send("reset")
            new = self.password + "new"
            await self.post("reset-password", 400, password=new, code="invalid")
            await self.post("login", 429, password=self.password)
            await self.post("reset-password", password=new, code=code)
            self.assertEqual(list(attempts[ip]), failures)
            await self.post("login", password=new)

    async def test_legacy_qq_with_existing_deadline_keeps_login_without_redirecting_mail(self):
        self.qq = "0123456"
        await self.legacy()
        await self.db.execute("UPDATE email_policy SET deadline=1")
        await self.db.commit()
        await self.post("login", password=self.password)
        me = await self.me()
        self.assertTrue(me["authenticated"])
        self.assertIsNone(me["email_binding_deadline"])
        await self.post("send-code", 400, purpose="bind")
        self.mail.assert_not_awaited()

    async def test_first_window_requires_migration_of_active_legacy_accounts(self):
        await self.legacy()
        await self.db.execute("UPDATE web_accounts SET role='root'")
        await self.db.execute("DELETE FROM email_policy")
        await self.db.execute("DELETE FROM email_settings")
        await self.db.commit()
        root = self.qq
        self.qq = "0123456"
        await self.legacy()
        await email_auth.initialize(self.app, self.db)
        self.assertFalse((await email_policy.settings(self.db))["registration"])
        self.assertIsNone(await email_policy.deadline(self.db))
        login = await self.post("login", qq_id=root, password=self.password)
        headers = {"X-CSRF-Token": login["csrf_token"]}
        settings = dict(email_policy.DEFAULTS, registration=True)
        path = "/api/admin/email"
        response = await self.client.post(path, headers=headers, json=settings)
        self.assertEqual(response.status_code, 409)
        self.assertEqual((await response.get_json())["code"], "UNBINDABLE_ACCOUNTS")
        self.assertIsNone(await email_policy.deadline(self.db))
        accounts = "/api/admin/web-accounts"
        target = accounts + "/" + self.qq
        disabled = await self.client.patch(target, headers=headers, json={"is_active": False})
        self.assertEqual(disabled.status_code, 200)
        self.assertEqual((await self.client.post(path, headers=headers, json=settings)).status_code, 200)
        self.assertIsNotNone(await email_policy.deadline(self.db))
        enabled = await self.client.patch(target, headers=headers, json={"is_active": True})
        self.assertEqual(enabled.status_code, 400)
        for qq in ("0123457", "１２３４", "1234567890123"):
            response = await self.client.post(accounts, headers=headers, json={
                "qq_id": qq, "name": "test", "initial_password": self.password})
            self.assertEqual(response.status_code, 400)
        batch = await self.client.post(accounts + "/batch", headers=headers, json={"qq_ids": ["0123457"]})
        self.assertEqual((await batch.get_json())["skipped"][0]["reason"], "invalid_qq")

    async def test_deadline_and_recovery(self):
        await self.legacy()
        await self.post("login", password=self.password)
        due = (await self.me())["email_binding_deadline"]
        await email_auth.initialize(self.app, self.db)
        self.assertEqual(await email_policy.deadline(self.db), due)
        await self.db.execute("UPDATE email_policy SET deadline=1")
        await self.db.commit()
        self.assertFalse((await self.me())["authenticated"])
        blocked = await self.post("login", 403, password=self.password)
        self.assertEqual(blocked["code"], "EMAIL_BINDING_REQUIRED")
        code = await self.send("bind")
        await self.post("login", 401, password="incorrect", email_code=code)
        await self.post("login", password=self.password, email_code=code)
        self.assertTrue((await self.me())["authenticated"])
        await self.post("login", password=self.password)

    async def test_bind_in_session_before_registration_opens(self):
        await self.db.execute("DELETE FROM email_policy")
        settings = dict(email_policy.DEFAULTS, registration=False)
        await self.db.execute("UPDATE email_settings SET value=?", (json.dumps(settings),))
        await self.legacy()
        await self.post("send-code", 403, purpose="register")
        login = await self.post("login", password=self.password)
        before = await self.me()
        self.assertIsNone(before["email_binding_deadline"])
        self.assertFalse(before["email_bound"])
        payload = {"purpose": "bind", "turnstile_token": "bind:session"}
        denied = await self.client.post("/api/auth/send-code", json=payload)
        self.assertEqual(denied.status_code, 403)
        sent = await self.client.post("/api/auth/send-code", json=payload,
                                      headers={"X-CSRF-Token": login["csrf_token"]})
        self.assertEqual(sent.status_code, 200)
        qq, purpose, code = self.mail.await_args.args
        self.assertEqual((qq, purpose), (self.qq, "bind"))
        await self.post("bind-email", 403, code=code)
        response = await self.client.post("/api/auth/bind-email", json={"code": code},
                                          headers={"X-CSRF-Token": login["csrf_token"]})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone((await self.me())["email_binding_deadline"])
        self.assertTrue((await self.me())["email_bound"])
        self.assertIsNone(await email_policy.deadline(self.db))

    async def test_limits_and_purpose(self):
        code = await self.send("register")
        await self.post("send-code", 429, purpose="bind")
        await self.post("reset-password", 400, password=self.password, code=code)
        for _ in range(5):
            await self.post("register", 400, password=self.password, name="test", code="bad")
        await self.post("register", 400, password=self.password, name="test", code=code)
        await self.db.execute("UPDATE email_settings SET value=?", (json.dumps(dict(email_policy.DEFAULTS, registration=False)),))
        await self.db.commit()
        await self.post("send-code", 403, purpose="register")

    async def test_no_overwrite(self):
        await self.legacy()
        await self.post("register", 409, password=self.password+"new", name="test", code=await self.send("register"))
        await self.post("login", password=self.password)

    async def test_failed_delivery(self):
        self.mail.return_value = False
        await self.post("send-code", 503, purpose="register")
        await self.post("register", 400, password=self.password, name="test", code=self.mail.await_args.args[2])

    async def test_resend_request(self):
        async with self.app.app_context():
            with patch.object(email_auth.aiohttp, "ClientSession") as session:
                post = MagicMock()
                session.return_value.__aenter__.return_value.post = post
                response = post.return_value.__aenter__.return_value
                response.status = 200
                response.json = AsyncMock(return_value={"id": "test-id"})
                self.assertTrue(await self.deliver(self.qq, "bind", "000012"))
                self.assertEqual(post.call_args.args, ("https://api.resend.com/emails",))
                kwargs = post.call_args.kwargs
                self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-only")
                self.assertEqual(kwargs["json"]["to"], [self.qq + "@qq.com"])
                self.assertIn("000012", kwargs["json"]["text"])
                response.status = 403
                self.assertFalse(await self.deliver(self.qq, "bind", "000012"))

    async def test_code_expiry(self):
        code = await self.send("register")
        with patch.object(email_auth, "time") as clock:
            clock.time.return_value = 4102444800
            result = await self.post("register", 400, password=self.password, name="user", code=code)
        self.assertEqual(result["code"], "CODE_EXPIRED")

    def test_calendar(self):
        start = datetime.fromisoformat("2028-01-31T12:00:00+08:00")
        end = datetime.fromisoformat("2028-02-29T12:00:00+08:00")
        self.assertEqual(email_policy.month_later(start.timestamp()), end.timestamp())

    async def test_turnstile(self):
        await self.post("send-code", 400, purpose="register", turnstile_token="")
        self.check.assert_not_awaited()
        await self.post("send-code", 403, purpose="register", turnstile_token="bind:wrong")
        self.check.side_effect = None
        self.check.return_value = dict(success=True, hostname="bad.example.org", action="email_register")
        await self.post("send-code", 403, purpose="register")
        self.check.side_effect = TimeoutError()
        await self.post("send-code", 503, purpose="register")
        self.mail.assert_not_awaited()
        self.check.side_effect = None
        self.check.return_value = dict(success=True, hostname="example.org", action="email_register")
        await self.post("send-code", purpose="register", turnstile_token="same")
        await self.post("send-code", 403, purpose="register", turnstile_token="same")
        self.mail.assert_awaited_once()
        self.app.config["TURNSTILE_SECRET_KEY"] = ""
        await self.post("send-code", 503, purpose="register")

    async def test_admin_policy(self):
        await self.legacy()
        path = "/api/admin/email"
        self.assertEqual((await self.client.get(path)).status_code, 401)
        await self.db.execute("UPDATE web_accounts SET role='admin'")
        await self.db.commit()
        login = await self.post("login", password=self.password)
        headers = {"X-CSRF-Token": login["csrf_token"]}
        response = await self.client.get(path)
        data = await response.get_json()
        self.assertFalse(data["editable"])
        self.assertNotIn("private", str(data))
        policy = dict(data["settings"], site_day=1, cooldown=15)
        self.assertEqual((await self.client.post(path, headers=headers, json=policy)).status_code, 403)
        await self.db.execute("UPDATE web_accounts SET role='root'")
        await self.db.commit()
        self.assertEqual((await self.client.post(path, json=policy)).status_code, 403)
        self.assertEqual((await self.client.post(path, headers=headers, json=dict(policy,qq_day=0))).status_code, 400)
        self.assertEqual((await self.client.post(path, headers=headers, json=policy)).status_code, 200)
        result = await self.post("send-code", purpose="register")
        self.assertEqual(result["cooldown"], 15)
        await self.post("send-code", 429, purpose="bind", qq_id="12345679")
        stats = (await (await self.client.get(path)).get_json())["history"][0]
        self.assertEqual((stats["attempts"], stats["accepted"], stats["limited"]), (1,1,1))
        policy["registration"] = False
        await self.client.post(path, headers=headers, json=policy)
        await email_auth.initialize(self.app, self.db)
        await self.post("send-code", 403, purpose="register")
        self.assertEqual(await email_policy.deadline(self.db), data["deadline"])

    async def test_rolling_ip_and_qq_limits(self):
        async def limits(**values):
            settings = dict(email_policy.DEFAULTS, registration=True)
            settings.update(values)
            await self.db.execute("UPDATE email_settings SET value=?", (json.dumps(settings),))
            await self.db.commit()
        await limits(ip_hour=1)
        await self.send("register")
        await self.post("send-code", 429, purpose="reset", qq_id="777777")
        await self.db.execute("UPDATE email_codes SET issued=issued-3601")
        await limits(ip_day=1)
        await self.post("send-code", 429, purpose="reset", qq_id="777777")
        await limits(qq_day=1)
        await self.post("send-code", 429, purpose="bind")
        await self.post("send-code", purpose="reset", qq_id="777777")
        self.assertEqual(self.mail.await_count, 2)


class EmailSchemaTests(unittest.IsolatedAsyncioTestCase):
    async def test_standalone_database_has_schema_without_starting_binding_window(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "standalone.db"
            for _ in range(2):
                db = await connect_db(path)
                try:
                    self.assertIsNone(await email_policy.deadline(db))
                    for table in ("email_codes", "email_settings", "email_daily", "email_tokens"):
                        async with db.execute(f"SELECT COUNT(*) FROM {table}") as cursor:
                            self.assertEqual((await cursor.fetchone())[0], 0)
                finally:
                    await db.close()
