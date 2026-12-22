<script setup>
import Announcements from './Announcements.vue';
</script>
<template>
  <main class="landing" aria-label="首页">
    <Announcements>
      <figure class="landing-journey" aria-label="思考、灵感、解决">
        <ol class="landing-stages" aria-hidden="true">
          <li class="landing-stage stage-think">
            <span class="stage-tile">
              <span class="stage-mark">
                <span class="thought-cloud" />
                <span class="thought-dots" />
              </span>
            </span>
          </li>
          <li class="landing-stage stage-idea">
            <span class="stage-tile">
              <span class="stage-mark">
                <span class="bulb-rays" />
                <span class="bulb-glass" />
                <span class="bulb-base" />
              </span>
            </span>
          </li>
          <li class="landing-stage stage-solve">
            <span class="stage-tile">
              <span class="stage-mark">
                <span class="balloon-body" />
                <span class="balloon-string" />
              </span>
            </span>
          </li>
        </ol>
      </figure>
    </Announcements>
  </main>
</template>

<style scoped>
.landing {
  padding: clamp(12px, 2vw, 24px);
}

.landing-journey {
  display: grid;
  place-items: center;
  min-height: 280px;
  margin: 0;
  padding: 24px 12px;
  background: var(--hero-bg);
}

.landing-stages {
  --tile-size: clamp(4.5rem, 13vw, 9rem);
  --stage-gap: clamp(0.875rem, 5vw, 5rem);
  display: grid;
  grid-template-columns: repeat(3, minmax(0, var(--tile-size)));
  gap: var(--stage-gap);
  width: min(100%, calc(3 * var(--tile-size) + 2 * var(--stage-gap)));
  padding: 0;
  margin: 0;
  list-style: none;
}

.landing-stage {
  --stage-tint: color-mix(in srgb, var(--stage-color) 12%, var(--hero-bg));
  --stage-border: color-mix(in srgb, var(--stage-color) 26%, var(--hero-bg));
  --stage-highlight: color-mix(in srgb, var(--stage-color) 91%, var(--hero-bg));
  animation: stage-enter 560ms var(--stage-delay) both cubic-bezier(0.2, 0.75, 0.25, 1);
}

.stage-think {
  --stage-delay: 0ms;
  --stage-color: var(--gh-link);
}

.stage-idea {
  --stage-delay: 480ms;
  --stage-color: color-mix(in srgb, var(--accent) 44%, var(--text));
}

.stage-solve {
  --stage-delay: 960ms;
  --stage-color: color-mix(in srgb, var(--gh-attention) 72%, var(--text));
}

.stage-tile {
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 1;
  border: 1px solid var(--stage-border);
  border-radius: 26%;
  background: var(--stage-tint);
  color: var(--stage-color);
}

.stage-mark {
  position: relative;
  display: block;
  width: 56%;
  aspect-ratio: 1;
}

.thought-cloud {
  position: absolute;
  top: 39%;
  left: 13%;
  width: 74%;
  height: 34%;
  border-radius: 999px;
  background: currentColor;
}

.thought-cloud::before,
.thought-cloud::after {
  content: '';
  position: absolute;
  aspect-ratio: 1;
  border-radius: 50%;
  background: currentColor;
}

.thought-cloud::before {
  bottom: 41%;
  left: 12%;
  width: 50%;
}

.thought-cloud::after {
  right: 5%;
  bottom: 36%;
  width: 43%;
}

.thought-dots {
  position: absolute;
  bottom: 12%;
  left: 23%;
  width: 11%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: currentColor;
  box-shadow: -0.34em 0.36em 0 -0.04em currentColor;
  animation: stage-enter 540ms 200ms both ease-out;
}

.bulb-glass,
.bulb-base {
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  background: currentColor;
}

.bulb-glass {
  top: 26%;
  width: 49%;
  height: 46%;
  border-radius: 50%;
  background: radial-gradient(circle at 36% 26%, var(--stage-highlight), currentColor 70%);
}

.bulb-glass::after {
  content: '';
  position: absolute;
  bottom: -13%;
  left: 23%;
  width: 54%;
  height: 42%;
  border-radius: 0 0 30% 30%;
  background: currentColor;
}

.bulb-base {
  top: 82%;
  width: 23%;
  height: 5%;
  border-radius: 999px;
  box-shadow: 0 0.29em 0 -0.035em currentColor;
}

.bulb-rays {
  position: absolute;
  inset: 0;
  background: linear-gradient(currentColor, currentColor) center 5% / 2px 17% no-repeat;
  animation: rays-light 540ms calc(var(--stage-delay) + 210ms) both ease-out;
}

.bulb-rays::before,
.bulb-rays::after {
  content: '';
  position: absolute;
  top: 17%;
  left: 20%;
  width: 2px;
  height: 18%;
  border-radius: 999px;
  background: currentColor;
  transform: rotate(-48deg);
}

.bulb-rays::after {
  right: 20%;
  left: auto;
  transform: rotate(48deg);
}

.stage-solve .stage-mark {
  animation: balloon-rise 760ms calc(var(--stage-delay) + 140ms) both ease-out;
}

.balloon-body {
  position: absolute;
  top: 9%;
  left: 25%;
  width: 50%;
  height: 57%;
  border-radius: 49% 51% 50% 50% / 43% 43% 57% 57%;
  background: radial-gradient(circle at 34% 28%, var(--stage-highlight), currentColor 70%);
}

.balloon-body::after {
  content: '';
  position: absolute;
  bottom: -12%;
  left: 39%;
  width: 22%;
  height: 15%;
  background: currentColor;
  clip-path: polygon(50% 0, 100% 100%, 0 100%);
}

.balloon-string {
  position: absolute;
  top: 72%;
  left: 49%;
  width: 17%;
  height: 24%;
  border-left: 2px solid currentColor;
  border-radius: 52%;
  transform: rotate(-24deg);
}

@media (forced-colors: active) {
  .stage-mark {
    forced-color-adjust: none;
    color: CanvasText;
  }

  .bulb-glass,
  .balloon-body {
    background: currentColor;
  }
}

@keyframes stage-enter {
  from {
    opacity: 0;
    transform: translateY(0.6rem) scale(0.96);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

@keyframes rays-light {
  from {
    opacity: 0.2;
    transform: scale(0.7);
  }
}

@keyframes balloon-rise {
  from {
    transform: translateY(0.55rem) rotate(-9deg);
  }
  66% {
    transform: translateY(-0.2rem) rotate(4deg);
  }
  to {
    transform: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .landing-stage,
  .thought-dots,
  .bulb-rays,
  .stage-solve .stage-mark {
    animation: none;
  }
}
</style>
