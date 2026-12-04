import { expect, test } from '@playwright/test';

async function totalColors(total) {
  return total.evaluate((element) => {
    const foreground = getComputedStyle(element).color;
    const platformCount = element.closest('td').previousElementSibling;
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
      platform: getComputedStyle(platformCount).color,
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

  const totals = page.locator('.community-table .rank-total');
  await expect(totals).toHaveText(['27', '16']);
  const checkTotal = async (total) => {
    const { foreground, platform } = await totalColors(total);
    expect(foreground).toBe(platform);
    await expect.poll(async () => (await totalColors(total)).contrast).toBeGreaterThanOrEqual(4.5);
  };
  await checkTotal(totals.nth(0));
  await checkTotal(totals.nth(1));

  if (!isMobile) {
    const row = page.locator('.community-table tbody tr').first();
    await row.locator('.rank-member-name').hover();
    await row.evaluate(async (element) => {
      await Promise.all(element.getAnimations().map((animation) => animation.finished));
    });
    await checkTotal(totals.first());
  }

  const selectedPlatform = page.locator('.oj-filter:has(input:checked)').first();
  const { labelColor, checkmarkColor, content } = await selectedPlatform.evaluate((element) => {
    const checkmark = getComputedStyle(element, '::after');
    return {
      labelColor: getComputedStyle(element).color,
      checkmarkColor: checkmark.color,
      content: checkmark.content,
    };
  });
  expect(content).toContain('✓');
  expect(checkmarkColor).toBe(labelColor);
});
