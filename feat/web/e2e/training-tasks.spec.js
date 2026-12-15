import { test, expect } from '@playwright/test';
const password = 'Browser-fixture-only!2026';
const local = (stamp) => new Date(stamp + 8 * 3600000).toISOString().slice(0, 16);
async function login(context, qq) {
  // Stop fixture requests, not Edge's transient browser-owned download page.
  await Promise.all(
    context
      .pages()
      .filter((page) => page.url().startsWith('http://127.0.0.1:'))
      .map((page) => page.goto('about:blank')),
  );
  const response = await context.request.post('/api/auth/login', { data: { qq_id: qq, password } });
  expect(response.status()).toBe(200);
  const identity = await context.request.get('/api/auth/me');
  expect(identity.status()).toBe(200);
  expect((await identity.json()).qq_id).toBe(qq);
  return (await response.json()).csrf_token;
}

test('assigned task publish, frozen progress, member entry and statement round trip', async ({
  page,
  context,
}, testInfo) => {
  await login(context, '10000003');
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/admin.html?section=training');
  await page.getByRole('button', { name: '＋ 新建训练任务', exact: true }).click();
  const title = '端到端题单 ' + testInfo.project.name + ' ' + Date.now();
  await page.getByLabel('任务标题', { exact: true }).fill(title);
  await page.getByLabel('训练说明', { exact: true }).fill('合成数据验收：所有题均为必做题。');
  await page.getByLabel('标准题号', { exact: true }).fill('2A 1A 1A');
  await page.getByRole('button', { name: '校验并添加题号', exact: true }).click();
  await expect(page.getByText('合成训练题一', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '下一步', exact: true }).click();
  await page.getByLabel('训练任务测试组', { exact: true }).check();
  await page.getByLabel('开始时间', { exact: true }).fill(local(Date.now() - 2 * 86400000));
  await page.getByRole('button', { name: '保存并预览发放', exact: true }).click();
  await expect(page.getByRole('row').filter({ hasText: '训练任务未开户成员' })).toBeVisible();
  await expect(page.getByRole('button', { name: '确认发布任务', exact: true })).toBeDisabled();
  await page.getByLabel('我已确认以上排除原因，仍向有效成员发放。', { exact: true }).check();
  await page.screenshot({ path: testInfo.outputPath('publish-preview.png'), fullPage: true });
  await page.getByRole('button', { name: '确认发布任务', exact: true }).click();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  const taskId = new URL(page.url()).searchParams.get('task_id');
  await page.getByRole('button', { name: '完成情况', exact: true }).click();
  const table = page.getByRole('table', { name: '成员完成情况' });
  const member = table.getByRole('row').filter({ hasText: '训练测试姓名甲' });
  await expect(member).toContainText('1 / 2 题');
  const bar = member.getByRole('progressbar', { name: '训练测试姓名甲的做题进度' });
  await expect(bar).toHaveAttribute('aria-valuenow', '1');
  await expect(bar).toHaveAttribute('aria-valuemax', '2');
  await expect(bar.locator('.tt-problem-cell')).toHaveText(['1', '2']);
  await expect(bar.locator('.tt-problem-cell').nth(0)).not.toHaveClass(/is-ac/);
  await expect(bar.locator('.tt-problem-cell').nth(1)).toHaveClass(/is-ac/);
  await expect(bar.locator('.tt-problem-cell').nth(1)).toHaveAttribute('title', /cf_1A.*AC/);
  // A filtered page must still export the entire fixed training audience.
  await page.getByPlaceholder('真实姓名、昵称或 QQ').fill('训练测试姓名甲');
  await page.getByRole('button', { name: '筛选成员', exact: true }).click();
  await expect(table.getByRole('progressbar')).toHaveCount(1);
  const downloading = page.waitForEvent('download');
  await page.getByRole('button', { name: '导出 Excel', exact: true }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe(title + '-完成情况.xlsx');
  const exported = testInfo.outputPath('training-progress.xlsx');
  await download.saveAs(exported);
  const { readFile } = await import('node:fs/promises');
  const bytes = await readFile(exported);
  expect(bytes.subarray(0, 2).toString()).toBe('PK');
  expect(bytes.length).toBeGreaterThan(3000);
  await expect(table).not.toContainText('10000118');
  await expect(table).not.toContainText('任务状态');
  await expect(table).not.toContainText('核验与账号');
  await member.getByRole('button', { name: '逐题证据', exact: true }).click();
  await expect(page.getByText(/提交 #801/)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('admin-progress.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await login(context, '10000118');
  await page.goto('/home.html');
  const shortcuts = page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: '训练与题目', exact: true }) })
    .first();
  await expect(shortcuts.getByRole('link')).toHaveText([
    '今日训练',
    '训练任务',
    '题库',
    '赛事复盘',
  ]);
  const passwordLink = page
    .getByRole('region', { name: '账号安全', exact: true })
    .getByRole('link', { name: '修改密码', exact: true });
  await expect(passwordLink).toBeVisible();
  await expect(passwordLink).toHaveAttribute('href', '/change-password.html?next=/home.html');
  await shortcuts.getByRole('link', { name: '训练任务', exact: true }).click();
  const card = page
    .locator('article')
    .filter({ has: page.getByRole('heading', { name: title, exact: true }) });
  await card.getByRole('link', { name: '查看任务 ↗', exact: true }).click();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  await expect(page.getByText(/提交 #801/)).toBeVisible();
  await page.route('**/api/me/training-tasks/*/refresh', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ message: '合成同步服务暂不可用，已有进度保留。' }),
    }),
  );
  await page.getByRole('button', { name: '刷新进度', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('已有进度保留');
  await expect(page.getByText('1 / 2 题', { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('member-detail-light.png'), fullPage: true });
  await page.getByRole('button', { name: '切换到墨夜', exact: true }).click();
  await expect(page.locator('html')).toHaveClass(/\btheme-ink\b/);
  await page.screenshot({ path: testInfo.outputPath('member-detail-dark.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.getByRole('link', { name: '查看题目', exact: true }).first().click();
  await page.getByRole('link', { name: '← 返回训练任务', exact: true }).click();
  await expect(page).toHaveURL(new RegExp('training-tasks.html.*task_id=' + taskId));
  expect((await context.request.get('/api/admin/training-tasks')).status()).toBe(403);
  expect(errors).toEqual([]);
});

test('unsaved internal task navigation keeps editor and query history stable', async ({
  page,
  context,
}) => {
  await login(context, '10000003');
  await page.goto('/admin.html?section=training&task_id=new&tab=edit&step=1');
  await page.getByLabel('任务标题', { exact: true }).fill('尚未保存的草稿');
  page.once('dialog', (dialog) => dialog.dismiss());
  await page.getByRole('button', { name: '返回列表', exact: true }).click();
  await expect(page.getByLabel('任务标题', { exact: true })).toHaveValue('尚未保存的草稿');
  expect(new URL(page.url()).searchParams.get('task_id')).toBe('new');
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: '返回列表', exact: true }).click();
  await expect(page.getByRole('button', { name: '＋ 新建训练任务', exact: true })).toBeVisible();
});

test('anonymous direct links preserve the full task destination', async ({ page }) => {
  await page.goto('/training-tasks.html?task_id=17&tab=history');
  await expect(page.getByRole('heading', { name: '欢迎回来', exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.get('next')).toBe(
    '/training-tasks.html?task_id=17&tab=history',
  );
});

async function createBoundaryTask(context, csrf, title) {
  const now = Math.floor(Date.now() / 1000);
  const response = await context.request.post('/api/admin/training-tasks', {
    headers: { 'X-CSRF-Token': csrf },
    data: {
      title,
      statuses: ['训练任务测试组'],
      starts_at: now - 86400,
      due_at: now + 86400,
      rule: 'period_ac',
      problems: [{ platform: 'codeforces', problem_id: '1A' }],
    },
  });
  expect(response.status()).toBe(201);
  return await response.json();
}

async function setBoundaryBinding(context, csrf, account) {
  const current = await (await context.request.get('/api/admin/members/10000119')).json();
  if ((current.cf_handle || '') === account) return;
  const response = await context.request.patch('/api/admin/members/10000119', {
    headers: { 'X-CSRF-Token': csrf },
    data: {
      cf_handle: account,
      expected_account_epoch: current.account_epoch,
      profile_revision: current.profile_revision,
      confirm_bindings: true,
      expected_bindings: {
        cf_handle: current.cf_handle,
        atcoder_handle: current.atcoder_handle,
        luogu_id: current.luogu_id,
        nowcoder_id: current.nowcoder_id,
      },
      binding_versions: current.binding_versions,
    },
  });
  expect([200, 202]).toContain(response.status());
}

test('saving keeps text entered after submission and preserves the unsaved leave guard', async ({
  page,
  context,
}, testInfo) => {
  const csrf = await login(context, '10000003');
  const task = await createBoundaryTask(context, csrf, '保存响应边界 ' + testInfo.project.name);
  await page.goto('/admin.html?section=training&task_id=' + task.id + '&tab=edit');
  const title = page.getByLabel('任务标题', { exact: true });
  await expect(title).toHaveValue(task.title);
  await title.fill('Submitted title');
  let release,
    submitted,
    held = false;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route('**/api/admin/training-tasks/' + task.id, async (route) => {
    if (route.request().method() !== 'PATCH' || held) return route.continue();
    held = true;
    submitted = route.request().postDataJSON();
    const response = await route.fetch();
    await gate;
    await route.fulfill({ response });
  });
  await page.getByRole('button', { name: '保存草稿', exact: true }).click();
  try {
    await expect.poll(() => Boolean(submitted)).toBe(true);
    await title.fill('Text entered during saving');
    await page.getByLabel('训练说明', { exact: true }).fill('Description entered during saving');
  } finally {
    release();
  }
  await expect(page.getByRole('button', { name: '保存草稿', exact: true })).toBeEnabled();
  await expect(title).toHaveValue('Text entered during saving');
  await expect(page.getByLabel('训练说明', { exact: true })).toHaveValue(
    'Description entered during saving',
  );
  const server = await (await context.request.get('/api/admin/training-tasks/' + task.id)).json();
  expect(server.title).toBe('Submitted title');
  page.once('dialog', (dialog) => dialog.dismiss());
  await page.getByRole('button', { name: '返回列表', exact: true }).click();
  await expect(title).toHaveValue('Text entered during saving');
  await page.screenshot({
    path: testInfo.outputPath('saving-retains-later-input.png'),
    fullPage: true,
  });
  await page.getByRole('button', { name: '保存草稿', exact: true }).click();
  await expect
    .poll(
      async () =>
        (await (await context.request.get('/api/admin/training-tasks/' + task.id)).json()).title,
    )
    .toBe('Text entered during saving');
});

test('first binding permits task refresh before a successful sync', async ({
  page,
  context,
}, testInfo) => {
  const csrf = await login(context, '10000003');
  await setBoundaryBinding(context, csrf, '');
  const task = await createBoundaryTask(context, csrf, '首次绑定边界 ' + testInfo.project.name);
  const headers = { 'X-CSRF-Token': csrf };
  const preview = await (
    await context.request.post('/api/admin/training-tasks/' + task.id + '/audience-preview', {
      headers,
      data: { version: task.version },
    })
  ).json();
  const published = await context.request.post(
    '/api/admin/training-tasks/' + task.id + '/publish',
    {
      headers: {
        ...headers,
        'Idempotency-Key': 'first-binding-' + testInfo.project.name + '-' + task.id,
      },
      data: {
        version: task.version,
        preview_token: preview.preview_token,
        confirm_exclusions: true,
      },
    },
  );
  expect(published.status()).toBe(200);
  await setBoundaryBinding(context, csrf, 'WaitingBindingFixture');
  await login(context, '10000119');
  const detail = await (await context.request.get('/api/me/training-tasks/' + task.id)).json();
  expect(detail.problems[0].verification).not.toBe('unbound');
  expect(detail.recipient.pending).toBe(true);
  await page.goto('/training-tasks.html?task_id=' + task.id);
  const refresh = page.getByRole('button', { name: '刷新进度', exact: true });
  await expect(refresh).toBeEnabled();
  let refreshRequests = 0;
  await page.route('**/api/me/training-tasks/' + task.id + '/refresh', (route) => {
    refreshRequests++;
    return route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ message: '合成同步暂不可用，已有进度保留。' }),
    });
  });
  await refresh.click();
  await expect.poll(() => refreshRequests).toBe(1);
  await expect(page.getByRole('alert')).toContainText('已有进度保留');
  await page.screenshot({
    path: testInfo.outputPath('first-binding-refresh-enabled.png'),
    fullPage: true,
  });
});

