<template>
  <FmWindow :title="$t('fileManager.places.addTitle')" @close="emit('close')">
    <form :id="formId" class="fm-add" @submit.prevent="save">
      <label :for="nameId">{{ $t('fileManager.places.name') }}</label>
      <input :id="nameId" v-model.trim="name" class="fm-add-name" maxlength="60" required />
      <span :id="folderId">{{ $t('fileManager.places.folder') }}</span>
      <div class="fm-add-path">
        <MkButton
          variant="icon"
          size="sm"
          icon="arrow-up"
          :disabled="path === ROOT"
          :aria-label="$t('fileManager.places.above')"
          @click="look(above)"
        />
        <code>{{ path }}</code>
      </div>
      <ul class="fm-add-folders" :aria-labelledby="folderId">
        <li v-if="error" class="fm-add-note" role="alert">{{ error }}</li>
        <li v-else-if="!isReading && !folders.length" class="fm-add-note">
          {{ $t('fileManager.places.noFolder') }}
        </li>
        <li v-for="one in folders" :key="one.path">
          <button type="button" class="fm-add-folder" @click="look(one.path, one.name)">
            <Folder :size="15" aria-hidden="true" />
            {{ one.name }}
          </button>
        </li>
      </ul>
    </form>
    <template #actions>
      <MkButton variant="ghost" @click="emit('close')">{{ $t('common.cancel') }}</MkButton>
      <MkButton type="submit" :form="formId" :disabled="!name || path === ROOT" :loading="isSaving">
        {{ $t('common.add') }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, onMounted, ref, useId } from 'vue'
import { Folder } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { useServerFolders } from '@/composables/file-manager/useServerFolders'
import FmWindow from './FmWindow.vue'

const emit = defineEmits(['close'])
const { addPlace } = useFileManager()
const { ROOT, path, above, folders, error, isReading, look: read } = useServerFolders()
const [formId, nameId, folderId] = [useId(), useId(), useId()]

const name = ref('')
const isSaving = ref(false)
// The name of the folder, until another one is typed.
const isProposed = computed(() => !name.value || name.value === proposed.value)
const proposed = ref('')

async function look(where, folderName = '') {
  const isMine = !isProposed.value
  await read(where)
  if (isMine) return
  name.value = proposed.value = folderName
}
async function save() {
  isSaving.value = true
  const isSaved = await addPlace(name.value, path.value)
  isSaving.value = false
  if (isSaved) emit('close')
}
onMounted(() => read(ROOT))
</script>

<style scoped>
.fm-add {
  display: grid;
  gap: var(--space-2);
}

.fm-add-name {
  height: 36px;
  margin-bottom: var(--space-2);
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-add-path {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.fm-add-folders {
  height: 260px;
  margin: 0;
  padding: var(--space-1);
  overflow-y: auto;
  list-style: none;
  background: var(--surface-1);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-card);
}

.fm-add-folder {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  min-height: 32px;
  padding: 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-add-folder:hover {
    color: var(--text-primary);
    background: var(--surface-3);
  }
}

.fm-add-note {
  padding: var(--space-3);
  color: var(--text-muted);
}

.fm-add-name:focus-visible,
.fm-add-folder:focus-visible {
  outline: var(--focus-ring);
  outline-offset: -2px;
}
</style>
