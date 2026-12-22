<template>
  <Teleport to="body">
    <transition name="atl-fade">
      <div
        v-if="open"
        class="atl-overlay mk-modal-sheet"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        @click.self="close"
      >
        <div ref="panelRef" class="atl-panel mk-modal-sheet-panel ru-import-panel" tabindex="-1">
          <div class="atl-header">
            <h2 :id="titleId" class="atl-title">
              {{ $t('requestsAdmin.users.embyChanges.title') }}
            </h2>
            <button
              ref="closeBtnRef"
              class="atl-close"
              type="button"
              :aria-label="$t('common.close')"
              @click="close"
            >
              <X :size="14" />
            </button>
          </div>
          <p class="ru-import-sub">{{ $t('requestsAdmin.users.embyChanges.intro') }}</p>
          <p class="ru-import-sub">{{ $t('requestsAdmin.users.embyChanges.effect') }}</p>

          <div class="atl-body">
            <ul class="ru-import-list">
              <li v-for="change in changes" :key="change.profile_id" class="ru-import-row">
                <label>
                  <input
                    v-model="chosen"
                    type="checkbox"
                    :value="change.profile_id"
                    :disabled="change.holder?.live"
                  />
                  <div class="ru-import-info">
                    <span class="ru-import-name">{{ change.username }}</span>
                    <span v-for="line in describe(change)" :key="line" class="ru-import-meta">
                      {{ line }}
                    </span>
                  </div>
                </label>
              </li>
            </ul>
          </div>

          <footer class="ru-import-footer">
            <button type="button" class="ru-btn ru-btn--ghost" @click="close">
              {{ $t('common.cancel') }}
            </button>
            <button
              type="button"
              class="ru-btn ru-btn--primary"
              :disabled="busy || !chosen.length"
              @click="apply"
            >
              {{ $t('requestsAdmin.users.embyChanges.apply', { count: chosen.length }) }}
            </button>
          </footer>
        </div>
      </div>
    </transition>
  </Teleport>
</template>

<script setup>
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'
import { useFocusTrap } from '@/composables/useFocusTrap'
import '@/assets/styles/portal/admin-users-modals.css'

const props = defineProps({
  changes: { type: Array, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'apply'])

const { t } = useI18n()
const titleId = useId()
const chosen = ref([])
const panelRef = ref(null)
const closeBtnRef = ref(null)
const open = computed(() => props.changes.length > 0)

// Ticked from the start only when nothing speaks against it: the former Emby account is gone
// and nobody else holds the new one.
watch(
  () => props.changes,
  changes => {
    chosen.value = changes.filter(c => c.gone && !c.holder).map(c => c.profile_id)
  },
  { immediate: true },
)

/** Today's link, then who holds the Emby account that bears the member's name. */
function describe({ gone, linked_to: linkedTo, emby_username: emby, holder }) {
  const text = (key, params) => t(`requestsAdmin.users.embyChanges.${key}`, params)
  const lines = [linkedTo ? text('linkedTo', { emby: linkedTo }) : text(gone ? 'gone' : 'none')]
  if (holder) lines.push(text(holder.live ? 'held' : 'releases', { emby, name: holder.username }))
  return lines
}

function apply() {
  emit(
    'apply',
    props.changes
      .filter(c => chosen.value.includes(c.profile_id))
      .map(({ profile_id, emby_user_id }) => ({ profile_id, emby_user_id })),
  )
}

function close() {
  if (props.busy) return
  emit('close')
}

useFocusTrap({
  active: open,
  containerRef: panelRef,
  initialFocusRef: closeBtnRef,
  onEscape: close,
})
</script>
