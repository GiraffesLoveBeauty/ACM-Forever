import { test, expect } from '@playwright/test';

for (const authFirst of [false, true]) {
  for (const [target, endpoint, content] of [
    ['/index.html', '/api/announcements', '.bulletins[data-ready=true]'],
    ['/forum.html', '/api/forum/posts', '.forum-post-card'],
    ['/post.html?id=1', '/api/forum/posts/1', '.forum-article-header h1'],
    ['/leaderboard.html', '/api/community/leaderboard', '.leaderboard-main table tbody tr'],
  ]) {
    test(`${target} loads when ${authFirst ? 'authentication' : 'public data'} finishes first`, async ({
      page,
      context,
    }) => {
      const login = await context.request.post('/api/auth/login', {
        data: { qq_id: '10000001', password: 'Browser-fixture-only!2026' },
      });
      expect(login.status()).toBe(200);
      const errors = [];
      page.on('pageerror', (error) => errors.push(error.message));
      let releaseAuth, releaseData;
      const requests = [];
      async function expectPublicContent(request) {
        const visible = page.locator(content).first();
        if (target !== '/leaderboard.html') {
          await expect(visible).toBeVisible();
          return;
        }
        const response = await request.response();
        expect(response?.status()).toBe(200);
        const { rows } = await response.json();
        expect(rows.length).toBeGreaterThan(0);
        const [firstRow] = rows;
        await expect(visible.getByText(firstRow.name, { exact: true })).toBeVisible();
        await expect(visible.locator('.rank-total-cell > b')).toHaveText(
          Number(firstRow.total_count).toLocaleString('en-US'),
        );
      }
      const authGate = new Promise((resolve) => {
        releaseAuth = resolve;
      });
      const dataGate = new Promise((resolve) => {
        releaseData = resolve;
      });
      await page.route('**/api/auth/me', async (route) => {
        const response = await route.fetch();
        await authGate;
        await route.fulfill({ response });
      });
      await page.route(
        (url) =>
          url.pathname === endpoint &&
          (endpoint !== '/api/forum/posts' || url.searchParams.get('sort') === 'latest'),
        async (route) => {
          requests.push(route.request());
          if (requests.length > 1) return route.continue();
          const response = await route.fetch();
          if (authFirst) await dataGate;
          // Identity confirmation disposes the initial App view, aborting this request.
          await route.fulfill({ response }).catch(() => {});
        },
      );
      try {
        await page.goto(target);
        await expect.poll(() => requests.length).toBe(1);
        if (!authFirst) await expectPublicContent(requests[0]);
        releaseAuth();
        await expect(
          page.getByRole('banner').getByRole('button', { name: '退出', exact: true }),
        ).toBeVisible();
        await expect.poll(() => requests.length).toBe(2);
        releaseData();
        await expectPublicContent(requests[1]);
        if (target === '/forum.html')
          await expect(page.locator('#forum-feed')).not.toHaveAttribute('aria-busy', 'true');
        expect(errors).toEqual([]);
      } finally {
        releaseAuth();
        releaseData();
      }
    });
  }
}
