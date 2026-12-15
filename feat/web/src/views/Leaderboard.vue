<script setup>
import { computed, ref, reactive, watch, onMounted } from 'vue';
import { useRequests, avatar, showError, notify } from '../lib/api.js';

const request = useRequests();
const rows = ref([]),
  total = ref(0),
  page = ref(1),
  loading = ref(false);
const search = ref(''),
  error = ref('');
const platforms = [
  { key: 'codeforces', field: 'cf_count', label: 'Codeforces', short: 'CF' },
  { key: 'luogu', field: 'luogu_count', label: '洛谷', short: '洛谷' },
  { key: 'nowcoder', field: 'nowcoder_count', label: '牛客', short: '牛客' },
  { key: 'atcoder', field: 'atcoder_count', label: 'AtCoder', short: 'AT' },
  { key: 'cjlu', field: 'cjlu_count', label: '校 OJ', short: '校 OJ' },
];
const ranges = [
  { value: '7', label: '近 7 日' },
  { value: '30', label: '近 30 日' },
  { value: '90', label: '近 90 日' },
  { value: '365', label: '近 1 年' },
  { value: 'all', label: '生涯' },
];
const filters = reactive({
  days: '7',
  sort: 'total_count',
  search: '',
  page_size: 20,
  platforms: platforms.map((platform) => platform.key),
});
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / filters.page_size)));
const rangeLabel = computed(() => ranges.find((range) => range.value === filters.days)?.label);
const sortLabel = computed(
  () => platforms.find((platform) => platform.field === filters.sort)?.label || '总 AC',
);
const hasFilters = computed(
  () =>
    filters.days !== '7' ||
    filters.sort !== 'total_count' ||
    filters.search ||
    filters.platforms.length !== platforms.length,
);
const formatCount = (value) => Number(value || 0).toLocaleString('en-US');
const position = (index) => (page.value - 1) * filters.page_size + index + 1;

async function load(reset = false) {
  if (reset) page.value = 1;
  loading.value = true;
  error.value = '';
  try {
    const data = await request(
      '/community/leaderboard?' +
        new URLSearchParams({
          ...filters,
          platforms: filters.platforms.join(','),
          page: page.value,
        }),
      {},
      'rank',
    );
    rows.value = data.rows;
    total.value = data.total;
    page.value = data.page;
    loading.value = false;
  } catch (failure) {
    if (failure.name !== 'AbortError') {
      loading.value = false;
      error.value = '排行榜暂时未能加载，请稍后重试。';
      showError(failure);
    }
  }
}
function platformToggle(value) {
  if (filters.platforms.includes(value)) {
    if (filters.platforms.length === 1) {
      notify('至少选择一个平台');
      return;
    }
    filters.platforms = filters.platforms.filter((platform) => platform !== value);
  } else filters.platforms.push(value);
}
function clearSearch() {
  search.value = '';
  filters.search = '';
}
function resetFilters() {
  search.value = '';
  Object.assign(filters, {
    days: '7',
    sort: 'total_count',
    search: '',
    platforms: platforms.map((platform) => platform.key),
  });
}
function changePage(value) {
  page.value = value;
  load();
}
watch(filters, () => load(true));
onMounted(() => load());
</script>

