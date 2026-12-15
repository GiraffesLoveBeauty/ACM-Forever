import { test, expect } from '@playwright/test';

test('member gets recommendations, saves feedback and resumes the problem bank', async ({ page }, testInfo) => {
  // The fixture owns a temporary database and disables background sync engines.
  await page.route(/^https?:\/\/(?!127\.0\.0\.1:|localhost:)/, route => route.abort());
  const login = await page.request.post('/api/auth/login', {
    data: { qq_id: '10000001', password: 'Browser-fixture-only!2026' },
  });
  expect(login.status()).toBe(200);
  await page.goto('/my-problems.html?platform=all');
  const panel = page.getByRole('region', { name: '个性化推题' });
  await panel.getByRole('button', { name: '查看推荐' }).click();
  await expect(panel.locator('.recommendation-card').first()).toBeVisible();
  await expect(panel).toContainText('不代表人工确认');
  await expect(panel).toContainText('覆盖不完整');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('recommendations.png'), fullPage: true });
  const card = panel.locator('.recommendation-card').first();
  const name = await card.locator('h3 a').textContent();
  await card.getByRole('button', { name: '暂时跳过' }).click();
  await expect(panel.getByRole('status')).toHaveText(/已跳过，(?:并补上了新题|暂时没有合适的新题可补)。/);
  await expect(panel.getByRole('link', { name, exact: true })).toHaveCount(0);
  const next = panel.locator('.recommendation-card').first();
  await expect(next).toBeVisible();
  await next.locator('h3 a').click();
  await expect(page).toHaveURL(/\/problem\.html\?/);
  await page.getByRole('link', { name: '返回题库' }).click();
  await expect(page).toHaveURL(/\/my-problems\.html\?platform=all/);
});
