<template>
  <SceneFrame :title="title">
    <div class="srt" role="group" :aria-label="$t('portal.wrapped.scenes.roots.pick')">
      <button
        v-for="(one, i) in roots.decades"
        :key="one.decade"
        type="button"
        class="srt-decade"
        :aria-pressed="one === shown"
        :aria-label="told(one)"
        @click="picked = one"
      >
        <span
          class="srt-bar"
          :style="{ '--share': `${8 + (one.titles / most) * 82}%`, '--i': i }"
        />
        <span>{{ one.decade }}</span>
      </button>
    </div>
    <p class="yst-text yst-rise" :style="{ '--i': 4 }">
      <strong>{{ told(shown) }}</strong>
      <br />
      <template v-if="roots.oldest">
        {{
          $t('portal.wrapped.scenes.roots.oldest', {
            title: roots.oldest.title.title,
            year: roots.oldest.year,
          })
        }}
      </template>
    </p>
    <div v-if="roots.languages.length > 1" class="yst-rise" :style="{ '--i': 5 }">
      <p :id="originId" class="yst-text">{{ $t('portal.wrapped.scenes.roots.origin') }}</p>
      <ul class="srt-languages" :aria-labelledby="originId">
        <li v-for="one in languages" :key="one.language" class="yst-glass">
          {{ formatLanguage(one.language, locale) }}
          {{ $t('portal.wrapped.scenes.percent', { n: one.share }) }}
        </li>
      </ul>
    </div>
  </SceneFrame>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { useYearWords } from '@/composables/portal/useYearWords'
import { formatLanguage } from '@/utils/formatIntlLabel'

const LANGUAGES_SHOWN = 6

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t, locale } = useI18n()
const { counted } = useYearWords()
const originId = useId()

const roots = computed(() => props.review.roots)
const most = computed(() => Math.max(...roots.value.decades.map(one => one.titles)))
const picked = ref(null)
const shown = computed(
  () => picked.value ?? roots.value.decades.find(one => one.titles === most.value),
)
const told = one =>
  t('portal.wrapped.scenes.roots.decade', {
    decade: one.decade,
    titles: counted('titles', one.titles),
  })
const languages = computed(() => {
  const all = roots.value.languages.reduce((sum, one) => sum + one.titles, 0)
  return roots.value.languages
    .slice(0, LANGUAGES_SHOWN)
    .map(one => ({ ...one, share: Math.max(1, Math.round((100 * one.titles) / all)) }))
})
</script>

<style scoped>
.srt {
  display: flex;
  gap: clamp(3px, 1vw, 12px);
  align-items: end;
  justify-content: center;
  height: min(28dvh, 210px);
  margin-top: var(--portal-space-5);
}
.srt-decade {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--portal-space-1-5);
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
  max-width: 110px;
  height: 100%;
  padding: 0;
  font-size: clamp(11px, 1.4vw, 14px);
  font-weight: var(--portal-font-extrabold);
  color: var(--portal-year-ink-soft);
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: var(--portal-radius-md);
}
.srt-bar {
  width: 100%;
  height: var(--share);
  background: var(--portal-year-decade);
  border-radius: var(--portal-radius-md);
  opacity: 0.5;
  transform-origin: 50% 100%;
  animation: srt-grow 0.9s var(--portal-ease-emphasis) calc(0.25s + var(--i) * 0.06s) both;
}
.srt-decade[aria-pressed='true'] {
  color: var(--portal-year-ink);
}
.srt-decade[aria-pressed='true'] .srt-bar {
  opacity: 1;
}
@keyframes srt-grow {
  from {
    transform: scaleY(0);
  }
}
.srt-languages {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-2);
  justify-content: center;
  padding: 0;
  margin: var(--portal-space-2-5) 0 0;
  list-style: none;
}
.srt-languages li {
  padding: var(--portal-space-2) var(--portal-space-4);
  font-weight: var(--portal-font-bold);
  border-radius: var(--portal-radius-pill);
}
</style>
