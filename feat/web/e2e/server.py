"""Disposable localhost fixture: never loads production data, secrets or sync jobs."""
import argparse
import contextlib
import asyncio
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

SYNC_CENTER_QQ_IDS = ("10000211", "10000212", "10000213")


async def run(port):
    with contextlib.ExitStack() as stack:
        # E2E_DB 指定持久化库路径；不指定则每次用临时库（浏览器测试用）。
        persistent_db = os.environ.get("E2E_DB")
        if persistent_db:
            database = Path(persistent_db).resolve()
            database.parent.mkdir(parents=True, exist_ok=True)
        else:
            temporary = stack.enter_context(tempfile.TemporaryDirectory(prefix="acm-browser-tests-"))
            database = Path(temporary) / "fixture.db"
        # Ignore inherited production configuration, including custom upload directories.
        for name in list(os.environ):
            if name.startswith("ACM_"):
                del os.environ[name]
        os.environ.update({
            "ACM_DATABASE_PATH": str(database),
            "ACM_WEBUI_SECRET_KEY": secrets.token_hex(32),
            "ACM_BOOTSTRAP_ROOT_QQ_ID": "",
            "ACM_BOOTSTRAP_ROOT_PASSWORD": "",
            "ACM_ACCOUNT_CLOSURE_ENABLED": "true",
            # 手动联调时可通过 E2E_* 传入洛谷登录态，验证带时间的记录同步。
            "ACM_LUOGU_COOKIE": os.environ.get("E2E_LUOGU_COOKIE", ""),
            "ACM_LUOGU_CSRF_TOKEN": os.environ.get("E2E_LUOGU_CSRF_TOKEN", ""),
        })
        from feat.api.acm_api.auth_service import hash_password
        from feat.api.acm_api.database import connect_db
        from feat.api.acm_api.cf_practice_jobs import PracticeJobs
        from feat.api.service_runtime import SyncEngine
        from feat.api.app import create_app
        from hypercorn.asyncio import serve
        from hypercorn.config import Config

        db = await connect_db(database)
        try:
            now = int(time.time())
            async with db.execute("SELECT COUNT(*) AS count FROM web_accounts") as cursor:
                already_seeded = (await cursor.fetchone())["count"] > 0
            if already_seeded:
                # 持久化库已有数据：跳过种子，直接起服务。
                config = Config()
                config.bind = [f"127.0.0.1:{port}"]
                await serve(create_app(), config)
                return
            encoded = hash_password("Browser-fixture-only!2026")
            for qq, role in [("10000001", "member"), ("10000002", "member"), ("10000003", "admin"),
                             ("10000004", "member"), ("10000005", "member"),
                             ("10000006", "member"), ("10000007", "member"),
                             ("10000008", "member"), ("10000009", "member")]:
                await db.execute("INSERT INTO users(qq_id,name) VALUES(?,?)", (qq, "浏览器测试" + role))
                await db.execute(
                    "INSERT INTO web_accounts(qq_id,password_hash,role,must_change_password,is_active,created_at,updated_at) "
                    "VALUES(?,?,?,0,1,?,?)", (qq, encoded, role, now, now),
                )
            for qq, name, active, has_account in [
                ("10000118", "训练任务成员A", 1, True), ("10000119", "训练任务成员B", 1, True),
                ("10000120", "训练任务停用成员", 0, True), ("10000121", "训练任务未开户成员", 1, False),
            ]:
                await db.execute("INSERT INTO users(qq_id,name,status) VALUES(?,?,'训练任务测试组')", (qq, name))
                if has_account:
                    await db.execute("INSERT INTO web_accounts(qq_id,password_hash,role,must_change_password,is_active,created_at,updated_at) VALUES(?,?,'member',0,?,?,?)", (qq, encoded, active, now, now))
            await db.execute("UPDATE users SET cf_handle='TrainingFixture',real_name='训练测试姓名甲' WHERE qq_id='10000118'")
            await db.execute("UPDATE users SET luogu_id='81234' WHERE qq_id='10000118'")
            await db.execute("INSERT INTO submissions(user_qq_id,platform,problem_id,problem_name,submit_time) VALUES('10000118','luogu','P1001','洛谷训练合成题',0)")
            # 合成近 120 天的 AC 记录，供个人中心「做题墙」演示与测试使用
            demo_heatmap_rows = []
            for index in range(48):
                demo_platform = "codeforces" if index % 3 else "luogu"
                demo_day_offset = (index * 5) % 120
                demo_rating = 800 + (index % 7) * 200
                demo_heatmap_rows.append(
                    (
                        "10000118",
                        demo_platform,
                        f"demo-{demo_platform[:2]}-{index:02d}",
                        f"合成训练题 {index:02d}",
                        str(demo_rating),
                        now - demo_day_offset * 86400 - 3600,
                    )
                )
            await db.executemany(
                "INSERT INTO submissions(user_qq_id,platform,problem_id,problem_name,problem_rating,submit_time)"
                " VALUES(?,?,?,?,?,?)",
                demo_heatmap_rows,
            )
            await db.execute("INSERT INTO user_platform_sync_state(user_qq_id,platform,binding_key,full_history_at,coverage_through_at,last_status,last_success_at) VALUES('10000118','codeforces','trainingfixture:1',?,?,'success',?)", (now, now, now))
            await db.execute("INSERT INTO submission_attempts(owner_qq_id,platform,external_submission_id,problem_id,verdict,submitted_at,created_at) VALUES('10000118','codeforces','fixture:801','cf_1A','OK',?,?)", (now-3600, now))
            for pid, name in [('cf_1A', '合成训练题一'), ('cf_2A', '合成训练题二')]:
                await db.execute("INSERT INTO recommendations(platform,problem_id,problem_name,problem_rating,problem_url,tags) VALUES('codeforces',?,?, '1000',?,'implementation')", (pid, name, 'https://codeforces.com/contest/' + pid[3:-1] + '/problem/A'))
            await db.execute("INSERT INTO recommendations(platform,problem_id,problem_name,problem_url,tags) VALUES('luogu','P1001','合成洛谷训练题','https://www.luogu.com.cn/problem/P1001','[]')")
            await db.execute("INSERT INTO crawler_problems(platform,problem_id,contest_id,problem_name,problem_url,metadata_json,statement_html,samples,sample_count,statement_language,requested_language,last_fetch_status,created_at,updated_at) VALUES('luogu','P1001','','合成洛谷训练题','https://www.luogu.com.cn/problem/P1001',?, '<h2>题目描述</h2><p>计算两个整数的和，仅用于训练任务自动化测试。</p>',?,1,'zh','zh','ok','2026-11-17','2026-11-17')", ('{"luogu":{"difficulty":1,"tag_ids":[]}}', '[{"input":"1 2\\n","output":"3\\n"}]'))
            for number in range(26):
                await db.execute(
                    "INSERT INTO users(qq_id,name,real_name,school,status,cf_handle,atcoder_handle,luogu_id,nowcoder_id,cjlu_username) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (str(21000000 + number), f"资料夹具{number:02}", None if number % 2 else f"合成姓名{number:02}",
                     "测试学校甲" if number % 2 else "测试学校乙", "测试现役" if number % 3 else "测试集训",
                     f"ProfileCF_{number}", f"ProfileAC_{number}", str(81000 + number), str(91000 + number), f"ProfileCampus_{number}"),
                )
            for index, qq_id in enumerate(SYNC_CENTER_QQ_IDS, 1):
                await db.execute(
                    "INSERT INTO users(qq_id,name,status,luogu_id) VALUES(?,?,'同步中心测试组',?)",
                    (qq_id, f"同步中心测试成员{index}", str(82000 + index)),
                )
                await db.execute(
                    "INSERT INTO user_platform_sync_state(user_qq_id,platform,last_status,sync_enabled,"
                    "last_error_code,last_error_message,last_attempt_at) "
                    "VALUES(?,'luogu','disabled',0,'access_restricted','洛谷用户开启了访问限制（HTTP 403）',?)",
                    (qq_id, now),
                )
            for number in range(1, 31):
                body = "## 思路\n\n仅用于自动化测试的内容。"
                if number == 30:
                    body = (
                        '## 多语言代码\n\n'
                        '```cpp\n#include <iostream>\nint main() { std::cout << "你好 <AC>"; return 0; }\n```\n\n'
                        '```python\ndef solve(n):\n    # 保留缩进\n    return "AC" * n\n```\n\n'
                        '```java\npublic class Main {\n    public static void main(String[] args) { System.out.println(42); }\n}\n```'
                    )
                await db.execute(
                    "INSERT INTO forum_posts(id,category_id,author_qq_id,title,body,status,created_at,updated_at,reviewed_at) "
                    "VALUES(?,2,'10000001',?,?,'published',?,?,?)",
                    (number, f"合成算法讨论 {number:02}", body, now - number, now, now),
                )
            await db.commit()
        finally:
            await db.close()
        # 默认不启动真实同步引擎，避免浏览器测试联网；
        # 手动联调时用 E2E_SYNC=1 启动，才能真正拉取 OJ 记录。
        if os.environ.get("E2E_SYNC") != "1":
            SyncEngine.start = AsyncMock()
            SyncEngine.close = AsyncMock()
            PracticeJobs.start = AsyncMock()
            PracticeJobs.close = AsyncMock()
        config = Config()
        config.bind = [f"127.0.0.1:{port}"]
        config.accesslog = None
        app = create_app()
        app.config["RECOMMENDATION_TAG_ROOT"] = Path(temporary) / "labels"
        sync_account = app.sync_engine.sync_account

        async def fixture_sync_account(qq_id, platforms, task, **kwargs):
            # Exercise real task submission without making Luogu requests.
            if qq_id in SYNC_CENTER_QQ_IDS:
                task.update(status="completed", result=dict.fromkeys(platforms, 0), finished_at=int(time.time()))
            else:
                await sync_account(qq_id, platforms, task, **kwargs)

        app.sync_engine.sync_account = fixture_sync_account
        await serve(app, config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("port must be between 1024 and 65535")
    asyncio.run(run(args.port))