<template>
  <main class="community-main leaderboard-main">
    <header class="rank-page-heading">
      <div>
        <p class="rank-eyebrow">社区 · 训练记录</p>
        <h1>社区排行榜<span class="rank-heading-dot" aria-hidden="true"></span></h1>
        <p class="rank-description">每一道 AC，都是积累。看看大家最近的训练成果。</p>
      </div>
      <div class="rank-heading-note" aria-hidden="true">
        <svg viewBox="0 0 48 48" fill="none">
          <path d="M15 9h18v13a9 9 0 0 1-18 0V9Z" />
          <path d="M15 13H9v5a8 8 0 0 0 8 8m16-13h6v5a8 8 0 0 1-8 8M24 31v8m-7 0h14" />
        </svg>
        <span>每一题，都算数。</span>
      </div>
    </header>
    <nav class="rank-periods" aria-label="统计区间">
      <button
        v-for="range in ranges"
        :key="range.value"
        type="button"
        :aria-pressed="filters.days === range.value"
        @click="filters.days = range.value"
      >
        {{ range.label }}
      </button>
    </nav>
    <section class="community-panel leaderboard-panel" aria-label="成员排行榜">
      <div class="rank-filter-area">
        <div class="rank-filter-top">
          <form
            class="rank-search-form"
            role="search"
            @submit.prevent="filters.search = search.trim()"
          >
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="10.5" cy="10.5" r="6.5" />
              <path d="m16 16 4 4" />
            </svg>
            <input
              v-model="search"
              type="search"
              aria-label="搜索成员"
              placeholder="搜索昵称或身份…"
            />
            <button type="submit">搜索</button>
          </form>
          <label class="rank-sort-control"
            >排序方式
            <select v-model="filters.sort" aria-label="排序方式">
              <option value="total_count">总 AC 数</option>
              <option v-for="platform in platforms" :key="platform.key" :value="platform.field">
                {{ platform.label }}
              </option>
            </select>
          </label>
        </div>
        <div class="rank-platform-controls">
          <span class="rank-filter-label">计入总 AC</span>
          <div class="rank-platform-options" role="group" aria-label="计入总 AC 的平台">
            <button
              v-for="platform in platforms"
              :key="platform.key"
              type="button"
              class="rank-platform-toggle"
              :aria-pressed="filters.platforms.includes(platform.key)"
              @click="platformToggle(platform.key)"
            >
              <span class="rank-platform-check" aria-hidden="true">{{
                filters.platforms.includes(platform.key) ? '✓' : '+'
              }}</span>
              {{ platform.label }}
            </button>
          </div>
          <button v-if="hasFilters" type="button" class="rank-reset" @click="resetFilters">
            重置筛选
          </button>
        </div>
      </div>
      <div class="leaderboard-summary" role="status" aria-live="polite" aria-atomic="true">
        <div class="rank-summary-title">
          <span class="rank-live-dot" :class="{ 'is-loading': loading }" aria-hidden="true"></span>
          <b>{{
            loading ? '正在加载排行榜…' : error ? '加载未完成' : `共 ${formatCount(total)} 名成员`
          }}</b>
          <span v-if="filters.search" class="rank-search-tag"
            >“{{ filters.search }}”<button type="button" aria-label="清除搜索" @click="clearSearch">
              ×
            </button></span
          >
        </div>
        <span class="rank-summary-detail"
          >{{ rangeLabel }}<span aria-hidden="true"> · </span>按{{ sortLabel }}排序</span
        >
      </div>
      <div class="rank-results" :class="{ 'is-loading': loading }" :aria-busy="loading">
        <table class="rank-table">
          <caption class="rank-sr-only">
            {{
              rangeLabel
            }}成员 AC 统计，按{{
              sortLabel
            }}从高到低排序。{{
              filters.search ? '搜索结果中的序号表示结果顺序。' : ''
            }}
          </caption>
          <thead>
            <tr>
              <th scope="col" class="rank-position-cell">{{ filters.search ? '序号' : '排名' }}</th>
              <th scope="col" class="rank-person-cell">成员</th>
              <th
                scope="col"
                class="rank-total-cell"
                :class="{ 'is-sorted': filters.sort === 'total_count' }"
                :aria-sort="filters.sort === 'total_count' ? 'descending' : 'none'"
              >
                <button
                  type="button"
                  aria-label="按总 AC 数排序"
                  @click="filters.sort = 'total_count'"
                >
                  总 AC<span aria-hidden="true">↓</span>
                </button>
              </th>
              <th
                v-for="platform in platforms"
                :key="platform.key"
                scope="col"
                class="rank-platform-cell"
                :class="{ 'is-sorted': filters.sort === platform.field }"
                :aria-sort="filters.sort === platform.field ? 'descending' : 'none'"
              >
                <button
                  type="button"
                  :aria-label="`按${platform.label}排序`"
                  @click="filters.sort = platform.field"
                >
                  {{ platform.label }}<span aria-hidden="true">↓</span>
                </button>
              </th>
            </tr>
          </thead>
          <tbody v-if="!error && rows.length">
            <tr v-for="(user, index) in rows" :key="`${page}-${index}`">
              <td class="rank-position-cell">
                <span
                  class="rank-place"
                  :class="
                    !filters.search && position(index) <= 3 ? `rank-place-${position(index)}` : ''
                  "
                  >{{ String(position(index)).padStart(2, '0') }}</span
                >
              </td>
              <td class="rank-person-cell">
                <div class="rank-person">
                  <img
                    class="rank-avatar"
                    :src="avatar(user.avatar_url)"
                    alt=""
                    width="36"
                    height="36"
                    loading="lazy"
                  />
                  <div class="rank-person-copy">
                    <b :title="user.name">{{ user.name }}</b
                    ><span :title="user.status || ''">{{ user.status || 'ACM 成员' }}</span>
                  </div>
                </div>
                <div class="rank-mobile-breakdown">
                  <dl>
                    <div
                      v-for="platform in platforms"
                      :key="platform.key"
                      :class="{ 'is-sorted': filters.sort === platform.field }"
                    >
                      <dt>
                        <abbr :title="platform.label">{{ platform.short }}</abbr>
                      </dt>
                      <dd>{{ formatCount(user[platform.field]) }}</dd>
                    </div>
                  </dl>
                </div>
              </td>
              <td class="rank-total-cell" :class="{ 'is-sorted': filters.sort === 'total_count' }">
                <b>{{ formatCount(user.total_count) }}</b
                ><span class="rank-mobile-total-label">总 AC</span>
              </td>
              <td
                v-for="platform in platforms"
                :key="platform.key"
                class="rank-platform-cell"
                :class="{
                  'is-sorted': filters.sort === platform.field,
                  'is-zero': !user[platform.field],
                }"
              >
                {{ formatCount(user[platform.field]) }}
              </td>
            </tr>
          </tbody>
          <tbody v-else>
            <tr>
              <td colspan="8" class="rank-empty">
                <svg viewBox="0 0 40 40" fill="none" aria-hidden="true">
                  <path d="M9 7h22v27H9zM15 15h10m-10 6h10m-10 6h5" />
                </svg>
                <b>{{
                  loading
                    ? '正在整理训练记录…'
                    : error
                      ? '暂时无法显示排行榜'
                      : '没有找到符合条件的成员'
                }}</b>
                <p>
                  {{
                    loading
                      ? '请稍候，马上就好。'
                      : error || '试试其他昵称，或调整时间区间与平台筛选。'
                  }}
                </p>
                <button v-if="error" type="button" class="btn" @click="load()">重新加载</button>
                <button
                  v-else-if="!loading && hasFilters"
                  type="button"
                  class="btn"
                  @click="resetFilters"
                >
                  重置筛选
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer class="leaderboard-pagination">
        <label class="rank-page-size"
          >每页
          <select v-model="filters.page_size" aria-label="每页显示">
            <option v-for="size in [10, 20, 50, 100]" :key="size" :value="size">
              {{ size }} 人
            </option>
          </select>
        </label>
        <div class="rank-page-buttons">
          <button
            type="button"
            class="btn"
            :disabled="loading || page <= 1"
            aria-label="上一页"
            @click="changePage(page - 1)"
          >
            <span aria-hidden="true">←</span><span class="rank-page-button-text"> 上一页</span>
          </button>
          <span class="rank-page-indicator"
            >第 <b>{{ page }}</b> / {{ pageCount }} 页</span
          >
          <button
            type="button"
            class="btn"
            :disabled="loading || page >= pageCount"
            aria-label="下一页"
            @click="changePage(page + 1)"
          >
            <span class="rank-page-button-text">下一页 </span><span aria-hidden="true">→</span>
          </button>
        </div>
      </footer>
    </section>
    <p class="leaderboard-footnote">
      <span aria-hidden="true">ⓘ</span> 根据已同步的 OJ 通过记录统计，按平台与题号去重。{{
        filters.search ? '搜索序号仅表示当前结果顺序。' : '仅展示公开昵称与统计。'
      }}
    </p>
  </main>
