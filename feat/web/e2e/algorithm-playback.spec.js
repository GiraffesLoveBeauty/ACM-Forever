import { test, expect } from '@playwright/test';

async function finishPlayback(page) {
  const timeline = page.getByLabel('执行步骤');
  await timeline.evaluate((input) => {
    input.value = input.max;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await expect(page.locator('.algo-finished')).toHaveText('演示结束');
}

test('homepage steps through BFS and Dijkstra with synchronized graph and code', async ({ page }) => {
  await page.goto('/index.html');
  await expect(page.getByRole('heading', { name: '让算法每一步都看得见' })).toBeVisible();
  await expect(page.locator('.algo-node')).toHaveCount(7);
  await expect(page.locator('.algo-edge-path')).toHaveCount(12);
  await expect(page.locator('.algo-code li[aria-current="step"]')).toContainText('unordered_map<string, int> dist = initializeDistances(nodes, INF);');
  await expect(page.locator('.algo-code-panel .algo-panel-heading span')).toHaveText('C++ · 逐行执行');

  await page.getByRole('button', { name: '下一步' }).click();
  await expect(page.locator('.algo-step-count')).toHaveText(/^2 \/ \d+$/);
  await expect(page.locator('.algo-code li[aria-current="step"]')).toContainText('unordered_map<string, string> prev;');

  await page.getByLabel('播放速度').selectOption('2');
  await page.getByRole('button', { name: '播放' }).click();
  await expect(page.getByRole('button', { name: '暂停' })).toBeVisible();
  await expect(page.locator('.algo-step-count')).not.toHaveText(/^2 \/ \d+$/);
  await page.getByRole('button', { name: '暂停' }).click();

  await finishPlayback(page);
  await expect(page.locator('.algo-path-result strong')).toHaveText('S → A → C → T');

  await page.getByLabel('选择算法').selectOption('dijkstra');
  await expect(page.locator('.algo-code li[aria-current="step"]')).toContainText('unordered_map<string, int> dist = initializeDistances(nodes, INF);');
  await page.getByLabel('选择起点').selectOption('B');
  await page.getByLabel('选择终点').selectOption('T');
  await finishPlayback(page);
  await expect(page.locator('.algo-path-result strong')).toHaveText('B → A → C → D → T');

  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    .toBe(true);
});

test('graph editor supports graph changes, data import, layouts, export and playback on edited graphs', async ({ page }) => {
  await page.goto('/index.html');
  const canvas = page.locator('.algo-graph');
  await expect.poll(() => canvas.evaluate((svg) => getComputedStyle(svg).overflow)).toBe('hidden');
  await canvas.scrollIntoViewIfNeeded();
  const canvasBounds = await canvas.boundingBox();
  const startNode = page.getByRole('button', { name: /节点 S/ });
  const startBounds = await startNode.boundingBox();
  await page.mouse.move(startBounds.x + startBounds.width / 2, startBounds.y + startBounds.height / 2);
  await page.mouse.down();
  await page.mouse.move(canvasBounds.x + 4, canvasBounds.y + 4);
  await page.mouse.up();
  const movedStart = await startNode.boundingBox();
  expect(movedStart.x + movedStart.width / 2).toBeGreaterThan(canvasBounds.x + 15);
  expect(movedStart.y + movedStart.height / 2).toBeGreaterThan(canvasBounds.y + 15);

  await page.getByLabel('有向图').check();
  const directedEdge = page.locator('.algo-edge-path').first();
  await expect(directedEdge).toHaveAttribute('marker-end', 'url(#algo-edge-arrow)');
  const arrowPlacement = await directedEdge.evaluate((path) => {
    const destination = [...document.querySelectorAll('.algo-node')].find((node) => node.querySelector('.algo-node-name')?.textContent.trim() === 'A');
    const endpoint = path.getPointAtLength(path.getTotalLength());
    const circle = destination.querySelector('circle');
    return {
      markerFill: getComputedStyle(document.querySelector('#algo-edge-arrow path')).fill,
      distanceToTarget: Math.hypot(endpoint.x - Number(circle.getAttribute('cx')), endpoint.y - Number(circle.getAttribute('cy'))),
    };
  });
  expect(arrowPlacement.markerFill).not.toBe('none');
  expect(arrowPlacement.distanceToTarget).toBeGreaterThan(24);
  expect(arrowPlacement.distanceToTarget).toBeLessThan(45);
  await page.getByLabel('有向图').uncheck();
  await expect(directedEdge).not.toHaveAttribute('marker-end', 'url(#algo-edge-arrow)');

  await page.getByRole('button', { name: '添加边' }).click();
  await page.getByRole('button', { name: /节点 S/ }).click();
  await page.getByRole('button', { name: /节点 T/ }).click();
  await expect(page.locator('.algo-edge-path')).toHaveCount(13);
  await expect(page.locator('.graph-editor-message')).toContainText('已添加边 S—T');

  await page.getByRole('button', { name: /节点 S/ }).click();
  await expect(page.getByLabel('显示名称')).toHaveValue('S');

  await page.getByRole('combobox', { name: '选择算法' }).selectOption('bfs');
  await finishPlayback(page);
  await expect(page.locator('.algo-path-result strong')).toHaveText('S → T');

  await page.getByRole('combobox', { name: '图布局' }).selectOption('circle');
  await page.getByRole('combobox', { name: '图分析结果' }).selectOption('mst');
  await expect(page.locator('.graph-analysis-result')).toContainText('选中');

  await page.getByText('图数据导入与导出').click();
  await page.getByLabel('图数据格式').selectOption('coords');
  await page.getByLabel('图数据文本').fill('X 80 100\nY 200 150\nedge X Y 4');
  await page.getByRole('button', { name: '导入图' }).click();
  await expect(page.locator('.algo-node')).toHaveCount(2);
  await expect(page.locator('.algo-edge-path')).toHaveCount(1);
  await expect(page.getByLabel('选择起点')).toHaveValue('X');
  await expect(page.getByLabel('选择终点')).toHaveValue('Y');

  const svgDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: '导出 SVG' }).click();
  expect((await svgDownload).suggestedFilename()).toContain('.svg');

  await page.getByRole('button', { name: '放大画布' }).click();
  await expect(page.getByText('120%', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '适应画布' }).click();
  await expect(page.getByText('100%', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: '＋ 新建画布' }).click();
  await expect(page.locator('.algo-node')).toHaveCount(1);
  await expect(page.getByRole('tab', { name: '图例 2' })).toHaveAttribute('aria-selected', 'true');
  await page.getByRole('button', { name: '添加边' }).click();
  await page.getByRole('button', { name: /节点 A/ }).click();
  await page.getByRole('button', { name: /节点 A/ }).click();
  await expect(page.locator('.algo-edge-path')).toHaveCount(1);
  await expect(page.locator('.algo-edge-path')).toHaveAttribute('d', /C/);

  await page.getByRole('button', { name: '删除对象' }).click();
  const selfLoopHitTarget = page.locator('.algo-edge-hit');
  await page.locator('.algo-graph').evaluate((canvas) => canvas.scrollIntoView({ block: 'center' }));
  const selfLoopPoint = await selfLoopHitTarget.evaluate((path) => {
    const point = path.getPointAtLength(path.getTotalLength() / 2);
    const screenPoint = new DOMPoint(point.x, point.y).matrixTransform(path.getScreenCTM());
    return { x: screenPoint.x, y: screenPoint.y };
  });
  await page.mouse.click(selfLoopPoint.x, selfLoopPoint.y);
  await expect(page.locator('.algo-edge-path')).toHaveCount(0);
  await page.getByRole('button', { name: '撤销' }).click();
  await expect(page.locator('.algo-edge-path')).toHaveCount(1);

  await page.getByLabel('图数据格式').selectOption('point_set');
  await page.getByRole('button', { name: '填入点集示例' }).click();
  await expect(page.getByLabel('图数据文本')).toHaveValue(/1 1\.0 1\.0/);
  await page.getByRole('button', { name: '导入图' }).click();
  await expect(page.locator('.algo-node')).toHaveCount(4);
  await expect(page.locator('.algo-edge-path')).toHaveCount(0);
  const pointCenters = await page.locator('.algo-node circle').evaluateAll((circles) =>
    circles.map((circle) => ({ x: Number(circle.getAttribute('cx')), y: Number(circle.getAttribute('cy')) })),
  );
  expect(pointCenters.every((point) => point.x > 55 && point.x < 777 && point.y > 55 && point.y < 365)).toBe(true);
});

