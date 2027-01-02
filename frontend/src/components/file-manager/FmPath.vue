<template>
  <div v-if="spot.place" class="fm-path">
    <nav class="fm-crumbs" :aria-label="$t('fileManager.path.title')">
      <strong v-if="spot.scope === SCOPE.ALL" class="fm-here">
        {{ $t('fileManager.path.all') }}
      </strong>
      <template v-else>
        <template v-for="(step, i) in steps" :key="step.path">
          <ChevronRight v-if="i" :size="15" aria-hidden="true" />
          <strong v-if="isHere(i)" class="fm-here" aria-current="location">{{ step.name }}</strong>
          <button
            v-else
            type="button"
            class="fm-crumb"
            :class="{ 'fm-crumb--target': over === onDisk(step) }"
            @click="openFolder(spot.place.key, step.path)"
            @dragover="overFolder($event, onDisk(step))"
            @drop="dropIn($event, onDisk(step))"
          >
            {{ step.name }}
          </button>
        </template>
        <template v-if="spot.scope === SCOPE.TOGETHER">
          <ChevronRight :size="15" aria-hidden="true" />
          <strong class="fm-here" aria-current="location">
            {{ $t('fileManager.path.together', { n: spot.opened.length }, spot.opened.length) }}
          </strong>
        </template>
      </template>
    </nav>
    <MkButton
      variant="icon"
      size="sm"
      icon="refresh-cw"
      :loading="isLoading"
      :aria-label="$t('fileManager.path.reload')"
      :title="$t('fileManager.path.reload')"
      @click="reload"
    />
    <template v-if="spot.scope === SCOPE.FOLDER && listing.here">
      <MkButton
        v-if="spot.path"
        variant="icon"
        size="sm"
        icon="pencil"
        :aria-label="$t('fileManager.folder.rename')"
        :title="$t('fileManager.folder.rename')"
        @click="emit('rename')"
      />
      <MkButton
        variant="icon"
        size="sm"
        icon="folder-plus"
        :aria-label="$t('fileManager.folder.create')"
        :title="$t('fileManager.folder.create')"
        @click="emit('create')"
      />
    </template>
    <span class="fm-counts" role="status">{{ counts }}</span>

    <nav v-if="around" class="fm-around" :aria-label="$t('fileManager.path.around')">
      <MkButton
        variant="ghost"
        size="sm"
        icon="chevron-left"
        :disabled="!around.previous"
        aria-keyshortcuts="Alt+ArrowLeft"
        @click="openSibling(around.previous)"
      >
        {{ around.previous?.name ?? $t('fileManager.path.first') }}
      </MkButton>
      <template v-if="areSeasons">
        <button
          v-for="(one, i) in around.all"
          :key="one.name"
          type="button"
          class="fm-season"
          :class="{ on: i === around.at }"
          :aria-current="i === around.at || undefined"
          :aria-label="one.name"
          :title="one.name"
          @click="openSibling(one)"
        >
          {{ one.season }}
        </button>
      </template>
      <span v-else class="fm-rank">
        {{ $t('fileManager.path.rank', { at: around.at + 1, total: around.all.length }) }}
      </span>
      <MkButton
        variant="ghost"
        size="sm"
        icon-right="chevron-right"
        :disabled="!around.next"
        aria-keyshortcuts="Alt+ArrowRight"
        @click="openSibling(around.next)"
      >
        {{ around.next?.name ?? $t('fileManager.path.last') }}
      </MkButton>
    </nav>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronRight } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'

/** More numbers than this would not fit beside the path. */
const SEASONS_SHOWN = 20

const emit = defineEmits(['rename', 'create'])
const { spot, steps, around, listing, isLoading, openFolder, openSibling, reload } =
  useFileManager()
const { over, overFolder, dropIn } = useFileManager()
const { t } = useI18n()

const onDisk = step => [spot.value.place.path, step.path].filter(Boolean).join('/')
const isHere = i => i === steps.value.length - 1 && spot.value.scope === SCOPE.FOLDER
const areSeasons = computed(
  () =>
    around.value.all.length <= SEASONS_SHOWN && around.value.all.every(one => one.season !== null),
)
const counts = computed(() => {
  const { items } = listing.value
  const folders = items.filter(one => one.type === FILE_TYPE.FOLDER).length
  const files = items.length - folders
  return [
    folders && t('fileManager.path.folders', { n: folders }, folders),
    (files || !folders) && t('fileManager.path.files', { n: files }, files),
  ]
    .filter(Boolean)
    .join(', ')
})
</script>

<style scoped>
.fm-path {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  min-height: 32px;
}

.fm-crumbs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
  color: var(--text-muted);
}

.fm-crumb {
  padding: var(--space-1);
  color: var(--text-secondary);
  font-size: var(--text-base);
  background: none;
  border: 0;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-crumb:hover {
    color: var(--text-primary);
    text-decoration: underline;
  }
}

.fm-crumb--target {
  color: var(--text-primary);
  background: rgb(var(--accent-rgb), 0.24);
}

.fm-here {
  padding: var(--space-1);
  color: var(--text-primary);
  font-size: var(--text-md);
  font-weight: var(--font-bold);
}

.fm-counts,
.fm-rank {
  color: var(--text-muted);
}

.fm-around {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
  margin-left: auto;
}

.fm-season {
  min-width: 28px;
  height: 28px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-weight: var(--font-medium);
  background: var(--surface-2);
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-season:hover {
    color: var(--text-primary);
    background: var(--surface-3);
  }
}

.fm-season.on {
  color: var(--color-on-accent);
  background: var(--accent-700);
}

.fm-crumb:focus-visible,
.fm-season:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
