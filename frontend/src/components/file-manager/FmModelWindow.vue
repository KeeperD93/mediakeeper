<template>
  <FmWindow :title="$t('fileManager.model.window')" is-wide @close="emit('close')">
    <FmModelForm :id="formId" ref="form" :naming="naming" @save="save" />
    <template #actions>
      <MkButton variant="ghost" @click="emit('close')">{{ $t('common.cancel') }}</MkButton>
      <MkButton type="submit" :form="formId" :loading="isSaving">
        {{ $t('fileManager.model.save') }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { onMounted, ref, useId } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import FmModelForm from './FmModelForm.vue'
import FmWindow from './FmWindow.vue'

const props = defineProps({ isSeries: { type: Boolean, default: true } })
const emit = defineEmits(['close'])
const { naming, saveNaming } = useFileManager()
const formId = useId()
const form = ref(null)
const isSaving = ref(false)

async function save(changes) {
  isSaving.value = true
  const isSaved = await saveNaming(changes)
  isSaving.value = false
  if (isSaved) emit('close')
}
onMounted(() => form.value.focus(props.isSeries ? 'series' : 'movie'))
</script>
