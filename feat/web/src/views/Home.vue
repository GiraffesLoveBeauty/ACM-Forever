<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue';
import { useRequests, auth, avatar, external, date, showError } from '../lib/api.js';
import { compressAvatar } from '../lib/avatar.js';
import CommunityArt from '../components/CommunityArt.vue';
import OjBindings from '../components/OjBindings.vue';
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
  busy = ref(false),
  deletingPostId = ref(null),
  input = ref(),
  preview = ref(''),
  note = ref('选择图片后会自动压缩并上传（最大 2 MB）');
let syncTimer,
  profileRevision = 0;
let avatarRevision = 0,
  disposed = false;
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
/* ---------- 战绩卡：平台切换 + 做题墙 ---------- */
const BATTLE_PLATFORMS = [
  { id: 'codeforces', label: 'Codeforces' },
  { id: 'luogu', label: '洛谷' },
  { id: 'atcoder', label: 'AtCoder' },
  { id: 'nowcoder', label: '牛客' },
];
const SYNC_LABELS = {
  success: '已同步',
  never: '未同步',
  running: '同步中',
  queued: '排队中',
  failed: '同步失败',
  disabled: '已停用',
};
const battlePlatform = ref('codeforces');
const heatmap = ref({});
const heatmapLoading = ref(false);
const heatmapError = ref('');

const battleTabs = computed(() =>
  BATTLE_PLATFORMS.map((item) => {
    const count = (profile.value?.platform_counts || {})[item.id] || 0;
    return { ...item, count, active: battlePlatform.value === item.id };
  }),
);
const battleBinding = computed(
  () => (profile.value?.bindings || []).find((item) => item.platform === battlePlatform.value) || {},
);
const battleCount = computed(
  () => (profile.value?.platform_counts || {})[battlePlatform.value] || 0,
);
const battleDays = computed(() => heatmap.value[battlePlatform.value]?.days || {});
const battleTotalHeat = computed(() => heatmap.value[battlePlatform.value]?.total || 0);

