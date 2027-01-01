<template>
  <div class="pt-debug-panel">
    <section class="pt-debug-card">
      <h3 class="pt-debug-title">{{ $t('portal.admin.debug.userPicker') }}</h3>
      <p class="pt-debug-sub">{{ $t('portal.admin.debug.userPickerHint') }}</p>
      <MemberSelect
        v-model="userId"
        :users="users"
        :label="$t('portal.admin.debug.userPicker')"
        required
      />
      <p v-if="!user" class="pt-debug-warn">{{ $t('portal.admin.debug.noUserSelected') }}</p>
      <DebugLoadFailed v-else-if="memberFailed" @retry="$emit('retry')" />
      <p v-else-if="!member" class="pt-debug-sub">{{ $t('common.loading') }}</p>
      <MemberSummary v-else :user="user" :member="member" />
    </section>

    <div class="pt-debug-pair">
      <section
        ref="xpCard"
        class="pt-debug-card"
        :class="{ 'pt-debug-card--disabled': !ready }"
        tabindex="-1"
      >
        <h3 class="pt-debug-title">{{ $t('portal.admin.debug.xpSection') }}</h3>
        <p class="pt-debug-sub">{{ $t('portal.admin.debug.xpHint') }}</p>
        <div class="pt-debug-row">
          <input
            v-model.number="xpAmount"
            type="number"
            class="pt-debug-input"
            :min="-MAX_XP_CHANGE"
            :max="MAX_XP_CHANGE"
            :placeholder="$t('portal.admin.debug.xpAmount')"
            :aria-label="$t('portal.admin.debug.xpAmount')"
            :disabled="!ready"
          />
          <input
            v-model="xpNote"
            type="text"
            class="pt-debug-input"
            :placeholder="$t('portal.admin.debug.xpNote')"
            :aria-label="$t('portal.admin.debug.xpNote')"
            maxlength="120"
            :disabled="!ready"
          />
          <button
            type="button"
            class="pt-debug-btn pt-debug-btn--primary"
            :disabled="!ready || isBusy || memberReading || !xpInRange"
            @click="applyXp"
          >
            {{ $t('portal.admin.debug.xpApply') }}
          </button>
        </div>
      </section>

      <section
        ref="levelCard"
        class="pt-debug-card"
        :class="{ 'pt-debug-card--disabled': !ready }"
        tabindex="-1"
      >
        <h3 class="pt-debug-title">{{ $t('portal.admin.debug.levelSection') }}</h3>
        <p class="pt-debug-sub">{{ $t('portal.admin.debug.levelHint') }}</p>
        <div class="pt-debug-row">
          <input
            v-model.number="levelTarget"
            type="number"
            class="pt-debug-input"
            :min="MIN_LEVEL"
            :max="MAX_LEVEL"
            :placeholder="$t('portal.admin.debug.levelTarget')"
            :aria-label="$t('portal.admin.debug.levelTarget')"
            :disabled="!ready"
          />
          <button
            type="button"
            class="pt-debug-btn pt-debug-btn--primary"
            :disabled="!ready || isBusy || memberReading || !levelInRange"
            @click="applyLevel"
          >
            {{ $t('portal.admin.debug.levelApply') }}
          </button>
        </div>
      </section>
    </div>

    <section class="pt-debug-card" :class="{ 'pt-debug-card--disabled': !ready }">
      <h3 class="pt-debug-title">{{ $t('portal.admin.debug.achievementSection') }}</h3>
      <p class="pt-debug-sub">{{ $t('portal.admin.debug.achievementHint') }}</p>
      <MemberTrophies
        :trophies="trophies"
        :standings="standings"
        :revealed="revealed"
        :disabled="!ready || isBusy || memberReading"
        :acted-on="actedOn"
        @give="giveTrophy"
        @take="takeTrophy"
      />
    </section>
  </div>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'

import DebugLoadFailed from '@/components/portal/admin/debug/DebugLoadFailed.vue'
import MemberSelect from '@/components/portal/admin/debug/MemberSelect.vue'
import MemberSummary from '@/components/portal/admin/debug/MemberSummary.vue'
import MemberTrophies from '@/components/portal/admin/debug/MemberTrophies.vue'
import { useMemberActions } from '@/composables/portal/useMemberActions'
import { MAX_XP_CHANGE } from '@/constants/adminDebug'
import { MAX_LEVEL, MIN_LEVEL } from '@/constants/portal'
import { isFocusLost } from '@/utils/lostFocus'

const props = defineProps({
  users: { type: Array, required: true },
  trophies: { type: Array, required: true },
  /** The XP and the level of the member chosen; null without one, or while it is read. */
  member: { type: Object, default: null },
  memberFailed: { type: Boolean, default: false },
  /** Read again after an action: a question asked now would tell the former numbers. */
  memberReading: { type: Boolean, default: false },
  /** How far they are on each trophy, by its id. */
  standings: { type: Map, default: null },
  revealed: { type: Set, required: true },
})
const userId = defineModel('userId', { type: Number, default: null })
// `changed`: something of the member may have, the page reads everything again.
const emit = defineEmits(['changed', 'retry'])

const user = computed(() => props.users.find(one => one.user_id === userId.value))
const ready = computed(() => Boolean(user.value && props.member))

const { isBusy, actedOn, grantXp, setLevel, giveTrophy, takeTrophy } = useMemberActions(
  () => user.value,
  () => props.member,
  () => emit('changed'),
)

const xpAmount = ref(null)
const xpNote = ref('')
const levelTarget = ref(null)

// min/max only bound the arrows: a typed value outside the server's bounds stays unsent.
const within = (value, least, most) => Number.isInteger(value) && value >= least && value <= most
const xpInRange = computed(
  () => within(xpAmount.value, -MAX_XP_CHANGE, MAX_XP_CHANGE) && xpAmount.value !== 0,
)
const levelInRange = computed(() => within(levelTarget.value, MIN_LEVEL, MAX_LEVEL))

const xpCard = ref(null)
const levelCard = ref(null)
// The button pressed goes off, and the focus with it: its card keeps the place of the keyboard.
async function stayIn(card) {
  await nextTick()
  if (isFocusLost()) card.value.focus({ preventScroll: true })
}

async function applyXp() {
  if (await grantXp(xpAmount.value, xpNote.value.trim())) {
    xpAmount.value = null
    xpNote.value = ''
  }
  stayIn(xpCard)
}

async function applyLevel() {
  if (await setLevel(levelTarget.value)) levelTarget.value = null
  stayIn(levelCard)
}
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
