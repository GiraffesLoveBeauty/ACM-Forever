import { test, expect } from '@playwright/test';

const names = [
  '动态规划 DP',
  '二分',
  '单调队列',
  'O2优化',
  '树形 DP',
  '树的直径',
  '树链剖分',
  '虚树',
  'ST 表',
  '2026',
  'CSP-S 提高级',
  '单调栈',
];
const taxonomy = {
  difficulties: [{ id: 7, name: 'NOI/NOI+/CTSC', color: 'lapis-3' }],
  tag_types: [{ id: 2, name: '算法', order: 1 }],
  tags: names.map((name, index) => ({ id: index + 1, name, type: 2, parent: null })),
};
const problems = [
  {
    platform: 'luogu',
    problem_id: 'P17834',
    problem_name: '[CSP-S 2026] 研发基地 / hub（布局回归）',
    native_difficulty: taxonomy.difficulties[0],
    native_tags: taxonomy.tags.map((tag) => ({
      ...tag,
      category:
        tag.name === 'O2优化'
          ? { name: '特殊题目', color: 'orange-3' }
          : { name: '算法', color: 'lapis-3' },
    })),
  },
  {
    platform: 'luogu',
    problem_id: 'P17835',
    problem_name: '短标签题目（布局回归）',
    native_difficulty: { id: 3, name: '普及−', color: 'orange-3' },
    native_tags: [{ id: 21, name: '字符串', category: { name: '算法', color: 'cyan-3' } }],
  },
  {
    platform: 'codeforces',
    problem_id: 'cf_100A',
    problem_name: '通用题目（布局回归）',
    problem_rating: '1000',
    tags: ['implementation', 'math', 'greedy', 'interactive', 'dp', 'data structures'],
    has_secondary: false,
    time_basis: 'contest',
  },
].map((row) => ({
  problem_time: 1794834815,
  time_basis: 'first_seen',
  ...row,
  is_favorite: false,
}));

test.beforeEach(async ({ page }) => {
  const login = await page.request.post('/api/auth/login', {
    data: { qq_id: '10000001', password: 'Browser-fixture-only!2026' },
  });
  expect(login.status()).toBe(200);
  const favorites = new Set();
  await page.route('**/api/me/problems?*', (route) => {
    const query = new URL(route.request().url()).searchParams;
    const items = problems
      .filter((row) => !query.get('platform') || row.platform === query.get('platform'))
      .map((row) => ({ ...row, is_favorite: favorites.has(row.problem_id) }));
    return route.fulfill({ json: { items, total: items.length, tag_facets: [] } });
  });
  await page.route('**/api/me/problems/tags?*', (route) => route.fulfill({ json: { tags: [] } }));
  await page.route('**/api/problems/taxonomy?*', (route) => route.fulfill({ json: taxonomy }));
  await page.route('**/api/me/problems/taxonomy?*', (route) => route.fulfill({ json: taxonomy }));
  await page.route('**/api/me/problems/*/*/state', (route) => {
    const id = new URL(route.request().url()).pathname.split('/').at(-2);
    if (route.request().postDataJSON().is_favorite) favorites.add(id);
    else favorites.delete(id);
    return route.fulfill({ json: { success: true } });
  });
});

test('Codeforces algorithm tags use distinct colors with the Luogu badge style in Ink', async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem('acm-theme', 'ink'));
  await page.goto('/problem-bank.html?platform=all');
  await expect(page.locator('html')).toHaveClass(/\btheme-ink\b/);

  const list = page.locator('#problem-list');
  const appearance = (tag) =>
    tag.evaluate((element) => {
      const badge = getComputedStyle(element);
      const dot = getComputedStyle(element, '::before');
      return {
        color: badge.color,
        radius: badge.borderRadius,
        border: badge.borderColor,
        background: badge.backgroundColor,
        dot: dot.backgroundColor,
        dotWidth: dot.width,
      };
    });

  const nativeAlgorithm = list.locator('.luogu-tag').filter({ hasText: /^动态规划 DP$/ });
  await expect(nativeAlgorithm).toBeVisible();
  const algorithm = await appearance(nativeAlgorithm);
  expect(algorithm.dot).toBe('rgb(41, 73, 180)');
  expect(algorithm.dotWidth).toBe('7px');
  for (const [name, dotColor] of [
    ['模拟', 'rgb(52, 152, 219)'],
    ['贪心', 'rgb(52, 152, 219)'],
    ['数学', 'rgb(255, 193, 22)'],
    ['动态规划', 'rgb(157, 61, 207)'],
    ['数据结构', 'rgb(19, 194, 194)'],
  ]) {
    const tag = list.getByText(name, { exact: true }).and(list.locator('.algorithm-tag'));
    await expect(tag).toBeVisible();
    const badge = await appearance(tag);
    expect(badge).toMatchObject({
      color: algorithm.color,
      radius: algorithm.radius,
      dotWidth: algorithm.dotWidth,
      dot: dotColor,
    });
    expect(badge.background).not.toBe(algorithm.background);
  }
  const nativeSpecial = list.locator('.luogu-tag').filter({ hasText: /^O2优化$/ });
  const cfSpecial = list.locator('.algorithm-tag').filter({ hasText: /^交互题$/ });
  await expect(cfSpecial).toBeVisible();
  expect(await appearance(cfSpecial)).toEqual(await appearance(nativeSpecial));
});

