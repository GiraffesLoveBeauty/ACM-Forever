import assert from 'node:assert/strict';
import { after, afterEach, beforeEach, test } from 'node:test';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'http://127.0.0.1/wiki.html',
  pretendToBeVisual: true,
});
for (const name of [
  'window',
  'document',
  'Node',
  'Element',
  'HTMLElement',
  'SVGElement',
  'navigator',
  'location',
  'history',
  'localStorage',
])
  Object.defineProperty(globalThis, name, { configurable: true, value: dom.window[name] });
const { createApp, nextTick } = await import('vue');
const { createRouter, createMemoryHistory } = await import('vue-router');
const { setAuth } = await import('../src/lib/api.js');
const { loadSfc, cleanupCompiled } = await import('./helpers/vue-harness.mjs');
const Sidebar = (await import(await loadSfc('src/components/GitHubSidebar.vue'))).default;
const storageKey = 'acm-site-sidebar-v1';
const layout = () => document.documentElement.style.getPropertyValue('--gh-sidebar-width');
const saved = () => JSON.parse(localStorage.getItem(storageKey));
let app, host, router;
const q = (selector) => host.querySelector(selector);
const separator = () => q('[role=separator]');
const toggle = () => q('.gh-sidebar-toggle');
async function mount() {
  host = document.createElement('div');
  document.body.append(host);
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', alias: '/index.html', name: 'landing', component: { render: () => null } },
      { path: '/:pathMatch(.*)*', component: { render: () => null } },
    ],
  });
  await router.push('/wiki.html');
  await router.isReady();
  app = createApp(Sidebar);
  app.use(router).mount(host);
  await nextTick();
}
function unmount() {
  app?.unmount();
  app = undefined;
  host?.remove();
}
function pointer(target, type, x, pointerId = 1, button = 0) {
  const event = new dom.window.MouseEvent(type, {
    clientX: x,
    button,
    bubbles: true,
    cancelable: true,
  });
  Object.defineProperty(event, 'pointerId', { value: pointerId });
  target.dispatchEvent(event);
}
async function key(key, shiftKey = false) {
  separator().dispatchEvent(
    new dom.window.KeyboardEvent('keydown', { key, shiftKey, bubbles: true, cancelable: true }),
  );
  await nextTick();
}
async function viewport(width) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: width });
  window.dispatchEvent(new dom.window.Event('resize'));
  await nextTick();
}
beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('style');
  document.documentElement.className = 'github-design';
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1500 });
  setAuth({ authenticated: false }, true);
  globalThis.fetch = async () => new Response(JSON.stringify({ user: { name: 'Test' } }));
});
afterEach(unmount);
after(async () => {
  await cleanupCompiled();
  dom.window.close();
});

test('collapse leaves accessible navigation and preserves width independently of Wiki settings', async () => {
  const wiki = JSON.stringify({ left: { width: 310, collapsed: true } });
  localStorage.setItem('acm-wiki-panels-v1', wiki);
  await mount();
  assert.equal(layout(), '256px');
  toggle().click();
  await nextTick();
  assert.equal(layout(), '60px');
  assert.equal(toggle().getAttribute('aria-expanded'), 'false');
  assert.equal(toggle().getAttribute('aria-label'), '展开网站导航');
  assert.equal(separator(), null);
  const link = q('a[aria-label="排行榜"]');
  assert.equal(link.title, '排行榜');
  link.click();
  await new Promise((resolve) => setImmediate(resolve));
  await nextTick();
  assert.equal(router.currentRoute.value.path, '/leaderboard.html');
  assert.equal(link.getAttribute('aria-current'), 'page');
  assert.equal(localStorage.getItem('acm-wiki-panels-v1'), wiki);
  unmount();
  await mount();
  assert.equal(layout(), '60px');
  toggle().click();
  await nextTick();
  assert.equal(layout(), '256px');
});

test('the collapsed home link is active on both home entry URLs', async () => {
  localStorage.setItem(storageKey, JSON.stringify({ width: 256, collapsed: true }));
  await mount();
  const home = q('a[aria-label="首页"]');
  assert.equal(home.getAttribute('href'), '/index.html');
  for (const path of ['/', '/index.html']) {
    await router.push('/forum.html');
    assert.equal(home.getAttribute('aria-current'), null);
    await router.push(path);
    assert.equal(router.currentRoute.value.path, path);
    assert.equal(home.getAttribute('aria-current'), 'page');
  }
});

test('pointer resize captures the handle and persists the new width across remounts', async () => {
  await mount();
  const handle = separator();
  let capture, release;
  handle.setPointerCapture = (id) => {
    capture = id;
  };
  handle.hasPointerCapture = () => true;
  handle.releasePointerCapture = (id) => {
    release = id;
  };
  pointer(handle, 'pointerdown', 256);
  pointer(window, 'pointermove', 336, 2);
  assert.equal(layout(), '256px');
  pointer(window, 'pointermove', 336);
  pointer(window, 'pointerup', 336);
  await nextTick();
  assert.equal(capture, 1);
  assert.equal(release, 1);
  assert.equal(layout(), '336px');
  assert.deepEqual(saved(), { width: 336, collapsed: false });
  assert.equal(document.documentElement.classList.contains('site-sidebar-resizing'), false);
  unmount();
  await mount();
  assert.equal(separator().getAttribute('aria-valuenow'), '336');
  assert.equal(layout(), '336px');
});