test('completion real names, search and ordered cells remain usable across widths and themes', async ({
  page,
  context,
}, testInfo) => {
  const csrf = await login(context, '10000003');
  const task = await createBoundaryTask(context, csrf, '进度布局验收 ' + testInfo.project.name);
  const base = '/api/admin/training-tasks/' + task.id;
  const preview = await (
    await context.request.post(base + '/audience-preview', {
      headers: { 'X-CSRF-Token': csrf },
      data: { version: task.version },
    })
  ).json();
  const published = await context.request.post(base + '/publish', {
    headers: {
      'X-CSRF-Token': csrf,
      'Idempotency-Key': 'completion-layout-' + testInfo.project.name + '-' + Date.now(),
    },
    data: { version: task.version, preview_token: preview.preview_token, confirm_exclusions: true },
  });
  expect(published.status()).toBe(200);
  await page.goto('/admin.html?section=training&task_id=' + task.id + '&tab=progress');
  const table = page.getByRole('table', { name: '成员完成情况' });
  const complete = table.getByRole('progressbar', { name: '训练测试姓名甲的做题进度' });
  const empty = table.getByRole('progressbar', { name: '未填写姓名的做题进度' });
  await expect(complete).toHaveAttribute('aria-valuetext', '已完成 1 / 1 题');
  await expect(empty).toHaveAttribute('aria-valuetext', '已完成 0 / 1 题');
  expect(await table.getByRole('columnheader').allTextContents()).toEqual([
    '成员 / 身份快照',
    '完成进度',
    '操作',
  ]);
  for (const [theme, label] of [
    ['original', '原版'],
    ['mist', '晨雾'],
    ['forest', '林绿'],
    ['sand', '暖砂'],
    ['ink', '墨夜'],
  ]) {
    await page.getByRole('button', { name: '切换到' + label, exact: true }).click();
    await expect(page.locator('html')).toHaveClass(new RegExp('\\btheme-' + theme + '\\b'));
    await expect(complete.locator('.tt-problem-cell.is-ac')).toHaveCSS(
      'background-color',
      theme === 'ink' ? 'rgb(169, 130, 255)' : 'rgb(130, 80, 223)',
    );
    for (const width of [1440, 768, 414, 360]) {
      await page.setViewportSize({ width, height: 960 });
      await expect(complete).toBeVisible();
      const track = await complete.boundingBox();
      expect(track.width).toBeGreaterThan(90);
      expect(
        await complete
          .locator('span')
          .evaluate(
            (fill) =>
              fill.getBoundingClientRect().width / fill.parentElement.getBoundingClientRect().width,
          ),
      ).toBeCloseTo(1, 2);
      await expect(empty.locator('.tt-problem-cell')).toHaveCount(1);
      await expect(empty.locator('.tt-problem-cell.is-ac')).toHaveCount(0);
      await expect(complete.locator('.tt-problem-cell.is-ac')).toHaveCount(1);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      ).toBe(true);
      expect(await table.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      await page.screenshot({
        path: testInfo.outputPath('completion-' + theme + '-' + width + '.png'),
        fullPage: true,
      });
      if (width === 1440)
        await table.screenshot({ path: testInfo.outputPath('completion-table-' + theme + '.png') });
    }
  }
  await page.getByPlaceholder('真实姓名、昵称或 QQ').fill('训练测试姓名甲');
  await page.getByRole('button', { name: '筛选成员', exact: true }).click();
  await expect(table.getByRole('progressbar')).toHaveCount(1);
  await expect(complete).toBeVisible();
  await page.reload();
  await expect(complete).toBeVisible();
  await expect(page.getByPlaceholder('真实姓名、昵称或 QQ')).toHaveValue('训练测试姓名甲');
  await page.getByPlaceholder('真实姓名、昵称或 QQ').fill('不存在的合成姓名');
  await page.getByRole('button', { name: '筛选成员', exact: true }).click();
  await expect(table).toContainText('没有符合筛选条件的成员。');
  await expect(table.getByRole('progressbar')).toHaveCount(0);
});