function dayKey(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}
const wallMonths = ref(12);
const WALL_WEEKS = computed(() => Math.round(wallMonths.value * 4.345));
const battleWeeks = computed(() => {
  const days = battleDays.value;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const start = new Date(today);
  start.setDate(start.getDate() - (WALL_WEEKS.value * 7 - 1));
  start.setDate(start.getDate() - start.getDay()); // 对齐到周日
  const weeks = [];
  const labels = [];
  let lastMonth = -1;
  const cursor = new Date(start);
  for (let w = 0; w <= WALL_WEEKS.value; w += 1) {
    const column = [];
    for (let d = 0; d < 7; d += 1) {
      const date = new Date(cursor);
      date.setDate(date.getDate() + d);
      const key = dayKey(date);
      const entry = days[key];
      column.push({
        key,
        count: entry?.count || 0,
        rating: entry?.max_rating || 0,
        future: date > today,
      });
      if (date.getDate() === 1 && date.getMonth() !== lastMonth) {
        lastMonth = date.getMonth();
        labels.push({ week: w, label: `${date.getMonth() + 1}月` });
      }
    }
    weeks.push(column);
    cursor.setDate(cursor.getDate() + 7);
  }
  labels.forEach((label, index) => {
    const next = labels[index + 1];
    label.span = Math.max(1, (next ? next.week : weeks.length) - label.week);
  });
  return { weeks, labels };
});
const WALL_WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六'];
const battleUndated = computed(() => heatmap.value[battlePlatform.value]?.undated || 0);
const battleDifficulty = computed(() => {
  const raw = heatmap.value[battlePlatform.value]?.difficulty || {};
  return Object.entries(raw)
    .map(([rating, count]) => ({ rating, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 8);
});
const battleDifficultyMax = computed(() =>
  Math.max(1, ...battleDifficulty.value.map((item) => item.count)),
);
const wallUsesCalendar = computed(() => battleTotalHeat.value > 0);
const wallDense = computed(() => WALL_WEEKS.value > 60);
const battleHasRated = computed(() => battleDifficulty.value.some((row) => row.rating));
function analysisValue(value) {
  // 该平台没有带日期的记录时，统计指标没有意义，显示破折号。
  if (!wallUsesCalendar.value && battleUndated.value) return '—';
  return value;
}
const battleStats = computed(() => {
  const days = battleDays.value;
  const keys = Object.keys(days);
  const today = new Date();
  const recent = keys.filter((key) => (today - new Date(`${key}T00:00:00`)) / 86400000 <= 30);
  const totalRecent = recent.reduce((sum, key) => sum + (days[key]?.count || 0), 0);
  const ratings = keys.map((key) => days[key]?.max_rating || 0).filter(Boolean);
  return {
    activeDays: keys.length,
    recent30: totalRecent,
    peakRating: ratings.length ? Math.max(...ratings) : 0,
    average: keys.length ? Math.round(battleTotalHeat.value / keys.length) : 0,
  };
});
const LUGUO_LEVELS = {
  '入门': 1,
  '普及-': 2,
  '普及/提高-': 3,
  '普及+/提高': 4,
  '提高+/省选-': 5,
  '省选/NOI-': 6,
  'NOI/NOI+/CTSC': 7,
};
function ratingLevel(rating) {
  if (!rating) return 0;
  if (typeof rating === 'string' && !/^\d+$/.test(rating.trim())) {
    const key = rating.trim().replace('−', '-').replace('—', '-');
    return LUGUO_LEVELS[key] || 0;
  }
  const value = Number(rating);
  if (!Number.isFinite(value)) return 0;
  if (value < 1000) return 1;
  if (rating < 1300) return 2;
  if (rating < 1600) return 3;
  if (rating < 1900) return 4;
  if (rating < 2200) return 5;
  if (rating < 2500) return 6;
  return 7;
}
function cellLevel(cell) {
  return ratingLevel(cell.rating);
}
function cellOpacity(cell) {
  if (!cell.count) return 0;
  return Math.min(1, 0.78 + cell.count * 0.06);
}
function cellTitle(cell) {
  if (!cell.count) return `${cell.key} · 无记录`;
  return `${cell.key} · ${cell.count} 题${cell.rating ? ` · 最高 ${cell.rating}` : ''}`;
}
async function loadHeatmap(platform = battlePlatform.value, force = false) {
  if (!auth.authenticated) return;
  if (!force && heatmap.value[platform]) return;
  heatmapLoading.value = true;
  heatmapError.value = '';
  try {
    const data = await request(`/me/heatmap?platform=${platform}&months=${wallMonths.value}`, {}, `heatmap-${platform}`);
    heatmap.value = { ...heatmap.value, [platform]: data };
  } catch (error) {
    heatmapError.value = '做题墙数据暂不可用';
    showError(error);
  } finally {
    heatmapLoading.value = false;
  }
}
const platformRating = ref({});
async function loadRating(platform = battlePlatform.value, force = false) {
  if (!auth.authenticated) return;
  const cached = platformRating.value[platform];
  if (cached && !force) return;
  try {
    const data = await request(
      `/me/rating?platform=${platform}${force ? '&refresh=1' : ''}`,
      {},
      `rating-${platform}`,
    );
    platformRating.value = { ...platformRating.value, [platform]: data };
  } catch {
    platformRating.value = { ...platformRating.value, [platform]: { rating: null } };
  }
}
const battleRating = computed(() => platformRating.value[battlePlatform.value] || {});

function pickWallMonths(months) {
  if (wallMonths.value === months) return;
  wallMonths.value = months;
  loadHeatmap(battlePlatform.value, true);
}
function pickBattlePlatform(id) {
  if (battlePlatform.value === id) return;
  battlePlatform.value = id;
  loadHeatmap(id, true);
  loadRating(id, false);
}
async function refreshBattle() {
  battlePlatform.value = battlePlatform.value;
  await load();
  await loadHeatmap(battlePlatform.value, true);
  await loadRating(battlePlatform.value, true);
}

function clearPreview() {
  if (preview.value) URL.revokeObjectURL(preview.value);
  preview.value = '';
}
async function load() {
  const operation = ++profileRevision;
  clearTimeout(syncTimer);
  profileBusy.value = true;
  profileError.value = '';
  const version = avatarRevision;
  try {
    const data = await request('/me/profile', {}, 'profile');
    if (operation !== profileRevision) return;
    if (version !== avatarRevision) data.user.avatar_url = auth.avatar_url;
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
async function rename() {
  const name = prompt('请输入新昵称', profile.value?.user.name || '');
  if (!name) return;
  try {
    await request('/me/profile', { method: 'PUT', body: { name } });
    await load();
  } catch (e) {
    showError(e);
  }
}
async function upload(event) {
  const file = event.target.files?.[0];
  if (!file || busy.value) return;
  busy.value = true;
  clearPreview();
  preview.value = URL.createObjectURL(file);
  note.value = '正在压缩图片…';
  try {
    const compressed = await compressAvatar(file);
    if (disposed) return;
    const form = new FormData();
    form.append('avatar', compressed, compressed.name);
    note.value = '正在上传…';
    const data = await request('/me/avatar', { method: 'POST', body: form });
    avatarRevision++;
    auth.avatar_url = data.avatar_url;
    if (profile.value) profile.value.user.avatar_url = data.avatar_url;
    note.value = `头像已更新（${Math.ceil(compressed.size / 1024)} KB）`;
  } catch (e) {
    if (e.name !== 'AbortError') note.value = '上传失败：' + e.message;
  } finally {
    clearPreview();
    busy.value = false;
    event.target.value = '';
  }
}
async function reset() {
  if (busy.value) return;
  busy.value = true;
  try {
    await request('/me/avatar', { method: 'DELETE' });
    avatarRevision++;
    auth.avatar_url = null;
    if (profile.value) profile.value.user.avatar_url = null;
    note.value = '已恢复默认头像';
  } catch (e) {
    showError(e);
  } finally {
    busy.value = false;
  }
}
watch(tab, content);
onMounted(() => Promise.allSettled([load().then(() => Promise.all([loadHeatmap(), loadRating()])), content()]));
onBeforeUnmount(() => {
  disposed = true;
  clearTimeout(syncTimer);
  clearPreview();
});
</script>
<template>
  <main class="community-main personal-main">
    <section class="personal-welcome">
      <div>
        <h1>{{ profile ? `欢迎回来，${profile.user.name}` : '个人中心' }}</h1>
        <p>查看刷题进度、账号绑定和社区参与。</p>
      </div>
      <CommunityArt scene="journey" /><RouterLink class="personal-rank-link" to="/leaderboard.html"
        ><span>社区排行榜</span><b>查看大家的进度　↗</b></RouterLink
      >
    </section>
    <p v-if="profileBusy" role="status">正在加载个人资料…</p>
    <section v-else-if="profileError" class="card" role="alert">
      <p>个人资料加载失败：{{ profileError }}</p>
      <button class="btn" @click="load">重试</button>
    </section>
    <section class="profile-stat-grid grid kpis">
      <div v-for="([count, label, icon], i) in stats" :key="i" class="card profile-stat-card">
        <div class="stat-icon">{{ icon }}</div>
        <div class="label">{{ label }}</div>
        <div class="value">{{ count }}</div>
        <small>已通过题目</small>
      </div>
    </section>
    <section class="battle-card" aria-labelledby="battle-title">
      <header class="battle-head">
        <div class="battle-heading">
          <p class="battle-kicker">战绩</p>
          <h2 id="battle-title">{{ profile?.user?.name || '我的' }} 战绩</h2>
        </div>
        <button type="button" class="battle-refresh" :disabled="heatmapLoading" @click="refreshBattle">
          {{ heatmapLoading ? '刷新中…' : '刷新' }}
        </button>
        <div class="battle-tabs" role="tablist" aria-label="战绩平台">
          <button
            v-for="tab in battleTabs"
            :key="tab.id"
            type="button"
            role="tab"
            class="battle-tab"
            :class="{ active: tab.active }"
            :aria-selected="tab.active"
            @click="pickBattlePlatform(tab.id)"
          >
            {{ tab.label }}<span class="battle-tab-count">{{ tab.count }}</span>
          </button>
        </div>
      </header>

      <div class="battle-identity">
        <img class="battle-avatar" :src="avatar(profile?.user?.avatar_url)" alt="头像" />
        <div class="battle-identity-copy">
          <p class="battle-name">{{ profile?.user?.name || '未设置昵称' }}</p>
          <p class="battle-handle">
            {{ battleBinding.account || '未绑定账号' }} ·
            {{ SYNC_LABELS[battleBinding.sync_status] || '未同步' }}
          </p>
        </div>
        <dl class="battle-basic">
          <div>
            <dt>该平台 AC</dt>
            <dd>{{ battleCount }}</dd>
          </div>
          <div>
            <dt>累计 AC</dt>
            <dd>{{ profile?.total_count || 0 }}</dd>
          </div>
          <div>
            <dt>Rating</dt>
            <dd>
              {{ battleRating.rating ?? '—' }}
              <small v-if="battleRating.max_rating" class="battle-rating-max">最高 {{ battleRating.max_rating }}</small>
            </dd>
          </div>
          <div>
            <dt>最高难度</dt>
            <dd>{{ battleStats.peakRating || '—' }}</dd>
          </div>
        </dl>
      </div>

      <div class="battle-analysis">
        <div><span>活跃天数</span><strong>{{ analysisValue(battleStats.activeDays) }}</strong></div>
        <div><span>近 30 天 AC</span><strong>{{ analysisValue(battleStats.recent30) }}</strong></div>
        <div><span>日均通过</span><strong>{{ analysisValue(battleStats.average) }}</strong></div>
        <div><span>全年累计</span><strong>{{ analysisValue(battleTotalHeat) }}</strong></div>
      </div>

      <div class="battle-wall">
        <div class="battle-wall-head">
          <div class="battle-wall-title">
            <h3>做题墙</h3>
            <div class="wall-range" role="group" aria-label="统计区间">
              <button
                v-for="option in [12, 24]"
                :key="option"
                type="button"
                class="wall-range-btn"
                :class="{ active: wallMonths === option }"
                @click="pickWallMonths(option)"
              >{{ option }} 个月</button>
            </div>
          </div>
          <span class="battle-wall-note">{{ heatmapLoading ? '加载中…' : '数据非实时更新' }}</span>
        </div>
        <p v-if="heatmapError" class="battle-wall-error">{{ heatmapError }}</p>
        <p v-else-if="!heatmapLoading && !battleTotalHeat && !battleUndated" class="battle-wall-empty">
          <template v-if="battleCount">
            近 12 个月没有 AC 记录：该平台共同步 {{ battleCount }} 题，时间都在更早。
          </template>
          <template v-else>
            还没有已同步的 AC 记录：先在下方「OJ 绑定与同步」里点「同步记录」，完成后回到这里刷新。
          </template>
        </p>
        <div v-if="!wallUsesCalendar && battleUndated" class="wall-difficulty">
          <p class="wall-difficulty-note">
            {{
              battleHasRated
                ? `该平台只返回题目列表、不含每题通过时间，改为按难度展示已同步的 ${battleUndated} 题。`
                : `该平台不提供每题的通过时间与难度，无法绘制做题趋势；已同步 ${battleUndated} 题，可在题库页查看。`
            }}
          </p>
          <div
            v-for="row in battleHasRated ? battleDifficulty : []"
            :key="row.rating"
            class="wall-difficulty-row"
          >
            <span class="wall-difficulty-label">{{ row.rating || '未评定' }}</span>
            <span class="wall-difficulty-bar">
              <i :style="{ width: `${Math.round((row.count / battleDifficultyMax) * 100)}%` }" />
            </span>
            <span class="wall-difficulty-count">{{ row.count }}</span>
          </div>
        </div>
        <div v-else class="wall-scroll">
          <div v-if="!wallDense" class="wall-months">
            <span
              v-for="label in battleWeeks.labels"
              :key="`${label.week}-${label.label}`"
              class="wall-month"
              :style="{ flex: label.span }"
            >{{ label.label }}</span>
          </div>
          <div class="wall-body" :class="{ dense: wallDense }">
            <div class="wall-weekdays">
              <span v-for="day in WALL_WEEKDAYS" :key="day">{{ day }}</span>
            </div>
            <div class="wall-weeks" :class="{ dense: wallDense }">
              <div v-for="(week, wi) in battleWeeks.weeks" :key="wi" class="wall-week">
                <span
                  v-for="cell in week"
                  :key="cell.key"
                  class="wall-cell"
                  :class="[{ 'is-empty': !cell.count, 'is-future': cell.future }, `level-${cellLevel(cell)}`]"
                  :title="cellTitle(cell)"
                >
                  <i
                    v-if="cell.count"
                    class="wall-cell-fill"
                    :class="[`level-${cellLevel(cell)}`, { unrated: !cell.rating }]"
                    :style="{ opacity: cellOpacity(cell) }"
                  />
                </span>
              </div>
            </div>
          </div>
        </div>
        <div v-if="wallUsesCalendar || !battleUndated" class="battle-legend">
          <span>最高难度：</span>
          <span class="battle-legend-chip level-0">未评定</span>
          <span class="battle-legend-chip level-1">低</span>
          <span class="battle-legend-chip level-2"></span>
          <span class="battle-legend-chip level-3"></span>
          <span class="battle-legend-chip level-4"></span>
          <span class="battle-legend-chip level-5"></span>
          <span class="battle-legend-chip level-6"></span>
          <span class="battle-legend-chip level-7"></span>
          <span class="battle-legend-chip level-8">高</span>
          <span class="battle-legend-note">深浅表示通过题数</span>
          <span class="wall-hint">点击或触摸方格查看当日数据</span>
        </div>
      </div>
    </section>
    <section class="community-panel">
      <div class="panel-heading"><h2>训练与题目</h2></div>
      <p class="panel-caption">
        查看本人的今日训练、{{ auth.training_tasks_enabled ? '训练任务、' : '' }}题库和赛事复盘。
      </p>
      <div class="chips">
        <RouterLink class="btn" to="/challenge.html">今日训练</RouterLink
        ><RouterLink
          v-if="auth.training_tasks_enabled"
          class="btn primary"
          to="/training-tasks.html"
          >训练任务</RouterLink
        ><RouterLink class="btn" to="/my-problems.html">题库</RouterLink
        ><RouterLink class="btn" to="/contest-review.html">赛事复盘</RouterLink
        ><RouterLink class="btn" to="/change-password.html?next=/home.html">修改密码</RouterLink>
      </div>
    </section>
    <AssignedTaskOverview v-if="auth.training_tasks_enabled" />
    <div class="personal-columns">
      <section class="community-panel profile-details-panel">
        <div class="panel-heading">
          <h2>个人资料</h2>
          <button class="btn" @click="rename">修改昵称</button>
        </div>
        <p class="panel-caption">绑定账号和做题统计仅本人及管理员可见。</p>
        <div class="profile-avatar-editor">
          <img
            class="user-avatar profile-avatar-preview"
            :src="preview || avatar(profile?.user.avatar_url)"
            alt="当前头像"
          />
          <div class="profile-avatar-copy">
            <b>社区头像</b><small role="status">{{ note }}</small>
            <div class="profile-avatar-actions">
              <button class="btn primary" :disabled="busy" @click="input.click()">
                {{ busy ? '处理中…' : '上传头像' }}</button
              ><input ref="input" type="file" accept="image/*" hidden @change="upload" /><button
                class="btn"
                :disabled="busy"
                @click="reset"
              >
                恢复默认
              </button>
            </div>
          </div>
        </div>
        <div class="profile-binding-grid">
          <div
            v-for="(label, key) in {
              name: '社区昵称',
              status: '身份',
              cf_handle: 'Codeforces',
              luogu_id: '洛谷',
              atcoder_handle: 'AtCoder',
              nowcoder_id: '牛客',
            }"
            :key="key"
            class="binding-row"
          >
            <span>{{ label }}</span
            ><b>{{
              profileBusy ? '加载中…' : profileError ? '暂不可用' : profile?.user[key] || '未设置'
            }}</b>
          </div>
        </div>
      </section>
      <section class="community-panel recent-panel">
        <div class="panel-heading">
          <h2>最近 AC</h2>
          <RouterLink class="panel-text-link" to="/my-problems.html?scope=solved"
            >查看全部已 AC 题目 ↗</RouterLink
          >
        </div>
        <div class="list">
          <div
            v-for="(item, i) in (profileError ? [] : profile?.recent_ac?.slice(0, 6)) || []"
            :key="i"
            class="recent-ac-row"
          >
            <span class="recent-ac-check">✓</span
            ><span class="recent-ac-copy"
              ><b>{{ item.problem_name || item.problem_id }}</b
              ><small
                >{{ item.platform }} · <ProblemDifficulty :problem="item" /> ·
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
          <p
            v-if="profile && !profileBusy && !profileError && !profile.recent_ac?.length"
            class="empty"
          >
            暂未同步到已 AC 题目，请检查 OJ 绑定与同步状态。
          </p>
        </div>
      </section>
    </div>
    <OjBindings
      v-if="profile && !profileError"
      :bindings="profile.bindings || []"
      @refresh="refreshBattle"
    />
    <section id="my-posts" class="community-panel personal-community-panel">
      <div class="panel-heading">
        <h2>我的社区内容</h2>
        <RouterLink class="panel-text-link" to="/compose.html">查看草稿 / 写新话题　↗</RouterLink>
      </div>
      <div class="personal-content-tabs">
        <button
          v-for="(label, key) in { posts: '我的话题', bookmarks: '我的收藏' }"
          :key="key"
          class="personal-content-tab"
          :class="{ active: tab === key }"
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
            <span class="personal-community-icon">{{ tab === 'posts' ? '↗' : '☆' }}</span>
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
        <p v-if="!posts.length" class="empty">这里还没有内容，去论坛看看吧。</p>
      </div>
    </section>
    <section v-if="auth.account_closure_enabled" class="community-panel account-security-panel">
      <h2>账号安全</h2>
      <p>注销会清理私有数据并停止账号服务，提交后不可恢复。</p>
      <RouterLink class="btn" to="/account-closure.html">了解并申请注销账号</RouterLink>
    </section>
  </main>
</template>

<style scoped>
.battle-card {
  margin-top: 16px;
  padding: 20px 22px 18px;
  border: 1px solid var(--gh-border, #d5dfda);
  border-radius: var(--gh-radius, 10px);
  background: var(--gh-panel, #fffefa);
}
.battle-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.battle-kicker {
  margin: 0 0 4px;
  font-size: 11px;
  letter-spacing: .12em;
  color: var(--gh-fg-muted, #566b6a);
}
.battle-heading h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 750;
  color: var(--gh-fg, #1d3738);
}
.battle-refresh {
  margin-left: auto;
  border: 1px solid var(--gh-border, #d5dfda);
  background: transparent;
  color: var(--gh-fg-muted, #566b6a);
  font-size: 12px;
  font-weight: 600;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
}
.battle-refresh:hover:not(:disabled) {
  background: var(--gh-hover-bg, #e8efcf);
  color: var(--gh-fg, #1d3738);
}
.battle-refresh:disabled {
  opacity: .6;
  cursor: default;
}
.battle-wall-empty {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--gh-fg-muted, #566b6a);
}
.battle-tabs {
  display: inline-flex;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--gh-border, #d5dfda);
  border-radius: 999px;
  background: var(--gh-canvas-inset, #e7ece8);
  flex-wrap: wrap;
}
.battle-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 0;
  background: transparent;
  color: var(--gh-fg-muted, #566b6a);
  font-size: 12.5px;
  font-weight: 650;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
  transition: background .15s ease, color .15s ease;
}
.battle-tab:hover {
  background: var(--gh-hover-bg, #e8efcf);
  color: var(--gh-fg, #1d3738);
}
.battle-tab.active {
  background: rgb(var(--gh-accent-rgb));
  color: var(--on-accent, #1d3738);
}
.battle-tab-count {
  font-size: 11px;
  font-weight: 700;
  opacity: .7;
}
.battle-identity {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.battle-avatar {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid var(--gh-border, #d5dfda);
  background: var(--gh-canvas-inset, #e7ece8);
  flex: 0 0 auto;
}
.battle-identity-copy {
  min-width: 0;
}
.battle-name {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--gh-fg, #1d3738);
}
.battle-handle {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--gh-fg-muted, #566b6a);
}
.battle-basic {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px 18px;
  margin: 0 0 0 auto;
  flex: 1 1 380px;
}
.battle-basic dt {
  font-size: 11px;
  letter-spacing: .06em;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.battle-basic dd {
  margin: 3px 0 0;
  font-size: 16px;
  font-weight: 750;
  color: var(--gh-fg, #1d3738);
}
.battle-rating-max {
  display: block;
  font-size: 10.5px;
  font-weight: 500;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.battle-analysis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: var(--gh-radius, 8px);
  background: var(--gh-canvas-inset, #e7ece8);
}
.battle-analysis div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.battle-analysis span {
  font-size: 11px;
  color: var(--gh-fg-muted, #566b6a);
}
.battle-analysis strong {
  font-size: 15px;
  font-weight: 750;
  color: var(--gh-fg, #1d3738);
}
.battle-wall {
  margin-top: 16px;
}
.battle-wall-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.battle-wall-title {
  display: flex;
  align-items: center;
  gap: 10px;
}
.wall-range {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--gh-border, #d5dfda);
  border-radius: 999px;
  background: var(--gh-canvas-inset, #e7ece8);
}
.wall-range-btn {
  border: 0;
  background: transparent;
  color: var(--gh-fg-muted, #566b6a);
  font-size: 11px;
  font-weight: 600;
  padding: 3px 9px;
  border-radius: 999px;
  cursor: pointer;
}
.wall-range-btn.active {
  background: rgb(var(--gh-accent-rgb));
  color: var(--on-accent, #1d3738);
}
.battle-wall-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 750;
  color: var(--gh-fg, #1d3738);
}
.battle-wall-note,
.battle-wall-error {
  font-size: 11.5px;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.battle-wall-error {
  margin: 6px 0 0;
  color: var(--gh-attention, #b4602f);
}
.wall-difficulty {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.wall-difficulty-note {
  margin: 0 0 2px;
  font-size: 12px;
  color: var(--gh-fg-muted, #566b6a);
}
.wall-difficulty-row {
  display: grid;
  grid-template-columns: 74px 1fr 40px;
  align-items: center;
  gap: 10px;
}
.wall-difficulty-label {
  font-size: 12px;
  color: var(--gh-fg-muted, #566b6a);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wall-difficulty-bar {
  height: 10px;
  border-radius: 999px;
  background: var(--gh-canvas-inset, #e7ece8);
  overflow: hidden;
}
.wall-difficulty-bar i {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: rgb(var(--gh-accent-rgb));
}
.wall-difficulty-count {
  font-size: 12px;
  font-weight: 700;
  color: var(--gh-fg, #1d3738);
  text-align: right;
}
.wall-scroll {
  margin-top: 10px;
  overflow-x: auto;
  padding-bottom: 4px;
}
.wall-months {
  display: flex;
  gap: 5px;
  margin: 0 0 6px 30px;
  height: 16px;
}
.wall-month {
  font-size: 11.5px;
  line-height: 16px;
  color: var(--gh-fg-muted, #566b6a);
  white-space: nowrap;
}
.wall-body {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.wall-weekdays {
  display: flex;
  flex-direction: column;
  gap: 5px;
  width: 22px;
  flex: 0 0 auto;
}
.wall-weekdays span {
  font-size: 10.5px;
  line-height: 18px;
  height: 18px;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.wall-weeks {
  display: flex;
  gap: 5px;
  flex: 1 1 auto;
  min-width: 0;
}
/* 24 个月视图：固定小格，横向滚动 */
.wall-weeks.dense {
  flex: none;
  width: max-content;
  gap: 3px;
}
.wall-weeks.dense .wall-week {
  flex: 0 0 8px;
  gap: 3px;
}
.wall-weeks.dense .wall-cell {
  width: 8px;
  height: 8px;
  border-radius: 2px;
}
.wall-body.dense .wall-weekdays {
  gap: 3px;
}
.wall-body.dense .wall-weekdays span {
  height: 8px;
  line-height: 8px;
  font-size: 7.5px;
}
.wall-dense-hint {
  margin: 0 0 6px;
  font-size: 11.5px;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.wall-week {
  display: flex;
  flex-direction: column;
  gap: 5px;
  flex: 1 1 0;
  min-width: 0;
}
.wall-cell {
  position: relative;
  display: block;
  width: 100%;
  aspect-ratio: 1 / 1;
  border-radius: 4px;
  background: var(--gh-border-muted, #e6eaf1);
  flex: 0 0 auto;
}
.wall-cell.is-empty {
  background: var(--gh-canvas-inset, #e7ece8);
}
.wall-cell.is-future {
  background: transparent;
  box-shadow: inset 0 0 0 1px var(--gh-border-muted, #e6eaf1);
}
.wall-cell-fill {
  position: absolute;
  inset: 0;
  border-radius: 2.5px;
}
/* 平台没给难度时，用主题强调色区分「有通过」与空白 */
.wall-cell-fill.unrated {
  background: rgb(var(--gh-accent-rgb));
}
.level-0 { background: var(--gh-border-muted, #e6eaf1); }
.level-1 { background: #d9534f; }
.level-2 { background: #e8833a; }
.level-3 { background: #e0b93a; }
.level-4 { background: #57b06a; }
.level-5 { background: #35a8a0; }
.level-6 { background: #3d7fd0; }
.level-7 { background: #7a5bd0; }
.level-8 { background: #7a5bd0; }
.battle-legend {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 10px;
  font-size: 11.5px;
  color: var(--gh-fg-muted, #566b6a);
  flex-wrap: wrap;
}
.battle-legend-chip {
  width: 12px;
  height: 12px;
  border-radius: 3px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 9px;
  color: var(--on-accent, #fff);
}
.battle-legend-chip.level-0 {
  width: auto;
  padding: 0 6px;
  color: var(--gh-fg-muted, #566b6a);
  background: var(--gh-border-muted, #e6eaf1);
}
.battle-legend-chip.level-1,
.battle-legend-chip.level-8 {
  width: auto;
  padding: 0 5px;
}
.battle-legend-note {
  margin-left: 6px;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.wall-hint {
  margin-left: auto;
  color: var(--gh-fg-subtle, #7c8f8a);
}
@media (max-width: 900px) {
  .battle-basic { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-left: 0; flex-basis: 100%; }
  .battle-analysis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 480px) {
  .battle-card { padding: 16px 14px; }
  .battle-analysis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .battle-basic { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.account-security-panel {
  padding: 24px;
  margin-top: 24px;
}
</style>
