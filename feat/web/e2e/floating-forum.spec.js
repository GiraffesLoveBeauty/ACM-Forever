import { chromium, test, expect } from '@playwright/test';

const homeURL = /\/(?:index\.html)?$/;
const forumURL = /\/forum\.html$/;

function forumLink(page) {
  return page.getByRole('link', { name: '进入论坛', exact: true });
}

async function expectLanding(page) {
  const workbench = page
    .getByRole('main', { name: '首页' })
    .getByRole('region', { name: '让算法每一步都看得见', exact: true });
  await expect(workbench).toBeVisible();
  const canvas = workbench.getByRole('img', { name: 'BFS 交互式图编辑画布' });
  await expect(canvas).toBeVisible();
  const nodes = canvas.locator('.algo-node');
  await expect(nodes).toHaveCount(7);
  for (const node of await nodes.all()) await expect(node).toBeVisible();
  await expect(workbench.getByLabel('选择算法')).toHaveValue('bfs');
  await expect(workbench.getByLabel('逐步执行代码')).toBeVisible();
  await expect(page.locator('#forum-feed')).toHaveCount(0);
  return { workbench, canvas, nodes };
}

async function dragForumLink(page, link, touch, destination) {
  const { x, y, width, height } = await link.boundingBox();
  const start = { x: x + width / 2, y: y + height / 2 };
  const end = destination ?? { x: start.x - 96, y: start.y - 120 };
  if (!touch) {
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(end.x, end.y, { steps: 5 });
    await page.mouse.up();
    return;
  }

  const session = await page.context().newCDPSession(page);
  try {
    await session.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [start] });
    const steps = 6;
    for (let step = 1; step <= steps; step++) {
      await page.evaluate(() => new Promise(requestAnimationFrame));
      const x = start.x + ((end.x - start.x) * step) / steps;
      const y = start.y + ((end.y - start.y) * step) / steps;
      await session.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: [{ x, y }],
      });
    }
    await session.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  } finally {
    await session.detach();
  }
}

async function reopenWithoutTouchGesture(page) {
  // Chromium can retain click suppression from CDP drags even after a reload.
  // A new page keeps the persisted position while giving taps a fresh input state.
  const freshPage = await page.context().newPage();
  await freshPage.setViewportSize(page.viewportSize());
  await freshPage.goto(page.url());
  await page.close();
  return freshPage;
}

async function expectSamePosition(link, previous) {
  await expect
    .poll(async () => {
      const current = await link.boundingBox();
      if (!current) return Infinity;
      return Math.max(Math.abs(current.x - previous.x), Math.abs(current.y - previous.y));
    })
    .toBeLessThan(24);
}

test('home shows the algorithm editor and leaves forum loading to the entrance link', async ({
  page,
}) => {
  const forumRequests = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (['/api/forum/posts', '/api/forum/categories'].includes(pathname))
      forumRequests.push(pathname);
  });
  await page.goto('/');
  await expectLanding(page);
  await page.goto('/index.html');
  await expectLanding(page);
  await expect(page.getByRole('link', { name: /^(论坛|论坛首页|写新话题)$/ })).toHaveCount(0);
  expect(forumRequests).toEqual([]);

  const link = forumLink(page);
  await expect(link).toHaveText('论');
  await link.press('Enter');
  await expect(page).toHaveURL(forumURL);
  await expect(page.locator('.forum-post-card').first()).toBeVisible();
  await expect(page.getByRole('heading', { name: '探索版块' })).toBeFocused();
  await expect(forumLink(page)).toBeHidden();

  await page.locator('.forum-brand').click();
  await expect(page).toHaveURL(homeURL);
  await expectLanding(page);
  await page.getByRole('link', { name: '排行榜', exact: true }).click();
  await expect(page).toHaveURL(/\/leaderboard\.html$/);
  await page.getByRole('link', { name: 'Wiki', exact: true }).click();
  await expect(page).toHaveURL(/\/wiki\.html$/);
  await expect(forumLink(page)).toBeVisible();
  await page.getByRole('link', { name: '首页', exact: true }).click();
  await expect(page).toHaveURL(homeURL);
  await expectLanding(page);
});