test('Luogu training task publishes from the catalog and opens for an unbound member', async ({
  page,
  context,
}, testInfo) => {
  const csrf = await login(context, '10000003');
  await setBoundaryBinding(context, csrf, '');
  await page.goto('/admin.html?section=training&task_id=new&tab=edit');
  const title = '洛谷发布验收 ' + testInfo.project.name + ' ' + Date.now();
  await page.getByLabel('任务标题', { exact: true }).fill(title);
  await page.getByRole('combobox', { name: '题目平台', exact: true }).selectOption('luogu');
  await page.getByRole('button', { name: '搜索题库', exact: true }).click();
  const catalog = page.locator('.tt-catalog-row').filter({ hasText: '合成洛谷训练题' });
  await expect(catalog).toBeVisible();
  await catalog.getByRole('button', { name: '添加', exact: true }).click();
  await expect(page.locator('.tt-problems')).toContainText('洛谷 P1001');
  await expect(page.locator('.tt-problems')).not.toContainText('完成进度不会自动更新');
  await page.getByRole('combobox', { name: '批量输入平台', exact: true }).selectOption('luogu');
  await expect(page.getByLabel('标准题号', { exact: true })).toHaveAttribute(
    'placeholder',
    'P1001 P1002 P1003',
  );
  // P1002 has no locally saved statement; its trusted original link still permits practice.
  await page.getByLabel('标准题号', { exact: true }).fill('P1001 p1002');
  await page.getByRole('button', { name: '校验并添加题号', exact: true }).click();
  await expect(page.locator('.tt-problem')).toHaveCount(2);
  await page.getByRole('button', { name: '下一步', exact: true }).click();
  await page.getByLabel('训练任务测试组', { exact: true }).check();
  await page.getByLabel('开始时间', { exact: true }).fill(local(Date.now() - 86400000));
  await page.getByRole('button', { name: '保存并预览发放', exact: true }).click();
  await page.getByLabel('我已确认以上排除原因，仍向有效成员发放。', { exact: true }).check();
  await page.screenshot({ path: testInfo.outputPath('luogu-publish-preview.png'), fullPage: true });
  const publication = page.waitForResponse(
    (response) => response.url().endsWith('/publish') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: '确认发布任务', exact: true }).click();
  expect((await publication).status()).toBe(200);
  await expect(page).toHaveURL(/tab=overview/);
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  const taskId = new URL(page.url()).searchParams.get('task_id');
  await login(context, '10000119');
  await page.goto('/training-tasks.html');
  const card = page
    .locator('article')
    .filter({ has: page.getByRole('heading', { name: title, exact: true }) });
  await expect(card).toContainText('有待核验的记录');
  await card.getByRole('link', { name: '查看任务 ↗', exact: true }).click();
  await expect(page.getByRole('button', { name: '绑定 Codeforces', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '刷新进度', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: '查看账号绑定', exact: true })).toBeVisible();
  await expect(page.locator('.tt-problem')).toHaveCount(2);
  await expect(page.locator('.tt-problem').first()).toContainText('待绑定 洛谷');
  await expect(
    page.locator('.tt-problem').last().getByRole('link', { name: '原题 ↗', exact: true }),
  ).toHaveAttribute('href', 'https://www.luogu.com.cn/problem/P1002');
  await page.screenshot({ path: testInfo.outputPath('luogu-member-task.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page
    .locator('.tt-problem')
    .first()
    .getByRole('link', { name: '查看题目', exact: true })
    .click();
  await expect(
    page.getByText('计算两个整数的和，仅用于训练任务自动化测试。', { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('heading', { name: '样例 1 · 输入', exact: true })).toBeVisible();
  await page.getByRole('link', { name: '← 返回训练任务', exact: true }).click();
  await expect(page).toHaveURL(new RegExp('training-tasks.html.*task_id=' + taskId));
  expect((await context.request.get('/api/admin/training-tasks')).status()).toBe(403);
});

test('Luogu historical AC is already credited and visible to the member without a date review', async ({
  page,
  context,
}, testInfo) => {
  const csrf = await login(context, '10000003');
  const headers = { 'X-CSRF-Token': csrf };
  const now = Math.floor(Date.now() / 1000);
  const created = await context.request.post('/api/admin/training-tasks', {
    headers,
    data: {
      title: '洛谷历史AC验收 ' + testInfo.project.name + ' ' + now,
      description: '历史AC直接完成，实际AC时间未知',
      statuses: ['训练任务测试组'],
      starts_at: now - 86400,
      due_at: now + 86400,
      rule: 'period_ac',
      luogu_snapshot: true,
      problems: [{ platform: 'luogu', problem_id: 'P1001' }],
    },
  });
  expect(created.status()).toBe(201);
  const task = await created.json();
  const preview = await context.request.post(
    `/api/admin/training-tasks/${task.id}/audience-preview`,
    { headers, data: { version: task.version } },
  );
  expect(preview.status()).toBe(200);
  const token = (await preview.json()).preview_token;
  const published = await context.request.post(`/api/admin/training-tasks/${task.id}/publish`, {
    headers: {
      ...headers,
      'Idempotency-Key': 'luogu-browser-' + testInfo.project.name + '-' + now,
    },
    data: { version: task.version, preview_token: token, confirm_exclusions: true },
  });
  expect(published.status()).toBe(200);
  await page.goto(`/admin.html?section=training&task_id=${task.id}&tab=progress`);
  const member = page
    .getByRole('table', { name: '成员完成情况' })
    .getByRole('row')
    .filter({ hasText: '训练测试姓名甲' });
  await expect(member).toContainText('1 / 1 题');
  await member.getByRole('button', { name: '逐题证据', exact: true }).click();
  await expect(
    page.locator('.tt-problems').getByText('AC 时间未知', { exact: false }),
  ).toBeVisible();
  await expect(page.getByLabel('公开审核原因', { exact: true })).toHaveCount(0);
  await expect(page.locator('.tt-problems')).toContainText('已完成 · 历史 AC');
  await page.screenshot({ path: testInfo.outputPath('luogu-admin-review.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await login(context, '10000118');
  await page.goto(`/training-tasks.html?task_id=${task.id}`);
  await expect(page.locator('.tt-problems')).toContainText('已完成 · 历史 AC');
  await expect(
    page.locator('.tt-problems').getByText('AC 时间未知', { exact: false }),
  ).toBeVisible();
  await expect(page.getByText('实际 AC：', { exact: false })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '保存 P1001 核验结果', exact: true })).toHaveCount(
    0,
  );
  await page.screenshot({ path: testInfo.outputPath('luogu-member-evidence.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await expect(page.getByText('已 AC，完成时段待确认', { exact: true })).toHaveCount(0);
});

test('fifty ordered cells wrap without moving scattered ACs on narrow screens', async ({
  page,
  context,
}, testInfo) => {
  await login(context, '10000003');
  const problems = Array.from({ length: 50 }, (_, index) => ({
    id: index + 1,
    position: index,
    platform: 'codeforces',
    problem_id: `cf_${index + 1}A`,
    problem_name: `合成题目 ${index + 1}`,
  }));
  const cells = problems.map((problem, index) => ({
    ...problem,
    completed: [1, 4, 49].includes(index),
    status: [1, 4, 49].includes(index) ? 'on_time' : 'pending',
  }));
  const task = {
    id: 999998,
    title: '多题逐格布局验收',
    state: 'published',
    phase: 'active',
    description: '',
    creator_name: '合成管理员',
    statuses: ['合成训练组'],
    starts_at: 1795593600,
    due_at: 1795680000,
    rule: 'period_ac',
    problems,
    audit: [],
  };
  await page.route('**/api/admin/training-tasks/999998', (route) => route.fulfill({ json: task }));
  await page.route('**/api/admin/training-tasks/999998/progress?*', (route) =>
    route.fulfill({
      json: {
        summary: {
          recipient_count: 1,
          on_time_count: 0,
          late_count: 0,
          pending_count: 0,
          completed_problem_count: 3,
          total_problem_count: 50,
          abnormal_count: 0,
        },
        items: [
          {
            id: 1,
            real_name: '合成逐题成员',
            account_status: 'active',
            status_snapshot: '合成训练组',
            completed_problems: 3,
            problem_count: 50,
            problem_cells: cells,
          },
        ],
        total: 1,
      },
    }),
  );
  await page.goto('/admin.html?section=training&task_id=999998&tab=progress');
  const bar = page.getByRole('progressbar', { name: '合成逐题成员的做题进度' });
  for (const width of [1440, 768, 414, 360]) {
    await page.setViewportSize({ width, height: 960 });
    await expect(bar.locator('.tt-problem-cell')).toHaveCount(50);
    await expect(bar.locator('.is-ac')).toHaveText(['2', '5', '50']);
    await expect(bar.locator('.tt-problem-cell').first()).not.toHaveClass(/is-ac/);
    const first = await bar.locator('.tt-problem-cell').first().boundingBox();
    const last = await bar.locator('.tt-problem-cell').last().boundingBox();
    expect(last.y).toBeGreaterThan(first.y);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    await page.screenshot({
      path: testInfo.outputPath(`ordered-cells-${width}.png`),
      fullPage: true,
    });
  }
});
