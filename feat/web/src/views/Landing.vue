<script setup>
import AlgorithmPlayback from '../components/AlgorithmPlayback.vue';
</script>

<template>
  <main class="landing" aria-label="首页">
    <AlgorithmPlayback />
  </main>
</template>

<style scoped>
.landing {
  min-height: calc(100svh - 62px);
  padding: clamp(12px, 2vw, 24px);
}
</style>
