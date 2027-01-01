<template>
  <div class="pt-calendar">
    <div class="pt-cal-header">
      <h2>{{ $t('portal.calendar.title') }}</h2>
      <div class="pt-cal-nav">
        <button @click="prevMonth">‹</button>
        <span>{{ monthLabel }}</span>
        <button @click="nextMonth">›</button>
      </div>
    </div>

    <div class="pt-cal-grid">
      <div v-for="day in ['L', 'M', 'M', 'J', 'V', 'S', 'D']" :key="day" class="pt-cal-day-header">
        {{ day }}
      </div>
      <div
        v-for="cell in calendarCells"
        :key="cell.key"
        class="pt-cal-cell"
        :class="{ 'pt-cal-today': cell.isToday, 'pt-cal-empty': !cell.day }"
      >
        <span v-if="cell.day" class="pt-cal-num">{{ cell.day }}</span>
        <div
          v-for="item in cell.items"
          :key="item.id"
          class="pt-cal-item"
          @click="$emit('select', item)"
        >
          <img
            v-if="item.poster_url"
            :src="item.poster_url"
            :alt="item.title"
            class="pt-cal-poster"
            loading="lazy"
          />
          <span class="pt-cal-item-title">{{ item.title }}</span>
        </div>
      </div>
    </div>

    <h3 class="pt-section-title">{{ $t('portal.calendar.reminders') }}</h3>
    <FollowedTitles class="pt-cal-followed" :media-type="MEDIA_TYPE.MOVIE" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useApi } from '@/composables/useApi'
import FollowedTitles from '@/components/portal/follows/FollowedTitles.vue'
import { MEDIA_TYPE } from '@/constants/media'
import { localizedDate } from '@/utils/datetime'

defineEmits(['select'])

const { apiGet } = useApi()

const currentMonth = ref(new Date())
const upcomingItems = ref([])

const monthLabel = computed(() => {
  const d = currentMonth.value
  return localizedDate(d, { month: 'long', year: 'numeric' })
})

const calendarCells = computed(() => {
  const d = currentMonth.value
  const year = d.getFullYear()
  const month = d.getMonth()
  const firstDay = (new Date(year, month, 1).getDay() + 6) % 7
  const daysInMonth = new Date(year, month + 1, 0).getDate()
  const today = new Date()
  const cells = []

  for (let i = 0; i < firstDay; i++) {
    cells.push({ key: `e${i}`, day: null, items: [], isToday: false })
  }
  for (let day = 1; day <= daysInMonth; day++) {
    const dateStr = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
    const items = upcomingItems.value.filter(item => item.release_date?.startsWith(dateStr))
    const isToday =
      today.getFullYear() === year && today.getMonth() === month && today.getDate() === day
    cells.push({ key: `d${day}`, day, items, isToday })
  }
  return cells
})

function prevMonth() {
  const d = new Date(currentMonth.value)
  d.setMonth(d.getMonth() - 1)
  currentMonth.value = d
}
function nextMonth() {
  const d = new Date(currentMonth.value)
  d.setMonth(d.getMonth() + 1)
  currentMonth.value = d
}

onMounted(async () => {
  const res = await apiGet('/api/portal/catalog/upcoming').catch(() => null)
  if (res) {
    upcomingItems.value = (res.items || []).map(item => ({
      ...item,
      release_date: item.year ? `${item.year}-01-01` : null,
    }))
  }
})
</script>

<style scoped>
.pt-calendar {
  width: min(100%, 900px);
  margin: 0 auto;
  padding: 1.5rem;
}
.pt-cal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 1rem;
}
.pt-cal-header h2 {
  font-size: var(--portal-text-xl);
  font-weight: var(--portal-font-bold);
  color: var(--text-primary);
}
.pt-cal-nav {
  display: flex;
  align-items: center;
  gap: 1rem;
}
.pt-cal-nav button {
  background: none;
  border: none;
  color: var(--portal-accent-light);
  font-size: var(--portal-text-xl);
  cursor: pointer;
}
.pt-cal-nav span {
  font-weight: var(--portal-font-medium);
  color: var(--text-primary);
  min-width: 150px;
  text-align: center;
}
.pt-cal-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 1px;
  background: var(--border);
  border-radius: var(--radius-card);
  overflow: hidden;
  margin-bottom: 2rem;
}
.pt-cal-day-header {
  background: var(--bg-tertiary);
  padding: 0.5rem;
  text-align: center;
  font-size: var(--portal-text-xs);
  font-weight: var(--portal-font-bold);
  color: var(--text-muted);
}
.pt-cal-cell {
  background: var(--bg-secondary);
  min-height: 80px;
  padding: 0.3rem;
}
.pt-cal-empty {
  background: var(--portal-bg-primary);
}
.pt-cal-today {
  outline: 2px solid var(--portal-accent);
  outline-offset: -2px;
}
.pt-cal-num {
  font-size: var(--portal-text-xs);
  font-weight: var(--portal-font-medium);
  color: var(--text-muted);
}
.pt-cal-item {
  display: flex;
  align-items: center;
  gap: 0.25rem;
  cursor: pointer;
  margin-top: 0.2rem;
}
.pt-cal-poster {
  width: 20px;
  height: 30px;
  border-radius: 2px;
  object-fit: cover;
}
.pt-cal-item-title {
  font-size: var(--portal-text-3xs);
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pt-section-title {
  font-size: var(--portal-text-md);
  font-weight: var(--portal-font-bold);
  color: var(--text-primary);
  margin-bottom: 0.75rem;
}
/* Scrolled to the end, its last button clears the bar of a phone and the FAB of the page. */
.pt-cal-followed {
  margin-bottom: calc(var(--portal-bottom-nav-space) + var(--portal-fab-space));
}
</style>
