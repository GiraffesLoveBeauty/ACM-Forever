import { expect, test } from '@playwright/test';

async function textColors(locator) {
  return locator.evaluate((element) => {
    const foreground = getComputedStyle(element).color;
    const backgrounds = [];
    for (let layer = element; layer; layer = layer.parentElement) {
      backgrounds.unshift(getComputedStyle(layer).backgroundColor);
    }

    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const context = canvas.getContext('2d');
    for (const color of backgrounds) {
      context.fillStyle = color;
      context.fillRect(0, 0, 1, 1);
    }
    const background = context.getImageData(0, 0, 1, 1).data;
    context.fillStyle = foreground;
    context.fillRect(0, 0, 1, 1);
    const text = context.getImageData(0, 0, 1, 1).data;
    const luminance = (rgba) => {
      const [r, g, b] = Array.from(rgba.slice(0, 3), (value) => {
        const channel = value / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      });
      return r * 0.2126 + g * 0.7152 + b * 0.0722;
    };
    const foregroundLightness = luminance(text);
    const backgroundLightness = luminance(background);
    return {
      foreground,
      parentColor: getComputedStyle(element.parentElement).color,
      contrast:
        (Math.max(foregroundLightness, backgroundLightness) + 0.05) /
        (Math.min(foregroundLightness, backgroundLightness) + 0.05),
    };
  });
}

test('Ink theme keeps leaderboard totals and checked platform marks readable', async ({
  page,
  isMobile,
}) => {
  await page.addInitScript(() => localStorage.setItem('acm-theme', 'ink'));
  await page.route('**/api/community/leaderboard?*', (route) =>
    route.fulfill({
      json: {
        rows: [
          { name: '排行榜测试甲', cf_count: 27, total_count: 27 },
          { name: '排行榜测试乙', cf_count: 16, total_count: 16 },
        ],
        total: 2,
        page: 1,
      },
    }),
  );
  await page.goto('/leaderboard.html');
  await expect(page.locator('html')).toHaveClass(/\btheme-ink\b/);

  const totalCells = page.locator('.rank-table tbody .rank-total-cell');
  const totals = totalCells.locator('b');
  await expect(totals).toHaveText(['27', '16']);
  await expect(totalCells.first()).toHaveClass(/\bis-sorted\b/);
  const expectReadable = async (text) => {
    await expect(text).toBeVisible();
    const { foreground, parentColor } = await textColors(text);
    expect(foreground).toBe(parentColor);
    await expect.poll(async () => (await textColors(text)).contrast).toBeGreaterThanOrEqual(4.5);
  };
  await expectReadable(totals.nth(0));
  await expectReadable(totals.nth(1));

  if (!isMobile) {
    const row = page.locator('.rank-table tbody tr').first();
    await row.getByText('排行榜测试甲', { exact: true }).hover();
    await row.evaluate(async (element) => {
      await Promise.all(element.getAnimations().map((animation) => animation.finished));
    });
    await expectReadable(totals.first());
  }

  await page.getByRole('combobox', { name: '排序方式' }).selectOption('cf_count');
  await expect(totalCells.first()).not.toHaveClass(/\bis-sorted\b/);
  await expect(page.locator('.rank-results')).toHaveAttribute('aria-busy', 'false');
  await expectReadable(totals.first());

  const selectedPlatform = page
    .getByRole('group', { name: '计入总 AC 的平台' })
    .getByRole('button', { name: 'Codeforces', exact: true });
  await expect(selectedPlatform).toHaveAttribute('aria-pressed', 'true');
  const checkmark = selectedPlatform.locator('.rank-platform-check');
  await expect(checkmark).toHaveText('✓');
  await expectReadable(checkmark);
});