test('undo stays on its canvas and manual edges have independent IDs after import', async ({ page }) => {
  await page.goto('/index.html');
  const button = (name) => page.getByRole('button', { name, exact: true });
  await page.getByText('图数据导入与导出').click();
  await page.getByLabel('图数据文本').fill('A B 3');
  await button('导入图').click();
  await button('添加边').click();
  await page.getByRole('button', { name: /节点 B/ }).click();
  await page.getByRole('button', { name: /节点 A/ }).click();
  await expect(page.locator('.algo-edge-path')).toHaveCount(2);
  await button('删除边').click();
  await expect(page.locator('.algo-edge-path')).toHaveCount(1);
  await expect(page.getByLabel('图数据文本')).toHaveValue(/A B 3/);
  await button('＋ 新建画布').click();
  await button('＋ 节点').click();
  await page.getByRole('tab', { name: '图例 1' }).click();
  await button('撤销').click();
  await expect(page.locator('.algo-edge-path')).toHaveCount(2);
  await page.getByRole('tab', { name: '图例 2' }).click();
  await button('撤销').click();
  await expect(page.locator('.algo-node')).toHaveCount(1);
  await expect(page.locator('.algo-edge-path')).toHaveCount(0);
});

test('ink theme keeps homepage panels aligned and playback controls compact', async ({ page, isMobile }) => {
  if (!isMobile) await page.setViewportSize({ width: 1820, height: 1066 });
  await page.addInitScript(() => localStorage.setItem('acm-theme', 'ink'));
  await page.goto('/index.html');
  const checkbox = page.locator('.algo-graph-check input');
  await expect(checkbox).toBeVisible();
  const box = await checkbox.boundingBox();
  expect(box.width).toBeLessThanOrEqual(20);
  expect(box.height).toBe(box.width);
  const banner = await page.locator('.summit').boundingBox();
  const board = await page.locator('.algo-board').boundingBox();
  expect(board.x).toBeCloseTo(banner.x, 0);
  expect(board.width).toBeCloseTo(banner.width, 0);
  for (const selector of ['.algo-toolbar', '.algo-code-panel']) {
    const rgb = await page.locator(selector).evaluate((el) =>
      getComputedStyle(el).backgroundColor.match(/\d+/g).map(Number),
    );
    expect(Math.max(...rgb)).toBeLessThan(80);
  }
});