test('Tab reaches the forum entrance before the leaderboard controls', async ({ page }) => {
  await page.goto('/leaderboard.html');
  await expect(page.getByRole('heading', { name: '社区排行榜' })).toBeVisible();

  for (let step = 0; step < 50; step++) {
    await page.keyboard.press('Tab');
    const reachedEntranceOrContent = await page.evaluate(() =>
      Boolean(document.activeElement?.closest('.floating-forum-button, .leaderboard-main')),
    );
    if (reachedEntranceOrContent) break;
  }
  await expect(forumLink(page)).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(forumURL);
  await expect(page.getByRole('heading', { name: '探索版块' })).toBeFocused();
});

test('the algorithm editor stays visible with reduced motion enabled', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const { workbench, nodes } = await expectLanding(page);
  expect(await workbench.evaluate((element) => element.getAnimations({ subtree: true }).length)).toBe(
    0,
  );
  expect(
    await nodes.evaluateAll((elements) =>
      elements.every((element) => element.checkVisibility({ opacityProperty: true })),
    ),
  ).toBe(true);
});

test('the algorithm graph keeps visible nodes and edges in forced colors', async ({ page }) => {
  for (const colorScheme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme, forcedColors: 'active', reducedMotion: 'reduce' });
    await page.goto('/');
    const { canvas } = await expectLanding(page);
    const palette = await canvas.evaluate((element) => ({
      surface: getComputedStyle(element).backgroundColor,
      nodeFill: getComputedStyle(element.querySelector('.algo-node circle')).fill,
      nodeStroke: getComputedStyle(element.querySelector('.algo-node circle')).stroke,
      label: getComputedStyle(element.querySelector('.algo-node-name')).fill,
      edgeStroke: getComputedStyle(element.querySelector('.algo-edge-path')).stroke,
    }));
    expect(palette.nodeStroke, `${colorScheme} node outline`).not.toBe(palette.nodeFill);
    expect(palette.label, `${colorScheme} node label`).not.toBe(palette.nodeFill);
    expect(palette.edgeStroke, `${colorScheme} edge`).not.toBe(palette.surface);
    expect(palette.edgeStroke).not.toBe('none');
  }
});

