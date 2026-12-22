<script setup>
import Landing from './Landing.vue';
import { computed, ref, watch, onUnmounted } from 'vue';
import { auth, date, showError } from '../lib/api.js';
import { categories, useAnnouncements } from '../lib/announcements.js';

const { items, loading, error, load, request } = useAnnouncements();
const query = ref(''),
  category = ref('全部'),
  limit = ref(10);
const featured = computed(() => items.value.find((item) => item.pinned));
const results = computed(() =>
  items.value.filter(
    (item) =>
      (category.value === '全部' || item.category === category.value) &&
      item.title.toLowerCase().includes(query.value.trim().toLowerCase()),
  ),
);
watch([query, category], () => (limit.value = 10));
const now = ref(Date.now());
const timer = setInterval(() => (now.value = Date.now()), 30000);
onUnmounted(() => clearInterval(timer));
const upcoming = computed(() =>
  items.value
    .flatMap((item) => item.events.map((event) => ({ ...event, item })))
    .filter((event) => Date.parse(event.at + ':00+08:00') >= now.value)
    .sort((a, b) => a.at.localeCompare(b.at))
    .slice(0, 4),
);
const dialog = ref(),
  detail = ref();
async function open(item) {
  try {
    detail.value = await request('/announcements/' + item.id, {}, 'detail');
    dialog.value.showModal();
    dialog.value.scrollTop = 0;
  } catch (e) {
    showError(e);
    if (e.status === 404) load();
  }
}
const shortDate = new Intl.DateTimeFormat('zh-CN', {
  month: 'long',
  day: 'numeric',
  timeZone: 'Asia/Shanghai',
});
</script>
<template>
  <div class="bulletins" :data-ready="!loading && !error">
    <section class="summit">
      <template v-if="featured">
        <div class="eyebrow">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="m15 3 6 6-3 1-5 6v4l-9-9h4l6-5zM9 15l-6 6" /></svg
          >置顶公告　·　{{ featured.category }}
        </div>
        <h1>{{ featured.title }}</h1>
        <p v-if="featured.summary">{{ featured.summary }}</p>
        <button @click="open(featured)">查看公告　→</button>
      </template>
      <template v-else>
        <div class="eyebrow">ACM FOREVER　/　计量算法社区</div>
        <h1>首页公告</h1>
        <p>查看队内训练、赛事安排与社区动态。</p>
        <RouterLink to="/forum.html">进入社区讨论　→</RouterLink>
      </template>
    </section>
    <div class="columns">
      <section class="sheet">
        <div class="line">
          <h2>最新公告</h2>
          <input type="search" v-model="query" placeholder="搜索公告" aria-label="搜索公告" />
        </div>
        <div class="filters">
          <button
            v-for="c in ['全部', ...categories]"
            :key="c"
            :aria-pressed="category === c"
            @click="category = c"
          >
            {{ c }}
          </button>
        </div>
        <div v-if="loading" class="line" role="status">正在加载公告…</div>
        <div v-else-if="error" role="alert" class="line">
          {{ error }}<button @click="load">重试</button>
        </div>
        <div v-else-if="!results.length" class="line">
          {{ items.length ? '没有匹配的公告，请更换关键词或分类。' : '暂时没有公告。' }}
        </div>
        <template v-else>
          <button
            v-for="item in results.slice(0, limit)"
            :key="item.id"
            class="entry"
            @click="open(item)"
          >
            <span class="badge" :data-kind="item.category">{{ item.category }}</span>
            <span class="copy"
              ><strong>{{ item.title }}</strong
              ><small>{{ item.publisher }}{{ item.pinned ? ' · 置顶' : '' }}</small></span
            >
            <time :title="date(item.created_at)">{{
              shortDate.format(item.created_at * 1000)
            }}</time>
          </button>
          <button v-if="results.length > limit" class="entry" @click="limit += 10">加载更多</button>
        </template>
      </section>
      <aside>
        <section class="sheet">
          <div class="line">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <rect x="3" y="5" width="18" height="16" rx="2" />
              <path d="M7 3v4m10-4v4M3 11h18" />
            </svg>
            <h2>近期日程</h2>
          </div>
          <button class="entry" v-for="(event, i) in upcoming" :key="i" @click="open(event.item)">
            <span class="stamp"
              >{{ Number(event.at.slice(5, 7)) }} 月<b>{{ event.at.slice(8, 10) }}</b></span
            >
            <span
              ><strong>{{ event.label }}</strong
              ><small>{{ event.at.slice(11) }}</small></span
            >
          </button>
          <div v-if="!upcoming.length && !loading && !error" class="line">暂无近期日程</div>
        </section>
        <RouterLink class="shortcut" to="/forum.html">社区讨论　→</RouterLink>
        <RouterLink
          v-if="['admin', 'root'].includes(auth.role)"
          class="shortcut"
          to="/admin.html?section=announcements"
          >公告管理　→</RouterLink
        >
      </aside>
    </div>
    <dialog ref="dialog" aria-labelledby="notice-title">
      <template v-if="detail">
        <button class="close" aria-label="关闭" @click="dialog.close()">×</button>
        <span class="badge" :data-kind="detail.category">{{ detail.category }}</span>
        <h2 id="notice-title">{{ detail.title }}</h2>
        <small>{{ detail.publisher }} · {{ date(detail.created_at) }}</small>
        <p v-for="(event, i) in detail.events" :key="i">
          {{ event.at.replace('T', ' ') }}　{{ event.label }}
        </p>
        <p class="body">{{ detail.body }}</p>
      </template>
    </dialog>
  </div>
  <Landing :class="{ 'has-bulletins': loading || error || items.length }" />