test('keyboard and pointer resize clamp to bounds and reserve space for content', async () => {
  await mount();
  await key('ArrowLeft');
  assert.equal(layout(), '246px');
  await key('ArrowRight', true);
  assert.equal(layout(), '286px');
  await key('Home');
  assert.equal(layout(), '180px');
  await key('End');
  assert.equal(layout(), '400px');
  await viewport(920);
  assert.equal(layout(), '320px');
  assert.equal(separator().getAttribute('aria-valuemax'), '320');
  assert.equal(saved().width, 400);
  await viewport(1500);
  assert.equal(layout(), '400px');
  pointer(separator(), 'pointerdown', 400);
  pointer(window, 'pointermove', -1000);
  assert.equal(layout(), '180px');
  pointer(window, 'pointermove', 2000);
  assert.equal(layout(), '400px');
  pointer(window, 'pointerup', 2000);
});

test('Escape restores the preferred width and cancellation or blur removes drag listeners', async () => {
  await mount();
  pointer(separator(), 'pointerdown', 256);
  pointer(window, 'pointermove', 310);
  await nextTick();
  window.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Escape' }));
  await nextTick();
  assert.equal(layout(), '256px');
  assert.equal(saved().width, 256);
  pointer(window, 'pointermove', 390);
  assert.equal(layout(), '256px');
  for (const finish of ['pointercancel', 'blur']) {
    const initialWidth = parseInt(layout());
    pointer(separator(), 'pointerdown', 256);
    pointer(window, 'pointermove', 300);
    window.dispatchEvent(
      finish === 'blur'
        ? new dom.window.Event('blur')
        : Object.assign(new dom.window.Event('pointercancel'), { pointerId: 1 }),
    );
    pointer(window, 'pointermove', 390);
    assert.equal(layout(), `${initialWidth + 44}px`);
    assert.equal(document.documentElement.classList.contains('site-sidebar-resizing'), false);
    await key('Home');
  }
});

test('unmount restores previous layout and cleans up an active drag', async () => {
  document.documentElement.style.setProperty('--gh-sidebar-width', '230px', 'important');
  await mount();
  pointer(separator(), 'pointerdown', 256);
  unmount();
  assert.equal(layout(), '230px');
  assert.equal(
    document.documentElement.style.getPropertyPriority('--gh-sidebar-width'),
    'important',
  );
  pointer(window, 'pointermove', 350);
  window.dispatchEvent(new dom.window.Event('resize'));
  assert.equal(layout(), '230px');
  assert.equal(document.documentElement.classList.contains('site-sidebar-resizing'), false);
});

test('entering mobile layout ends dragging and ignores attempts to drag hidden desktop controls', async () => {
  await mount();
  pointer(separator(), 'pointerdown', 256);
  await viewport(390);
  assert.equal(document.documentElement.classList.contains('site-sidebar-resizing'), false);
  pointer(window, 'pointermove', 350);
  pointer(separator(), 'pointerdown', 180);
  pointer(window, 'pointermove', 350);
  await viewport(1500);
  assert.equal(layout(), '256px');
});

test('malformed or unavailable storage does not break layout controls', async () => {
  for (const [value, expected] of [
    ['broken', '256px'],
    ['null', '256px'],
    ['{"width":-1}', '180px'],
    ['{"width":900,"collapsed":"true"}', '400px'],
    ['{"width":"300"}', '256px'],
  ]) {
    localStorage.setItem(storageKey, value);
    await mount();
    assert.equal(layout(), expected);
    unmount();
  }
  const proto = dom.window.Storage.prototype;
  const { getItem, setItem } = proto;
  proto.getItem = proto.setItem = () => {
    throw new Error('Storage disabled');
  };
  try {
    await mount();
    await key('End');
    assert.equal(layout(), '400px');
    toggle().click();
    await nextTick();
    assert.equal(layout(), '60px');
  } finally {
    proto.getItem = getItem;
    proto.setItem = setItem;
  }
});

test('role-based links and profile controls remain available in the collapsed rail', async () => {
  localStorage.setItem(storageKey, JSON.stringify({ width: 300, collapsed: true }));
  await mount();
  assert.equal(q('a[aria-label="账户与成员"]'), null);
  assert.equal(q('.gh-sidebar-signout'), null);
  setAuth({ authenticated: true, role: 'admin', qq_id: 'test' }, true);
  await new Promise((resolve) => setImmediate(resolve));
  await nextTick();
  assert.ok(q('a[aria-label="账户与成员"]'));
  assert.equal(q('.gh-sidebar-signout').getAttribute('aria-label'), '退出登录');
  assert.equal(q('.gh-sidebar-brand').getAttribute('aria-label'), '设置头像与昵称');
  await router.push('/admin.html?section=training');
  assert.equal(q('a[aria-label="训练与题目"]').getAttribute('aria-current'), 'page');
  assert.equal(q('a[aria-label="账户与成员"]').getAttribute('aria-current'), null);
});