test('the algorithm editor and forum entrance follow the selected theme', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const { workbench } = await expectLanding(page);
  const link = forumLink(page);
  const initialPosition = await link.boundingBox();

  async function readPalette() {
    const editor = await workbench.evaluate((element) => ({
      'editor text': getComputedStyle(element).color,
      'editor surface': getComputedStyle(element.querySelector('.algo-board')).backgroundColor,
      'graph surface': getComputedStyle(element.querySelector('.algo-graph')).backgroundColor,
      'forum link': getComputedStyle(element.querySelector('.algo-forum-link')).color,
    }));
    const entrance = await link.evaluate(async (element) => {
      // Selecting a swatch updates aria-pressed before the color transitions finish.
      await Promise.all(element.getAnimations().map((animation) => animation.finished));
      const { color, backgroundColor, borderTopColor } = getComputedStyle(element);
      return {
        'entrance label': color,
        'entrance fill': backgroundColor,
        'entrance rim': borderTopColor,
      };
    });
    return { ...editor, ...entrance };
  }

  const palettes = [];
  for (const [name, foreground] of [
    ['原版', 'rgb(29, 55, 56)'],
    ['晨雾', 'rgb(27, 36, 50)'],
    ['林绿', 'rgb(29, 42, 22)'],
    ['暖砂', 'rgb(44, 36, 28)'],
    ['墨夜', 'rgb(233, 230, 224)'],
  ]) {
    const swatch = page.getByRole('button', { name: `切换到${name}`, exact: true });
    await swatch.click();
    await expect(swatch).toHaveAttribute('aria-pressed', 'true');
    const palette = await readPalette();
    expect(palette['entrance label'], `${name} entrance label`).toBe(foreground);
    palettes.push(palette);
  }
  for (const part of Object.keys(palettes[0])) {
    expect(new Set(palettes.map((palette) => palette[part])).size, part).toBe(palettes.length);
  }

  await expect(page).toHaveURL(homeURL);
  await expectSamePosition(link, initialPosition);
  await page.reload();
  await expect(page.getByRole('button', { name: '切换到墨夜' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  expect(await readPalette()).toEqual(palettes.at(-1));
});

test('members can access the forum entrance from signed-in study pages', async ({ page }) => {
  const login = await page.request.post('/api/auth/login', {
    data: { qq_id: '10000001', password: 'Browser-fixture-only!2026' },
  });
  expect(login.status()).toBe(200);

  for (const path of ['/my-problems.html', '/training-tasks.html', '/home.html']) {
    await page.goto(path);
    await expect(page).toHaveURL((url) => url.pathname === path);
    await expect(forumLink(page)).toBeVisible();
  }
});

test('dragging preserves position across routes and reloads, and activation opens the forum', async ({
  page,
}, { project }) => {
  const touch = project.name === 'mobile';
  await page.goto('/');
  let link = forumLink(page);
  await expect(link).toBeVisible();
  const initial = await link.boundingBox();
  const viewport = page.viewportSize();
  expect(initial.x).toBeGreaterThan(viewport.width / 2);
  expect(initial.y).toBeGreaterThan(viewport.height / 2);

  await dragForumLink(page, link, touch);
  await expect(page).toHaveURL(homeURL);
  await expect.poll(async () => initial.x - (await link.boundingBox()).x).toBeGreaterThan(60);
  await expect.poll(async () => initial.y - (await link.boundingBox()).y).toBeGreaterThan(80);
  const moved = await link.boundingBox();

  await page.getByRole('link', { name: '排行榜', exact: true }).click();
  await expect(page).toHaveURL(/\/leaderboard\.html$/);
  await expectSamePosition(link, moved);
  await page.reload();
  await expectSamePosition(link, moved);

  await page.setViewportSize({ width: 320, height: 460 });
  await expect
    .poll(() =>
      link.evaluate((element) => {
        const bounds = element.getBoundingClientRect();
        return (
          bounds.left >= 0 &&
          bounds.top >= 0 &&
          bounds.right <= innerWidth + 1 &&
          bounds.bottom <= innerHeight + 1
        );
      }),
    )
    .toBe(true);

  if (touch) {
    const resized = await link.boundingBox();
    page = await reopenWithoutTouchGesture(page);
    link = forumLink(page);
    await expectSamePosition(link, resized);
    await link.tap();
  } else await link.click();
  await expect(page).toHaveURL(forumURL);
  await expect(page.locator('.forum-post-card').first()).toBeVisible();
  await expect(link).toBeHidden();
});

test('the dragged forum entrance follows the desktop sidebar edge when resized and collapsed', async ({
  page,
}, { project }) => {
  test.skip(project.name !== 'desktop', 'The sidebar resize control is desktop-only.');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const link = forumLink(page);
  const sidebar = page.getByRole('complementary', { name: '主导航' });
  const resize = sidebar.getByRole('separator', { name: '调整网站导航宽度' });
  await expect(link).toBeVisible();

  const bounds = await link.boundingBox();
  const centerY = bounds.y + bounds.height / 2;
  await page.mouse.move(bounds.x + bounds.width / 2, centerY);
  await page.mouse.down();
  await page.mouse.move(8, centerY, { steps: 5 });
  await page.mouse.up();
  await expect(page).toHaveURL(homeURL);

  async function gapToSidebar() {
    const sidebarBounds = await sidebar.boundingBox();
    const linkBounds = await link.boundingBox();
    return linkBounds.x - (sidebarBounds.x + sidebarBounds.width);
  }

  await expect.poll(gapToSidebar).toBeCloseTo(16, 0);
  await resize.press('End');
  await expect(resize).toHaveAttribute('aria-valuenow', '400');
  await expect.poll(gapToSidebar).toBeCloseTo(16, 0);

  await sidebar.getByRole('button', { name: '收起网站导航' }).click();
  await expect(sidebar.getByRole('button', { name: '展开网站导航' })).toBeVisible();
  await expect.poll(gapToSidebar).toBeCloseTo(16, 0);
});

test('the forum entrance keeps native new-tab actions', async ({ page }, { project }) => {
  test.skip(project.name !== 'desktop', 'These pointer shortcuts are desktop-only.');
  await page.goto('/');
  const link = forumLink(page);
  await expect(link).toHaveAttribute('href', '/forum.html');

  for (const options of [{ button: 'middle' }, { modifiers: ['ControlOrMeta'] }]) {
    const [tab] = await Promise.all([page.context().waitForEvent('page'), link.click(options)]);
    await expect(tab).toHaveURL(forumURL);
    await expect(page).toHaveURL(homeURL);
    await tab.close();
  }
});

test('the floating entrance stays below the mobile navigation after dragging and reloading', async ({
  page,
}, { project }) => {
  test.skip(project.name !== 'mobile', 'The horizontal navigation is mobile-only.');
  await page.goto('/leaderboard.html');
  const link = forumLink(page);
  const navigation = page.getByRole('complementary', { name: '主导航' });
  await expect(link).toBeVisible();
  await dragForumLink(page, link, true, { x: 8, y: 8 });
  await expect(page).toHaveURL(/\/leaderboard\.html$/);

  async function gapBelowNavigation() {
    const navigationBounds = await navigation.boundingBox();
    const linkBounds = await link.boundingBox();
    return linkBounds.y - (navigationBounds.y + navigationBounds.height);
  }
  await expect.poll(gapBelowNavigation).toBeGreaterThanOrEqual(0);
  await expect.poll(gapBelowNavigation).toBeLessThan(16);
  await page.reload();
  await expect.poll(gapBelowNavigation).toBeGreaterThanOrEqual(0);
  await expect.poll(gapBelowNavigation).toBeLessThan(16);

  const persisted = await link.boundingBox();
  page = await reopenWithoutTouchGesture(page);
  await expectSamePosition(forumLink(page), persisted);
  await page
    .getByRole('complementary', { name: '主导航' })
    .getByRole('link', { name: '首页', exact: true })
    .tap();
  await expect(page).toHaveURL(homeURL);
});

test('forum deep links keep filters and restore the reading position after opening a post', async ({
  page,
}) => {
  const filters = new URLSearchParams({
    sort: 'unanswered',
    q: '合成算法讨论',
    page: '2',
    view: 'list',
  });
  const path = `/forum.html?${filters}`;
  const matchesFilters = (url) =>
    url.pathname === '/forum.html' &&
    [...filters].every(([key, value]) => url.searchParams.get(key) === value);
  const response = await page.goto(path);
  expect(response.status()).toBe(200);
  await expect(page.locator('.forum-post-card')).toHaveCount(12);
  await page.reload();
  await expect(page).toHaveURL(matchesFilters);
  await expect(page.locator('.forum-post-card')).toHaveCount(12);
  await expect(page.locator('.forum-directory-card').nth(1)).toBeVisible();

  const post = page.locator('.forum-post-card h2 a').nth(5);
  const { top, scroll } = await post.evaluate(async (element) => {
    window.scrollTo({
      top: scrollY + element.getBoundingClientRect().top - innerHeight / 2,
      behavior: 'instant',
    });
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const readingPosition = { top: element.getBoundingClientRect().top, scroll: scrollY };
    // Keep the sampled reading position when following the link.
    element.click();
    return readingPosition;
  });
  expect(scroll).toBeGreaterThan(100);
  await expect(page).toHaveURL(/\/post\.html\?/);
  await expect(forumLink(page)).toBeHidden();
  let releaseCategories;
  const categoriesGate = new Promise((resolve) => (releaseCategories = resolve));
  await page.route('**/api/forum/categories', async (route) => {
    await categoriesGate;
    await route.continue();
  });
  try {
    await page.getByRole('link', { name: /返回论坛/ }).click();
    await expect(page).toHaveURL(matchesFilters);
    await expect(page.locator('.forum-post-card')).toHaveCount(12);
  } finally {
    releaseCategories();
  }
  await expect
    .poll(() =>
      post.evaluate((element, y) => Math.abs(element.getBoundingClientRect().top - y), top),
    )
    .toBeLessThan(30);

  const legacy = new URLSearchParams({ id: '1', from: `/index.html?${filters}` });
  await page.goto(`/post.html?${legacy}`);
  await page.getByRole('link', { name: /返回论坛/ }).click();
  await expect(page).toHaveURL(matchesFilters);
});

test('a legacy forum anchor keeps its target when delayed categories arrive', async ({ page }) => {
  await page.setViewportSize({ ...page.viewportSize(), height: 400 });
  await page.addInitScript(() => {
    sessionStorage.setItem('acm.forum.scroll:/forum.html?view=list', '1400');
  });
  let releaseCategories;
  const categoriesGate = new Promise((resolve) => (releaseCategories = resolve));
  await page.route('**/api/forum/categories', async (route) => {
    await categoriesGate;
    await route.continue();
  });
  try {
    await page.goto('/index.html#forum-feed');
    await expect(page).toHaveURL(/\/forum\.html#forum-feed$/);
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'false');
    await expect(page.locator('.forum-directory-card')).toHaveCount(1);
  } finally {
    releaseCategories();
  }
  await expect(page.locator('.forum-directory-card').nth(1)).toBeVisible();
  await expect
    .poll(() =>
      page
        .locator('#forum-feed')
        .evaluate((element) => Math.abs(element.getBoundingClientRect().top - 110)),
    )
    .toBeLessThan(2);
});

async function holdForumRequests(page) {
  let releaseFeed, releaseCategories;
  const feedGate = new Promise((resolve) => (releaseFeed = resolve));
  const categoriesGate = new Promise((resolve) => (releaseCategories = resolve));
  await page.route('**/api/forum/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/forum/categories') await categoriesGate;
    if (url.pathname === '/api/forum/posts' && url.searchParams.get('page_size') === '12')
      await feedGate;
    await route.continue();
  });
  return { releaseFeed, releaseCategories };
}

