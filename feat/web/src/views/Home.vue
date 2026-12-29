<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue';
import { useRequests, auth, avatar, date, showError } from '../lib/api.js';
import BattleCard from '../components/BattleCard.vue';
import AssignedTaskOverview from '../components/AssignedTaskOverview.vue';
import ProblemDifficulty from '../components/ProblemDifficulty.vue';
import ProblemTags from '../components/ProblemTags.vue';
import { problemLink } from '../lib/member-problems.js';
const request = useRequests(),
  profile = ref(),
  profileBusy = ref(true),
  profileError = ref(''),
  tab = ref('posts'),
  posts = ref([]),
  deletingPostId = ref(null);
let syncTimer,
  profileRevision = 0,
  disposed = false;
const trainingTools = computed(() => [
  {
    label: '今日训练',
    description: '开始今天的练习',
    to: '/challenge.html',
    icon: 'M12 3v3m0 12v3M3 12h3m12 0h3M8 8l8 8m0-8-8 8',
  },
  ...(auth.training_tasks_enabled
    ? [
        {
          label: '训练任务',
          description: '跟进队内训练安排',
          to: '/training-tasks.html',
          icon: 'M9 5H5v16h14V5h-4M9 3h6v4H9V3Zm0 10 2 2 4-4',
        },
      ]
    : []),
  {
    label: '题库',
    description: '找题、筛选与查看过题',
    to: '/my-problems.html',
    icon: 'M4 4h6l2 2 2-2h6v16h-6l-2 2-2-2H4V4Zm8 2v16M7 8h2m6 0h2M7 12h2m6 0h2',
  },
  {
    label: '赛事复盘',
    description: '整理比赛与补题进度',
    to: '/contest-review.html',
    icon: 'M4 20h16M7 16v-5m5 5V4m5 12V8',
  },
]);
const platformNames = {
  codeforces: 'Codeforces',
  atcoder: 'AtCoder',
  luogu: '洛谷',
  nowcoder: '牛客',
  cjlu: '校 OJ',
};
const stats = computed(() => {
  if (!profile.value || profileError.value)
    return [
      ['—', '累计 AC', '✦'],
      ['—', 'Codeforces', 'CF'],
      ['—', 'AtCoder', 'At'],
      ['—', '其他平台', '＋'],
    ];
  const counts = profile.value.platform_counts || {};
  return [
    [profile.value?.total_count || 0, '累计 AC', '✦'],
    [counts.codeforces || 0, 'Codeforces', 'CF'],
    [counts.atcoder || 0, 'AtCoder', 'At'],
    [
      Object.entries(counts)
        .filter(([k]) => !['codeforces', 'atcoder'].includes(k))
        .reduce((sum, [, c]) => sum + c, 0),
      '其他平台',
      '＋',
    ],
  ];
});
async function load() {
  const operation = ++profileRevision;
  clearTimeout(syncTimer);
  profileBusy.value = true;
  profileError.value = '';
  try {
    const data = await request('/me/profile', {}, 'profile');
    if (operation !== profileRevision) return;
    profile.value = data;
    clearTimeout(syncTimer);
    if (
      !disposed &&
      data.bindings?.some((binding) => ['queued', 'running'].includes(binding.sync_status))
    )
      syncTimer = setTimeout(load, 3000);
  } catch (e) {
    if (operation === profileRevision && e.name !== 'AbortError') profileError.value = e.message;
  } finally {
    if (operation === profileRevision) profileBusy.value = false;
  }
}
async function content() {
  try {
    posts.value = await request(`/forum/mine/${tab.value}`, {}, 'mine');
  } catch (e) {
    showError(e);
  }
}
async function deletePost(item) {
  if (deletingPostId.value !== null || !confirm(`确定删除「${item.title}」吗？删除后无法恢复。`))
    return;
  deletingPostId.value = item.id;
  try {
    await request(`/forum/posts/${item.id}`, { method: 'DELETE' });
    await content();
  } catch (e) {
    showError(e);
  } finally {
    deletingPostId.value = null;
  }
}
watch(tab, content);
onMounted(() => Promise.allSettled([load(), content()]));
onBeforeUnmount(() => {
  disposed = true;
  clearTimeout(syncTimer);
});
</script>
<template>
  <main class="community-main personal-main">
    <header class="personal-page-heading">
      <div>
        <p class="personal-eyebrow">个人空间 · 训练记录</p>
        <h1>个人中心<span class="personal-heading-dot" aria-hidden="true"></span></h1>
        <p class="personal-description">
          <template v-if="profile && !profileError">欢迎回来，{{ profile.user.name }}。</template>
          查看刷题进度，继续积累每一次 AC。
        </p>
      </div>
      <div class="workspace-links">
        <RouterLink class="btn" to="/account-settings.html">账号设置</RouterLink>
        <RouterLink class="btn personal-leaderboard-link" to="/leaderboard.html">
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M8 3h8v6a4 4 0 0 1-8 0V3Zm0 2H4v3a4 4 0 0 0 5 4m7-7h4v3a4 4 0 0 1-5 4m-3 1v6m-4 2h8"
            />
          </svg>
          社区排行榜<span aria-hidden="true">↗</span>
        </RouterLink>
      </div>
    </header>
    <div v-if="profileBusy" class="personal-notice" role="status">正在加载个人资料…</div>
    <div v-else-if="profileError" class="personal-notice personal-error" role="alert">
      <span>个人资料加载失败：{{ profileError }}</span>
      <button class="btn" @click="load">重试</button>
    </div>
    <section class="personal-stats" aria-label="已同步的过题统计" :aria-busy="profileBusy">
      <div v-for="([count, label, icon], i) in stats" :key="label" class="personal-stat">
        <div class="personal-stat-label">
          <span>{{ label }}</span
          ><span class="personal-stat-mark" aria-hidden="true">{{ icon }}</span>
        </div>
        <b class="personal-stat-value">{{
          typeof count === 'number' ? count.toLocaleString('en-US') : count
        }}</b>
        <small>{{ i === 0 ? '各平台已通过题目合计' : '已通过题目' }}</small>
      </div>
    </section>
    <BattleCard :profile="profile" />
    <section class="personal-training" aria-labelledby="personal-training-heading">
      <div class="personal-section-heading">
        <h2 id="personal-training-heading">训练与题目</h2>
        <span>从这里开始今天的训练</span>
      </div>
      <nav
        class="personal-tools"
        :class="{ 'has-tasks': auth.training_tasks_enabled }"
        aria-label="训练与题目"
      >
        <article v-for="tool in trainingTools" :key="tool.to" class="personal-tool">
          <svg class="personal-tool-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path :d="tool.icon" />
          </svg>
          <div>
            <RouterLink :to="tool.to">{{ tool.label }}</RouterLink>
            <p>{{ tool.description }}</p>
          </div>
          <span class="personal-tool-arrow" aria-hidden="true">↗</span>
        </article>
      </nav>
    </section>
    <AssignedTaskOverview v-if="auth.training_tasks_enabled" />
    <section
      class="community-panel personal-panel recent-panel"
      aria-labelledby="personal-recent-heading"
    >
      <div class="panel-heading">
        <h2 id="personal-recent-heading">最近 AC</h2>
        <RouterLink class="panel-text-link" to="/my-problems.html?scope=solved"
          >查看全部已 AC 题目 ↗</RouterLink
        >
      </div>
      <div class="list" role="region" aria-label="最近 AC 记录" tabindex="0">
        <div
          v-for="(item, i) in (profileError ? [] : profile?.recent_ac?.slice(0, 6)) || []"
          :key="i"
          class="recent-ac-row"
        >
          <span class="recent-ac-check" aria-hidden="true">✓</span
          ><span class="recent-ac-copy"
            ><b>{{ item.problem_name || item.problem_id }}</b
            ><small
              >{{ platformNames[item.platform] || item.platform }} ·
              <ProblemDifficulty :problem="item" /> ·
              {{ item.submit_time ? date(item.submit_time) : 'AC 时间未知' }}</small
            ><ProblemTags
              v-if="item.platform !== 'luogu' && item.tags"
              :tags="item.tags"
              :platform="item.platform" /></span
          ><RouterLink
            class="recent-ac-open"
            :to="problemLink(item, '/home.html')"
            aria-label="查看站内题面"
            >查看题面 ↗</RouterLink
          >
        </div>
        <p v-if="profileBusy" class="personal-empty" role="status">正在加载最近 AC…</p>
        <p v-else-if="profileError" class="personal-empty">
          资料加载后，将在这里显示最近的过题记录。
        </p>
        <p
          v-if="profile && !profileBusy && !profileError && !profile.recent_ac?.length"
          class="personal-empty"
        >
          <span class="personal-empty-icon" aria-hidden="true">✓</span>
          <b>还没有过题记录</b>
          <span
            >暂未同步到已 AC 题目，请前往<RouterLink to="/account-settings.html"
              >账号设置</RouterLink
            >检查 OJ 绑定与同步状态。</span
          >
        </p>
      </div>
    </section>
    <section
      id="my-posts"
      class="community-panel personal-panel personal-community-panel"
      aria-labelledby="personal-community-heading"
    >
      <div class="panel-heading">
        <h2 id="personal-community-heading">我的社区内容</h2>
        <RouterLink class="panel-text-link" to="/compose.html">查看草稿 / 写新话题　↗</RouterLink>
      </div>
      <div class="personal-content-tabs">
        <button
          v-for="(label, key) in { posts: '我的话题', bookmarks: '我的收藏' }"
          :key="key"
          class="personal-content-tab"
          :class="{ active: tab === key }"
          :aria-pressed="tab === key"
          @click="tab = key"
        >
          {{ label }}
        </button>
      </div>
      <div class="personal-content-list">
        <article v-for="item in posts" :key="item.id" class="personal-community-item">
          <RouterLink
            class="personal-community-link"
            :to="tab === 'posts' ? `/my-post.html?id=${item.id}` : `/post.html?id=${item.id}`"
          >
            <span class="personal-community-icon" aria-hidden="true">{{
              tab === 'posts' ? '↗' : '☆'
            }}</span>
            <span class="personal-community-copy"
              ><b>{{ item.title }}</b
              ><small
                >{{ item.category_name }} ·
                {{
                  { pending: '待审核', published: '已发布', rejected: '未通过' }[item.status] ||
                  item.author_name
                }}</small
              ><small
                v-if="tab === 'posts' && item.status === 'rejected'"
                class="forum-review-reason-summary"
                >退回原因：{{ item.review_reason || '此前未记录原因，请查看投稿进度。' }}</small
              ></span
            >
          </RouterLink>
          <button
            v-if="tab === 'posts'"
            class="btn personal-community-delete"
            :disabled="deletingPostId !== null"
            @click="deletePost(item)"
          >
            {{ deletingPostId === item.id ? '删除中…' : '删除' }}
          </button>
        </article>
        <div v-if="!posts.length" class="personal-empty">
          <span class="personal-empty-icon" aria-hidden="true">{{
            tab === 'posts' ? '↗' : '☆'
          }}</span>
          <b>{{ tab === 'posts' ? '分享你的第一篇话题' : '还没有收藏的话题' }}</b>
          <span>{{
            tab === 'posts'
              ? '记录解题思路，也和队友交流训练心得。'
              : '在论坛收藏感兴趣的内容，方便下次继续阅读。'
          }}</span>
          <RouterLink
            class="panel-text-link"
            :to="tab === 'posts' ? '/compose.html' : '/index.html'"
            >{{ tab === 'posts' ? '写新话题 →' : '去论坛看看 →' }}</RouterLink
          >
        </div>
      </div>
    </section>
  </main>
