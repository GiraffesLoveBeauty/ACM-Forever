<script setup>
import { ref } from 'vue';
import { api, auth, notify } from '../lib/api.js';
import EmailCode from './EmailCode.vue';
const opened = ref(false),
  dialog = ref(),
  busy = ref(false),
  code = ref(''),
  message = ref('');
async function bind() {
  busy.value = true;
  try {
    await api('/auth/bind-email', { method: 'POST', body: { code: code.value } });
    dialog.value.close();
    auth.email_binding_deadline = null;
    notify('QQ 邮箱已绑定');
  } catch (e) {
    message.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <aside class="email-reminder">
    请在 {{ new Date(auth.email_binding_deadline * 1000).toLocaleString('zh-CN') }} 前绑定 QQ
    邮箱，逾期将无法直接登录。
    <button
      class="btn"
      type="button"
      @click="
        opened = true;
        dialog.showModal();
      "
    >
      绑定邮箱
    </button>
    <dialog
      @close="
        opened = false;
        code = '';
        message = '';
      "
      ref="dialog"
      class="card"
      aria-label="绑定邮箱"
    >
      <form class="auth-card" @submit.prevent="bind">
        <h2>绑定 QQ 邮箱</h2>
        <EmailCode v-if="opened" v-model="code" :qq="auth.qq_id" purpose="bind" :disabled="busy" />
        <span v-if="message" role="alert">{{ message }}</span>
        <button class="btn primary" :disabled="busy">确认绑定</button>
        <button class="btn" type="button" @click="dialog.close()">稍后再说</button>
      </form>
    </dialog>
  </aside>
</template>
<style scoped>
.email-reminder {
  padding: 10px 16px;
  text-align: center;
  background: #fff4cd;
  color: #624600;
  font-size: 14px;
}
dialog.card {
  width: min(400px, 92vw);
  margin: auto;
  text-align: left;
  padding: 24px;
}
dialog:not([open]) {
  display: none;
}
dialog::backdrop {
  background: rgb(15 23 42 / 40%);
}
</style>
