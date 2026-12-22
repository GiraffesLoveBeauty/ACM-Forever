<script setup>
import { computed, onMounted, ref } from 'vue';
import { api, notify } from '../lib/api.js';
const report = ref(),
  form = ref({}),
  busy = ref(false),
  error = ref('');
const fields = {
  cooldown: '同一 QQ 发信间隔（秒）',
  qq_day: '每 QQ / 24 小时',
  ip_hour: '每 IP / 小时',
  ip_day: '每 IP / 24 小时',
  site_day: '全站 / 自然日',
};
const today = computed(() => report.value.history[0]);
const used = computed(() => today.value.attempts || 0);
const limit = computed(() => report.value.settings.site_day);
const changed = computed(
  () => JSON.stringify(form.value) !== JSON.stringify(report.value.settings),
);
const rate = (r) =>
  r.accepted + r.failed ? ((100 * r.accepted) / (r.accepted + r.failed)).toFixed(1) + '%' : '—';
async function refresh(save = false) {
  if (busy.value) return;
  if (
    save &&
    form.value.registration &&
    !report.value.deadline &&
    !confirm(
      '首次开启后，所有未绑定邮箱的 QQ 账号将在一个自然月后被限制登录。关闭注册不会取消期限。确认开启？',
    )
  )
    return;
  busy.value = true;
  error.value = '';
  try {
    const data = await api('/admin/email', save ? { method: 'POST', body: { ...form.value } } : {});
    report.value = data;
    form.value = { ...data.settings };
    if (save) notify('邮件设置已生效');
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(() => refresh());
</script>
<template>
  <div class="mail-panel">
    <header>
      <div>
        <h2>邮件服务</h2>
        <small class="muted">北京时间 · 仅统计本站验证码请求</small>
      </div>
      <button class="btn" :disabled="busy || (report && changed)" @click="refresh()">
        刷新统计
      </button>
    </header>
    <p v-if="error" role="alert" class="warning">{{ error }}</p>
    <template v-if="report">
      <section class="card">
        <header>
          <h3>今日发送</h3>
          <span>{{ today.date }}</span>
        </header>
        <div class="metrics">
          <div>
            发信请求<strong>{{ used }} / {{ limit }}</strong>
          </div>
          <div>
            剩余额度<strong>{{ Math.max(0, limit - used) }}</strong>
          </div>
          <div>
            Resend 接受率<strong>{{ rate(today) }}</strong>
          </div>
          <div>
            限流拦截<strong>{{ today.limited || 0 }}</strong>
          </div>
        </div>
        <progress
          :value="Math.min(limit, used)"
          :max="limit"
          aria-label="今日额度使用量"
        ></progress>
        <p role="alert" class="warning" v-if="used >= 0.8 * limit">
          {{
            used >= limit
              ? '今日额度已用完，发码已暂停。'
              : '已使用至少 80% 的当日额度，请关注剩余用量。'
          }}
        </p>
        <small class="muted"
          >注册 {{ today.register_count || 0 }} · 邮箱绑定 {{ today.bind_count || 0 }} · 找回密码
          {{ today.reset_count || 0 }}。失败请求也占用额度，每日零点重置。</small
        >
      </section>
      <section class="card">
        <h3>近 7 天记录</h3>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>日期</th>
                <th>请求</th>
                <th>已接受</th>
                <th>失败</th>
                <th>接受率</th>
                <th>限流</th>
                <th>验证拒绝</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in report.history" :key="r.date">
                <td>{{ r.date }}</td>
                <td>{{ r.attempts || 0 }}</td>
                <td>{{ r.accepted || 0 }}</td>
                <td>{{ r.failed || 0 }}</td>
                <td>{{ rate(r) }}</td>
                <td>{{ r.limited || 0 }}</td>
                <td>{{ r.rejected || 0 }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <small class="muted">接受率按已有结果的请求计算，实际送达情况请在 Resend 查看。</small>
      </section>
      <form class="card" @submit.prevent="refresh(true)">
        <header>
          <h3>注册与限流</h3>
          <span>{{ report.settings.registration ? '注册开关已开启' : '注册已关闭' }}</span>
        </header>
        <p>{{ report.sender }}</p>
        <p>
          Resend {{ report.resend ? '已配置' : '未配置' }} · Turnstile
          {{ report.turnstile ? '已配置' : '未配置' }}
        </p>
        <p v-if="!report.resend || !report.turnstile" class="warning">
          发码暂停，请在服务器配置 Resend 和 Turnstile。
        </p>
        <p v-if="report.deadline">
          绑定截止时间
          {{
            new Date(report.deadline * 1000).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
          }}（北京时间）
        </p>
        <fieldset :disabled="busy || !report.editable">
          <label class="toggle"
            ><input type="checkbox" v-model="form.registration" />允许公开注册</label
          >
          <small class="muted"
            >首次开启将启动一个自然月的邮箱绑定期。关闭注册不影响已有期限、绑定和找回密码。</small
          >
          <div class="fields">
            <label v-for="(label, key) in fields" :key="key"
              >{{ label
              }}<input
                type="number"
                v-model.number="form[key]"
                min="1"
                :max="report.maximum[key]"
                step="1"
                required
            /></label>
          </div>
          <small class="muted">注册、绑定和找回密码共用限额。全站上限请按 Resend 套餐设置。</small>
          <footer v-if="report.editable">
            <button
              type="button"
              class="btn"
              :disabled="!changed"
              @click="form = { ...report.settings }"
            >
              撤销修改</button
            ><button class="btn primary" :disabled="!changed">保存设置</button>
          </footer>
          <p v-else>仅 root 可修改邮件设置。</p>
        </fieldset>
      </form>
    </template>
    <p v-else-if="busy">正在读取邮件统计…</p>
  </div>
</template>
<style scoped>
.mail-panel {
  display: grid;
  gap: 18px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
.card {
  padding: 22px;
  min-width: 0;
  overflow-wrap: anywhere;
}
header,
footer,
.toggle {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
header {
  justify-content: space-between;
}
footer {
  justify-content: flex-end;
  margin-top: 20px;
}
h2,
h3 {
  margin: 0;
}
.metrics,
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 175px), 1fr));
  gap: 18px;
  margin: 20px 0;
}
.metrics div,
.fields label {
  display: grid;
  gap: 8px;
  font-size: 14px;
}
strong {
  font-size: 23px;
}
progress {
  width: 100%;
  height: 10px;
  accent-color: #167153;
  margin-bottom: 12px;
}
.warning {
  background: #fff3d2;
  color: #724700;
  padding: 12px;
  border-radius: 8px;
}
.scroll {
  overflow: auto;
  margin: 12px 0;
}
table {
  width: 100%;
  white-space: nowrap;
  border-collapse: collapse;
}
th,
td {
  text-align: right;
  padding: 10px;
  border-bottom: 1px solid #8899aa38;
}
th:first-child,
td:first-child {
  text-align: left;
}
fieldset {
  border: none;
  padding: 0;
  margin: 0;
  min-width: 0;
}
input[type='checkbox'] {
  width: 18px;
  height: 18px;
}
input[type='number'] {
  width: 100%;
  min-width: 0;
}
.toggle {
  margin: 16px 0 8px;
}
</style>