test('default entry, platform selector and native filters agree across navigation', async ({
  page,
}, info) => {
  const requests = [];
  page.on('request', (request) => {
    if (/\/api\/me\/problems\?/.test(request.url())) requests.push(request.url());
  });
  for (const path of ['/my-problems.html', '/problem-bank.html']) {
    requests.length = 0;
    await page.goto(path);
    const platform = page.getByRole('combobox', { name: /^平台/ });
    await expect(platform).toHaveValue('luogu');
    const heading = page.getByRole('heading', { name: '题库', level: 1, exact: true });
    const description = page.getByText('寻找练习题，记录每一次 AC。', {
      exact: true,
    });
    await expect(heading).toBeVisible();
    await expect(description).toBeVisible();
    await expect(page.getByRole('heading', { name: '洛谷题库', exact: true })).toHaveCount(0);
    await expect(page.getByRole('combobox', { name: /^洛谷难度下限/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /按标签筛选/ })).toBeVisible();
    await expect(page.getByLabel('算法标签筛选', { exact: true })).toHaveCount(0);
    await expect(page.getByLabel('时间依据', { exact: true })).toHaveCount(0);
    await expect(page.locator('#problem-list article')).toHaveCount(2);
    await expect(page.locator('#problem-list')).not.toContainText('首次收录');
    expect(requests).toHaveLength(1);
    expect(new URL(requests[0]).searchParams.get('platform')).toBe('luogu');
    await expect(page.getByText(/人工修正后的有效标签/)).toHaveCount(0);
    if (path === '/my-problems.html')
      await page.screenshot({ path: info.outputPath('default-luogu.png'), fullPage: true });
    await platform.selectOption('all');
    await expect(page.getByLabel('算法标签筛选', { exact: true })).toHaveCount(0);
    await expect(page.locator('#problem-list article')).toHaveCount(3);
    await expect(page.locator('#problem-list')).not.toContainText('首次收录');
    await expect(page.locator('#problem-list article').last()).toContainText('比赛时间');
    await expect(heading).toBeVisible();
    await expect(description).toBeVisible();
    // Check same-document history separately from the browser's reload navigation.
    await page.goBack();
    await expect(platform).toHaveValue('luogu');
    await expect(page.getByRole('combobox', { name: /^洛谷难度下限/ })).toBeVisible();
    await page.goForward();
    await expect(platform).toHaveValue('all');
    await expect(page.locator('#problem-list article')).toHaveCount(3);
    await page.reload();
    await expect(platform).toHaveValue('all');
    await expect(page.locator('#problem-list article')).toHaveCount(3);
  }
});

