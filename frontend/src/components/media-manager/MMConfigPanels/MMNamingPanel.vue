<template>
  <div class="mm-config-body">
    <FmModelForm v-if="namingSettings" :id="formId" :naming="namingSettings" @save="save" />
    <p v-else class="mm-naming-wait">{{ $t('mediaManager.errors.failed') }}</p>
    <div class="mm-config-footer">
      <button
        v-if="namingSettings"
        type="submit"
        :form="formId"
        class="mm-btn-sm mm-btn-success"
        :class="{ 'mm-btn-saved': saved }"
        :disabled="isSaving"
      >
        <Check />
        {{ saved ? $t('mediaManager.savedBtnLabel') : $t('fileManager.model.save') }}
      </button>
      <button v-else type="button" class="mm-btn-sm" @click="loadNaming">
        {{ $t('common.retry') }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { ref, useId } from 'vue'
import { Check } from 'lucide-vue-next'
import FmModelForm from '@/components/file-manager/FmModelForm.vue'
import { useMediaManager } from '@/composables/useMediaManager'

/** The same models and replacements as in the new media manager. */
defineProps({ saved: { type: Boolean, default: false } })
const emit = defineEmits(['saved'])
const { namingSettings, loadNaming, saveNaming } = useMediaManager()
const formId = useId()
const isSaving = ref(false)

async function save(changes) {
  isSaving.value = true
  const isSaved = await saveNaming(changes)
  isSaving.value = false
  if (isSaved) emit('saved')
}
</script>

<style scoped>
.mm-naming-wait {
  color: var(--text-muted);
  font-size: var(--text-sm);
}
</style>
