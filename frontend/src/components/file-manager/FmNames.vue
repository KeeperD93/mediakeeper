<template>
  <section
    v-if="files.length"
    class="fm-names"
    data-tour="names"
    :aria-label="$t('fileManager.names.title')"
  >
    <p v-if="waitsForConsent" class="fm-names-ask">
      {{ $t('fileManager.names.many', { n: files.length }, files.length) }}
      <MkButton size="sm" @click="nameAll">{{ $t('fileManager.names.nameAll') }}</MkButton>
    </p>
    <template v-else>
      <button type="button" class="fm-title" @click="isChoosingTitle = true">
        <img v-if="only?.found?.poster" :src="only.found.poster" alt="" class="fm-title-poster" />
        <span v-else class="fm-title-icon">
          <component :is="titleIcon" :size="20" aria-hidden="true" />
        </span>
        <span class="fm-title-text">
          <small>{{ titleLabel }}</small>
          <b>{{ titleName }}</b>
          <u>{{ $t(only ? 'fileManager.names.changeTitle' : 'fileManager.names.giveTitle') }}</u>
        </span>
      </button>

      <label v-if="isSeries" class="fm-field">
        <small>{{ $t('fileManager.names.season') }}</small>
        <select v-model="season" class="fm-select mk-select-chevron">
          <option :value="null">{{ $t('fileManager.names.seasonRead') }}</option>
          <option v-for="one in only.seasons" :key="one.number" :value="one.number">
            {{
              $t(
                'fileManager.names.seasonOf',
                { number: one.number, n: one.episodes },
                one.episodes,
              )
            }}
          </option>
          <option :value="0">{{ $t('fileManager.names.specials') }}</option>
        </select>
      </label>

      <label v-if="isSeries" class="fm-field">
        <small>{{ $t('fileManager.names.start') }}</small>
        <input
          v-model.lazy="start"
          type="number"
          min="0"
          max="9999"
          class="fm-input fm-input--short"
        />
      </label>

      <div class="fm-field">
        <small>{{ $t('fileManager.names.model') }}</small>
        <button type="button" class="fm-input fm-model" @click="isChoosingModel = true">
          <Pencil :size="13" aria-hidden="true" />
          {{ modelShown }}
        </button>
      </div>

      <div class="fm-field" role="group" :aria-label="$t('fileManager.names.replace')">
        <small>{{ $t('fileManager.names.replace') }}</small>
        <span class="fm-pair">
          <input
            v-model="wanted.find"
            class="fm-input"
            maxlength="255"
            :aria-label="$t('fileManager.names.find')"
            :placeholder="$t('fileManager.names.find')"
          />
          <input
            v-model="wanted.replace"
            class="fm-input"
            maxlength="255"
            :aria-label="$t('fileManager.names.by')"
            :placeholder="$t('fileManager.names.by')"
          />
        </span>
      </div>

      <MkButton
        variant="ghost"
        size="sm"
        class="fm-more-tools"
        :icon="areToolsOpen ? 'chevron-up' : 'chevron-down'"
        :aria-expanded="areToolsOpen"
        @click="areToolsOpen = !areToolsOpen"
      >
        {{ $t('fileManager.names.tools') }}
      </MkButton>

      <FmNameTools v-if="areToolsOpen" class="fm-names-tools" />
    </template>

    <FmTitleWindow v-if="isChoosingTitle" @close="isChoosingTitle = false" />
    <FmModelWindow v-if="isChoosingModel" :is-series="isSeries" @close="isChoosingModel = false" />
  </section>
  <p v-if="note" class="fm-names-note" role="status">{{ note }}</p>
  <FmMissing />
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Files, Pencil, Search } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import FmMissing from './FmMissing.vue'
import FmModelWindow from './FmModelWindow.vue'
import FmNameTools from './FmNameTools.vue'
import FmTitleWindow from './FmTitleWindow.vue'
import { exampleOf } from './models'

const { files, wanted, proposal, naming, waitsForConsent, nameAll, isNaming, hasFailed, named } =
  useFileManager()
