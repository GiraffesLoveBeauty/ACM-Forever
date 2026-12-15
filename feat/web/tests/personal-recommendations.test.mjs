import assert from 'node:assert/strict';
import { after, afterEach, beforeEach, test } from 'node:test';
import { h } from 'vue';
import { JSDOM } from 'jsdom';
import { setAuth } from '../src/lib/api.js';
import { cleanupCompiled, find, loadSfc, mount, settle, textOf } from './helpers/vue-harness.mjs';

const Panel = (await import(await loadSfc('src/components/PersonalRecommendations.vue'))).default;
const keys = ['window', 'document', 'Document', 'Node', 'ShadowRoot', 'fetch', 'location'];
const originals = new Map(keys.map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
const row = { platform: 'codeforces', problem_id: 'cf_100A', problem_key: 'codeforces:CF_100A', problem_name: 'Synthetic recommendation',
  bucket_label: '巩固训练', difficulty_known: true, problem_rating: 800, label_source: 'effective_tags',
  algorithm_tags: [{ id: 'binary_search', name_zh: '二分', source: 'manual_add' }], reasons: ['难度接近当前参考范围'] };
let dom, mounted, calls, result, error;
beforeEach(() => {
  dom = new JSDOM('<!doctype html><body></body>', { url: 'http://127.0.0.1/my-problems.html' });
  for (const k of keys.filter(k => !['fetch', 'location'].includes(k)))
    Object.defineProperty(globalThis, k, { value: dom.window[k], configurable: true, writable: true });
  globalThis.location = { pathname: '/my-problems.html', search: '', assign() {} };
  setAuth({ authenticated: true, qq_id: '12345678', role: 'member', csrf_token: 'synthetic' }, true);
  calls = []; error = null; mounted = null;
  result = { recommendation_id: 'a'.repeat(64), generated_at: 1800000000, returned: 1, items: [structuredClone(row)], warnings: [],
    profile: { platforms: { codeforces: { target: 800, basis: 'self_assessment', confidence: 'low', coverage: 'partial_or_unknown' } }, note: '掌握分是训练参考，不是正确率' } };
  globalThis.fetch = async (url, options = {}) => {
    calls.push({ url, options });
    if (error) return new Response(JSON.stringify({ message: error }), { status: 503 });
    return new Response(JSON.stringify(url.includes('/feedback') ? { saved: true } : result));
  };
});
afterEach(() => {
  mounted?.unmount(); dom.window.close(); setAuth({ authenticated: false }, true);
  for (const [k, descriptor] of originals) {
    if (descriptor) Object.defineProperty(globalThis, k, descriptor);
    else delete globalThis[k];
  }
});
after(cleanupCompiled);
async function page() {
  mounted = await mount({ render: () => h(Panel) }, [
    { path: '/my-problems.html', component: { template: '<div />' } },
    { path: '/problem.html', component: { template: '<div />' } },
  ], '/my-problems.html?platform=all');
}
async function click(text) {
  const button = find(mounted.root, n => n.type === 'button' && textOf(n) === text)[0];
  assert(button, text);
  if (button.props.onClick) await button.props.onClick();
  else await button.parent.props.onSubmit({ preventDefault() {} });
  await settle();
}

test('recommendations are opt-in and do not change default bank requests', async () => {
  await page(); assert.equal(calls.length, 0); assert.match(textOf(mounted.root), /为我推荐/);
});
test('opening renders real response labels, reasons and an explicit confidence caveat', async () => {
  await page(); await click('查看推荐');
  assert.equal(calls.length, 1); assert.match(calls[0].url, /^\/api\/me\/recommendations\?/);
  const text = textOf(mounted.root);
  for (const expected of ['Synthetic recommendation', '二分', '难度接近当前参考范围', '证据较少', '覆盖不完整或未知', '不代表人工确认']) assert(text.includes(expected), expected);
});
test('question link retains the member bank return location', async () => {
  await page(); await click('查看推荐');
  const link = find(mounted.root, n => n.type === 'a' && textOf(n).includes('Synthetic recommendation'))[0];
  const url = new URL(link.props.href, 'https://local.invalid');
  assert.equal(url.pathname, '/problem.html');
  assert.equal(url.searchParams.get('problem_id'), 'cf_100A');
  assert.equal(url.searchParams.get('from'), '/my-problems.html?platform=all');
});
test('feedback is session-owned, uses CSRF and names the exact saved batch', async () => {
  await page(); await click('查看推荐'); await click('太难');
  const call = calls.find(c => c.url.endsWith('/feedback'));
  assert.equal(call.options.method, 'POST');
  assert.equal(new Headers(call.options.headers).get('X-CSRF-Token'), 'synthetic');
  assert.deepEqual(JSON.parse(call.options.body), { recommendation_id: 'a'.repeat(64), problem_key: row.problem_key, kind: 'too_hard' });
  assert.match(textOf(mounted.root), /反馈已保存/);
});
test('skipping saves feedback before fetching a replacement without another click', async () => {
  await page(); await click('查看推荐');
  const replacement = { ...row, problem_id: 'cf_101A', problem_key: 'codeforces:CF_101A', problem_name: 'Replacement problem' };
  result = { ...result, recommendation_id: 'b'.repeat(64), items: [replacement] };
  await click('暂时跳过');
  assert.equal(calls.length, 3);
  assert.equal(JSON.parse(calls[1].options.body).kind, 'skip');
  assert.equal(JSON.parse(calls[1].options.body).recommendation_id, 'a'.repeat(64));
  assert.equal(calls[2].url, calls[0].url);
  assert.match(textOf(mounted.root), /Replacement problem/);
  assert.doesNotMatch(textOf(mounted.root), /Synthetic recommendation/);
  assert.match(textOf(mounted.root), /已跳过，并补上了新题/);
  await click('适合我');
  assert.equal(JSON.parse(calls[3].options.body).recommendation_id, 'b'.repeat(64));
});
test('skipping reports when the current filters have no replacement', async () => {
  await page(); await click('查看推荐');
  result = { ...result, items: [], returned: 0 };
  await click('暂时跳过');
  assert.match(textOf(mounted.root), /暂时没有合适的新题可补/);
  assert.doesNotMatch(textOf(mounted.root), /Synthetic recommendation/);
});
test('a failed refresh retains other cards and manual retry does not resend skip', async () => {
  const other = { ...row, problem_id: 'cf_100B', problem_key: 'codeforces:CF_100B', problem_name: 'Other problem' };
  result.items.push(other);
  await page(); await click('查看推荐');
  result = { ...result, items: [other], returned: 1 };
  const fetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    const response = await fetch(url, options);
    if (url.endsWith('/feedback')) error = '刷新暂时失败';
    return response;
  };
  await click('暂时跳过');
  assert.match(textOf(mounted.root), /已跳过，但刷新推荐失败/);
  assert.match(textOf(mounted.root), /Other problem/);
  assert.doesNotMatch(textOf(mounted.root), /Synthetic recommendation/);
  error = null;
  await click('重新检查');
  assert.equal(calls.filter((call) => call.url.endsWith('/feedback')).length, 1);
  assert.doesNotMatch(textOf(mounted.root), /刷新推荐失败/);
});
test('changing platform requests an independent native scale', async () => {
  await page(); await click('查看推荐');
  const select = find(mounted.root, n => n.type === 'select')[0];
  select.props['onUpdate:modelValue']('luogu'); await select.props.onChange(); await settle();
  assert.equal(new URL(calls.at(-1).url, 'https://local.invalid').searchParams.get('platform'), 'luogu');
});
test('insufficient candidates show empty state without fake recommendations', async () => {
  result.items = []; result.returned = 0; result.warnings = ['候选不足'];
  await page(); await click('查看推荐');
  assert.match(textOf(mounted.root), /暂时没有合适的候选题/); assert.match(textOf(mounted.root), /候选不足/);
});
test('API validation failure is readable and retry is explicit', async () => {
  error = '题库或有效标签数据需要核验';
  await page(); await click('查看推荐');
  assert.match(textOf(mounted.root), /有效标签数据需要核验/); assert.equal(calls.length, 1);
  error = null; await click('重新检查'); assert.match(textOf(mounted.root), /Synthetic recommendation/);
});
test('HTML in model or source titles remains text and is never injected', async () => {
  result.items[0].problem_name = '<img src=x onerror=alert(1)>';
  await page(); await click('查看推荐');
  assert(textOf(mounted.root).includes('<img src=x onerror=alert(1)>'));
  assert.equal(find(mounted.root, n => n.type === 'img').length, 0);
});
test('collapse and reopen retain the current snapshot', async () => {
  await page(); await click('查看推荐'); await click('收起推荐'); await click('查看推荐');
  assert.equal(calls.length, 1);
});
