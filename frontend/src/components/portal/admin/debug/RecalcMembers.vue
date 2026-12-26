<template>
  <div v-if="rows.length" class="rms">
    <h4 class="rms-title">{{ $t('portal.admin.debug.recalc.membersTitle') }}</h4>
    <div class="pt-debug-ach-filter">
      <input
        v-model="query"
        type="search"
        class="pt-debug-input"
        :placeholder="$t('portal.admin.debug.recalc.memberSearch')"
        :aria-label="$t('portal.admin.debug.recalc.memberSearch')"
      />
      <select
        v-model="filter"
        class="pt-debug-select mk-select-chevron"
        :aria-label="$t('portal.admin.debug.recalc.memberFilter')"
      >
        <option v-for="id in RECALC_FILTER" :key="id" :value="id">
          {{ $t(`portal.admin.debug.recalc.filter.${id}`) }}
        </option>
      </select>
    </div>
    <p class="pt-debug-sub" role="status">
      {{
        $t(
          'portal.admin.debug.recalc.membersFound',
          { n: localizedNumber(found.length) },
          found.length,
        )
      }}
    </p>
    <ul ref="listRef" class="rms-list">
      <RecalcMember
        v-for="row in shown"
        :key="row.user_id"
        :row="row"
        :trophies="trophies"
        :revealed="revealed"
        :is-kept="isKept"
        @reveal="id => $emit('reveal', id)"
        @keep="(trophyId, isLeft) => $emit('keep', row.user_id, trophyId, isLeft)"
      />
    </ul>
    <button v-if="left" type="button" class="pt-debug-btn rms-more" @click="showMore">
      {{ $t('portal.admin.debug.recalc.showMore', { n: localizedNumber(left) }, left) }}
    </button>
  </div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import RecalcMember from '@/components/portal/admin/debug/RecalcMember.vue'
import { searched } from '@/composables/portal/useTrophyCatalogue'
import { RECALC_FILTER } from '@/constants/fullRecalc'
import { DEFAULT_PAGE_SIZE } from '@/constants/pagination'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** What the simulation says of each member there is something to say of. */
  rows: { type: Array, required: true },
  trophies: { type: Array, required: true },
  revealed: { type: Set, required: true },
  /** Whether the administrator leaves a trophy to a member: `(userId, trophyId)`. */
  isKept: { type: Function, required: true },
})
defineEmits(['reveal', 'keep'])

const query = ref('')
const filter = ref(RECALC_FILTER.ALL)
const room = ref(DEFAULT_PAGE_SIZE)

const isAskedFor = {
  [RECALC_FILTER.ALL]: () => true,
  [RECALC_FILTER.TAKEN]: row => row.taken.length > 0,
  [RECALC_FILTER.DOWN]: row => row.level_after < row.level,
}
const found = computed(() => {
  const wanted = searched(query.value)
  return props.rows.filter(
    row =>
      isAskedFor[filter.value](row) &&
      [row.display_name, row.username].some(name => searched(name ?? '').includes(wanted)),
  )
})
const shown = computed(() => found.value.slice(0, room.value))
const left = computed(() => Math.min(DEFAULT_PAGE_SIZE, found.value.length - shown.value.length))

watch([query, filter, () => props.rows], () => {
  room.value = DEFAULT_PAGE_SIZE
})

const listRef = ref(null)
// The button moves down, or goes: whoever uses the keyboard goes on from the first one it brought.
async function showMore() {
  const first = shown.value.length
  room.value += DEFAULT_PAGE_SIZE
  await nextTick()
  listRef.value.children[first].querySelector('button').focus()
}
</script>

<style scoped>
.rms {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.rms-title {
  margin: 0;
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  color: var(--text-primary);
}
.rms-list {
  margin: 0;
  padding: 0;
  list-style: none;
  border-block: var(--border-width-thin) solid var(--border);
}
.rms-more {
  align-self: center;
}
</style>
