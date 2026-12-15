<script setup>
import { computed } from 'vue';
import { algorithmCategory, normalizeTags } from '../lib/problem-presentation.js';
import { codeforcesTagName } from '../lib/codeforces-tags.js';
import { nativeColor } from '../lib/luogu-problems.js';
const props = defineProps({
  tag: { type: [String, Object], default: '' },
  as: { type: String, default: 'span' },
  platform: { type: String, default: '' },
  neutral: { type: Boolean, default: false },
});
const category = computed(() => algorithmCategory(props.tag));
const label = computed(() => {
  const name = normalizeTags([props.tag])[0]?.label;
  if (!name) return '无标签';
  return !props.neutral && props.platform === 'codeforces' ? codeforcesTagName(name) : name;
});
</script>
<template>
  <component
    :is="as === 'button' ? 'button' : 'span'"
    class="algorithm-tag"
    :style="{ '--problem-tag-color': neutral ? nativeColor() : category.color }"
    :title="neutral ? '原始标签 · 尚未关联原生分类' : category.name"
    :data-tag-category="neutral ? undefined : category.category"
    :type="as === 'button' ? 'button' : undefined"
    ><slot>{{ label }}</slot></component
  >
</template>
