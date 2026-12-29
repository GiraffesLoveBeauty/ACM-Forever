<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { auth, useRequests, date } from '../lib/api.js';
import { memberFilters, memberQuery, problemLink } from '../lib/member-problems.js';
import Pager from '../components/Pager.vue';
import LuoguBadges from '../components/LuoguBadges.vue';
import LuoguFilters from '../components/LuoguFilters.vue';
import LuoguTagPicker from '../components/LuoguTagPicker.vue';
import ProblemRangeFilters from '../components/ProblemRangeFilters.vue';
import { ratingFilters } from '../lib/problem-filters.js';
import { nativeFilters } from '../lib/luogu-problems.js';
import { nativeParams } from '../lib/luogu-problems.js';
import ProblemTracker from '../components/ProblemTracker.vue';
import ProblemDifficulty from '../components/ProblemDifficulty.vue';
import AlgorithmTag from '../components/AlgorithmTag.vue';
import ProblemTags from '../components/ProblemTags.vue';
import PersonalRecommendations from '../components/PersonalRecommendations.vue';
import { reviewLabels, sourceLabels } from '../lib/tag-management.js';
const route = useRoute(),
  router = useRouter(),
  request = useRequests();
const form = reactive(memberFilters(route.query));
const rows = ref([]),
  total = ref(0),
  busy = ref(false),
  error = ref('');
const canManage = computed(() => ['admin', 'root'].includes(auth.role));
const tags = ref([]),
  tagsBusy = ref(false),
  tagsError = ref('');
