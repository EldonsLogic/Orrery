import { expect, test, type Page } from '@playwright/test';

test('homepage loads locally, paints the logo field, and has no assistant', async ({ page }, info) => {
  const errors: string[] = [], external: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => { if (!/^(http:\/\/127\.0\.0\.1:5180|data:)/.test(request.url())) external.push(request.url()); });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Your whole business.');
  await expect(page.locator('.hero-slide.active .hero-field canvas')).toHaveAttribute('data-ready', 'true');
  expect(await page.locator('.hero-slide.active .hero-field canvas').evaluate(canvas => {
    if (!(canvas instanceof HTMLCanvasElement)) throw new Error('Expected canvas');
    const ctx = canvas.getContext('2d')!;
    return ctx.getImageData(0, 0, canvas.width, canvas.height).data.some((value, index) => index % 4 === 3 && value > 0);
  })).toBe(true);
  await expect(page.locator('.desktop-copilot,.mobile-narration-bar')).toHaveCount(0);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: `design/a2ui-${info.project.name}-hero.png` });
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});

/** Real-screen stories: the request types into Ask Seshna, then the capture assembles. */
async function chooseScreen(page: Page, intent: string, kind: 'setup' | 'daily' = 'daily') {
  await page.locator(`#${kind} [data-intent="${intent}"]`).click();
  const frame = page.locator(`#${kind} .screen-frame`);
  await expect(frame).toHaveAttribute('data-active-intent', intent);
  await expect(frame).toHaveAttribute('data-phase', 'ready');
  return frame;
}

test('daily stories show real product screens for every request', async ({ page }, info) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#daily');
  for (const [intent, image] of [['overview', 'home'], ['answer', 'answer'], ['approval', 'approval'], ['change', 'change']]) {
    const frame = await chooseScreen(page, intent);
    await expect(frame.locator('.screen-base')).toHaveAttribute('src', `/screens/${image}-en-light.jpg`);
    expect(await frame.locator('.screen-base').evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
    await expect(frame.locator('.screen-highlight')).toHaveClass(/on/);
    await expect(frame.locator('.screen-tile.in')).toHaveCount(await frame.locator('.screen-tile').count());
  }
  await page.screenshot({ path: `design/a2ui-${info.project.name}-operations.png` });
});

test('setup stories show real setup screens for every request', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#setup');
  for (const intent of ['talk', 'blueprint', 'flows', 'approve']) {
    const frame = await chooseScreen(page, intent, 'setup');
    await expect(frame.locator('.screen-base')).toHaveAttribute('src', `/screens/setup-${intent}-en-light.jpg`);
    expect(await frame.locator('.screen-base').evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
    await expect(frame.locator('.screen-highlight')).toHaveClass(/on/);
    await expect(frame.locator('.screen-tile.in')).toHaveCount(await frame.locator('.screen-tile').count());
  }
});

test('section text streams in once and concept visuals render', async ({ page }) => {
  await page.goto('/#trust');
  const heading = page.locator('#trust .section-heading');
  await expect(heading).toHaveClass(/revealed/);
  await expect(heading).toHaveClass(/gen-done/, { timeout: 5000 });
  await expect(heading.locator('h2')).toContainText('AI prepares the work.');
  await expect(page.locator('#trust .pipe-step')).toHaveCount(4);
  await expect(page.locator('#trust .pipe-math')).toContainText('12,075.00');
  await page.locator('.converge').scrollIntoViewIfNeeded();
  await expect(page.locator('.converge .pair')).toHaveCount(4);
  await expect(page.locator('.converge')).toHaveClass(/play/);
  await expect(page.locator('.converge .pair-after').last()).toHaveCSS('opacity', '1', { timeout: 5000 });
});

test('a daily story types the request, then builds the screen', async ({ page }) => {
  await page.goto('/#daily');
  const frame = page.locator('#daily .screen-frame');
  await page.locator('#daily [data-intent="approval"]').click();
  await expect(frame).toHaveAttribute('data-phase', 'typing');
  await expect(frame.locator('.composer-text')).toContainText('What is waiting');
  await expect(frame).toHaveAttribute('data-phase', 'building');
  await expect(frame).toHaveAttribute('data-phase', 'ready', { timeout: 8000 });
  await frame.getByRole('button', { name: 'Replay this experience' }).last().click();
  await expect(frame).toHaveAttribute('data-phase', 'typing');
});

