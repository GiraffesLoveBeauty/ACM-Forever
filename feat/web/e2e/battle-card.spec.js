import { expect, test } from '@playwright/test';

test('one personal battle card updates the AC share and latest solve per platform', async ({
  page,
}) => {
  const login = await page.request.post('/api/auth/login', {
    data: { qq_id: '10000118', password: 'Browser-fixture-only!2026' },
  });
  expect(login.ok()).toBeTruthy();
  const profile = await (await page.request.get('/api/me/profile')).json();
  await page.goto('/home.html');
  const card = page.getByRole('region', { name: /战绩$/ });
  await expect(card).toHaveCount(1);
  for (const [id, label] of [
    ['codeforces', 'Codeforces'],
    ['luogu', '洛谷'],
  ]) {
    const tab = card.getByRole('tab', { name: new RegExp(label) });
    await tab.click();
    await expect(tab).toHaveAttribute('aria-selected', 'true');
    const share = Math.round((profile.platform_counts[id] / profile.total_count) * 100);
    await expect(card.getByText(`占 ${share}%`, { exact: true })).toBeVisible();
    const latest = profile.recent_ac.find((item) => item.platform === id);
    await expect(card.locator('.battle-recent')).toContainText(latest.problem_name);
  }
  await card.getByRole('tab', { name: /AtCoder/ }).click();
  await expect(card.locator('.battle-recent')).toContainText('还没有绑定账号');
  await expect(card.getByText('占 0%', { exact: true })).toBeVisible();
});