const selectedProblemTags = computed(() => {
  if (form.platform !== 'codeforces') {
    return form.problem_tag ? [form.problem_tag] : [];
  }
  return (form.problem_tags || form.problem_tag)
    .split(',')
    .map((tag) => tag.trim())
    .filter(Boolean);
});
const current = computed(() => memberFilters(route.query));
const isTracker = computed(() => current.value.view === 'tracker');
const platforms = computed(() => ({
  ...(!isTracker.value ? { all: '全部平台' } : {}),
  codeforces: 'Codeforces',
  atcoder: 'AtCoder',
  ...(!isTracker.value ? { luogu: '洛谷', nowcoder: '牛客', cjlu: '校 OJ' } : {}),
}));
let revision = 0;
let tagsRevision = 0;
const tagCache = new Map();
const pageCursors = new Map();
let cursorQuery = '';
let tagsAfterPending = null;
async function loadTags(platform = form.platform, expectedVersion = '') {
  const version = ++tagsRevision;
  tagsAfterPending = null;
  tags.value = [];
  tagsError.value = '';
  const cached = tagCache.get(platform);
  if (
    cached &&
    (expectedVersion ? cached.version === expectedVersion : Date.now() < cached.expires)
  ) {
    tags.value = cached.tags;
    tagsBusy.value = false;
    return;
  }
  tagsBusy.value = true;
  try {
    const data = await request(
      '/me/problems/tags?' + new URLSearchParams({ platform: platform === 'all' ? '' : platform }),
      {},
      'member-problem-tags',
    );
    if (version !== tagsRevision) return;
    tags.value = data.tags;
    tagCache.set(platform, {
      tags: data.tags,
      version: data.tags_version,
      expires: Date.now() + 60000,
    });
  } catch (e) {
    if (version === tagsRevision && e.name !== 'AbortError') tagsError.value = e.message;
  } finally {
    if (version === tagsRevision) {
      tagsBusy.value = false;
      const pending = tagsAfterPending;
      tagsAfterPending = null;
      if (pending && tagCache.get(pending.platform)?.version !== pending.version)
        loadTags(pending.platform, pending.version);
    }
  }
}
async function load() {
  const version = ++revision;
  Object.assign(form, current.value);
  rows.value = [];
  error.value = '';
  busy.value = true;
  try {
    const { view, rating_min, rating_max, ...filters } = current.value;
    for (const key of Object.keys(filters)) if (key.startsWith('native_')) delete filters[key];
    Object.assign(filters, nativeParams(current.value));
    if (rating_min) filters.rating_min = rating_min;
    if (rating_max) filters.rating_max = rating_max;
    if (!filters.problem_tags) delete filters.problem_tags;
    // The backend treats every nonempty platform as a literal platform name.
    if (filters.platform === 'all') delete filters.platform;
    const pageQuery = { ...filters, page_size: 20 };
    const { page, ...withoutPage } = pageQuery;
    const queryKey = new URLSearchParams(withoutPage).toString();
    if (queryKey !== cursorQuery) {
      pageCursors.clear();
      cursorQuery = queryKey;
    }
    if (view !== 'tracker' && pageCursors.has(Number(page)))
      pageQuery.cursor = pageCursors.get(Number(page));
    const data = await request(
      (view === 'tracker' ? '/me/problems/tracker?' : '/me/problems?') +
        new URLSearchParams(pageQuery),
      {},
      'member-problems',
    );
    if (version !== revision) return;
    if (view !== 'tracker') {
      for (const key of pageCursors.keys()) if (key > Number(data.page)) pageCursors.delete(key);
      if (data.next_cursor) pageCursors.set(Number(data.page) + 1, data.next_cursor);
      const platform = current.value.platform;
      if (
        platform !== 'luogu' &&
        data.tags_version &&
        tagCache.get(platform)?.version !== data.tags_version
      ) {
        if (tagsBusy.value) tagsAfterPending = { platform, version: data.tags_version };
        else loadTags(platform, data.tags_version);
      }
    }
    rows.value = data.items;
    total.value = data.total;
  } catch (e) {
    if (version === revision && e.name !== 'AbortError') error.value = e.message;
  } finally {
    if (version === revision) busy.value = false;
  }
}
function navigate(page = 1) {
  router.push({ path: route.path, query: memberQuery({ ...form, page }) });
}
function changePlatform() {
  form.problem_tag = '';
  form.problem_tags = '';
  navigate();
}
function applyProblemTags(selected) {
  const multiTag = form.platform === 'codeforces';
  form.problem_tag = multiTag ? '' : selected[0] || '';
  form.problem_tags = multiTag ? selected.join(',') : '';
  navigate();
}
function scope(value) {
  Object.assign(form, current.value, { scope: value });
  navigate();
}
function changeView(view) {
  const next = memberFilters({ ...current.value, view, page: 1 });
  if (next.platform !== current.value.platform) {
    next.problem_tag = '';
    next.problem_tags = '';
  }
  Object.assign(form, next);
  navigate();
}
async function favorite(row) {
  try {
    await request(
      `/me/problems/${encodeURIComponent(row.platform)}/${encodeURIComponent(row.problem_id)}/state`,
      { method: 'PUT', body: { is_favorite: !row.is_favorite } },
    );
    await load();
  } catch (e) {
    if (e.name !== 'AbortError') error.value = e.message;
  }
}
function clear() {
  Object.assign(form, memberFilters({ scope: current.value.scope, view: current.value.view }));
  navigate();
}
watch(() => route.fullPath, load, { immediate: true });
watch(
  () => form.platform,
  (platform, previous) => {
    if (previous !== undefined && platform !== current.value.platform) {
      form.problem_tag = '';
      form.problem_tags = '';
      Object.assign(form, nativeFilters({ platform }), ratingFilters({ platform }));
    }
    if (platform !== 'luogu') loadTags(platform);
    else {
      ++tagsRevision;
      tags.value = [];
      tagsError.value = '';
      tagsBusy.value = false;
    }
  },
  { immediate: true, flush: 'sync' },
);
</script>
<template>
  <main class="community-main member-problems" :class="{ 'member-problems-tracker': isTracker }">
    <RouterLink class="forum-back-link" to="/home.html">← 返回个人中心</RouterLink>
    <header class="bank-heading">
      <div class="bank-heading-copy">
        <h1><span class="bank-heading-dot" aria-hidden="true"></span>题库</h1>
        <p>寻找练习题，记录每一次 AC。</p>
      </div>
      <PersonalRecommendations />
    </header>
    <div class="bank-toolbar">
      <nav class="member-problem-views" aria-label="题库视图">
        <button type="button" :aria-pressed="!isTracker" @click="changeView('list')">
          题目列表
        </button>
        <button type="button" :aria-pressed="isTracker" @click="changeView('tracker')">
          比赛进度
        </button>
      </nav>
      <div class="member-problem-scopes" role="group" aria-label="题库范围">
        <button type="button" :aria-pressed="current.scope === 'all'" @click="scope('all')">
          全部题目
        </button>
        <button type="button" :aria-pressed="current.scope === 'solved'" @click="scope('solved')">
          我已 AC
        </button>
      </div>
    </div>
    <section class="community-panel bank-workspace" aria-label="题库工作区">
      <div class="bank-filter-area">
        <form
          class="filters member-problem-filters"
          aria-label="筛选题目"
          @submit.prevent="navigate()"
        >
          <label class="bank-platform-filter"
            ><span>平台</span
            ><select v-model="form.platform" @change="changePlatform">
              <option v-for="(label, key) in platforms" :key="key" :value="key">
                {{ label }}
              </option>
            </select></label
          >
          <label class="bank-search-filter"
            ><span>搜索</span
            ><input
              v-model="form.tag"
              maxlength="100"
              :placeholder="isTracker ? '比赛 ID、题号、题名或标签' : '题号、题名或标签'"
          /></label>
          <LuoguFilters
            v-if="form.platform === 'luogu' && !isTracker"
            v-model:difficulty="form.native_difficulty"
            v-model:tag="form.native_tag"
            v-model:difficulty-min="form.native_difficulty_min"
            v-model:difficulty-max="form.native_difficulty_max"
            v-model:tags="form.native_tags"
            bank-layout
            @apply="navigate()"
          >
            <template #after-picker>
              <label class="member-problem-favorite">
                <span>收藏</span>
                <select v-model="form.state">
                  <option value="">全部</option>
                  <option value="favorite">已收藏</option>
                </select>
              </label>
            </template>
          </LuoguFilters>
          <template v-else>
            <LuoguTagPicker
              :key="form.platform"
              class="member-problem-tag-slot"
              :platform="form.platform"
              :tags="tags"
              :model-value="selectedProblemTags"
              :loading="tagsBusy"
              :error="tagsError"
              @update:model-value="applyProblemTags"
              @retry="loadTags()"
            />
            <label class="member-problem-favorite">
              <span>收藏</span>
              <select v-model="form.state">
                <option value="">全部</option>
                <option value="favorite">已收藏</option>
              </select>
            </label>
          </template>
          <ProblemRangeFilters
            class="member-problem-difficulty"
            v-if="!isTracker && ['codeforces', 'atcoder'].includes(form.platform)"
            :filters="form"
            difficulty-only
            @change="Object.assign(form, $event)"
          />
          <div v-else-if="form.platform !== 'luogu' || isTracker" class="bank-difficulty-note">
            <span>难度筛选</span>
            <p>
              {{
                isTracker
                  ? '比赛进度按整场比赛展示，可使用搜索和标签定位。'
                  : '当前平台暂无统一难度，试试搜索或按标签筛选。'
              }}
            </p>
          </div>
          <div class="member-problem-filter-actions">
            <button class="btn primary">查询</button>
            <button type="button" class="btn" @click="clear">清除筛选</button>
          </div>
        </form>
        <p
          v-if="tagsError && form.platform !== 'codeforces'"
          class="member-problem-tags-error"
          role="alert"
        >
          标签加载失败：{{ tagsError }}
          <button type="button" class="btn" @click="loadTags()">重试标签</button>
        </p>
        <p v-if="isTracker" class="muted tracker-description">
          按比赛查看 Codeforces / AtCoder 的站内目录。搜索、标签、收藏与“我已
          AC”筛选匹配的比赛，保留该场全部已收录题目。
        </p>
      </div>
      <div class="bank-results-heading">
        <h2>{{ isTracker ? '比赛进度' : '题目列表' }}</h2>
        <p v-if="busy">正在更新…</p>
        <p v-else-if="error">加载失败，请重试</p>
        <p v-else>
          {{ current.scope === 'solved' ? '本人已 AC' : '全站目录' }} · 共 <b>{{ total }}</b>
          {{ isTracker ? '场比赛' : '道题目' }}
        </p>
      </div>
      <div class="bank-results" :aria-busy="busy">
        <div v-if="busy" class="bank-state" role="status">
          <span class="bank-loading-dot" aria-hidden="true"></span>
          <b>{{ isTracker ? '正在加载比赛进度…' : '正在加载题目…' }}</b>
          <p>正在整理练习记录，请稍候。</p>
        </div>
        <div v-else-if="error" class="bank-state" role="alert">
          <b>{{ isTracker ? '比赛进度加载失败' : '题目加载失败' }}</b>
          <p>{{ error }}</p>
          <button class="btn" @click="load">重试</button>
        </div>
        <template v-else>
          <template v-if="isTracker">
            <p class="muted bank-tracker-summary">
              {{ current.scope === 'solved' ? '包含本人已 AC 的比赛' : '站内比赛目录' }} · 共
              {{ total }} 场比赛 · 按开始时间从新到旧 · 每页 20 场
            </p>
            <ProblemTracker
              v-if="rows.length"
              :contests="rows"
              :page="current.page"
              :page-size="20"
              :from="route.fullPath"
            />
            <p v-else class="empty bank-state">
              没有匹配的比赛。请调整筛选，并检查账号设置中的 OJ 绑定与同步状态。
            </p>
          </template>
          <template v-else>
            <div id="problem-list">
              <article
                v-for="row in rows"
                :key="`${row.platform}-${row.problem_id}`"
                class="list-item"
              >
                <div class="bank-problem-info">
                  <div class="bank-problem-id">
                    <span>{{ platforms[row.platform] || row.platform }}</span
                    ><b>{{ row.problem_id }}</b>
                  </div>
                  <RouterLink class="bank-problem-title" :to="problemLink(row, route.fullPath)">{{
                    row.problem_name || '未命名题目'
                  }}</RouterLink>
                  <div class="bank-problem-meta">
                    <ProblemDifficulty :problem="row" class="bank-problem-difficulty" />
                    <small v-if="row.time_basis === 'contest' && row.problem_time">
                      · 比赛时间 {{ date(row.problem_time) }}
                    </small>
                    <small v-if="row.ac_at"> · AC {{ date(row.ac_at) }}</small>
                    <small v-else-if="current.scope === 'solved'"> · 已 AC，时间未知</small>
                  </div>
                  <div v-if="row.platform === 'luogu'" class="bank-result-tags">
                    <LuoguBadges :problem="row" :difficulty="false" />
                  </div>
                  <div v-else-if="row.has_secondary" class="bank-result-tags">
                    <AlgorithmTag
                      v-for="tag in row.effective_tags"
                      :key="tag.id"
                      :tag="tag"
                      class="bank-result-tag"
                      :title="`${tag.id} · ${sourceLabels[tag.source] || tag.source}`"
                    >
                      {{ tag.name_zh
                      }}<small v-if="tag.source === 'manual_add'">人工</small></AlgorithmTag
                    ><span v-if="!row.effective_tags.length" class="muted">空标签</span
                    ><small class="bank-review-state">{{
                      reviewLabels[row.review_status] || row.review_status
                    }}</small>
                  </div>
                  <div v-else class="bank-result-tags">
                    <small class="muted">原站标签：</small
                    ><ProblemTags :tags="row.tags" :platform="row.platform" />
                    <small v-if="row.platform !== 'nowcoder'" class="muted">算法标签待接入</small>
                  </div>
                </div>
                <span class="chips bank-problem-actions"
                  ><RouterLink
                    v-if="canManage && row.has_secondary"
                    class="btn bank-edit-tags"
                    :to="{
                      path: '/admin.html',
                      query: {
                        section: 'problems',
                        platform: row.platform,
                        problem_id: row.problem_id,
                        action: 'manual',
                      },
                    }"
                  >
                    后台管理</RouterLink
                  ><button
                    class="btn bank-favorite"
                    :aria-pressed="Boolean(row.is_favorite)"
                    @click="favorite(row)"
                  >
                    {{ row.is_favorite ? '取消收藏' : '收藏' }}</button
                  ><RouterLink class="btn" :to="problemLink(row, route.fullPath)"
                    >查看题面</RouterLink
                  ></span
                >
              </article>
            </div>
            <p v-if="!rows.length" class="empty bank-state">
              {{
                current.scope === 'solved' && current.platform === 'luogu'
                  ? '暂无匹配的已保存洛谷 AC 记录。题库目录与成员记录分别同步。'
                  : current.scope === 'solved'
                    ? '暂未同步到匹配的已 AC 题目。请检查筛选与账号设置中的绑定、同步状态。'
                    : '没有匹配题目，请调整筛选。'
              }}
            </p>
          </template>
        </template>
      </div>
      <footer class="bank-pagination">
        <span class="bank-page-size">每页 20 {{ isTracker ? '场比赛' : '道题目' }}</span>
        <Pager
          :page="current.page"
          :total="total"
          :busy="busy || Boolean(error)"
          @change="navigate"
        />
      </footer>
    </section>
  </main>