test('language and theme preserve section and selected screen without overflow', async ({ page }, info) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#daily');
  const frame = await chooseScreen(page, 'change');
  await page.getByRole('button', { name: 'ع', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar');
  await expect(page.locator('#daily h2')).toBeInViewport();
  await expect(frame).toHaveAttribute('data-active-intent', 'change');
  await expect(frame.locator('.screen-base')).toHaveAttribute('src', '/screens/change-ar-light.jpg');
  await page.evaluate(() => document.fonts.ready);
  await page.getByRole('button', { name: 'استخدم المظهر الداكن', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(frame.locator('.screen-base')).toHaveAttribute('src', '/screens/change-ar-dark.jpg');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: `design/a2ui-${info.project.name}-arabic-dark.png` });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('#daily h2')).toBeInViewport();
  await expect(frame.locator('.screen-base')).toHaveAttribute('src', '/screens/change-en-dark.jpg');
});

test('module categories, clickable module views, and FAQ', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#platform');
  const platform = page.locator('#platform');
  await expect(platform).not.toContainText('Coming soon');
  await expect(platform.locator('.module-visual')).toHaveAttribute('data-module', 'accounting');
  await platform.locator('[data-module="inventory"]').first().click();
  await expect(platform.locator('.module-visual')).toHaveAttribute('data-module', 'inventory');
  await expect(platform.locator('.module-visual')).toContainText('What is running low?');
  await page.getByRole('button', { name: 'Build and work with AI', exact: true }).click();
  await expect(page.locator('.module-list')).toContainText('Discovery');
  await expect(platform.locator('.module-visual')).toHaveAttribute('data-module', 'discovery');
  await page.getByRole('button', { name: 'Fit the way you work', exact: true }).click();
  await expect(page.locator('.module-list')).toContainText('Local calendars');
  await platform.locator('button[data-module="vat-return"]').click();
  await expect(platform.locator('.module-visual')).toContainText('27,067.50');
  await page.getByRole('button', { name: 'ع', exact: true }).click();
  await expect(platform).not.toContainText('قريبًا');
  const faq = page.getByRole('button', { name: 'هل لازم فريقي يشتغل بالمحادثة فقط؟', exact: true });
  await faq.click();
  await expect(faq).toHaveAttribute('aria-expanded', 'true');
});

