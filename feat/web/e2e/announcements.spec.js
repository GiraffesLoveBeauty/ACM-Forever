import { test, expect } from '@playwright/test';

test('manage announcements and view them on the public homepage', async ({
  page,
  browser,
}, info) => {
  const title = '集训安排 ' + info.project.name;
  const admin = '/admin.html?section=announcements';
  const login = await page.request.post('/api/auth/login', {
    data: { qq_id: '10000003', password: 'Browser-fixture-only!2026' },
  });
  expect(login.ok()).toBeTruthy();
  await page.goto(admin);
  const panel = page.locator('.ann-admin');
  await panel.getByText('＋ 发布公告').click();
  await panel.getByLabel('标题').fill(title);
  await panel.getByLabel('正文').fill('第一阶段训练');
  await panel.getByLabel('置顶摘要').fill('请在周五前完成本周训练。');
  await panel.getByText('＋ 添加日程').click();
  await panel.getByLabel('日程名称').fill('提交截止');
  await panel.getByLabel('日程时间').fill('2099-12-24T22:00');
  await panel.getByText('确认发布').click();
  const row = panel.locator('article').filter({ hasText: title });
  await row.getByText('编辑').click();
  await panel.getByLabel('正文').fill('第二阶段训练');
  await panel.getByText('保存修改').click();
  await row.getByText('置顶', { exact: true }).click();
  await expect(row.getByText('取消置顶')).toBeVisible();
  const guest = await browser.newPage({
    baseURL: new URL(page.url()).origin,
    viewport: page.viewportSize(),
  });
  try {
    await guest.goto('/');
    await expect(guest.locator('.summit h1')).toHaveText(title);
    expect(
      await guest.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
    ).toBeTruthy();
    await guest.screenshot({ path: info.outputPath('home.png'), fullPage: true });
    await guest.getByText('提交截止', { exact: true }).click();
    await expect(guest.locator('dialog')).toContainText('第二阶段训练');
    await guest.getByLabel('关闭', { exact: true }).click();
    await guest.getByLabel('搜索公告').fill('未匹配内容');
    await expect(guest.getByText(/没有匹配的公告/)).toBeVisible();
    await row.getByText('取消置顶').click();
    await expect(row.getByText('置顶', { exact: true })).toBeVisible();
    page.once('dialog', (dialog) => dialog.accept());
    await row.getByText('删除').click();
    await expect(row).toHaveCount(0);
    await guest.goto('/index.html');
    await expect(guest.getByText('暂时没有公告。')).toBeVisible();
    await guest.locator('.summit a').click();
    await expect(guest.locator('#forum-feed')).toBeVisible();
    await guest.goto('/index.html?view=grid&category=help');
    await expect(guest).toHaveURL(/forum\.html\?view=grid&category=help/);
    await expect(guest.locator('#forum-feed')).toBeVisible();
  } finally {
    await guest.close();
  }
});