</template>

<style scoped>
.member-problems {
  min-width: 0;
  padding-top: 0;
}
.bank-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
}
.bank-heading-copy {
  flex: 1;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 20px;
}
.bank-heading h1 {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 0;
  color: var(--text);
  font-size: 26px;
  line-height: 1.35;
  letter-spacing: -0.04em;
}
.bank-heading-dot,
.bank-loading-dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--gh-link, var(--brand));
}
.bank-heading-copy p {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}
.bank-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 20px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--line);
}
.member-problem-views {
  display: flex;
  gap: 28px;
  margin: 0;
}
.member-problem-views button {
  position: relative;
  min-height: 46px;
  padding: 10px 4px;
  border: 0;
  border-radius: 0;
  background: none;
  color: var(--muted);
  font: inherit;
  font-size: 14px;
  cursor: pointer;
}
.member-problem-views button[aria-pressed='true'] {
  color: var(--gh-link, var(--brand));
  font-weight: 650;
}
.member-problem-views button[aria-pressed='true']::after {
  position: absolute;
  inset: auto 0 -1px;
  height: 3px;
  border-radius: 3px 3px 0 0;
  background: var(--gh-link, var(--brand));
  content: '';
}
.member-problems .bank-workspace {
  min-width: 0;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel);
  box-shadow: none;
}
.bank-filter-area {
  padding: 14px 18px;
}
.bank-results-heading h2 {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 650;
  line-height: 1.5;
}
.member-problem-scopes {
  display: flex;
  flex: none;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--gh-canvas, var(--bg));
}
.member-problem-scopes button {
  min-height: 30px;
  padding: 5px 12px;
  border: 1px solid transparent;
  border-radius: 5px;
  background: none;
  color: var(--muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.member-problem-scopes button[aria-pressed='true'] {
  border-color: var(--line);
  background: var(--panel);
  color: var(--gh-link, var(--brand));
  font-weight: 650;
}
form.member-problem-filters {
  --filter-label-gap: 5px;
  display: grid;
  grid-template-columns: 140px minmax(0, 1fr) 145px 105px 184px;
  align-items: start;
  gap: 12px;
  margin: 0;
}
.member-problem-filters > label,
.member-problem-filters :deep(.member-problem-favorite),
.member-problem-filters :deep(.member-problem-difficulty > label:not(.luogu-unrated)) {
  display: flex;
  flex-direction: column;
  gap: var(--filter-label-gap);
  min-width: 0;
  margin: 0;
}
.member-problem-filters :deep(label > span),
.bank-difficulty-note > span {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}
.member-problem-filters :deep(input:not([type='checkbox'])),
.member-problem-filters :deep(select) {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  min-height: 40px;
  padding: 7px 10px;
  border: 1px solid var(--gh-border-strong, var(--line));
  border-radius: 6px;
  background: var(--gh-canvas, var(--bg));
  color: var(--text);
  font: inherit;
  font-size: 13px;
  line-height: 1.5;
  box-shadow: none;
}
.member-problem-filters :deep(.member-problem-tag-slot) {
  grid-column: 3;
  grid-row: 1;
  min-width: 0;
  padding-top: calc(18px + var(--filter-label-gap));
}
.member-problem-filters :deep(.luogu-picker-trigger) {
  min-height: 40px;
  border: 1px solid var(--gh-border-strong, var(--line));
  border-radius: 6px;
  background: var(--panel);
  color: var(--text);
  font-size: 13px;
}
.member-problem-filters :deep(.member-problem-favorite) {
  grid-column: 4;
  grid-row: 1;
}
.member-problem-filters :deep(.member-problem-difficulty),
.bank-difficulty-note {
  grid-column: 1 / -1;
  grid-row: 2;
  min-width: 0;
}
.member-problem-filters :deep(.member-problem-difficulty) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
}
.member-problem-filters :deep(.member-problem-difficulty > label:not(.luogu-unrated)) {
  flex: 0 1 auto;
  flex-direction: row;
  align-items: center;
  gap: 8px;
}
.member-problem-filters :deep(.member-problem-difficulty > label > span) {
  white-space: nowrap;
}
.member-problem-filters
  :deep(.member-problem-difficulty :is(input:not([type='checkbox']), select)) {
  width: 120px;
}
.member-problem-filters :deep(.member-problem-difficulty > p) {
  flex: 1 1 260px;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}
.member-problem-filters :deep(.luogu-unrated) {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  flex: 0 0 auto;
  min-height: 24px;
}
.member-problem-filters :deep(.luogu-unrated input) {
  appearance: auto;
  -webkit-appearance: auto;
  flex: none;
  width: 16px;
  min-width: 16px;
  max-width: 16px;
  height: 16px;
  min-height: 0;
  padding: 0;
  margin: 0;
  accent-color: var(--gh-link, var(--brand));
  box-shadow: none;
}
.bank-difficulty-note {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.bank-difficulty-note > span {
  flex: none;
}
.bank-difficulty-note p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}
.member-problem-filter-actions {
  grid-column: 5;
  grid-row: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: calc(18px + var(--filter-label-gap));
}
.member-problems .member-problem-filter-actions > .btn {
  min-height: 40px;
  min-width: 0;
  flex: 1;
  padding-inline: 12px;
  border-radius: 6px;
  font-size: 13px;
  white-space: nowrap;
}
.member-problems .member-problem-filter-actions > .btn.primary {
  border-color: var(--gh-success-emphasis, var(--brand));
  background: var(--gh-success-emphasis, var(--brand));
  color: var(--on-accent, #fff);
}
.member-problems .member-problem-filter-actions > .btn.primary:hover {
  background: var(--gh-success-hover, var(--brand));
}
.member-problem-tags-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  color: var(--danger);
  font-size: 13px;
}
.tracker-description {
  margin: 16px 0 0;
  font-size: 12px;
  line-height: 1.7;
}
.bank-results-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  padding: 14px 22px;
  border-block: 1px solid var(--line);
  background: var(--gh-canvas, var(--bg));
}
.bank-results-heading p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}
.bank-results-heading b {
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.member-problems #problem-list > .list-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 20px;
  margin: 0;
  padding: 20px 22px;
  border: 0;
  border-bottom: 1px solid var(--line);
  border-radius: 0;
  background: var(--panel);
  box-shadow: none;
}
.member-problems #problem-list > .list-item:last-child {
  border-bottom: 0;
}
.bank-problem-info {
  min-width: 0;
  overflow-wrap: anywhere;
}
.bank-problem-id {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 11px;
}
.bank-problem-id span {
  padding: 2px 7px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--gh-canvas, var(--bg));
  font-weight: 500;
}
.bank-problem-id b {
  font-weight: 500;
}
.member-problems .bank-problem-title {
  display: inline-block;
  max-width: 100%;
  margin-top: 7px;
  color: var(--gh-link, var(--brand));
  font-size: 15px;
  font-weight: 650;
  line-height: 1.6;
  text-decoration: none;
}
.member-problems .bank-problem-title:hover {
  text-decoration: underline;
}
.bank-problem-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  color: var(--muted);
}
.bank-problem-meta > small {
  font-size: 11px;
  line-height: 1.7;
}
.bank-result-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 9px;
}
.bank-result-tag {
  padding: 4px 7px;
  font-size: 11px;
}
.bank-result-tag small {
  margin-left: 5px;
  color: inherit;
  font-size: 9px;
}
.bank-review-state {
  color: var(--muted);
  font-size: 10px;
}
.bank-problem-actions {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.member-problems .bank-problem-actions > .btn {
  min-height: 36px;
  min-width: 82px;
  padding: 7px 10px;
  border-radius: 6px;
  font-size: 12px;
  text-align: center;
  white-space: nowrap;
}
.member-problems .bank-favorite[aria-pressed='true'] {
  border-color: var(--gh-link, var(--brand));
  color: var(--gh-link, var(--brand));
}
.bank-state {
  display: flex;
  min-height: 220px;
  box-sizing: border-box;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin: 0;
  padding: 28px 22px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.8;
  text-align: center;
  overflow-wrap: anywhere;
}
.bank-state b {
  color: var(--text);
  font-size: 14px;
}
.bank-state p {
  max-width: 540px;
  margin: 0;
}
.bank-loading-dot {
  animation: bank-pulse 1s ease-in-out infinite alternate;
}
.bank-tracker-summary {
  margin: 16px 22px;
  font-size: 12px;
  line-height: 1.7;
}
.bank-results :deep(.problem-tracker) {
  margin: 16px 22px 22px;
}
.bank-pagination {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 22px;
  border-top: 1px solid var(--line);
}
.bank-page-size {
  color: var(--muted);
  font-size: 12px;
}
.bank-pagination :deep(.admin-pagination) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin: 0;
  padding: 0;
  color: var(--muted);
  font-size: 12px;
}
.bank-pagination :deep(.btn) {
  min-height: 36px;
  border-radius: 6px;
  font-size: 12px;
}
.member-problems :is(button, a):focus-visible,
.member-problem-filters :deep(:is(input, select, button):focus-visible) {
  outline: 2px solid var(--gh-link, var(--brand));
  outline-offset: 3px;
}
.community-main.member-problems-tracker {
  width: min(1920px, calc(100% - 32px));
  padding-inline: 16px;
}
@keyframes bank-pulse {
  from {
    opacity: 0.35;
  }
  to {
    opacity: 1;
  }
}
@media (hover: hover) {
  .member-problems #problem-list > .list-item:hover {
    background: var(--gh-hover-bg, var(--subtle-bg));
  }
  .member-problem-views button:hover,
  .member-problem-scopes button:hover {
    color: var(--gh-link, var(--brand));
  }
}
@media (max-width: 1100px) {
  form.member-problem-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .member-problem-filters :deep(.member-problem-tag-slot) {
    grid-column: 1;
    grid-row: 2;
    padding-top: calc(18px + var(--filter-label-gap));
  }
  .member-problem-filters :deep(.member-problem-favorite) {
    grid-column: 2;
    grid-row: 2;
  }
  .member-problem-filters :deep(.member-problem-difficulty),
  .bank-difficulty-note {
    grid-column: 1 / -1;
    grid-row: 3;
  }
  .member-problem-filter-actions {
    grid-column: 1 / -1;
    grid-row: 4;
    justify-content: flex-end;
    padding-top: 0;
  }
  .member-problems .member-problem-filter-actions > .btn {
    flex: 0 1 110px;
  }
}
@media (max-width: 900px) {
  .bank-problem-actions {
    flex-direction: column;
    align-items: stretch;
  }
}
@media (max-width: 640px) {
  .bank-heading {
    padding-block: 10px;
  }
  .bank-heading h1 {
    font-size: 26px;
  }
  .bank-filter-area {
    padding: 16px;
  }
  .member-problem-scopes {
    margin-left: auto;
  }
  .member-problem-scopes button {
    min-height: 44px;
  }
  form.member-problem-filters {
    gap: 12px;
  }
  .member-problem-filters :deep(.member-problem-difficulty) {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px 12px;
  }
  .member-problem-filters :deep(.member-problem-difficulty > label:not(.luogu-unrated)) {
    flex-direction: column;
    align-items: stretch;
    gap: var(--filter-label-gap);
  }
  .member-problem-filters
    :deep(.member-problem-difficulty :is(input:not([type='checkbox']), select)) {
    width: 100%;
  }
  .member-problem-filters :deep(.member-problem-difficulty > p),
  .member-problem-filters :deep(.luogu-unrated) {
    grid-column: 1 / -1;
  }
  .bank-difficulty-note {
    flex-wrap: wrap;
    gap: 4px;
  }
  .member-problem-filters :deep(input:not([type='checkbox'])),
  .member-problem-filters :deep(select) {
    min-height: 44px;
    font-size: 16px;
  }
  .member-problem-filters :deep(.luogu-picker-trigger) {
    min-height: 44px;
  }
  .member-problem-filters :deep(.luogu-unrated) {
    min-height: 44px;
  }
  .member-problems .member-problem-filter-actions > .btn {
    flex: 1;
    min-height: 44px;
  }
  .bank-results-heading {
    padding: 12px 16px;
  }
  .member-problems #problem-list > .list-item {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
    padding: 18px 16px;
  }
  .bank-problem-actions {
    flex-direction: row;
    flex-wrap: wrap;
    justify-content: flex-start;
  }
  .member-problems .bank-problem-actions > .btn {
    min-height: 44px;
  }
  .bank-pagination {
    justify-content: center;
    padding: 14px 12px;
  }
  .bank-results :deep(.problem-tracker) {
    margin-inline: 12px;
  }
  .bank-page-size {
    flex-basis: 100%;
    text-align: center;
  }
  .bank-pagination :deep(.admin-pagination) {
    gap: 8px;
  }
  .bank-pagination :deep(.btn) {
    min-height: 44px;
    padding-inline: 10px;
  }
  .community-main.member-problems-tracker {
    width: calc(100% - 24px);
    padding-inline: 8px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .bank-loading-dot {
    animation: none;
  }
}
</style>
