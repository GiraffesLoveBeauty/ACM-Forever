import unittest

import test_forum_notifications as fixture


class AnnouncementTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ForumNotificationTests.asyncSetUp
    asyncTearDown = fixture.ForumNotificationTests.asyncTearDown
    url = "/api/announcements"
    data = {"title": "选拔赛", "category": "赛事", "publisher": "竞赛组", "body": "报名说明",
            "pinned": True, "events": [{"at": "2030-12-24T22:00", "label": "报名截止"}]}

    async def test_access_and_validation(self):
        for client, headers, status in [(self.public, {}, 401), (self.owner, self.headers[self.owner], 403),
                                        (self.admin, {}, 403)]:
            response = await client.post(self.url, headers=headers, json=self.data)
            self.assertEqual(response.status_code, status)
        for invalid in [{"title": " "}, {"category": "未知"}, {"pinned": "false"},
                        {"events": [{"at": "2030-02-30T11:00", "label": "比赛"}]}]:
            response = await self.admin.post(self.url, headers=self.headers[self.admin], json=self.data | invalid)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(await (await self.public.get(self.url)).get_json(), [])

    async def test_publish_replace_pin_edit_delete(self):
        headers = self.headers[self.admin]
        pin = None
        for title in ("选拔赛", "集训"):
            response = await self.admin.post(self.url, headers=headers, json=self.data | {"title": title, "expected_pin": pin})
            self.assertEqual(response.status_code, 201)
            pin = {"id": (await response.get_json())["id"], "version": 1}
        first, second = await (await self.public.get(self.url)).get_json()
        self.assertTrue(first["pinned"])
        self.assertFalse(second["pinned"])
        self.assertNotIn("body", first)
        url = self.url + "/" + str(second["id"])
        self.assertEqual((await self.admin.delete(url, headers=headers, json={"version": 1})).status_code, 409)
        edit = self.data | {"expected_pin": pin, "version": second["version"], "body": "报名延期"}
        self.assertEqual((await self.admin.put(url, headers=headers, json=edit)).status_code, 200)
        item = await (await self.public.get(url)).get_json()
        self.assertEqual(item["body"], "报名延期")
        self.assertEqual(item["events"], self.data["events"])
        self.assertTrue(item["pinned"])
        response = await self.admin.patch(url, headers=headers, json={"pinned": False, "version": item["version"]})
        self.assertEqual(response.status_code, 200)
        item = await (await self.public.get(url)).get_json()
        self.assertFalse(item["pinned"])
        response = await self.admin.delete(url, headers=headers, json={"version": item["version"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.public.get(url)).status_code, 404)

    async def test_stale_pin_cannot_replace_another_admins_choice(self):
        headers = self.headers[self.admin]
        for title in ("A", "B", "C"):
            response = await self.admin.post(self.url, headers=headers,
                                             json=self.data | {"title": title, "pinned": title == "A"})
            self.assertEqual(response.status_code, 201)
        a, c, b = await (await self.public.get(self.url)).get_json()
        stale = {"pinned": True, "version": 1, "expected_pin": {"id": a["id"], "version": 1}}
        response = await self.admin.patch(f"{self.url}/{b['id']}", headers=headers, json=stale)
        self.assertEqual(response.status_code, 200)
        for method in ("POST", "PUT", "PATCH"):
            url = self.url if method == "POST" else f"{self.url}/{c['id']}"
            response = await self.admin.open(url, method=method, headers=headers, json=self.data | stale)
            self.assertEqual(response.status_code, 409)
        rows = await (await self.public.get(self.url)).get_json()
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["title"] for row in rows if row["pinned"]], ["B"])