async function expectScrollWhileForumLoads(page, scroll) {
  await page.addInitScript(() => {
    sessionStorage.setItem('acm.forum.scroll:/forum.html?view=list', '1400');
  });
  const { releaseFeed, releaseCategories } = await holdForumRequests(page);
  try {
    await page.goto('/forum.html?view=list');
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'true');
    await scroll();
    await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(100);
    const readingPosition = await page.evaluate(() => scrollY);
    releaseFeed();
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'false');
    releaseCategories();
    await expect(page.locator('.forum-directory-card').nth(1)).toBeVisible();
    await expect
      .poll(() => page.evaluate((previous) => Math.abs(scrollY - previous), readingPosition))
      .toBeLessThan(2);
  } finally {
    releaseFeed();
    releaseCategories();
  }
}

test('scrolling while the forum feed is loading cancels the saved position restore', async ({
  page,
}) => {
  const viewport = { ...page.viewportSize(), height: 400 };
  await page.setViewportSize(viewport);
  await expectScrollWhileForumLoads(page, async () => {
    await page.mouse.move(viewport.width / 2, viewport.height / 2);
    await page.mouse.wheel(0, 350);
  });
});

async function dragNativeScrollbar(page) {
  const { edge, gutter } = await page.evaluate(() => ({
    edge: document.documentElement.clientWidth,
    gutter: innerWidth - document.documentElement.clientWidth,
  }));
  expect(gutter).toBeGreaterThan(0);
  const x = edge + gutter / 2;
  await page.mouse.move(x, 75);
  await page.mouse.down();
  await page.mouse.move(x, 175, { steps: 6 });
  await page.mouse.up();
}

