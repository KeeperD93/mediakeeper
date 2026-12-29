<template>
  <Teleport to="body">
    <div v-if="modelValue" class="ta-overlay">
      <div
        ref="panelRef"
        class="ta-panel"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        tabindex="-1"
      >
        <!-- Header: global progress -->
        <div class="ta-header">
          <div class="ta-header-left">
            <h2 :id="titleId" class="ta-title">{{ $t('portal.profile.trophies') }}</h2>
            <div class="ta-progress-wrap">
              <div class="ta-progress-bar">
                <div class="ta-progress-fill" :style="{ width: globalProgressPct + '%' }" />
              </div>
              <div class="ta-progress-text">
                <strong>{{ unlockedCount }}</strong>
                / {{ totalCount }}
                <span class="ta-progress-pct">({{ globalProgressPct }}%)</span>
              </div>
            </div>
          </div>
          <button class="ta-close" :aria-label="$t('common.close')" @click="close">&times;</button>
        </div>

        <div class="ta-body">
          <!-- Sidebar: categories -->
          <div class="ta-sidebar">
            <div class="ta-search">
              <Search class="ta-search-icon" :size="14" />
              <input
                v-model="searchQuery"
                type="text"
                class="ta-search-input"
                :placeholder="$t('common.search')"
                :aria-label="$t('common.search')"
              />
              <button
                v-if="searchQuery"
                class="ta-search-clear"
                :aria-label="$t('common.clear')"
                @click="searchQuery = ''"
              >
                ×
              </button>
            </div>
            <button
              class="ta-reward-chip"
              :class="{ 'ta-reward-chip--active': rewardFilterOnly }"
              :title="$t('portal.profile.rewardFilterHint')"
              :aria-pressed="rewardFilterOnly"
              @click="rewardFilterOnly = !rewardFilterOnly"
            >
              <Gift :size="12" />
              <span>{{ $t('portal.profile.rewardFilter') }}</span>
            </button>
            <button
              v-for="cat in categoriesWithStats"
              :key="cat.id"
              type="button"
              class="ta-cat"
              :class="{ 'ta-cat--active': selectedCategory === cat.id }"
              :aria-pressed="selectedCategory === cat.id"
              @click="$emit('update:selectedCategory', cat.id)"
            >
              <component :is="cat.icon" :size="18" class="ta-cat-icon" />
              <span class="ta-cat-info">
                <span class="ta-cat-name">
                  {{ $t(`portal.profile.trophyCategories.${cat.id}`) }}
                </span>
                <span class="ta-cat-count">{{ cat.unlocked }} / {{ cat.total }}</span>
              </span>
              <span class="ta-cat-bar">
                <span
                  class="ta-cat-bar-fill"
                  :style="{
                    width:
                      cat.total > 0 ? Math.round((100 * cat.unlocked) / cat.total) + '%' : '0%',
                  }"
                />
              </span>
            </button>
          </div>

          <!-- Main: trophy list for selected category -->
          <div class="ta-main">
            <TrophyRow
              v-for="ach in searchedTrophies"
              :key="ach.id"
              :ach="ach"
              :description="trophyDesc(ach)"
              :icon="iconMap[ach.icon] || HelpCircle"
              :focused="focusedId === ach.id"
              :expanded="expandedId === ach.id"
              :pinned="pinnedIds.includes(ach.id)"
              :pins-full="pinnedIds.length >= 5"
              @toggle="toggleExpand(ach)"
              @toggle-pin="$emit('toggle-pin', ach)"
            />

            <div v-if="searchedTrophies.length === 0" class="ta-empty">
              {{ $t('portal.profile.noTrophiesInCategory') }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, computed, watch, nextTick, toRef, useId } from 'vue'
import { HelpCircle, Gift, Search } from 'lucide-vue-next'
import { useI18n } from 'vue-i18n'
import TrophyRow from '@/components/portal/profile/TrophyRow.vue'
import { TROPHY_STATUS } from '@/constants/achievements'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { usePrefersReducedMotion } from '@/composables/usePrefersReducedMotion'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  categoriesWithStats: { type: Array, required: true },
  filteredTrophies: { type: Array, required: true },
  selectedCategory: { type: String, default: 'all' },
  unlockedCount: { type: Number, default: 0 },
  totalCount: { type: Number, default: 0 },
  globalProgressPct: { type: Number, default: 0 },
  iconMap: { type: Object, required: true },
  focusTrophyId: { type: [String, Number], default: null },
  pinnedIds: { type: Array, default: () => [] },
})

const emit = defineEmits(['update:modelValue', 'update:selectedCategory', 'toggle-pin'])

const titleId = useId()
const panelRef = ref(null)
function close() {
  emit('update:modelValue', false)
}
useFocusTrap({ active: toRef(props, 'modelValue'), containerRef: panelRef, onEscape: close })

const reducedMotion = usePrefersReducedMotion()
const focusedId = ref(null)
const expandedId = ref(null)
function toggleExpand(ach) {
  expandedId.value = expandedId.value === ach.id ? null : ach.id
}

watch(
  () => [props.modelValue, props.focusTrophyId, props.selectedCategory],
  async ([open, fid]) => {
    if (!open || !fid) {
      focusedId.value = null
      return
    }
    await nextTick()
    const el = document.querySelector(`[data-trophy-id="${fid}"]`)
    if (el) {
      el.scrollIntoView({ behavior: reducedMotion.value ? 'auto' : 'smooth', block: 'center' })
      focusedId.value = fid
      setTimeout(() => {
        if (focusedId.value === fid) focusedId.value = null
      }, 2200)
    }
  },
  { immediate: true },
)

const { t, te } = useI18n()
function trophyDesc(ach) {
  const key = ach.description_key
  if (!key) return ''
  return te(key) ? t(key) : ''
}

const searchQuery = ref('')
const rewardFilterOnly = ref(false)
// Closed, the wall forgets them: they could hide the trophy it opens on next.
watch(
  () => props.modelValue,
  open => {
    if (open) return
    searchQuery.value = ''
    rewardFilterOnly.value = false
  },
)
const searchedTrophies = computed(() => {
  let list = props.filteredTrophies || []
  if (rewardFilterOnly.value) list = list.filter(ach => !!ach.title_reward)
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(ach => {
    const name = ach.name_key && te(ach.name_key) ? t(ach.name_key).toLowerCase() : ''
    // An unearned secret is searchable by name only: its other texts hint at how to earn it.
    if (ach.status === TROPHY_STATUS.SECRET) return name.includes(q)
    const desc = trophyDesc(ach).toLowerCase()
    const titleReward =
      ach.title_reward && te(ach.title_reward) ? t(ach.title_reward).toLowerCase() : ''
    return name.includes(q) || desc.includes(q) || titleReward.includes(q)
  })
})
</script>

<style>
@import url('@/assets/styles/portal/trophy-overlay.css');
</style>