const { t } = useI18n()
const isChoosingTitle = ref(false)
const isChoosingModel = ref(false)
const areToolsOpen = ref(false)

const titles = computed(() => proposal.value?.titles ?? [])
// The title of the whole list, when it has only one.
const only = computed(() => (titles.value.length === 1 ? titles.value[0] : null))
const isSeries = computed(() => titles.value.length > 0 && titles.value.every(one => one.is_series))
const titleIcon = computed(() => (titles.value.length > 1 ? Files : Search))
const titleLabel = computed(() => {
  if (isNaming.value && !proposal.value) return t('fileManager.names.looking')
  if (titles.value.length > 1)
    return t('fileManager.names.several', { n: titles.value.length }, titles.value.length)
  if (!only.value?.found) return t('fileManager.names.noTitle')
  return t(only.value.is_sure ? 'fileManager.names.recognized' : 'fileManager.names.unsure')
})
const titleName = computed(() => {
  if (titles.value.length > 1) return t('fileManager.names.eachItsOwn')
  const { found, searched } = only.value ?? {}
  if (!found) return searched || '…'
  return found.year ? `${found.title} (${found.year})` : found.title
})

const season = computed({
  get: () => wanted.value.season,
  set: value => (wanted.value.season = value),
})
// Shown as read in the names, until another one is typed.
const start = computed({
  get: () => wanted.value.start ?? firstRead.value,
  set: value =>
    (wanted.value.start = value === '' || value === firstRead.value ? null : Number(value)),
})
const firstRead = computed(() => {
  const numbers = [...named.value.values()]
    .map(one => one.first)
    .filter(one => one !== null && one !== undefined)
  return numbers.length ? Math.min(...numbers) : ''
})
const modelShown = computed(() =>
  naming.value ? exampleOf(naming.value, isSeries.value, t) : t('fileManager.names.usualModel'),
)
const note = computed(() => {
  if (hasFailed.value) return t('fileManager.names.failed')
  return proposal.value?.is_silent ? t('fileManager.names.silent') : ''
})
</script>

<style scoped>
.fm-names {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-4);
  background: linear-gradient(100deg, rgb(var(--accent-rgb), 0.16), var(--surface-2));
  border: 1px solid var(--border-default);
  border-radius: var(--radius-card);
}

.fm-names-ask {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  margin: 0;
}

.fm-title {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  max-width: 300px;
  padding: 0;
  color: inherit;
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

.fm-title-poster,
.fm-title-icon {
  flex: none;
  width: 36px;
  height: 54px;
  border-radius: var(--radius-input);
}

.fm-title-poster {
  object-fit: cover;
}

.fm-title-icon {
  display: grid;
  place-items: center;
  color: var(--text-muted);
  background: var(--surface-3);
}

.fm-title-text {
  display: grid;
  min-width: 0;
}

.fm-title-text b {
  overflow: hidden;
  color: var(--text-primary);
  font-size: var(--text-base);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fm-title-text u {
  color: var(--accent-300);
  font-size: var(--text-xs);
}

.fm-field {
  display: grid;
  gap: var(--space-1);
}

.fm-names small {
  color: var(--text-muted);
  font-size: var(--text-xs);
}

.fm-input,
.fm-select {
  height: 32px;
  color: var(--text-primary);
  font-size: var(--text-sm);
  background-color: var(--bg-tertiary);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-input {
  width: 130px;
  padding: 0 var(--space-3);
}

.fm-input--short {
  width: 72px;
}

.fm-select {
  max-width: 190px;
  padding-left: 12px;
}

.fm-model {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  width: auto;
  max-width: 320px;
  overflow: hidden;
  white-space: nowrap;
  cursor: pointer;
}

.fm-pair {
  display: flex;
  gap: var(--space-1);
}

.fm-more-tools {
  margin-left: auto;
}

.fm-names-tools {
  flex-basis: 100%;
}

.fm-names-note {
  margin: 0;
  color: var(--color-warning);
}

.fm-title:focus-visible,
.fm-input:focus-visible,
.fm-select:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
