<script setup>
import { ref } from 'vue';
import { useRoute } from 'vue-router';
import { date, useRequests } from '../lib/api.js';
import { problemLink } from '../lib/member-problems.js';
import AlgorithmTag from './AlgorithmTag.vue';

const route = useRoute();
const request = useRequests();
const opened = ref(false), busy = ref(false), error = ref(''), data = ref(null);
const platform = ref('all'), level = ref('beginner');
const sending = ref(''), feedback = ref({}), notice = ref('');
const platforms = { all: '全部支持平台', codeforces: 'Codeforces', atcoder: 'AtCoder', luogu: '洛谷' };
const choices = { useful: '适合我', too_hard: '太难', too_easy: '太简单', skip: '暂时跳过' };
let revision = 0;
async function load(previousKeys = null) {
  const version = ++revision;
  busy.value = true;
  error.value = '';
  if (!previousKeys) {
    notice.value = '';
    data.value = null;
    feedback.value = {};
  }
  try {
    const result = await request('/me/recommendations?' + new URLSearchParams({ platform: platform.value, level: level.value, limit: 5 }), {}, 'personal-recommendations');
    if (version !== revision) return;
    data.value = result;
    if (previousKeys) {
      const hasReplacement = result.items.some((item) => !previousKeys.has(item.problem_key));
      notice.value = hasReplacement ? '已跳过，并补上了新题。' : '已跳过，暂时没有合适的新题可补。';
    }
  } catch (e) {
    if (version === revision && e.name !== 'AbortError') {
      notice.value = '';
      error.value = previousKeys ? '已跳过，但刷新推荐失败。请点击“重新检查”。' : e.message;
    }
  } finally {
    if (version === revision) busy.value = false;
  }
}
function toggle() {
  opened.value = !opened.value;
  if (opened.value && !data.value && !busy.value) load();
}
async function respond(row, kind) {
  if (busy.value || sending.value) return;
  sending.value = row.problem_key;
  error.value = '';
  try {
    await request('/me/recommendations/feedback', { method: 'POST', body: {
      recommendation_id: data.value.recommendation_id, problem_key: row.problem_key, kind,
    } });
    if (kind === 'skip') {
      const previousKeys = new Set(data.value.items.map((item) => item.problem_key));
      const items = data.value.items.filter((item) => item.problem_key !== row.problem_key);
      data.value = { ...data.value, items, returned: items.length, warnings: [] };
      notice.value = '已跳过，正在刷新推荐。';
      await load(previousKeys);
    } else {
      feedback.value = { ...feedback.value, [row.problem_key]: kind };
      notice.value = '反馈已保存，点击“重新检查”会结合反馈更新推荐。';
    }
  } catch (e) {
    if (e.name !== 'AbortError') error.value = e.message;
  } finally {
    sending.value = '';
  }
}
function difficulty(row) {
  if (!row.difficulty_known) return '难度未知';
  return row.platform === 'luogu' ? `洛谷难度 ${row.native_difficulty}` : `难度 ${row.problem_rating}`;
}
</script>

