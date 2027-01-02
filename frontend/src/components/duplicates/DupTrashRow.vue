<template>
  <li class="trash-row">
    <div class="trash-info">
      <div class="trash-title">{{ title || $t('common.unknown') }}</div>
      <div v-if="place !== title" class="trash-file">{{ place }}</div>
      <div class="trash-state" :class="{ 'trash-state-warn': warning }">
        <TriangleAlert v-if="warning" class="ic-sm" />
        {{ warning || $t('duplicates.trash.left', { n: entry.left }, entry.left) }}
      </div>
    </div>
    <div class="trash-meta">
      <span v-if="!isMissing" class="hist-size">{{ formatBytes(entry.size) }}</span>
      <span class="hist-date">{{ entry.at ? fmtDate(entry.at * 1000) : '' }}</span>
    </div>
    <div class="trash-acts">
      <button
        v-if="canReturn"
        class="doub-btn doub-btn-primary"
        :disabled="busy"
        :aria-label="named('restoreNamed')"
        @click="emit('restore')"
      >
        <Undo2 class="ic" />
        {{ $t('duplicates.trash.restore') }}
      </button>
      <button
        class="doub-btn doub-btn-danger"
        :disabled="busy"
        :aria-label="named(isMissing ? 'forgetNamed' : 'deleteNamed')"
        @click="emit('delete')"
      >
        {{ $t(`duplicates.trash.${isMissing ? 'forget' : 'deleteNow'}`) }}
      </button>
    </div>
  </li>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { TriangleAlert, Undo2 } from 'lucide-vue-next'
import { TRASH_STATE } from '@/constants/duplicateTrash'
import { formatBytes } from '@/utils/bytes'
import { fmtDate } from '@/utils/duplicates'

const props = defineProps({
  entry: { type: Object, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['restore', 'delete'])
const { t } = useI18n()

const isMissing = computed(() => props.entry.state === TRASH_STATE.MISSING)
const canReturn = computed(() => !isMissing.value && props.entry.state !== TRASH_STATE.LEAVING)
const title = computed(() => props.entry.title || props.entry.name)
const place = computed(() =>
  [props.entry.folder, props.entry.name].filter(part => part && part !== '.').join('/'),
)
const named = key => t(`duplicates.trash.${key}`, { title: title.value })

// Why it does not simply wait for its day.
const warning = computed(() => {
  const { state, replaced } = props.entry
  const said = key => t(`duplicates.trash.states.${key}`)
  if (state === TRASH_STATE.LEAVING && replaced === false) return said('leavingLast')
  if (state !== TRASH_STATE.HERE) return said(state)
  // null: a disk says nothing, and the version kept may be there.
  if (replaced === null) return said('unsure')
  return replaced ? '' : said('last')
})
</script>
