<template>
  <div
    ref="root"
    class="yst"
    :class="{ 'yst--calm': calm, 'yst--held': drag }"
    :style="{ '--yst-way': way, '--yst-drag': `${drag}px`, '--yst-play': `${YEAR_SCENE_MS}ms` }"
    role="dialog"
    aria-modal="true"
    :aria-labelledby="titleId"
    tabindex="-1"
    @wheel="onWheel"
    v-on="listeners"
  >
    <YearSky :scene="scene.name" :calm="calm" />
    <div class="yst-veil" aria-hidden="true" />
    <h1 :id="titleId" class="sr-only">
      {{ $t('portal.wrapped.subtitle', { year: review.year }) }}
    </h1>
    <p class="sr-only" role="status">
      {{
        $t('portal.wrapped.scenes.position', { n: at + 1, total: scenes.length, title: names[at] })
      }}
    </p>

    <YearStageBar
      :titles="names"
      :at="at"
      :playing="playing"
      :calm="calm"
      @go="goTo"
      @play="togglePlay"
      @calm="chosenCalm = !calm"
      @summary="$emit('summary')"
    />
    <Transition name="yst-scene">
      <component
        :is="scene.component"
        :key="scene.name"
        :title="titles[at]"
        :review="review"
        @replay="goTo(0)"
        @summary="$emit('summary')"
      />
    </Transition>
    <button
      v-if="!isLast"
      type="button"
      class="yst-next"
      :aria-label="$t('portal.wrapped.scenes.next')"
      @click="move(1)"
    >
      <ChevronDown :size="24" aria-hidden="true" />
    </button>
    <YearSparks ref="sparks" :calm="calm" />
  </div>
</template>

<script setup>
import { computed, provide, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from 'lucide-vue-next'
import YearSky from '@/components/portal/wrapped/scenes/YearSky.vue'
import YearSparks from '@/components/portal/wrapped/scenes/YearSparks.vue'
import YearStageBar from '@/components/portal/wrapped/scenes/YearStageBar.vue'
import { scenesOf } from '@/components/portal/wrapped/scenes/yearScenes'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { useYearRival } from '@/composables/portal/useYearRival'
import { useYearStage } from '@/composables/portal/useYearStage'
import {
  prefersReducedMotion,
  usePrefersReducedMotion,
} from '@/composables/usePrefersReducedMotion'
import { YEAR_SCENE_MS } from '@/constants/yearInReview'
import '@/assets/styles/portal/year-stage.css'

const props = defineProps({
  // A year, as the server tells it.
  review: { type: Object, required: true },
})
const emit = defineEmits(['summary', 'end'])

const { t } = useI18n()
const titleId = useId()
const root = ref(null)
const sparks = ref(null)

const scenes = computed(() => scenesOf(props.review))
const titles = computed(() => scenes.value.map(one => one.title(t, props.review)))
// The same on one line, where they are read out.
const names = computed(() => titles.value.map(title => title.replaceAll('\n', ' ')))
const { at, way, playing, drag, isLast, goTo, move, togglePlay, listeners, onWheel } = useYearStage(
  computed(() => scenes.value.length),
  root,
)
const scene = computed(() => scenes.value[at.value])
watch(isLast, last => last && emit('end'))

// The device's setting, until the button of the page says otherwise.
const reducedMotion = usePrefersReducedMotion()
const chosenCalm = ref(null)
const calm = computed(() => chosenCalm.value ?? (reducedMotion.value || prefersReducedMotion()))
provide(YEAR_STAGE, {
  calm,
  burst: (...from) => sparks.value?.burst(...from),
  // Kept here: whoever comes back to the scene finds the rival they revealed.
  rival: useYearRival(),
})

useFocusTrap({
  active: ref(true),
  containerRef: root,
  initialFocusRef: root,
  onEscape: () => emit('summary'),
})
</script>