<template>
  <section class="personal-recommendations" :class="{ 'community-panel': opened }" aria-label="个性化推题">
    <div class="recommendation-heading">
      <div v-show="opened"><h2>为我推荐</h2><p>根据做题记录与算法标签，安排下一次练习。</p></div>
      <button class="btn" type="button" :aria-expanded="opened" @click="toggle">{{ opened ? '收起推荐' : '查看推荐' }}</button>
    </div>
    <div v-if="opened">
      <form class="recommendation-options" @submit.prevent="load()">
        <label>推荐平台<select v-model="platform" :disabled="busy || !!sending" @change="load()"><option v-for="(name, value) in platforms" :key="value" :value="value">{{ name }}</option></select></label>
        <label>自评起点<select v-model="level" :disabled="busy || !!sending" @change="load()"><option value="beginner">入门</option><option value="intermediate">有一定基础</option><option value="advanced">进阶</option></select></label>
        <button class="btn" type="submit" :disabled="busy || !!sending">{{ busy ? '正在检查…' : '重新检查' }}</button>
      </form>
      <p class="recommendation-hint">自评主要用于记录不足时的起点；各平台难度分别计算。推荐仅作训练参考，未同步的 AC 可能无法排除。</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="busy && !notice" role="status">正在整理适合你的题目…</p>
      <template v-if="data">
        <p class="recommendation-hint">生成时间：{{ date(data.generated_at) }} · 本批 {{ data.returned }} 题</p>
        <details class="recommendation-profile"><summary>能力参考与数据覆盖</summary>
          <p v-for="(item, name) in data.profile.platforms" :key="name">{{ platforms[name] }}：参考难度 {{ item.target }} · {{ item.basis === 'recent_solved' ? '根据近期已完成题目' : '使用自评起点' }} · {{ item.confidence === 'low' ? '证据较少' : '已有一定证据' }} · {{ item.coverage === 'complete_recent' ? '近期记录覆盖完整' : '覆盖不完整或未知' }}</p>
          <p>{{ data.profile.note }}</p>
        </details>
        <p v-if="!busy && !error && !data.items.length" class="recommendation-empty">暂时没有合适的候选题。可先同步做题记录、调整平台或检查题库数据。</p>
        <ol v-if="data.items.length" class="recommendation-list">
          <li v-for="row in data.items" :key="row.problem_key" class="recommendation-card">
            <div class="recommendation-meta"><span>{{ row.bucket_label }}</span><span>{{ platforms[row.platform] }} · {{ difficulty(row) }}</span></div>
            <h3><RouterLink :to="problemLink(row, route.fullPath)">{{ row.problem_name || row.problem_id }}</RouterLink><small>{{ row.problem_id }}</small></h3>
            <div class="recommendation-tags"><AlgorithmTag v-for="tag in row.algorithm_tags" :key="tag.id" :tag="tag" /><span v-if="!row.algorithm_tags.length" class="recommendation-hint">暂无具体算法标签</span></div>
            <ul class="recommendation-reasons"><li v-for="reason in row.reasons" :key="reason">{{ reason }}</li></ul>
            <p class="recommendation-hint">标签来源：{{ row.label_source === 'effective_tags' ? '有效标签（含人工修正）' : '原站标签精确映射' }}，不代表人工确认。</p>
            <div class="recommendation-feedback" :aria-label="row.problem_id + '的推荐反馈'"><button v-for="(text, kind) in choices" :key="kind" type="button" class="btn" :disabled="busy || !!sending" :aria-pressed="feedback[row.problem_key] === kind" @click="respond(row, kind)">{{ text }}</button></div>
          </li>
        </ol>
        <p v-for="warning in data.warnings" :key="warning" class="recommendation-hint">{{ warning }}</p>
      </template>
    </div>
  </section>
</template>

<style scoped>
.personal-recommendations.community-panel { flex: 0 0 100%; min-width: 0; padding: 20px; }
.recommendation-heading, .recommendation-meta { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }
.recommendation-heading h2 { margin:0 0 6px; font-size:1.15rem; }
.recommendation-heading p, .recommendation-hint { color:var(--muted, #6b7280); font-size:.86rem; line-height:1.65; }
.recommendation-heading p { margin:0; }
.recommendation-options { display:flex; gap:12px; align-items:end; flex-wrap:wrap; margin:20px 0 10px; }
.recommendation-options label { display:grid; gap:6px; font-size:.85rem; }
.recommendation-options select { min-height:38px; padding:6px 10px; border:1px solid var(--border, #d1d5db); border-radius:8px; background:var(--card, transparent); color:inherit; }
.recommendation-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%, 330px),1fr)); gap:14px; list-style:none; padding:0; }
.recommendation-card { border:1px solid var(--border, #d1d5db); border-radius:12px; padding:16px; min-width:0; }
.recommendation-meta { color:var(--muted, #6b7280); font-size:.8rem; }
.recommendation-card h3 { display:flex; flex-wrap:wrap; gap:8px; margin:12px 0; overflow-wrap:anywhere; font-size:1rem; }
.recommendation-card small { font-weight:normal; color:var(--muted, #6b7280); }
.recommendation-tags, .recommendation-feedback { display:flex; flex-wrap:wrap; gap:6px; }
.recommendation-feedback .btn { min-height:36px; font-size:.8rem; padding:6px 10px; }
.recommendation-feedback [aria-pressed=true] { outline:2px solid var(--accent, #2563eb); outline-offset:1px; }
.recommendation-reasons { padding-left:20px; font-size:.86rem; line-height:1.8; }
.recommendation-profile { font-size:.85rem; margin:12px 0; }
.recommendation-profile summary { cursor:pointer; }
.recommendation-empty { padding:20px 0; }
@media (max-width:600px) { .personal-recommendations.community-panel { padding:14px; } .recommendation-options label { flex:1; } }
</style>
