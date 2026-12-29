import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route('**/api/auth/email-options', (route) =>
    route.fulfill({ json: { registration: true, mail: true, site_key: 'test' } }),
  );
  await page.route('https://challenges.cloudflare.com/turnstile/v0/api.js*', (route) =>
    route.fulfill({
      contentType: 'application/javascript',
      body: `window.turnstile={render(el,o){el.textContent='验证完成';o.callback(o.action);return 'id'},remove(){},reset(){}}`,
    }),
  );
});

test('QQ registration and overdue binding use the matching code purpose', async ({ page }) => {
  const qq = '12345678';
  const password = 'Example-Password-123!';
  const requests = [];
  for (const action of ['register', 'send-code', 'login']) {
    await page.route('**/api/auth/' + action, (route) => {
      requests.push([action, route.request().postDataJSON()]);
      if (action === 'login')
        return route.fulfill({
          status: 403,
          json: { code: 'EMAIL_BINDING_REQUIRED', message: '请绑定邮箱' },
        });
      return route.fulfill({ json: { success: true } });
    });
  }
  await page.goto('/login.html');
  const form = page.locator('.auth-card');
  await form.getByText('注册账号').click();
  await form.getByLabel('QQ 号').fill(qq);
  await expect(form.getByText(qq + '@qq.com', { exact: false })).toBeVisible();
  await form.getByLabel('昵称').fill('Demo');
  await form.getByText('获取验证码').click();
  await expect(form.getByText(/秒后重发/)).toBeVisible();
  await form.getByLabel('邮箱验证码').fill('001234');
  await form.getByLabel('设置新密码').fill(password);
  await form.getByLabel('确认密码').fill(password);
  await form.getByText('立即注册').click();
  await expect(form.getByText(/注册成功/)).toBeVisible();
  expect(requests[0]).toEqual([
    'send-code',
    { qq_id: qq, purpose: 'register', turnstile_token: 'email_register' },
  ]);
  expect(requests[1]).toEqual(['register', { qq_id: qq, name: 'Demo', password, code: '001234' }]);
  await form.getByLabel('密码', { exact: true }).fill(password);
  await form.getByRole('button', { name: '登录', exact: true }).click();
  await form.getByText('获取验证码').click();
  await expect(form.getByText(/秒后重发/)).toBeVisible();
  expect(requests[3]).toEqual([
    'send-code',
    { qq_id: qq, purpose: 'bind', turnstile_token: 'email_bind' },
  ]);
  await form.getByLabel('邮箱验证码').fill('002345');
  await form.getByRole('button', { name: '绑定并登录' }).click();
  await expect.poll(() => requests[4]?.[1]?.email_code).toBe('002345');
});

test('signed-in member binds from deadline reminder', async ({ page, context }) => {
  const login = await context.request.post('/api/auth/login', {
    data: { qq_id: '10000001', password: 'Browser-fixture-only!2026' },
  });
  expect(login.ok()).toBeTruthy();
  await page.route('**/api/auth/me', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), email_binding_deadline: 2000000000 },
    });
  });
  await page.route('**/api/auth/send-code', (route) => route.fulfill({ json: { success: true } }));
  await page.route('**/api/auth/bind-email', (route) => route.fulfill({ json: { success: true } }));
  await page.goto('/index.html');
  await page.getByRole('button', { name: '绑定邮箱', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: '绑定邮箱' });
  await dialog.getByText('获取验证码').click();
  await expect(dialog.getByText(/秒后重发/)).toBeVisible();
  await dialog.getByLabel('邮箱验证码').fill('123456');
  await dialog.getByText('确认绑定').click();
  await expect(page.locator('.email-reminder')).toHaveCount(0);
});

test('admin can inspect mail history without editing limits', async ({ page, context }) => {
  const login = await context.request.post('/api/auth/login', {
    data: { qq_id: '10000003', password: 'Browser-fixture-only!2026' },
  });
  expect(login.ok()).toBeTruthy();
  await page.goto('/admin.html?section=email');
  await expect(page.getByText('近 7 天记录')).toBeVisible();
  await expect(page.locator('.mail-panel tbody tr')).toHaveCount(7);
  await expect(page.getByLabel('允许公开注册')).toBeDisabled();
  await expect(page.getByLabel('全站 / 自然日')).toHaveValue('100');
});

test('root confirms first opening and updates limits', async ({ page, context }) => {
  const login = await context.request.post('/api/auth/login', {
    data: { qq_id: '10000003', password: 'Browser-fixture-only!2026' },
  });
  expect(login.ok()).toBeTruthy();
  let saved;
  await page.route('**/api/admin/email', async (route) => {
    const request = route.request();
    if (request.method() === 'POST') saved = request.postDataJSON();
    const res = await route.fetch({ method: 'GET', postData: '' });
    const data = await res.json();
    await route.fulfill({
      json: {
        ...data,
        editable: true,
        resend: true,
        turnstile: true,
        settings: saved || data.settings,
        deadline: saved ? 2000000000 : null,
      },
    });
  });
  await page.goto('/admin.html?section=email');
  await page.getByLabel('允许公开注册').check();
  await page.getByLabel('全站 / 自然日').fill('80');
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: '保存设置' }).click();
  await expect(page.getByText(/绑定截止时间/)).toBeVisible();
  expect(saved).toMatchObject({ site_day: 80, registration: true });
});

test('settings allows binding before public registration opens', async ({ page, context }) => {
  const qq = '10000001';
  const login = await context.request.post('/api/auth/login', {
    data: { qq_id: qq, password: 'Browser-fixture-only!2026' },
  });
  expect(login.ok()).toBeTruthy();
  await page.route('**/api/auth/email-options', (route) =>
    route.fulfill({ json: { registration: false, mail: true, site_key: 'test' } }),
  );
  await page.route('**/api/auth/send-code', (route) => {
    expect(route.request().postDataJSON()).toEqual({
      purpose: 'bind',
      turnstile_token: 'email_bind',
    });
    return route.fulfill({ json: { success: true } });
  });
  await page.route('**/api/auth/bind-email', (route) => {
    expect(route.request().postDataJSON()).toEqual({ code: '123456' });
    return route.fulfill({ json: { success: true } });
  });
  await page.goto('/home.html');
  await expect(page.locator('.email-reminder')).toHaveCount(0);
  await page.locator('.workspace-links a[href="/account-settings.html"]').click();
  await expect(page).toHaveURL(/account-settings\.html$/);
  await page.reload();
  const security = page.getByRole('region', { name: '账号安全' });
  await expect(security.getByText('未绑定')).toBeVisible();
  await expect(security.getByText(qq + '@qq.com')).toBeVisible();
  await expect(security.getByRole('link', { name: '修改密码' })).toHaveAttribute(
    'href',
    '/change-password.html?next=/account-settings.html',
  );
  await expect(page.locator('.settings-profile')).toBeVisible();
  await expect(page.locator('.oj-bindings')).toBeVisible();
  await security.getByRole('button', { name: '绑定邮箱' }).click();
  const dialog = page.getByRole('dialog', { name: '绑定邮箱' });
  await dialog.getByText('获取验证码').click();
  await expect(dialog.getByText(/秒后重发/)).toBeVisible();
  await dialog.getByLabel('邮箱验证码').fill('123456');
  await dialog.getByText('确认绑定').click();
  await expect(security.getByText('已绑定')).toBeVisible();
  await expect(page.locator('.email-reminder')).toHaveCount(0);
});