test('dragging the native scrollbar while the forum feed loads keeps the new reading position', async ({
  baseURL,
}, { project }) => {
  test.skip(project.name !== 'desktop', 'The native scrollbar is desktop-only.');
  const launchOptions = project.use.launchOptions;
  const browser = await chromium.launch({
    ...launchOptions,
    ignoreDefaultArgs: ['--hide-scrollbars'],
    args: [...(launchOptions?.args ?? []), '--disable-features=OverlayScrollbar'],
  });
  try {
    const page = await browser.newPage({ baseURL, viewport: { width: 1280, height: 400 } });
    await expectScrollWhileForumLoads(page, () => dragNativeScrollbar(page));
  } finally {
    await browser.close();
  }
});

test('the skip link still follows the final feed after dragging the native scrollbar', async ({
  baseURL,
}, { project }) => {
  test.skip(project.name !== 'desktop', 'The native scrollbar is desktop-only.');
  const launchOptions = project.use.launchOptions;
  const browser = await chromium.launch({
    ...launchOptions,
    ignoreDefaultArgs: ['--hide-scrollbars'],
    args: [...(launchOptions?.args ?? []), '--disable-features=OverlayScrollbar'],
  });
  const page = await browser.newPage({ baseURL, viewport: { width: 1280, height: 400 } });
  const { releaseFeed, releaseCategories } = await holdForumRequests(page);
  try {
    await page.goto('/forum.html?view=list');
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'true');
    await dragNativeScrollbar(page);
    await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(100);
    const skipLink = page.getByRole('link', { name: '跳到讨论话题' });
    for (let step = 0; step < 50; step++) {
      await page.keyboard.press('Tab');
      if (await skipLink.evaluate((element) => element === document.activeElement)) break;
    }
    await expect(skipLink).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(/\/forum\.html\?view=list#forum-feed$/);
    releaseFeed();
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'false');
    releaseCategories();
    await expect(page.locator('.forum-directory-card').nth(1)).toBeVisible();
    await expect
      .poll(() =>
        page
          .locator('#forum-feed')
          .evaluate((element) => Math.abs(element.getBoundingClientRect().top - 110)),
      )
      .toBeLessThan(2);
  } finally {
    releaseFeed();
    releaseCategories();
    await browser.close();
  }
});

