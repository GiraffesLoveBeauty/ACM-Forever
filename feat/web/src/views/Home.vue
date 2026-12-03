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
/* 战绩卡：Codeforces / 洛谷 切换展示 */
const BATTLE_PLATFORMS = [
  { id: 'codeforces', label: 'Codeforces' },
  { id: 'luogu', label: '洛谷' },
];
const battlePlatform = ref('codeforces');
const SYNC_LABELS = {
  success: '已同步',
  never: '未同步',
  running: '同步中',
  queued: '排队中',
  failed: '同步失败',
  disabled: '已停用',
};
const battle = computed(() => {
  const platform = battlePlatform.value;
  const meta = BATTLE_PLATFORMS.find((item) => item.id === platform);
  const counts = profile.value?.platform_counts || {};
  const binding = (profile.value?.bindings || []).find((item) => item.platform === platform) || {};
  const recent = (profile.value?.recent_ac || []).find((item) => item.platform === platform);
  const solved = counts[platform] || 0;
  const total = profile.value?.total_count || 0;
  return {
    platform,
    label: meta ? meta.label : platform,
    solved,
    bound: binding.binding_status === 'bound',
    account: binding.account || '',
    syncLabel: SYNC_LABELS[binding.sync_status] || '未同步',
    recent: recent ? recent.problem_name || recent.problem_id || '—' : '—',
    recentTime: recent && recent.submit_time ? date(recent.submit_time) : '',
    share: total > 0 ? Math.round((solved / total) * 100) : 0,
  };
});
function pickBattlePlatform(id) {
  battlePlatform.value = id;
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
onMounted(() => Promise.allSettled([load(), content()]));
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
          <p class="battle-kicker">战绩卡</p>
          <h2 id="battle-title">{{ battle.label }} 战绩</h2>
        </div>
        <div class="battle-switch" role="group" aria-label="切换战绩平台">
          <button
            v-for="platform in BATTLE_PLATFORMS"
            :key="platform.id"
            type="button"
            class="battle-tab"
            :class="{ active: battlePlatform === platform.id }"
            :aria-pressed="battlePlatform === platform.id"
            @click="pickBattlePlatform(platform.id)"
          >
            {{ platform.label }}
          </button>
        </div>
      </header>
      <div class="battle-body">
        <div class="battle-score">
          <span class="battle-value">{{ battle.solved }}</span>
          <span class="battle-unit">已通过题目</span>
          <span v-if="profile?.total_count" class="battle-share">占全部 AC {{ battle.share }}%</span>
        </div>
        <dl class="battle-meta">
          <div><dt>绑定账号</dt><dd>{{ battle.account || '未绑定' }}</dd></div>
          <div><dt>同步状态</dt><dd>{{ battle.syncLabel }}</dd></div>
          <div><dt>最近 AC</dt><dd>{{ battle.recent }}</dd></div>
          <div><dt>通过时间</dt><dd>{{ battle.recentTime || '—' }}</dd></div>
        </dl>
      </div>
      <p v-if="!battle.bound" class="battle-hint">
        该平台还没有绑定账号，绑定并同步后这里会显示历史战绩。
      </p>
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
      @refresh="load"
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
  gap: 16px;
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
  font-size: 17px;
  font-weight: 750;
  color: var(--gh-fg, #1d3738);
}
.battle-switch {
  display: inline-flex;
  padding: 3px;
  gap: 3px;
  border: 1px solid var(--gh-border, #d5dfda);
  border-radius: 999px;
  background: var(--gh-canvas-inset, #e7ece8);
}
.battle-tab {
  border: 0;
  background: transparent;
  color: var(--gh-fg-muted, #566b6a);
  font-size: 12.5px;
  font-weight: 650;
  padding: 6px 14px;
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
.battle-body {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.battle-score {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}
.battle-value {
  font-family: var(--font-display, inherit);
  font-size: 42px;
  font-weight: 800;
  line-height: 1;
  color: var(--gh-fg, #1d3738);
}
.battle-unit {
  font-size: 13px;
  color: var(--gh-fg-muted, #566b6a);
}
.battle-share {
  font-size: 12px;
  color: var(--gh-fg-subtle, #7c8f8a);
}
.battle-meta {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px 20px;
  margin: 0;
  flex: 1 1 420px;
}
.battle-meta div {
  min-width: 0;
}
.battle-meta dt {
  font-size: 11px;
  letter-spacing: .08em;
  color: var(--gh-fg-subtle, #7c8f8a);
  margin-bottom: 3px;
}
.battle-meta dd {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--gh-fg, #1d3738);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.battle-hint {
  margin: 14px 0 0;
  font-size: 12px;
  color: var(--gh-fg-muted, #566b6a);
}
@media (max-width: 900px) {
  .battle-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .battle-value { font-size: 34px; }
}
@media (max-width: 480px) {
  .battle-card { padding: 16px 14px; }
  .battle-meta { grid-template-columns: minmax(0, 1fr); }
}
.account-security-panel {
  padding: 24px;
  margin-top: 24px;
}
</style>
