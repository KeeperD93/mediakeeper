<template>
  <li class="amr-row">
    <img v-if="mark.poster_url" class="amr-poster" :src="mark.poster_url" alt="" loading="lazy" />
    <div v-else class="amr-poster amr-poster--none">
      <Film :size="24" aria-hidden="true" />
    </div>

    <div class="amr-info">
      <a
        class="amr-title mk-touch-mobile"
        :href="tmdbWebUrl(mark.media_type, mark.tmdb_id, locale)"
        target="_blank"
        rel="noopener noreferrer"
      >
        <span>
          {{ mark.title }}
          <span v-if="mark.year" class="amr-year">({{ mark.year }})</span>
        </span>
        <ExternalLink
          class="amr-title-icon"
          :size="14"
          :aria-label="t('portal.admin.adultMarks.openTmdb')"
        />
      </a>
      <div class="amr-pills">
        <span class="amr-pill amr-pill--type">
          {{ isTv(mark) ? t('portal.type.tv') : t('portal.type.movie') }}
        </span>
        <span v-if="mark.requested" class="amr-pill amr-pill--requested">
          {{ t('portal.admin.adultMarks.requested') }}
        </span>
      </div>
      <p class="amr-who">{{ who('reportedBy', reporters, mark.created_at) }}</p>
      <p v-if="mark.reviewed_at" class="amr-who">
        {{ who(isConfirmed ? 'confirmedBy' : 'rejectedBy', mark.reviewer, mark.reviewed_at) }}
      </p>
    </div>

    <div class="amr-actions">
      <MkButton
        v-for="action in actions"
        :key="action.status"
        :variant="action.variant"
        :icon="action.icon"
        class="amr-btn mk-touch-mobile"
        :disabled="busy"
        :aria-label="
          t('portal.admin.adultMarks.actionOn', { action: action.label, title: mark.title })
        "
        @click="onDecide($event, action.status)"
      >
        {{ action.label }}
      </MkButton>
    </div>
  </li>
</template>

<script setup>
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ExternalLink, Film } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { ADULT_MARK_STATUS } from '@/constants/adultMarks'
import { isTv } from '@/constants/media'
import { localizedDate } from '@/utils/datetime'
import { tmdbWebUrl } from '@/utils/tmdb'

const props = defineProps({
  mark: { type: Object, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['decide'])

const { t, locale } = useI18n()

const isConfirmed = computed(() => props.mark.status === ADULT_MARK_STATUS.CONFIRMED)
const isRejected = computed(() => props.mark.status === ADULT_MARK_STATUS.REJECTED)

const actions = computed(() => {
  const label = key => t(`portal.admin.adultMarks.${key}`)
  const confirm = {
    status: ADULT_MARK_STATUS.CONFIRMED,
    variant: 'success',
    icon: 'check',
    label: label(isRejected.value ? 'confirmAnyway' : 'confirm'),
  }
  const reject = {
    status: ADULT_MARK_STATUS.REJECTED,
    variant: 'ghost',
    icon: 'x',
    label: label(isConfirmed.value ? 'undo' : 'reject'),
  }
  if (isConfirmed.value) return [reject]
  return isRejected.value ? [confirm] : [confirm, reject]
})

// Disabled while the server answers, the button loses the focus: a refusal gives it
// back. A row that is gone hands it over to its neighbour (AdminAdultMarks).
let pressed = null
function onDecide(event, status) {
  pressed = event.currentTarget
  emit('decide', status)
}
watch(
  () => props.busy,
  busy => {
    if (!busy && document.activeElement === document.body) pressed?.focus()
  },
  { flush: 'post' },
)

const reporters = computed(() => new Intl.ListFormat(locale.value).format(props.mark.reporters))

// No name left: the account was erased, the title and the decision were not.
const who = (key, name, iso) =>
  t(`portal.admin.adultMarks.${key}`, {
    name: name || t('portal.admin.adultMarks.deletedAccount'),
    date: localizedDate(new Date(iso)),
  })
</script>

<style scoped>
.amr-row {
  display: grid;
  grid-template-columns: 70px minmax(0, 1fr);
  gap: var(--space-3);
  align-items: center;
  padding: var(--space-3);
  background: var(--bg-secondary);
  border: var(--border-width-thin) solid var(--border);
  border-radius: var(--radius-card);
}
.amr-poster {
  width: 70px;
  aspect-ratio: var(--aspect-poster);
  object-fit: cover;
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}
.amr-poster--none {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-faint);
}
.amr-info {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}
.amr-title {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  align-self: flex-start;
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  color: var(--text-primary);
  overflow-wrap: anywhere;
}
.amr-title:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
@media (hover: hover) {
  .amr-title:hover {
    color: var(--accent-300);
  }
}
.amr-title-icon {
  flex-shrink: 0;
  color: var(--text-faint);
}
.amr-year {
  font-weight: var(--font-regular);
  color: var(--text-muted);
}
.amr-pills {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.amr-pill {
  padding: 2px 8px;
  font-size: var(--text-2xs);
  font-weight: var(--font-bold);
  letter-spacing: var(--tracking-wide);
  border: var(--border-width) solid transparent;
  border-radius: var(--radius-input);
}
.amr-pill--type {
  color: var(--accent-300);
  background: rgb(var(--accent-rgb), 0.15);
  border-color: rgb(var(--accent-rgb), 0.3);
}
.amr-pill--requested {
  color: var(--color-warning);
  background: rgb(var(--color-warning-rgb), 0.15);
  border-color: rgb(var(--color-warning-rgb), 0.3);
}
.amr-who {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.amr-actions {
  grid-column: 1 / -1;
  display: flex;
  gap: var(--space-2);
}
.amr-btn {
  flex: 1;
}
@media (min-width: 768px) {
  .amr-row {
    grid-template-columns: 70px minmax(0, 1fr) auto;
    gap: var(--space-4);
  }
  .amr-actions {
    grid-column: auto;
  }
}
</style>