test('horizontal wheel and moving the search caret keep the pending saved position', async ({
  page,
}) => {
  const viewport = { ...page.viewportSize(), height: 900 };
  await page.setViewportSize(viewport);
  await page.addInitScript(() => {
    sessionStorage.setItem('acm.forum.scroll:/forum.html?view=list', '1400');
  });
  const { releaseFeed, releaseCategories } = await holdForumRequests(page);
  try {
    await page.goto('/forum.html?view=list');
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'true');
    const search = page.locator('#search-query');
    await search.fill('forum');
    await search.press('Home');
    expect(await search.evaluate((element) => element.selectionStart)).toBe(0);
    await page.mouse.move(viewport.width / 2, viewport.height / 2);
    await page.mouse.wheel(400, 0);
    expect(await page.evaluate(() => scrollY)).toBe(0);
    releaseFeed();
    await expect(page.locator('#forum-feed')).toHaveAttribute('aria-busy', 'false');
    releaseCategories();
    await expect.poll(() => page.evaluate(() => scrollY)).toBe(1400);
  } finally {
    releaseFeed();
    releaseCategories();
  }
});

for (const [path, position] of [
  ['/index.html', 900],
  ['/', 600],
]) {
  test(`a legacy ${path} link migrates its own reading position when both aliases have records`, async ({
    page,
  }) => {
    await page.setViewportSize({ ...page.viewportSize(), height: 650 });
    await page.addInitScript(() => {
      sessionStorage.setItem('acm.forum.scroll:/index.html?page=2&view=list', '900');
      sessionStorage.setItem('acm.forum.scroll:/?page=2&view=list', '600');
    });
    await page.goto(`${path}?view=list&page=2`);
    await expect(page).toHaveURL(/\/forum\.html\?view=list&page=2$/);
    await expect(page.locator('.forum-post-card')).toHaveCount(12);
    await expect.poll(() => page.evaluate(() => scrollY)).toBe(position);
    expect(
      await page.evaluate(() =>
        sessionStorage.getItem('acm.forum.scroll:/forum.html?page=2&view=list'),
      ),
    ).toBe(String(position));
  });
}