</template>

<style scoped>
.personal-main {
  container: personal-center / inline-size;
  padding-top: 0;
  color: var(--text);
}
.personal-page-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 2px 0 24px;
}
.personal-page-heading > div {
  min-width: 0;
}
.personal-eyebrow {
  margin: 0 0 9px;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.06em;
}
.personal-page-heading h1 {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 0;
  font-size: 30px;
  line-height: 1.35;
  letter-spacing: -0.04em;
}
.personal-heading-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--gh-link);
}
.personal-description {
  margin: 9px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.personal-main .personal-leaderboard-link {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  background: var(--panel);
}
.personal-main svg {
  flex: none;
  width: 18px;
  height: 18px;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.personal-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  margin-bottom: 16px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--panel);
  color: var(--muted);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.personal-error {
  border-left: 3px solid var(--gh-attention);
}
.personal-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding: 22px 0;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel);
}
.personal-stat {
  min-width: 0;
  padding: 0 24px;
  border-right: 1px solid var(--line);
}
.personal-stat:last-child {
  border-right: 0;
}
.personal-stat-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
}
.personal-stat-mark {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border: 1px solid var(--line);
  border-radius: 6px;
  color: var(--gh-link);
  font-size: 10px;
  font-weight: 650;
}
.personal-stat-value {
  display: block;
  margin: 4px 0;
  font-size: 32px;
  font-weight: 650;
  line-height: 1.4;
  letter-spacing: -0.04em;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.personal-stat:first-child .personal-stat-value {
  color: var(--gh-link);
}
.personal-stat > small {
  color: var(--muted);
  font-size: 11px;
}
.personal-training {
  margin: 26px 0 20px;
}
.personal-section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.personal-main h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
  line-height: 1.5;
  letter-spacing: 0;
}
.personal-section-heading > span {
  color: var(--muted);
  font-size: 12px;
}
.personal-tools {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.personal-tools.has-tasks {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.personal-tool {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  padding: 18px 16px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
}
.personal-tool:hover,
.personal-tool:focus-within {
  border-color: var(--gh-link);
  background: var(--gh-overlay);
}
.personal-tool .personal-tool-icon {
  width: 23px;
  height: 23px;
  color: var(--gh-link);
}
.personal-tool > div {
  min-width: 0;
}
.personal-tool a {
  color: var(--text);
  font-size: 14px;
  font-weight: 650;
}
.personal-tool a::after {
  position: absolute;
  inset: 0;
  border-radius: 8px;
  content: '';
}
.personal-tool p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 11px;
  overflow-wrap: anywhere;
}
.personal-tool-arrow {
  margin-left: auto;
  color: var(--muted);
  font-size: 15px;
}
.workspace-links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.recent-panel {
  margin: 20px 0;
}
.personal-main .personal-panel {
  min-width: 0;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel);
  box-shadow: none;
}
.personal-main .panel-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-height: 63px;
  padding: 16px 20px;
  margin: 0;
  border-bottom: 1px solid var(--line);
}
.personal-main .panel-text-link {
  color: var(--gh-link);
  font-size: 12px;
  font-weight: 500;
  white-space: normal;
}
.personal-main .panel-text-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.personal-main .btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 32px;
  font-size: 12px;
}
.personal-main .btn:disabled {
  opacity: 0.55;
  cursor: default;
}
.personal-main .recent-panel .list {
  display: block;
  padding: 0 20px;
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: var(--line) transparent;
}
.personal-main .recent-ac-row {
  align-items: flex-start;
  gap: 12px;
  padding: 14px 0;
}
.personal-main .recent-ac-check {
  flex: none;
  width: 24px;
  height: 24px;
  margin-top: 2px;
  background: var(--gh-overlay);
  color: var(--gh-link);
  font-size: 12px;
}
.personal-main .recent-ac-copy b {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
  white-space: normal;
  overflow-wrap: anywhere;
}
.personal-main .recent-ac-copy small {
  margin: 4px 0 3px;
  font-size: 11px;
  line-height: 1.6;
  white-space: normal;
  overflow-wrap: anywhere;
}
.personal-main .recent-ac-open {
  flex: none;
  padding-top: 3px;
  color: var(--gh-link);
  font-size: 11px;
}
.personal-main .recent-ac-open:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.personal-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 40px 16px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.8;
  text-align: center;
}
.personal-empty > b {
  color: var(--text);
  font-size: 14px;
  font-weight: 500;
}
.personal-empty-icon {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  margin-bottom: 4px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--gh-overlay);
  color: var(--gh-link);
  font-size: 21px;
}
.personal-main .personal-community-panel {
  margin-top: 20px;
}
.personal-main .personal-content-tabs {
  gap: 24px;
  margin: 0;
  padding: 0 20px;
}
.personal-main .personal-content-tab {
  min-height: 46px;
  padding: 12px 2px;
  color: var(--muted);
  font-size: 13px;
  font-weight: 500;
}
.personal-main .personal-content-tab.active {
  border-color: var(--gh-link);
  color: var(--gh-link);
  font-weight: 650;
}
.personal-content-list {
  padding: 0 20px;
}
.personal-main .personal-community-item {
  padding: 16px 0;
  transition: none;
}
.personal-main .personal-community-item:hover {
  padding: 16px 0;
  background: var(--gh-overlay);
}
.personal-main .personal-community-link {
  gap: 12px;
}
.personal-main .personal-community-icon {
  flex: none;
  width: 30px;
  height: 30px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--panel);
  color: var(--gh-link);
}
.personal-main .personal-community-copy b {
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
  white-space: normal;
  overflow-wrap: anywhere;
}
.personal-main .personal-community-copy small {
  margin-top: 5px;
  color: var(--muted);
  font-size: 11px;
  white-space: normal;
  overflow-wrap: anywhere;
}
.personal-main .personal-community-delete {
  flex: none;
  background: var(--panel);
  color: var(--muted);
}
.personal-main .personal-community-delete:hover {
  color: var(--gh-danger);
}
.personal-main :deep(.training-tasks) {
  margin: 20px 0;
  border-radius: 10px;
}
.personal-main :deep(.training-tasks h2) {
  margin: 0;
  font-size: 15px;
}
.personal-main :deep(.training-tasks .tt-between > a) {
  color: var(--gh-link);
  font-size: 12px;
}
.personal-main :deep(.training-tasks .tt-muted) {
  color: var(--muted);
  font-size: 13px;
}
.personal-main :deep(:is(a, button, input):focus-visible) {
  outline: 2px solid var(--gh-link);
  outline-offset: 3px;
}
@container personal-center (max-width: 900px) {
  .personal-tools.has-tasks {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container personal-center (max-width: 640px) {
  .personal-page-heading {
    align-items: flex-start;
    flex-direction: column;
    gap: 14px;
    padding-bottom: 20px;
  }
  .personal-page-heading h1 {
    font-size: 26px;
  }
  .personal-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 0;
  }
  .personal-stat {
    padding: 16px 18px;
  }
  .personal-stat:nth-child(2) {
    border-right: 0;
  }
  .personal-stat:nth-child(n + 3) {
    border-top: 1px solid var(--line);
  }
  .personal-stat-value {
    font-size: 28px;
  }
  .personal-tools {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .personal-tool {
    align-items: flex-start;
    gap: 10px;
    padding: 16px 12px;
  }
  .personal-tool-arrow {
    display: none;
  }
  .personal-tools:not(.has-tasks) .personal-tool:last-child {
    grid-column: 1 / -1;
  }
  .personal-section-heading > span {
    display: none;
  }
  .personal-main .panel-heading {
    padding-inline: 16px;
  }
  .personal-main .recent-panel .list {
    padding-inline: 16px;
  }
  .personal-main .recent-ac-row {
    flex-wrap: wrap;
    gap: 6px 10px;
  }
  .personal-main .recent-ac-copy {
    flex-basis: calc(100% - 34px);
  }
  .personal-main .recent-ac-open {
    margin-left: 34px;
    padding: 0;
  }
  .personal-main .personal-content-tabs {
    padding-inline: 16px;
  }
  .personal-content-list {
    padding-inline: 16px;
  }
}
</style>
