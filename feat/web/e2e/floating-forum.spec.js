import { test, expect } from '@playwright/test';

const homeURL = /\/(?:index\.html)?$/;
const forumURL = /\/forum\.html$/;

function forumLink(page) {
  return page.getByRole('link', { name: '进入论坛', exact: true });
}

async function expectLanding(page) {
  const artwork = page
    .getByRole('main', { name: '首页' })
    .getByRole('figure', { name: '思考、灵感、解决', exact: true });
  await expect(artwork).toBeVisible();
  const icons = artwork.locator('.stage-tile');
  await expect(icons).toHaveCount(3);
  for (const icon of await icons.all()) await expect(icon).toBeVisible();
  await expect(artwork).toHaveText('', { useInnerText: true });
  await expect(page.locator('#forum-feed')).toHaveCount(0);
  return { artwork, icons };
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
    // A single instantaneous move can leave Chromium suppressing subsequent touch clicks.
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

async function expectSamePosition(link, previous) {
  await expect
    .poll(async () => {
      const current = await link.boundingBox();
      if (!current) return Infinity;
      return Math.max(Math.abs(current.x - previous.x), Math.abs(current.y - previous.y));
    })
    .toBeLessThan(24);
}

test('home shows the illustrated sequence and leaves forum loading to the entrance link', async ({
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

test('the home illustration is fully visible with reduced motion enabled', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const { artwork, icons } = await expectLanding(page);
  expect(await artwork.evaluate((element) => element.getAnimations({ subtree: true }).length)).toBe(
    0,
  );
  expect(
    await icons.evaluateAll((elements) =>
      elements.every((element) => element.checkVisibility({ opacityProperty: true })),
    ),
  ).toBe(true);
});

test('the home illustration and forum entrance follow the selected theme', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const { artwork } = await expectLanding(page);
  const link = forumLink(page);
  const initialPosition = await link.boundingBox();

  async function readPalette() {
    const art = await artwork.evaluate((element) => {
      const colors = { surface: getComputedStyle(element).backgroundColor };
      for (const [index, tile] of Array.from(element.querySelectorAll('.stage-tile')).entries()) {
        const { color, backgroundColor, borderTopColor } = getComputedStyle(tile);
        colors[`stage ${index + 1} icon`] = color;
        colors[`stage ${index + 1} tile`] = backgroundColor;
        colors[`stage ${index + 1} border`] = borderTopColor;
      }
      colors.bulb = getComputedStyle(element.querySelector('.bulb-glass')).backgroundImage;
      colors.balloon = getComputedStyle(element.querySelector('.balloon-body')).backgroundImage;
      return colors;
    });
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
    return { ...art, ...entrance };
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
  const link = forumLink(page);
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

  if (touch) await link.tap();
  else await link.click();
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

  await navigation.getByRole('link', { name: '首页', exact: true }).tap();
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
