<template>
  <FmWindow :title="title" @close="emit('close')">
    <form :id="formId" @submit.prevent="save">
      <label :for="nameId">{{ $t('fileManager.folder.name') }}</label>
      <input
        :id="nameId"
        ref="input"
        v-model.trim="typed"
        data-first
        class="fm-folder-name"
        maxlength="255"
        required
      />
    </form>
    <template #actions>
      <MkButton variant="ghost" @click="emit('close')">{{ $t('common.cancel') }}</MkButton>
      <MkButton type="submit" :form="formId" :disabled="!typed || typed === name">
        {{ action }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { onMounted, ref, useId } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import FmWindow from './FmWindow.vue'

/** The name of a folder: of a new one, or another one for a folder that is there. */
const props = defineProps({
  title: { type: String, required: true },
  action: { type: String, required: true },
  name: { type: String, default: '' },
})
const emit = defineEmits(['close', 'save'])
const [formId, nameId] = [useId(), useId()]
const input = ref(null)
const typed = ref(props.name)
function save() {
  emit('save', typed.value)
  emit('close')
}
onMounted(() => input.value.select())
</script>

<style scoped>
.fm-folder-name {
  width: 100%;
  height: 34px;
  margin-top: var(--space-2);
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-folder-name:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
