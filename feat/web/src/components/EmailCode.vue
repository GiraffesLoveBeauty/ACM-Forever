<script setup>
import { loadTurnstile } from '../lib/turnstile.js';
import { computed, ref, onBeforeUnmount, onMounted, watch } from 'vue';
import { api } from '../lib/api.js';
const props = defineProps({ qq: String, purpose: String, disabled: Boolean });
const code = defineModel({ type: String, default: '' });
const valid = computed(() => /^[1-9][0-9]{3,11}$/.test(props.qq || ''));
const sending = ref(false),
  remaining = ref(0),
  hint = ref('');
const container = ref(),
  token = ref(''),
  challengeError = ref('');
let timer,
  widget,
  disposed = false;
function removeWidget() {
  if (widget != null) window.turnstile.remove(widget);
  widget = undefined;
  token.value = '';
}
async function renderChallenge() {
  removeWidget();
  challengeError.value = '';
  try {
    const { site_key } = await api('/auth/email-options');
    if (!site_key) throw Error('人机验证尚未配置，请联系管理员。');
    const turnstile = await loadTurnstile();
    if (disposed) return;
    widget = turnstile.render(container.value, {
      sitekey: site_key,
      action: 'email_' + props.purpose,
      size: 'flexible',
      callback: (value) => {
        token.value = value;
        challengeError.value = '';
      },
      'expired-callback': () => {
        token.value = '';
      },
      'error-callback': () => {
        token.value = '';
        challengeError.value = '人机验证失败，请重试。';
        return true;
      },
    });
  } catch (e) {
    challengeError.value = e.message;
  }
}
onMounted(renderChallenge);
watch(
  () => [props.qq, props.purpose],
  () => {
    code.value = '';
    hint.value = '';
    remaining.value = 0;
    clearInterval(timer);
  },
);
onBeforeUnmount(() => {
  disposed = true;
  clearInterval(timer);
  removeWidget();
});
async function send() {
  if (!token.value || sending.value || remaining.value) return;
  const qq = props.qq;
  sending.value = true;
  hint.value = '';
  try {
    const { cooldown } = await api('/auth/send-code', {
      method: 'POST',
      timeoutMs: 22000,
      body: { qq_id: qq, purpose: props.purpose, turnstile_token: token.value },
    });
    if (props.qq !== qq) return;
    hint.value = '验证码已发送，5 分钟内有效。未收到请检查垃圾邮件。';
    remaining.value = cooldown || 60;
    timer = setInterval(() => {
      if (--remaining.value <= 0) clearInterval(timer);
    }, 1000);
  } catch (e) {
    hint.value = e.message;
  } finally {
    sending.value = false;
    token.value = '';
    if (widget != null) window.turnstile.reset(widget);
  }
}
</script>
<template>
  <div class="email-code">
    <small class="muted">{{
      valid ? '收件邮箱 ' + qq + '@qq.com' : '请输入 QQ 号以接收验证码'
    }}</small>
    <div ref="container"></div>
    <small role="alert" v-if="challengeError"
      >{{ challengeError }}
      <button class="btn" type="button" @click="renderChallenge">重试验证</button></small
    >
    <div class="email-row">
      <input
        v-model.trim="code"
        aria-label="邮箱验证码"
        inputmode="numeric"
        autocomplete="one-time-code"
        placeholder="6 位验证码"
        pattern="[0-9]{6}"
        maxlength="6"
        required
      />
      <button
        type="button"
        class="btn"
        :disabled="!valid || !token || sending || remaining > 0 || disabled"
        @click="send"
      >
        {{ sending ? '发送中…' : remaining ? remaining + ' 秒后重发' : '获取验证码' }}
      </button>
    </div>
    <small v-if="hint" role="status">{{ hint }}</small>
  </div>
</template>
<style scoped>
.email-code {
  display: grid;
  gap: 8px;
  min-width: 0;
}
.email-row {
  display: flex;
  gap: 8px;
}
.email-row input {
  min-width: 0;
  flex: 1;
}
.email-row button {
  white-space: nowrap;
}
</style>