test('phone story choices fit on screen and keep the screen in view', async ({ page }, info) => {
  test.skip(info.project.name !== 'mobile', 'phone layout only');
  await page.goto('/#setup');
  await page.locator('#setup [data-intent="approve"]').click();
  await expect(page.locator('#setup .screen-stage')).toBeInViewport();
  await expect(page.locator('#setup .intent-detail')).toContainText('What does the plan not cover yet?');
  for (const intent of ['talk', 'blueprint', 'flows', 'approve']) await expect(page.locator(`#setup [data-intent="${intent}"]`)).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('canvas animation pauses and reduced motion remains static', async ({ page }, info) => {
  await page.goto('/');
  const canvas = page.locator('.hero-slide.active .hero-field canvas');
  await expect(canvas).toHaveAttribute('data-ready', 'true');
  await page.getByRole('button', { name: 'Pause motion', exact: true }).click();
  const first = await canvas.evaluate(el => { if (!(el instanceof HTMLCanvasElement)) throw new Error('Expected canvas'); return el.toDataURL(); });
  await page.waitForTimeout(100);
  expect(await canvas.evaluate(el => { if (!(el instanceof HTMLCanvasElement)) throw new Error('Expected canvas'); return el.toDataURL(); })).toBe(first);
  await page.getByRole('button', { name: 'Resume motion', exact: true }).click();
  if (info.project.name === 'desktop') await page.mouse.move(1100, 200);
  await page.waitForTimeout(150);
  expect(await canvas.evaluate(el => { if (!(el instanceof HTMLCanvasElement)) throw new Error('Expected canvas'); return el.toDataURL(); })).not.toBe(first);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForTimeout(50);
  const staticFrame = await canvas.evaluate(el => { if (!(el instanceof HTMLCanvasElement)) throw new Error('Expected canvas'); return el.toDataURL(); });
  await page.waitForTimeout(100);
  expect(await canvas.evaluate(el => { if (!(el instanceof HTMLCanvasElement)) throw new Error('Expected canvas'); return el.toDataURL(); })).toBe(staticFrame);
});


test('hero carousel loops both ways, keeps one h1, and follows reading direction', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const slides = page.locator('.hero-slide');
  await expect(slides).toHaveCount(5);
  await expect(page.locator('h1')).toHaveCount(1);
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'intro');
  await expect(page.locator('.hero-slide[inert]')).toHaveCount(4);
  await page.getByRole('button', { name: 'Previous slide' }).click();
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'trust');
  for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'Next slide' }).click();
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'setup');
  await expect(page.locator('.slide-status')).toContainText('03 / 05');
  const x = (id: string) => page.locator(`.hero-slide[data-slide="${id}"]`).evaluate(el => el.getBoundingClientRect().left);
  expect(await x('daily')).toBeGreaterThan(await x('setup'));
  await page.locator('.hero-slide.active').getByRole('link', { name: 'How it works' }).click();
  await expect(page).toHaveURL(/#setup$/);
  await page.evaluate(() => scrollTo(0, 0));
  await page.getByRole('button', { name: 'ع', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  expect(await x('daily')).toBeLessThan(await x('setup'));
  await page.getByRole('button', { name: 'الشريحة التالية' }).press('ArrowLeft');
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'daily');
  // Arabic: a touch swipe to the right brings in the next card (it sits on the left); a mouse drag does nothing.
  const drag = async (dx: number, pointerType: string) => {
    const viewport = page.locator('.hero-viewport');
    await viewport.dispatchEvent('pointerdown', { pointerType, clientX: 200, clientY: 300 });
    await viewport.dispatchEvent('pointerup', { pointerType, clientX: 200 + dx, clientY: 305 });
  };
  await drag(120, 'mouse');
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'daily');
  await drag(120, 'touch');
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'trust');
  await drag(-120, 'touch');
  await expect(page.locator('.hero-slide.active')).toHaveAttribute('data-slide', 'daily');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('hero carousel moves on by itself and holds on hover and with the motion control', async ({ page }, info) => {
  await page.goto('/');
  const active = page.locator('.hero-slide.active');
  const progress = page.locator('.slide-progress');
  await expect(active).toHaveAttribute('data-slide', 'intro');
  await expect(progress).toHaveAttribute('data-running', 'true');
  expect(await progress.locator('i').evaluate(el => getComputedStyle(el).animationName)).toBe('fillBar');
  await progress.locator('i').dispatchEvent('animationend');
  await expect(active).toHaveAttribute('data-slide', 'brand');
  if (info.project.name === 'desktop') {
    await page.locator('.hero-viewport').hover();
    await expect(progress).toHaveAttribute('data-running', 'false');
    await page.mouse.move(5, 5);
  }
  await page.getByRole('button', { name: 'Pause motion', exact: true }).click();
  await expect(progress).toHaveAttribute('data-running', 'false');
  await page.getByRole('button', { name: 'Resume motion', exact: true }).click();
  await page.evaluate(() => (document.activeElement as HTMLElement)?.blur());
  await expect(progress).toHaveAttribute('data-running', 'true');
});

test('theme follows the system and dark uses the dark logo everywhere', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('img[src="/brand/seshna-mark.svg"], img[src*="lockup-horizontal-primary"]')).toHaveCount(0);
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
});

test('phone module list opens under the tapped module and closes on a second tap', async ({ page }, info) => {
  test.skip(info.project.name !== 'mobile', 'phone layout only');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/#platform');
  const item = page.locator('#platform button[data-module="purchasing"]');
  await item.click();
  await expect(item).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('#platform .module-visual')).toHaveAttribute('data-module', 'purchasing');
  await expect(page.locator('#platform button[data-module="inventory"]')).toBeInViewport();
  await item.click();
  await expect(item).toHaveAttribute('aria-expanded', 'false');
  await expect(page.locator('#platform .module-visual')).toHaveCount(0);
});
