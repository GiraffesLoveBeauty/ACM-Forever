<script setup>
import { ref } from 'vue';
import { avatar, notify, showError, useRequests } from '../lib/api.js';
import { compressAvatar } from '../lib/avatar.js';
import { setProfile, profileName, profileAvatar } from '../lib/profile-store.js';
defineProps({ qq: String, status: String });
const request = useRequests();
const busy = ref(false);
const name = ref('');
const editor = ref();
const input = ref();
function rename() {
  name.value = profileName.value;
  editor.value.showModal();
}
function onFile(event) {
  const file = event.target.files?.[0];
  if (file && !busy.value) upload(file);
  event.target.value = '';
}
async function upload(file) {
  busy.value = true;
  try {
    const compressed = await compressAvatar(file);
    const form = new FormData();
    form.append('avatar', compressed, compressed.name);
    const data = await request('/me/avatar', { method: 'POST', body: form }, 'quick-avatar');
    setProfile({ avatar_url: data.avatar_url });
    notify('头像已更新');
  } catch (error) {
    showError(error);
  } finally {
    busy.value = false;
  }
}

async function resetAvatar() {
  busy.value = true;
  try {
    await request('/me/avatar', { method: 'DELETE' }, 'quick-avatar');
    setProfile({ avatar_url: null });
    notify('已恢复默认头像');
  } catch (error) {
    showError(error);
  } finally {
    busy.value = false;
  }
}

async function saveName() {
  const value = name.value.trim();
  if (!value) {
    notify('昵称不能为空');
    return;
  }
  busy.value = true;
  try {
    const data = await request(
      '/me/profile',
      { method: 'PUT', body: { name: value } },
      'quick-profile',
    );
    const saved = (data?.user || {}).name || value;
    name.value = saved;
    setProfile({ name: saved });
    editor.value.close();
    notify('昵称已更新');
  } catch (error) {
    showError(error);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="settings-profile" aria-label="个人资料">
    <button class="avatar-button" :disabled="busy" aria-label="上传头像" @click="input.click()">
      <img class="user-avatar" :src="avatar(profileAvatar)" alt="当前头像" />
    </button>
    <div>
      <h2>{{ profileName }}</h2>
      <p>{{ status || '社区成员' }} · QQ {{ qq }}</p>
      <div class="actions">
        <input ref="input" type="file" accept="image/*" hidden @change="onFile" />
        <button class="btn" :disabled="busy" @click="input.click()">
          {{ busy ? '处理中…' : '更换头像' }}
        </button>
        <button class="btn" :disabled="busy" @click="rename">修改昵称</button>
        <button v-if="profileAvatar" class="btn" :disabled="busy" @click="resetAvatar">
          恢复默认头像
        </button>
      </div>
    </div>
    <dialog ref="editor" aria-label="修改昵称" @cancel="busy && $event.preventDefault()">
      <form @submit.prevent="saveName">
        <label>社区昵称<input v-model="name" maxlength="24" required autofocus /></label>
        <div class="actions">
          <button type="button" class="btn" :disabled="busy" @click="editor.close()">取消</button>
          <button class="btn primary" :disabled="busy">保存昵称</button>
        </div>
      </form>
    </dialog>
  </section>
</template>
<style scoped>
.settings-profile {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 24px 28px;
  background:
    url('../assets/summit.svg') no-repeat right bottom / auto 100%,
    color-mix(in srgb, var(--panel) 90%, #47aa99);
  border: 1px solid var(--line);
  border-radius: 12px;
}
.avatar-button {
  padding: 0;
  background: none;
  border: 0;
  cursor: pointer;
  flex: none;
}
.settings-profile .user-avatar {
  display: block;
  width: 78px;
  height: 78px;
  border-radius: 50%;
  border: 3px solid white;
  object-fit: cover;
}
.settings-profile h2 {
  margin: 0;
  font-size: 21px;
  overflow-wrap: anywhere;
}
.settings-profile p {
  margin: 4px 0 10px;
  font-size: 13px;
  color: var(--muted);
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
dialog {
  margin: auto;
  color: var(--text);
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 24px;
  width: min(400px, 92vw);
}
dialog::backdrop {
  background: #12233966;
}
dialog input {
  display: block;
  width: 100%;
  margin: 10px 0 20px;
}
dialog .actions {
  justify-content: flex-end;
}
@container (max-width:750px) {
  .settings-profile {
    background-size: 50% auto;
    padding: 16px 16px 28px;
    gap: 12px;
  }
  .settings-profile .user-avatar {
    width: 54px;
    height: 54px;
  }
}
</style>