test('member platform filters stay compact horizontally and pair controls on mobile', async ({
  page,
}, info) => {
  const form = page.locator('.member-problem-filters');
  const platform = form.getByRole('combobox', { name: /^平台/ });
  const search = form.getByRole('textbox', { name: '搜索', exact: true });
  const tags = form.getByRole('button', { name: /按标签筛选/ });
  const favorite = form.getByRole('combobox', { name: /^收藏/ });
  const query = form.getByRole('button', { name: '查询', exact: true });
  const clear = form.getByRole('button', { name: '清除筛选', exact: true });
  const bounds = async (control) => {
    await expect(control).toBeVisible();
    return control.boundingBox();
  };
  const end = (box) => box.y + box.height;
  const right = (box) => box.x + box.width;

  await page.setViewportSize({ width: 1280, height: 950 });
  await page.goto('/problem-bank.html?platform=codeforces');
  const resultPositions = [];
  for (const [id, name, role] of [
    ['codeforces', 'CF rating', 'spinbutton'],
    ['atcoder', 'AtCoder 难度', 'spinbutton'],
    ['luogu', '洛谷难度', 'combobox'],
    ['all', '', ''],
    ['nowcoder', '', ''],
    ['cjlu', '', ''],
  ]) {
    await platform.selectOption(id);
    await expect(platform).toHaveValue(id);
    const [platformBox, searchBox, tagsBox, favoriteBox, queryBox, clearBox] = await Promise.all(
      [platform, search, tags, favorite, query, clear].map(bounds),
    );
    expect(searchBox.x - right(platformBox)).toBeGreaterThan(8);
    expect(tagsBox.x - right(searchBox)).toBeGreaterThan(8);
    expect(Math.abs(platformBox.y - searchBox.y)).toBeLessThanOrEqual(3);
    expect(Math.abs(end(platformBox) - end(tagsBox))).toBeLessThanOrEqual(6);
    expect(favoriteBox.x).toBeGreaterThan(right(tagsBox));
    expect(queryBox.x).toBeGreaterThan(right(favoriteBox));
    expect(Math.abs(favoriteBox.y - platformBox.y)).toBeLessThanOrEqual(1);
    expect(Math.abs(queryBox.y - platformBox.y)).toBeLessThanOrEqual(1);
    expect(Math.abs(queryBox.y - clearBox.y)).toBeLessThanOrEqual(1);
    if (name) {
      const [lower, upper] = await Promise.all(
        ['下限', '上限'].map((suffix) =>
          bounds(form.getByRole(role, { name: new RegExp(`^${name} ?${suffix}`) })),
        ),
      );
      expect(lower.y).toBeGreaterThan(end(platformBox));
      expect(lower.x).toBeGreaterThanOrEqual(platformBox.x);
      expect(Math.abs(lower.y - upper.y)).toBeLessThanOrEqual(1);
      expect(upper.x).toBeGreaterThan(right(lower));
      expect(queryBox.y).toBeLessThan(lower.y);
    } else {
      await expect(form.getByText('当前平台暂无统一难度，试试搜索或按标签筛选。')).toBeVisible();
    }
    await expect(form.getByRole('checkbox', { name: '只看暂无评定' })).toHaveCount(
      id === 'luogu' ? 1 : 0,
    );
    resultPositions.push((await page.locator('.bank-results-heading').boundingBox()).y);
    expect((await page.locator('.bank-filter-area').boundingBox()).height).toBeLessThan(200);
    if (id === 'codeforces')
      await page.screenshot({ path: info.outputPath('compact-desktop.png'), fullPage: true });
  }
  expect(Math.max(...resultPositions)).toBeLessThan(440);

  await page.setViewportSize({ width: 390, height: 900 });
  await platform.selectOption('luogu');
  const [platformBox, searchBox, tagsBox, favoriteBox, lower, upper, queryBox] = await Promise.all(
    [
      platform,
      search,
      tags,
      favorite,
      form.getByRole('combobox', { name: /^洛谷难度下限/ }),
      form.getByRole('combobox', { name: /^洛谷难度上限/ }),
      query,
    ].map(bounds),
  );
  expect(Math.abs(platformBox.y - searchBox.y)).toBeLessThanOrEqual(1);
  expect(tagsBox.y).toBeGreaterThan(end(platformBox));
  expect(Math.abs(tagsBox.y - favoriteBox.y)).toBeLessThanOrEqual(1);
  expect(lower.y).toBeGreaterThan(end(tagsBox));
  expect(Math.abs(lower.y - upper.y)).toBeLessThanOrEqual(1);
  expect(queryBox.y).toBeGreaterThan(end(lower));
  // Native selects in WebKit are slightly taller than Chromium's controls.
  expect((await page.locator('.bank-filter-area').boundingBox()).height).toBeLessThan(440);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath('compact-mobile.png'), fullPage: true });
});

