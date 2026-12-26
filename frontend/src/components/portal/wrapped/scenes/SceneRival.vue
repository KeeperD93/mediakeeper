<template>
  <SceneFrame :title="title">
    <p class="yst-text yst-rise" role="status">
      <i18n-t
        v-if="met"
        keypath="portal.wrapped.scenes.rival.months"
        :plural="rival.months_apart"
        scope="global"
      >
        <template #name>
          <router-link
            class="sv-name"
            :to="{ name: 'portal-user-profile', params: { id: rival.user_id } }"
          >
            {{ rival.display_name }}
          </router-link>
        </template>
        <template #n>{{ rival.months_apart }}</template>
        <template #all>{{ rival.months_together }}</template>
      </i18n-t>
      <template v-else>
        {{ $t(`portal.wrapped.scenes.rival.${gone ? 'gone' : failed ? 'failed' : 'hint'}`) }}
      </template>
    </p>

    <!-- What it shows is said above and below. -->
    <div
      ref="duel"
      aria-hidden="true"
      class="sv yst-rise"
      :class="{ 'sv--flying': flying, 'sv--met': met }"
    >
      <div class="sv-one sv-one--me">
        <AvatarFrame
          :src="largePicture(profile?.avatar_url)"
          :name="profile?.display_name || ''"
          :tier="profile?.tier"
          :effect="profile?.avatar_effect"
        />
      </div>
      <span class="sv-versus">VS</span>
      <div class="sv-one sv-one--them">
        <AvatarFrame
          v-if="rival"
          :src="largePicture(rival.avatar_url)"
          :name="rival.display_name"
          :tier="rival.tier"
          :effect="rival.avatar_effect"
        />
        <span v-else class="sv-unknown">?</span>
      </div>
    </div>

    <button
      v-if="!rival && !gone"
      type="button"
      class="sv-reveal yst-rise"
      :style="{ '--i': 3 }"
      :disabled="asking"
      @click="ask"
    >
      {{ $t(`portal.wrapped.scenes.rival.${failed ? 'retry' : 'reveal'}`) }}
    </button>
    <table v-else-if="met" class="sv-score yst-glass yst-rise">
      <caption class="sr-only">
        {{ title }}
      </caption>
      <tbody>
        <tr v-for="row in rows" :key="row.key">
          <td>{{ localizedNumber(row.mine) }}</td>
          <th scope="row">
            <span class="sv-share" :style="{ '--mine': row.share }" aria-hidden="true" />
            {{ $t(`portal.wrapped.scenes.rival.duel.${row.key}`) }}
          </th>
          <td>{{ localizedNumber(row.theirs) }}</td>
        </tr>
      </tbody>
    </table>
  </SceneFrame>
</template>

<script setup>
import { computed, inject, onBeforeUnmount, ref, watch } from 'vue'
// Named as the template writes it: the page carries no translation component of its own.
import { I18nT } from 'vue-i18n'
import AvatarFrame from '@/components/portal/common/AvatarFrame.vue'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { localizedNumber } from '@/utils/localizedNumber'
import { largePicture } from '@/utils/portal/largePicture'
import '@/assets/styles/portal/year-rival.css'

// As in the flight below: when the two meet, and when it is over.
const CLASH_MS = 1290
const LANDED_MS = 2250

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { profile } = usePortalAuth()
const { calm, burst, rival: asked } = inject(YEAR_STAGE)
const { rival, asking, gone, failed, reveal } = asked

const duel = ref(null)
const flying = ref(false)
// Already revealed on an earlier visit of the scene: they are found side by side.
const met = ref(!!rival.value)
const rows = computed(() =>
  Object.entries(rival.value.duel).map(([key, [mine, theirs]]) => ({
    key,
    mine,
    theirs,
    share: mine + theirs ? mine / (mine + theirs) : 0.5,
  })),
)

// Asked for, then left the scene and came back before the answer: no flight to wait for.
let askedHere = false
watch(rival, () => (met.value ||= !askedHere))

let timers = []
async function ask() {
  askedHere = true
  // Gone to another scene meanwhile: they are there on the way back.
  if (!(await reveal(props.review.year)) || !duel.value) return
  if (calm.value) return (met.value = true)
  flying.value = true
  timers = [
    setTimeout(() => {
      const box = duel.value.getBoundingClientRect()
      burst(110, box.left + box.width / 2, box.top + box.height / 2)
    }, CLASH_MS),
    setTimeout(() => {
      flying.value = false
      met.value = true
    }, LANDED_MS),
  ]
}
onBeforeUnmount(() => timers.forEach(clearTimeout))
</script>
