<template>
  <FmWindow :title="$t('fileManager.where.title')" is-wide @close="emit('close')">
    <div class="fm-where">
      <nav class="fm-where-places" :aria-label="$t('fileManager.places.title')">
        <button
          v-for="one in places"
          :key="one.key"
          type="button"
          class="fm-where-place"
          :class="{ on: one.key === place?.key }"
          :aria-current="one.key === place?.key || undefined"
          @click="look(one, '')"
        >
          <Folder :size="15" aria-hidden="true" />
          {{ one.label }}
        </button>
        <template v-if="recents.length">
          <small>{{ $t('fileManager.where.recents') }}</small>
          <button
            v-for="one in recents"
            :key="one.place + one.path"
            type="button"
            class="fm-where-place"
            :title="one.path"
            @click="look(placeOf(one.place), one.path)"
          >
            <Clock :size="15" aria-hidden="true" />
            <span>{{ one.path.split('/').at(-1) || placeOf(one.place).label }}</span>
          </button>
        </template>
      </nav>

      <div class="fm-where-main">
        <div class="fm-where-path">
          <template v-for="(step, i) in steps" :key="step.path">
            <ChevronRight v-if="i" :size="14" aria-hidden="true" />
            <button type="button" class="fm-where-step" @click="look(place, step.path)">
              {{ step.name }}
            </button>
          </template>
        </div>
        <div class="fm-where-tools">
          <input
            v-model="filter"
            type="search"
            :aria-label="$t('fileManager.where.search')"
            :placeholder="$t('fileManager.where.search')"
          />
          <form @submit.prevent="goToTyped">
            <input
              v-model.trim="typedPath"
              :aria-label="$t('fileManager.where.paste')"
              :placeholder="$t('fileManager.where.paste')"
            />
          </form>
        </div>
        <p v-if="error" role="alert" class="fm-where-error">{{ error }}</p>
        <ul class="fm-where-list" :aria-label="$t('fileManager.where.folders')">
          <li v-for="one in shown" :key="one.path">
            <button
              type="button"
              class="fm-where-folder"
              @click="look(place, [path, one.name].filter(Boolean).join('/'))"
            >
              <Folder :size="15" aria-hidden="true" />
              {{ one.name }}
            </button>
          </li>
          <li v-if="!isReading && !error && !shown.length" class="fm-where-none">
            {{ $t('fileManager.places.noFolder') }}
          </li>
        </ul>
        <input
          v-model.trim="newFolder"
          class="fm-where-new"
          maxlength="255"
          :aria-label="$t('fileManager.where.create')"
          :placeholder="$t('fileManager.where.create')"
          @keydown.enter.prevent="choose"
        />
      </div>
    </div>
    <template #actions>
      <span class="fm-where-aim">{{ $t('fileManager.where.aim', { path: aim }) }}</span>
      <MkButton variant="ghost" @click="emit('close')">{{ $t('common.cancel') }}</MkButton>
      <MkButton :disabled="!here || isReading" @click="choose">
        {{ $t('fileManager.where.here') }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronRight, Clock, Folder } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { useFolderPicker } from '@/composables/file-manager/useFolderPicker'
import { keepRecent, readRecents } from '@/composables/file-manager/recentPlaces'
import FmWindow from './FmWindow.vue'

/** Gives back the folder chosen: its path on the disk, made when it is not there yet. */
const emit = defineEmits(['close', 'choose'])
const { places, spot } = useFileManager()
const { place, path, here, filter, error, isReading, steps, shown, look } = useFolderPicker()
const { t } = useI18n()

const typedPath = ref('')
const newFolder = ref('')
const placeOf = key => places.value.find(one => one.key === key)
// Those of a place that was taken out of the list are gone with it.
const recents = computed(() => readRecents().filter(one => placeOf(one.place)))

const aim = computed(() =>
  [...steps.value.map(one => one.name), newFolder.value].filter(Boolean).join(' › '),
)

/** A path copied from elsewhere, as the server sees it: inside one of the places. */
function goToTyped() {
  const wanted = typedPath.value.replaceAll('\\', '/').replace(/\/+$/, '')
  // The deepest: one place may be inside another.
  const [inside] = places.value
    .map(one => ({ one, root: one.path.replace(/\/+$/, '') }))
    .filter(({ root }) => `${wanted}/`.startsWith(`${root}/`))
    .toSorted((a, b) => b.root.length - a.root.length)
  if (inside) look(inside.one, wanted.slice(inside.root.length + 1))
  else error.value = t('fileManager.where.notInside')
}
function choose() {
  if (!here.value) return
  const names = newFolder.value.split('/').filter(Boolean)
  keepRecent({ place: place.value.key, path: [path.value, ...names].filter(Boolean).join('/') })
  emit('choose', [here.value, ...names].join('/'))
}
onMounted(() => look(spot.value.place))
</script>

<style scoped>
.fm-where {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  gap: var(--space-5);
}

.fm-where-places {
  display: grid;
  align-content: start;
  gap: var(--space-1);
  max-height: 420px;
  overflow-y: auto;
}

.fm-where-places small {
  margin-top: var(--space-3);
  color: var(--text-muted);
}

.fm-where-place,
.fm-where-folder {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  min-height: 32px;
  padding: 0 var(--space-3);
  overflow: hidden;
  color: var(--text-secondary);
  font-size: var(--text-sm);
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

.fm-where-place.on {
  color: var(--text-primary);
  background: rgb(var(--accent-rgb), 0.18);
}

@media (hover: hover) {
  .fm-where-place:hover,
  .fm-where-folder:hover {
    color: var(--text-primary);
    background: var(--surface-3);
  }
}

.fm-where-main {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}

.fm-where-path {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

.fm-where-step {
  padding: var(--space-1);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: none;
  border: 0;
  cursor: pointer;
}

.fm-where-tools {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-2);
}

.fm-where-tools form {
  display: contents;
}

.fm-where input {
  min-width: 0;
  height: 34px;
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-where-error {
  margin: 0;
  color: var(--color-error);
}

.fm-where-list {
  height: 260px;
  margin: 0;
  padding: var(--space-1);
  overflow-y: auto;
  list-style: none;
  background: var(--surface-1);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-card);
}

.fm-where-none {
  padding: var(--space-3);
  color: var(--text-muted);
}

.fm-where-aim {
  flex: 1;
  align-self: center;
  overflow-wrap: anywhere;
}

.fm-where-place:focus-visible,
.fm-where-folder:focus-visible,
.fm-where-step:focus-visible,
.fm-where input:focus-visible {
  outline: var(--focus-ring);
  outline-offset: -2px;
}
</style>