test('long native tags wrap within the information column and all actions stay aligned', async ({
  page,
}, info) => {
  test.setTimeout(90000);
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  for (const [theme, themeName] of [
    ['mist', '晨雾'],
    ['ink', '墨夜'],
  ]) {
    for (const [width, scale] of [
      [1440, 1],
      [1405, 1.5],
      [1024, 1],
      [768, 1],
      [640, 1.5],
      [390, 1],
      [360, 1.5],
    ]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto('/my-problems.html?platform=all');
      const rows = page.locator('#problem-list article');
      await expect(rows).toHaveCount(3);
      await page.getByRole('button', { name: `切换到${themeName}`, exact: true }).click();
      await expect(page.locator('html')).toHaveClass(new RegExp(`theme-${theme}`));
      await page.evaluate(
        (value) => document.documentElement.style.setProperty('--font-scale', String(value)),
        scale,
      );
      const layout = await rows.evaluateAll((items) =>
        items.map((row) => {
          const bounds = (el) => {
            const box = el.getBoundingClientRect();
            return { left: box.left, right: box.right, top: box.top, bottom: box.bottom };
          };
          const tags = [...row.querySelectorAll('.luogu-tag')].map(bounds);
          return {
            info: bounds(row.querySelector('.bank-problem-info')),
            actions: bounds(row.querySelector('.chips')),
            tags,
            row: bounds(row),
          };
        }),
      );
      expect(Math.abs(layout[0].actions.left - layout[1].actions.left)).toBeLessThanOrEqual(1);
      expect(Math.abs(layout[0].actions.right - layout[2].actions.right)).toBeLessThanOrEqual(1);
      if (width > 640) {
        for (const row of layout) expect(row.actions.left).toBeGreaterThanOrEqual(row.info.right);
        if (width === 1440)
          expect(
            new Set(layout[0].tags.map((tag) => Math.round(tag.top))).size,
          ).toBeGreaterThanOrEqual(2);
      } else {
        for (const row of layout) expect(row.actions.top).toBeGreaterThanOrEqual(row.info.bottom);
      }
      for (const tag of layout[0].tags) {
        expect(tag.left).toBeGreaterThanOrEqual(layout[0].info.left - 1);
        expect(tag.right).toBeLessThanOrEqual(layout[0].info.right + 1);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      if ([1440, 1405, 390].includes(width)) {
        await page.screenshot({
          path: info.outputPath(`bank-${width}-${theme}.png`),
          fullPage: true,
        });
        await page.locator('#problem-list').screenshot({
          path: info.outputPath(`rows-${width}-${theme}.png`),
        });
      }
    }
  }
  const long = page.locator('#problem-list article').filter({ hasText: 'P17834' });
  const favorite = long.getByRole('button', { name: '收藏', exact: true });
  await favorite.click();
  await expect(long.getByRole('button', { name: '取消收藏', exact: true })).toBeVisible();
  const link = long.getByRole('link', { name: '查看题面', exact: true });
  const target = new URL(await link.getAttribute('href'), page.url());
  expect(target.pathname).toBe('/problem.html');
  expect(target.searchParams.get('platform')).toBe('luogu');
  expect(target.searchParams.get('problem_id')).toBe('P17834');
  expect(target.searchParams.get('from')).toBe('/my-problems.html?platform=all');
  expect(errors).toEqual([]);
});

test('all OJ filters fit narrow screens and tag dialogs support keyboard dismissal', async ({
  page,
}) => {
  for (const width of [320, 768, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/problem-bank.html?platform=codeforces');
    const platform = page.getByRole('combobox', { name: /^平台/ });
    for (const id of ['codeforces', 'atcoder', 'luogu', 'nowcoder', 'cjlu', 'all']) {
      await platform.selectOption(id);
      await expect(page.locator('.bank-results')).toHaveAttribute('aria-busy', 'false');
      const overflow = await page.locator('.member-problems').evaluate((main) => {
        const controls = [...main.querySelectorAll('input, select, button')].filter(
          (element) => element.getClientRects().length,
        );
        return controls
          .filter((element) => {
            const rect = element.getBoundingClientRect();
            return rect.left < 0 || rect.right > innerWidth + 1;
          })
          .map((element) => element.outerHTML);
      });
      expect(overflow).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      const trigger = page.getByRole('button', { name: /按标签筛选/ });
      await trigger.click();
      const dialog = page.getByRole('dialog', { name: '选择标签' });
      await expect(dialog).toBeVisible();
      const bounds = await dialog.boundingBox();
      expect(bounds.x).toBeGreaterThanOrEqual(0);
      expect(bounds.x + bounds.width).toBeLessThanOrEqual(width + 1);
      await page.keyboard.press('Escape');
      await expect(dialog).not.toBeVisible();
      await expect(trigger).toBeFocused();
    }
  }
});

test('loading, errors, empty results and tracker use the shared workspace', async ({ page }) => {
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  let attempts = 0;
  await page.route('**/api/me/problems?*', async (route) => {
    if (++attempts === 1) {
      await gate;
      return route.fulfill({ status: 503, json: { error: '测试：题库暂时不可用' } });
    }
    return route.fulfill({ json: { items: [], total: 0 } });
  });
  await page.route('**/api/me/problems/tracker?*', (route) =>
    route.fulfill({ json: { items: [], total: 0 } }),
  );
  await page.goto('/problem-bank.html?platform=atcoder');
  await expect(page.locator('.bank-results').getByRole('status')).toContainText('正在加载题目');
  await expect(page.getByRole('button', { name: '下一页', exact: true })).toBeDisabled();
  release();
  await expect(page.getByRole('alert')).toContainText('题目加载失败');
  await expect(page.locator('.bank-results-heading')).toContainText('加载失败，请重试');
  await page.getByRole('button', { name: '重试', exact: true }).click();
  await expect(page.getByText('没有匹配题目，请调整筛选。', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '比赛进度', exact: true }).click();
  await expect(page.getByRole('combobox', { name: /^平台/ })).toHaveValue('atcoder');
  await expect(page.locator('.bank-results')).toContainText('没有匹配的比赛');
  await expect(page.locator('.bank-workspace')).toHaveCount(1);
  await page.getByRole('button', { name: '题目列表', exact: true }).click();
  await expect(page.getByRole('combobox', { name: /^平台/ })).toHaveValue('atcoder');
  await expect(page.getByRole('spinbutton', { name: 'AtCoder 难度下限' })).toBeVisible();
});

test('member lists ignore old time filters and reuse tags across cursor pages', async ({
  page,
}) => {
  const requests = [];
  let tagRequests = 0;
  await page.route('**/api/me/problems/tags?*', (route) => {
    tagRequests++;
    return route.fulfill({ json: { tags: ['implementation'], tags_version: '1:0' } });
  });
  await page.route('**/api/me/problems?*', (route) => {
    const query = new URL(route.request().url()).searchParams;
    requests.push(query);
    const number = Number(query.get('page') || 1);
    return route.fulfill({
      json: {
        items: [{ ...problems[2], problem_name: 'Cursor page ' + number }],
        total: 60,
        page: number,
        page_size: 20,
        tags_version: '1:0',
        next_cursor: number < 3 ? 'cursor-' + (number + 1) : null,
      },
    });
  });
  await page.goto(
    '/my-problems.html?platform=codeforces&time_basis=contest&start_at=100&end_at=200',
  );
  await expect(
    page.locator('#problem-list article').filter({ hasText: 'Cursor page 1' }),
  ).toBeVisible();
  await expect(page.getByLabel('时间依据', { exact: true })).toHaveCount(0);
  await expect(page.getByLabel(/^开始时间/)).toHaveCount(0);
  await expect(page.getByLabel(/^结束时间/)).toHaveCount(0);
  await expect(page.getByRole('spinbutton', { name: 'CF rating 下限' })).toBeVisible();
  await expect(page.locator('#problem-list')).toContainText('比赛时间');
  await expect(page.getByRole('button', { name: /按标签筛选/ })).toBeEnabled();
  await page.getByRole('button', { name: '下一页', exact: true }).click();
  await expect(
    page.locator('#problem-list article').filter({ hasText: 'Cursor page 2' }),
  ).toBeVisible();
  expect(requests.at(-1).get('cursor')).toBe('cursor-2');
  expect(tagRequests).toBe(1);
  await page.getByRole('textbox', { name: '搜索', exact: true }).fill('Cursor');
  await page.getByRole('button', { name: '查询', exact: true }).click();
  await expect(
    page.locator('#problem-list article').filter({ hasText: 'Cursor page 1' }),
  ).toBeVisible();
  expect(requests.at(-1).get('cursor')).toBeNull();
  for (const request of requests) {
    expect(request.has('time_basis')).toBe(false);
    expect(request.has('start_at')).toBe(false);
    expect(request.has('end_at')).toBe(false);
  }
  expect(tagRequests).toBe(1);
});