</template>
<style scoped>
.has-bulletins :deep(.landing-journey) {
  display: none;
}

.bulletins {
  width: min(1120px, 94%);
  margin: 28px auto 60px;
  color: var(--gh-fg);
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.bulletins button {
  font: inherit;
  color: inherit;
  cursor: pointer;
  border: none;
  background: none;
  padding: 0;
  text-align: left;
}
.summit {
  background: #103f3e url(../assets/summit.svg) right bottom / min(81%, 920px) auto no-repeat;
  color: white;
  border-radius: 15px;
  padding: 30px 36px;
  margin-bottom: 24px;
}
.eyebrow,
.line,
.filters,
.entry {
  display: flex;
  align-items: center;
  gap: 14px;
}
.eyebrow {
  color: #ffdc97;
  font-weight: 600;
  gap: 8px;
  font-size: 13px;
  letter-spacing: 0.04em;
}
svg {
  width: 18px;
  height: 18px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.summit h1 {
  font-size: clamp(22px, 2.4vw, 30px);
  line-height: 1.35;
  margin: 13px 0 6px;
  color: white;
  max-width: 58%;
}
.summit p {
  margin: 0;
  color: #d3e6e3;
  max-width: 52%;
}
.summit :is(a, button) {
  display: inline-block;
  margin-top: 22px;
  background: #fff;
  color: #124b45;
  padding: 8px 16px;
  border-radius: 7px;
  font-weight: 600;
  text-decoration: none;
}
.columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 28%;
  gap: 22px;
  align-items: start;
}
.sheet,
dialog {
  background: var(--gh-panel);
  border: 1px solid var(--gh-border);
  border-radius: 13px;
  color: inherit;
  overflow: hidden;
}
.line {
  padding: 20px 22px 16px;
}
.bulletins h2 {
  margin: 0;
  font-size: 19px;
  color: inherit;
}
.line input {
  margin-left: auto;
  width: min(48%, 180px);
  min-width: 0;
  padding: 7px 12px;
  border: 1px solid var(--gh-border);
  border-radius: 7px;
  font-size: 13px;
}
.filters {
  padding: 0 20px 18px;
  gap: 4px;
  flex-wrap: wrap;
}
.filters button {
  padding: 5px 14px;
  border-radius: 7px;
}
.filters button:hover,
.filters [aria-pressed='true'],
.stamp {
  background: #e1f3ec;
  color: #126351;
  font-weight: 600;
}
.bulletins .entry {
  border-top: 1px solid var(--gh-border);
  padding: 18px 22px;
  width: 100%;
}
.entry:hover {
  background: var(--gh-hover-bg);
}
.badge {
  font-size: 12px;
  border-radius: 5px;
  background: #e4f3ed;
  color: #14705c;
  padding: 3px 9px;
  flex: none;
}
[data-kind='赛事'] {
  background: #e7efff;
  color: #335eb2;
}
[data-kind='社区'] {
  background: #f0eafb;
  color: #714aa4;
}
[data-kind='系统'] {
  background: #fff1db;
  color: #925209;
}
strong {
  display: block;
  font-size: 15px;
  margin-bottom: 3px;
}
small,
time {
  color: var(--gh-fg-muted);
  font-size: 13px;
}
time {
  white-space: nowrap;
  margin-left: auto;
}
aside strong {
  font-size: 14px;
}
.stamp {
  border-radius: 8px;
  text-align: center;
  font-size: 12px;
  line-height: 1.3;
  padding: 6px 0;
  flex: 0 0 48px;
}
.stamp b {
  display: block;
  font-size: 19px;
}
aside button:first-of-type .stamp {
  background: #fff1dc;
  color: #9c5316;
}
.shortcut {
  display: inline-block;
  margin: 18px 14px 0 0;
  color: var(--gh-link);
}
dialog {
  width: min(580px, 92%);
  max-height: 82dvh;
  overflow: auto;
  padding: 26px;
}
dialog::backdrop {
  background: #0d242b77;
}
.bulletins .close {
  float: right;
  font-size: 24px;
  line-height: 1;
  padding: 0 6px;
}
.bulletins dialog h2 {
  margin: 14px 0 5px;
}
.body {
  white-space: pre-wrap;
  line-height: 1.9;
}
@media (max-width: 1100px) {
  .columns {
    grid-template-columns: minmax(0, 1fr) 250px;
  }
  .bulletins .entry {
    padding: 15px;
  }
  .summit {
    background-size: 68% auto;
  }
}
@media (max-width: 800px) {
  .columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 600px) {
  .bulletins {
    margin-top: 16px;
  }
  .summit {
    padding: 20px 18px 40px;
    background-size: 88% auto;
    margin-bottom: 16px;
  }
  .summit p,
  .summit h1 {
    max-width: 100%;
  }
  .summit p {
    font-size: 13px;
  }
  .summit :is(a, button) {
    margin-top: 16px;
    font-size: 13px;
    padding: 6px 10px;
  }
  .line {
    padding: 16px;
  }
  .filters {
    padding: 0 12px 14px;
    gap: 2px;
  }
  .filters button {
    padding: 5px 9px;
    font-size: 13px;
  }
  .columns > section .entry {
    display: grid;
    grid-template-columns: auto 1fr auto;
    align-items: start;
    gap: 4px 9px;
  }
  .copy {
    display: contents;
  }
  .copy strong {
    grid-column: 2/4;
    font-size: 14px;
  }
  .copy small {
    grid-column: 2;
  }
  time,
  small {
    font-size: 12px;
  }
  .badge {
    padding: 2px 6px;
  }
}
</style>
