import tempfile
import unittest
from pathlib import Path

from feat.api.acm_api.database import connect_db


class RetiredCredentialTests(unittest.IsolatedAsyncioTestCase):
    async def test_upgrade_removes_credentials_and_preserves_submissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            db = await connect_db(path)
            try:
                await db.execute("CREATE TABLE member_platform_credentials "
                                 "(qq_id TEXT, platform TEXT, secret TEXT, updated_at INTEGER)")
                await db.execute("INSERT INTO member_platform_credentials VALUES ('1','luogu','fixture',1)")
                await db.execute("INSERT INTO submissions (user_qq_id,platform,problem_id,submit_time) "
                                 "VALUES ('1','luogu','P1000',123)")
                await db.commit()
            finally:
                await db.close()
            for _ in range(2):
                db = await connect_db(path)
                try:
                    self.assertFalse(await db.execute_fetchall(
                        "SELECT 1 FROM sqlite_master WHERE name='member_platform_credentials'"))
                    rows = await db.execute_fetchall("SELECT problem_id,submit_time FROM submissions")
                    self.assertEqual([tuple(row) for row in rows], [("P1000", 123)])
                finally:
                    await db.close()
