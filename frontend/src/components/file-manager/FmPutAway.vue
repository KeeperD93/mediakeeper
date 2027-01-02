<template>
  <FmWindow :title="$t('fileManager.putAway.title')" is-wide @close="emit('close')">
    <label v-for="kind in toSay" :key="kind" class="fm-pa-place">
      {{ $t(`fileManager.putAway.${kind}`) }}
      <select
        :value="newPlaces[kind]"
        class="fm-pa-select mk-select-chevron"
        @change="choosePlace(kind, $event.target.value)"
      >
        <option v-for="place in places" :key="place.key" :value="place.key">
          {{ place.label }}
        </option>
      </select>
    </label>
    <p v-if="error" role="alert" class="fm-pa-error">{{ error }}</p>
    <MkSpinner v-else-if="isReading" size="sm" />
    <ul v-else class="fm-pa-list">
      <li v-for="one in homes" :key="one.folder">
        <Folder :size="15" aria-hidden="true" />
        <span>{{ shown(one) }}</span>
        <i v-if="!one.is_there">{{ $t('fileManager.putAway.toMake') }}</i>
        <small>{{ $t('fileManager.path.files', { n: one.lines.length }, one.lines.length) }}</small>
      </li>
    </ul>
    <p v-if="nHomeless && !isReading && !error" class="fm-pa-note">
      {{ $t('fileManager.putAway.homeless', { n: nHomeless }, nHomeless) }}
    </p>
    <template #actions>
      <MkButton variant="ghost" @click="emit('choose-folder')">
        {{ $t('fileManager.putAway.elsewhere') }}
      </MkButton>
      <MkButton :disabled="isReading || !nFiles" @click="putAway">
        {{ $t('fileManager.putAway.do', { n: nFiles }, nFiles) }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { Folder } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { useHomes } from '@/composables/file-manager/useHomes'
import FmWindow from './FmWindow.vue'

/** Each file to the folder its title has, or to one made for it in the place said for those of its kind. */
const props = defineProps({ lines: { type: Array, required: true } })
const emit = defineEmits(['close', 'choose-folder'])
const { places, putAwayAt } = useFileManager()
const { homes, newPlaces, toSay, nFiles, isReading, error, look, choosePlace, keepPlaces } =
  useHomes(props.lines)
const nHomeless = computed(() => props.lines.length - nFiles.value)

const shown = ({ place, inside }) =>
  [places.value.find(one => one.key === place)?.label, ...inside.split('/')]
    .filter(Boolean)
    .join(' › ')
function putAway() {
  keepPlaces()
  emit('close')
  putAwayAt(homes.value)
}
onMounted(look)
</script>

<style scoped>
.fm-pa-place {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.fm-pa-select {
  height: 34px;
  padding-left: 12px;
  color: var(--text-primary);
  font-size: var(--text-sm);
  background-color: var(--bg-tertiary);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-pa-list {
  display: grid;
  gap: var(--space-2);
  margin: var(--space-4) 0 0;
  padding: 0;
  list-style: none;
}

.fm-pa-list li {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--text-primary);
}

.fm-pa-list span {
  flex: 1;
  overflow-wrap: anywhere;
}

.fm-pa-list i {
  padding: 0 var(--space-2);
  color: var(--color-info-light);
  font-size: var(--text-xs);
  font-style: normal;
  background: rgb(var(--color-info-rgb), 0.15);
  border-radius: var(--radius-sm);
}

.fm-pa-list small,
.fm-pa-note {
  color: var(--text-muted);
}

.fm-pa-error {
  color: var(--color-error);
}

.fm-pa-select:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
