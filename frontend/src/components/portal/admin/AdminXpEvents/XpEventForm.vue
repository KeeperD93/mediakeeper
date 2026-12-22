<template>
  <Teleport to="body">
    <div class="pt-popup-overlay pt-admin-popup" @click.self="close">
      <div
        ref="panelRef"
        class="pt-popup"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="`${uid}-title`"
        tabindex="-1"
      >
        <div class="pt-popup-header">
          <h2 :id="`${uid}-title`">
            {{
              isEdit
                ? $t('portal.admin.xpEvents.editTitle')
                : $t('portal.admin.xpEvents.createTitle')
            }}
          </h2>
          <button
            class="pt-popup-close"
            type="button"
            :aria-label="$t('common.close')"
            :disabled="busy"
            @click="close"
          >
            <X :size="14" />
          </button>
        </div>
        <div class="pt-popup-body">
          <label class="pt-field-label" :for="`${uid}-name`">
            {{ $t('portal.admin.xpEvents.name') }}
          </label>
          <input
            :id="`${uid}-name`"
            v-model="form.name"
            class="pt-input"
            maxlength="100"
            :placeholder="$t('portal.admin.xpEvents.namePlaceholder')"
          />

          <label class="pt-field-label" :for="`${uid}-description`">
            {{ $t('portal.admin.xpEvents.description') }}
          </label>
          <textarea
            :id="`${uid}-description`"
            v-model="form.description"
            class="pt-input"
            rows="2"
            maxlength="500"
          />

          <div class="pt-row-2">
            <div>
              <label class="pt-field-label" :for="`${uid}-multiplier`">
                {{ $t('portal.admin.xpEvents.multiplier') }}
              </label>
              <input
                :id="`${uid}-multiplier`"
                v-model.number="form.multiplier"
                type="number"
                step="0.5"
                min="0.5"
                max="20"
                class="pt-input"
              />
            </div>
            <div>
              <span :id="`${uid}-actions`" class="pt-field-label">
                {{ $t('portal.admin.xpEvents.actionFilter') }}
              </span>
              <XpEventChecklist
                v-model="selectedActions"
                :items="actionItems"
                :all-label="$t('portal.admin.xpEvents.allActions')"
                :aria-labelledby="`${uid}-actions`"
              />
            </div>
          </div>

          <span :id="`${uid}-libraries`" class="pt-field-label">
            {{ $t('portal.admin.xpEvents.libraries') }}
          </span>
          <p class="pt-field-hint">
            {{
              selectedLibraries.length
                ? $t('portal.admin.xpEvents.librariesWatchOnly')
                : $t('portal.admin.xpEvents.librariesHint')
            }}
          </p>
          <XpEventChecklist
            v-if="libraries.length"
            :model-value="selectedLibraries"
            :items="libraryItems"
            :all-label="$t('portal.admin.xpEvents.allLibraries')"
            :aria-labelledby="`${uid}-libraries`"
            @update:model-value="limitToLibraries"
          />
          <p v-else class="pt-field-hint">{{ $t('portal.admin.xpEvents.librariesEmpty') }}</p>

          <div class="pt-row-2">
            <div>
              <label class="pt-field-label" :for="`${uid}-starts`">
                {{ $t('portal.admin.xpEvents.startsAt') }}
              </label>
              <input
                :id="`${uid}-starts`"
                v-model="form.starts_at"
                type="datetime-local"
                class="pt-input"
              />
            </div>
            <div>
              <label class="pt-field-label" :for="`${uid}-ends`">
                {{ $t('portal.admin.xpEvents.endsAt') }}
              </label>
              <input
                :id="`${uid}-ends`"
                v-model="form.ends_at"
                type="datetime-local"
                class="pt-input"
              />
            </div>
          </div>

          <label class="pt-check-row">
            <input v-model="form.enabled" type="checkbox" />
            {{ $t('portal.admin.xpEvents.enabled') }}
          </label>
        </div>
        <div class="pt-popup-footer">
          <button type="button" class="pt-btn mk-touch-mobile" :disabled="busy" @click="close">
            {{ $t('common.cancel') }}
          </button>
          <button
            type="button"
            class="pt-btn pt-btn--primary mk-touch-mobile"
            :disabled="!canSave || busy"
            @click="$emit('submit')"
          >
            {{ $t('common.save') }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
// The bonus form, mounted while open: the parent fills it, keeps it open when a save
// fails, and sends the payload.
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'
import XpEventChecklist from './XpEventChecklist.vue'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { WATCH_XP_ACTIONS, XP_ACTIONS } from '@/constants/xpActions'
import '@/assets/styles/portal/admin-popup.css'

const form = defineModel('form', { type: Object, required: true })
const selectedActions = defineModel('selectedActions', { type: Array, required: true })
const selectedLibraries = defineModel('selectedLibraries', { type: Array, required: true })
const props = defineProps({
  libraries: { type: Array, required: true },
  canSave: { type: Boolean, required: true },
  isEdit: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'submit'])

const { t } = useI18n()
const uid = useId()
const panelRef = ref(null)

// An older bonus may be limited to actions that pay nothing: they stay listed, and
// said to be so, until the form closes, for the admin to uncheck them.
const unpaidActions = selectedActions.value.filter(action => !XP_ACTIONS.includes(action))

const actionItems = computed(() =>
  [...XP_ACTIONS, ...unpaidActions].map(action => ({
    id: action,
    label: t(`portal.admin.xpEvents.actions.${action}`, action),
    ...(unpaidActions.includes(action)
      ? { note: t('portal.admin.xpEvents.paysNothing') }
      : { code: action }),
    locked: selectedLibraries.value.length > 0 && !WATCH_XP_ACTIONS.includes(action),
  })),
)
const libraryItems = computed(() => props.libraries.map(lib => ({ id: lib.id, label: lib.name })))

function limitToLibraries(ids) {
  selectedLibraries.value = ids
  // The actions a library cannot pay are dropped with it, so the form never holds a
  // pair the server refuses.
  if (ids.length) {
    selectedActions.value = selectedActions.value.filter(a => WATCH_XP_ACTIONS.includes(a))
  }
}

function close() {
  if (!props.busy) emit('close')
}

useFocusTrap({ active: ref(true), containerRef: panelRef, onEscape: close })
</script>

<style scoped>
.pt-field-hint {
  font-size: var(--text-2xs);
  color: var(--text-muted);
  margin: 0 0 0.35rem;
}
.pt-row-2 {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0 0.75rem;
}
@media (min-width: 640px) {
  .pt-row-2 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