</template>

<style scoped>
.leaderboard-main {
  padding-top: 0;
  container-type: inline-size;
  container-name: leaderboard;
}
.rank-page-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 2px 0 24px;
}
.rank-eyebrow {
  margin: 0 0 9px;
  color: var(--gh-fg-muted);
  font-size: 12px;
  letter-spacing: 0.06em;
}
.rank-page-heading h1 {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 0;
  color: var(--gh-fg);
  font-size: 30px;
  font-weight: 700;
  line-height: 1.35;
  letter-spacing: -0.04em;
}
.rank-heading-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--gh-link);
}
.rank-description {
  margin: 9px 0 0;
  color: var(--gh-fg-muted);
  font-size: 13px;
  line-height: 1.7;
}
.rank-heading-note {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--gh-fg-muted);
  font-size: 13px;
}
.rank-heading-note svg {
  width: 46px;
  height: 46px;
  stroke: var(--gh-link);
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.rank-periods {
  display: flex;
  gap: 28px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--gh-border);
}
.rank-periods button {
  position: relative;
  min-height: 46px;
  padding: 0 4px 13px;
  border: 0;
  border-radius: 0;
  background: none;
  color: var(--gh-fg-muted);
  font: inherit;
  font-size: 14px;
  cursor: pointer;
}
.rank-periods button[aria-pressed='true'] {
  color: var(--gh-link);
  font-weight: 650;
}
.rank-periods button[aria-pressed='true']::after {
  position: absolute;
  inset: auto 0 -1px;
  height: 3px;
  border-radius: 3px 3px 0 0;
  background: var(--gh-link);
  content: '';
}
.leaderboard-main .community-panel.leaderboard-panel {
  padding: 0;
  border: 1px solid var(--gh-border);
  border-radius: 10px;
  overflow: hidden;
  background: var(--gh-panel);
}
.rank-filter-area {
  padding: 20px 22px;
  border-bottom: 1px solid var(--gh-border);
}
.rank-filter-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
}
.rank-search-form {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  max-width: 440px;
  min-width: 0;
  height: 40px;
  padding: 0 5px 0 12px;
  border: 1px solid var(--gh-border-strong);
  border-radius: 6px;
  background: var(--gh-canvas);
}
.rank-search-form svg {
  flex: none;
  width: 17px;
  height: 17px;
  stroke: var(--gh-fg-muted);
  stroke-width: 1.7;
  stroke-linecap: round;
}
.leaderboard-main .rank-search-form input {
  flex: 1;
  width: 0;
  min-width: 0;
  height: 36px;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: none;
  color: var(--gh-fg);
  font: inherit;
  font-size: 13px;
  box-shadow: none;
  outline: none;
}
.rank-search-form:focus-within {
  border-color: var(--gh-link);
  outline: 2px solid color-mix(in srgb, var(--gh-link) 18%, transparent);
  outline-offset: 1px;
}
.rank-search-form button {
  flex: none;
  min-height: 30px;
  padding: 2px 12px;
  border: 1px solid var(--gh-border);
  border-radius: 4px;
  background: var(--gh-panel);
  color: var(--gh-fg);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.rank-sort-control,
.rank-page-size {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  color: var(--gh-fg-muted);
  font-size: 12px;
}
.leaderboard-main .rank-sort-control select,
.leaderboard-main .rank-page-size select {
  height: 36px;
  min-width: 130px;
  padding: 0 30px 0 11px;
  border: 1px solid var(--gh-border);
  border-radius: 6px;
  background-color: var(--gh-panel);
  color: var(--gh-fg);
  font: inherit;
  font-size: 12px;
}
.rank-platform-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 16px;
  margin-top: 16px;
}
.rank-filter-label {
  flex: none;
  color: var(--gh-fg-muted);
  font-size: 12px;
}
.rank-platform-options {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}
.rank-platform-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 30px;
  padding: 3px 10px;
  border: 1px solid var(--gh-border);
  border-radius: 5px;
  background: var(--gh-panel);
  color: var(--gh-fg-muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.rank-platform-toggle[aria-pressed='true'] {
  border-color: color-mix(in srgb, var(--gh-link) 35%, var(--gh-border));
  background: color-mix(in srgb, var(--gh-link) 6%, var(--gh-panel));
  color: var(--gh-link);
}
.rank-platform-check {
  width: 12px;
  font-size: 12px;
  text-align: center;
}
.rank-reset {
  margin-left: auto;
  padding: 5px 0;
  border: 0;
  background: none;
  color: var(--gh-link);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.leaderboard-main .leaderboard-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-direction: row;
  gap: 12px;
  margin: 0;
  padding: 17px 22px;
  border: 0;
}
.rank-summary-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  min-width: 0;
  gap: 9px;
}
.leaderboard-summary .rank-summary-title b {
  margin: 0;
  color: var(--gh-fg);
  font-size: 13px;
  font-weight: 600;
}
.rank-live-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--gh-link);
}
.rank-live-dot.is-loading {
  background: var(--gh-fg-muted);
}
.rank-summary-detail {
  color: var(--gh-fg-muted);
  font-size: 12px;
  white-space: nowrap;
}
.rank-search-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  padding: 1px 7px;
  border: 1px solid var(--gh-border);
  border-radius: 4px;
  color: var(--gh-link);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.rank-search-tag button {
  flex: none;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font-size: 18px;
  cursor: pointer;
}
.rank-results {
  overflow-x: auto;
  transition: opacity 0.15s;
}
.rank-results.is-loading {
  opacity: 0.5;
  pointer-events: none;
}
.rank-table {
  width: 100%;
  min-width: 820px;
  border-collapse: collapse;
  table-layout: fixed;
  color: var(--gh-fg);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.rank-table th {
  height: 44px;
  padding: 0 16px;
  border-block: 1px solid var(--gh-border-muted);
  background: var(--gh-overlay);
  color: var(--gh-fg-muted);
  font-size: 12px;
  font-weight: 500;
  text-align: right;
  white-space: nowrap;
}
.rank-table th button {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
  width: 100%;
  min-height: 42px;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  cursor: pointer;
}
.rank-table th button span {
  opacity: 0;
}
.rank-table th:hover button span,
.rank-table th.is-sorted button span {
  opacity: 1;
}
.rank-table td {
  height: 74px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--gh-border-muted);
  text-align: right;
}
.rank-table tr:last-child td {
  border-bottom: 0;
}
.rank-table .rank-position-cell {
  width: 70px;
  padding-left: 22px;
  text-align: left;
}
.rank-table .rank-person-cell {
  width: 26%;
  text-align: left;
}
.rank-table .rank-total-cell {
  width: 12%;
}
.rank-table td.is-sorted {
  background: color-mix(in srgb, var(--gh-link) 4%, var(--gh-panel));
  color: var(--gh-link);
  font-weight: 600;
}
.rank-table th.is-sorted {
  background: color-mix(in srgb, var(--gh-link) 7%, var(--gh-overlay));
  color: var(--gh-link);
  font-weight: 600;
}
.rank-table tbody tr:hover {
  background: var(--gh-overlay);
}
.rank-table tbody tr:hover td.is-sorted {
  background: color-mix(in srgb, var(--gh-link) 7%, var(--gh-overlay));
}
.rank-place {
  display: inline-grid;
  place-items: center;
  width: 28px;
  min-height: 28px;
  color: var(--gh-fg-muted);
  font-family: var(--gh-font-mono);
  font-size: 13px;
}
.rank-place-1,
.rank-place-2,
.rank-place-3 {
  border: 1px solid var(--gh-border);
  border-radius: 6px;
  background: var(--gh-overlay);
  color: var(--gh-fg);
  font-weight: 700;
}
.rank-place-1 {
  border-color: color-mix(in srgb, var(--gh-attention) 40%, var(--gh-border));
  background: color-mix(in srgb, var(--gh-attention) 10%, var(--gh-panel));
  color: var(--gh-attention);
}
.rank-person {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}
.rank-person .rank-avatar {
  flex: none;
  width: 36px;
  height: 36px;
  border: 1px solid var(--gh-border-muted);
  border-radius: 50%;
  object-fit: cover;
  background: var(--gh-overlay);
}
.rank-person-copy {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.rank-person-copy b {
  overflow: hidden;
  color: var(--gh-fg);
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rank-person-copy span {
  overflow: hidden;
  color: var(--gh-fg-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rank-total-cell b {
  font-size: 16px;
  font-weight: 650;
}
.rank-table .is-zero {
  color: var(--gh-fg-muted);
}
.rank-table .rank-mobile-breakdown,
.rank-mobile-total-label {
  display: none;
}
.rank-table .rank-empty {
  white-space: normal;
  overflow-wrap: anywhere;
  height: 260px;
  padding: 40px 20px;
  text-align: center;
}
.rank-empty > svg {
  display: block;
  width: 40px;
  height: 40px;
  margin: 0 auto 14px;
  stroke: var(--gh-fg-muted);
  stroke-width: 1.4;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.rank-empty > b {
  display: block;
  font-size: 14px;
  font-weight: 600;
}
.rank-empty > p {
  margin: 8px 0 16px;
  color: var(--gh-fg-muted);
  font-size: 12px;
}
.leaderboard-main .leaderboard-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin: 0;
  padding: 16px 22px;
  border-top: 1px solid var(--gh-border);
}
.leaderboard-main .rank-page-size select {
  min-width: 82px;
  height: 32px;
  padding-left: 9px;
}
.rank-page-buttons {
  display: flex;
  align-items: center;
  gap: 16px;
}
.rank-page-indicator {
  color: var(--gh-fg-muted);
  font-size: 12px;
  white-space: nowrap;
}
.rank-page-indicator b {
  color: var(--gh-fg);
  font-weight: 600;
}
.leaderboard-main .leaderboard-pagination .btn {
  min-height: 32px;
  padding: 4px 10px;
  border: 1px solid var(--gh-border);
  border-radius: 5px;
  font-size: 12px;
}
.leaderboard-main .leaderboard-footnote {
  margin: 16px 0 0;
  color: var(--gh-fg-muted);
  font-size: 11px;
  line-height: 1.8;
  text-align: center;
}
.leaderboard-footnote > span {
  margin-right: 3px;
}
.leaderboard-main :is(button, select):focus-visible {
  outline: 2px solid var(--gh-link);
  outline-offset: 3px;
}
.leaderboard-main button:not(:disabled):hover {
  filter: brightness(0.96);
}
.rank-periods button:hover,
.rank-table th button:hover {
  color: var(--gh-link);
}
.rank-sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
@media (max-width: 1100px) {
  .rank-table th,
  .rank-table td {
    padding-inline: 11px;
  }
  .rank-table .rank-position-cell {
    width: 60px;
    padding-left: 16px;
  }
  .rank-table .rank-person-cell {
    width: 24%;
  }
}
@container leaderboard (max-width: 820px) {
  .rank-page-heading {
    padding-bottom: 18px;
  }
  .rank-heading-note {
    display: none;
  }
  .rank-page-heading h1 {
    font-size: 26px;
  }
  .rank-periods {
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 16px;
  }
  .rank-periods button {
    min-height: 44px;
    padding: 0 4px 11px;
    font-size: 13px;
  }
  .rank-filter-area {
    padding: 16px;
  }
  .rank-filter-top {
    gap: 12px;
  }
  .rank-sort-control {
    gap: 7px;
  }
  .leaderboard-main .rank-sort-control select {
    min-width: 110px;
  }
  .rank-platform-controls {
    gap: 10px;
    margin-top: 14px;
  }
  .rank-platform-options {
    gap: 6px;
  }
  .rank-platform-toggle {
    min-height: 34px;
    padding-inline: 8px;
  }
  .leaderboard-main .leaderboard-summary {
    padding: 16px;
  }
  .rank-summary-detail {
    font-size: 11px;
  }
  .rank-results {
    overflow: visible;
  }
  .rank-table,
  .rank-table tbody {
    display: block;
    min-width: 0;
  }
  .rank-table thead {
    display: none;
  }
  .rank-table tbody tr {
    position: relative;
    display: grid;
    grid-template-columns: 30px minmax(0, 1fr) auto;
    align-items: center;
    gap: 12px 10px;
    padding: 16px 16px 82px;
    border-top: 1px solid var(--gh-border-muted);
  }
  .rank-table td {
    width: auto;
    height: auto;
    padding: 0;
    border: 0;
  }
  .rank-table .rank-position-cell {
    grid-area: 1 / 1;
    width: auto;
    padding: 0;
  }
  .rank-table .rank-person-cell {
    grid-area: 1 / 2;
    width: auto;
  }
  .rank-table .rank-total-cell {
    grid-area: 1 / 3;
    width: auto;
    padding: 0 0 0 3px;
    text-align: right;
  }
  .rank-table td.is-sorted,
  .rank-table tbody tr:hover td.is-sorted {
    background: none;
  }
  .rank-table .rank-platform-cell {
    display: none;
  }
  .rank-mobile-total-label {
    display: block;
    margin-top: 4px;
    color: var(--gh-fg-muted);
    font-size: 10px;
  }
  .rank-total-cell b {
    font-size: 19px;
  }
  .rank-table .rank-mobile-breakdown {
    position: absolute;
    display: block;
    left: 56px;
    right: 16px;
    bottom: 16px;
  }
  .rank-table tbody tr:has(.rank-empty) {
    display: block;
    padding: 0;
  }
  .rank-table .rank-person-cell {
    min-width: 0;
  }
  .rank-mobile-breakdown dl {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 5px;
    margin: 0;
  }
  .rank-mobile-breakdown dl > div {
    padding: 6px 3px;
    border: 1px solid transparent;
    border-radius: 4px;
    background: var(--gh-overlay);
    text-align: center;
  }
  .rank-mobile-breakdown dl > .is-sorted {
    border-color: color-mix(in srgb, var(--gh-link) 30%, var(--gh-border));
    background: color-mix(in srgb, var(--gh-link) 6%, var(--gh-panel));
    color: var(--gh-link);
  }
  .rank-mobile-breakdown dt {
    margin: 0 0 3px;
    color: var(--gh-fg-muted);
    font-size: 10px;
  }
  .rank-mobile-breakdown abbr {
    text-decoration: none;
  }
  .rank-mobile-breakdown dd {
    margin: 0;
    font-size: 12px;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .rank-table .rank-empty {
    grid-column: 1 / -1;
    height: auto;
    min-height: 220px;
    padding: 34px 12px;
  }
  .leaderboard-main .leaderboard-pagination {
    padding: 14px 16px;
  }
}
@media (max-width: 540px) {
  .rank-eyebrow {
    margin-bottom: 7px;
    font-size: 11px;
  }
  .rank-description {
    font-size: 12px;
  }
  .rank-filter-top {
    flex-wrap: wrap;
  }
  .rank-search-form {
    flex-basis: 100%;
    max-width: none;
    height: 42px;
  }
  .rank-sort-control {
    justify-content: space-between;
    width: 100%;
  }
  .rank-filter-label {
    width: 100%;
  }
  .rank-reset {
    margin-left: 0;
  }
  .rank-platform-toggle {
    padding-inline: 8px;
    font-size: 11px;
  }
  .leaderboard-main .leaderboard-summary {
    align-items: flex-start;
    flex-direction: column;
    gap: 7px;
  }
  .rank-table tbody tr {
    gap: 12px 8px;
    padding-inline: 12px;
  }
  .rank-person {
    gap: 9px;
  }
  .rank-person .rank-avatar {
    width: 32px;
    height: 32px;
  }
  .rank-person-copy b {
    font-size: 13px;
  }
  .rank-table .rank-mobile-breakdown {
    left: 12px;
    right: 12px;
  }
  .rank-page-size {
    gap: 6px;
    font-size: 11px;
  }
  .rank-page-buttons {
    gap: 10px;
  }
  .rank-page-button-text {
    display: none;
  }
  .leaderboard-main .leaderboard-pagination .btn {
    min-width: 32px;
    padding-inline: 8px;
  }
  .leaderboard-main .leaderboard-pagination {
    padding-inline: 12px;
  }
  .leaderboard-main .leaderboard-footnote {
    padding-inline: 8px;
    text-align: left;
  }
}
@media (prefers-reduced-motion: reduce) {
  .rank-results {
    transition: none;
  }
}
</style>
