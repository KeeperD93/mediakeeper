<template>
  <FmWindow :title="$t('fileManager.title.window')" is-wide @close="emit('close')">
    <p v-if="scope" class="fm-tw-scope">{{ scope }}</p>
    <form class="fm-tw-search" role="search" @submit.prevent="look">
      <div class="fm-tw-kinds" role="group" :aria-label="$t('fileManager.title.kind')">
        <button
          v-for="one in [true, false]"
          :key="String(one)"
          type="button"
          class="fm-tw-kind"
          :class="{ on: isSeries === one }"
          :aria-pressed="isSeries === one"
          @click="setKind(one)"
        >
          {{ $t(one ? 'fileManager.title.series' : 'fileManager.title.film') }}
        </button>
      </div>
      <input
        v-model.trim="words"
        data-first
        class="fm-tw-input"
        maxlength="200"
        required
        :aria-label="$t('fileManager.title.words')"
        :placeholder="$t('fileManager.title.words')"
      />
      <input
        v-model="year"
        class="fm-tw-input fm-tw-input--year"
        inputmode="numeric"
        pattern="(19|20)[0-9]{2}"
        :aria-label="$t('fileManager.title.year')"
        :placeholder="$t('fileManager.title.year')"
      />
      <MkButton type="submit" :loading="isLooking">{{ $t('fileManager.title.look') }}</MkButton>
    </form>
    <p v-if="error" role="alert" class="fm-tw-error">{{ error }}</p>
    <ul class="fm-tw-list" :aria-label="$t('fileManager.title.results')">
      <li v-for="one in results" :key="one.id">
        <button type="button" class="fm-tw-one" @click="choose(one)">
          <img v-if="one.poster" :src="one.poster" alt="" loading="lazy" />
          <span v-else class="fm-tw-blank" />
          <span class="fm-tw-about">
            <b>{{ one.title }}</b>
            <small>
              {{
                [one.year, one.vote ? $t('fileManager.title.vote', { vote: one.vote }) : '']
                  .filter(Boolean)
                  .join(' · ')
              }}
            </small>
            <span class="fm-tw-story">{{ one.overview }}</span>
          </span>
        </button>
        <a :href="one.tmdb_url" target="_blank" rel="noopener noreferrer">TMDB</a>
      </li>
      <li v-if="wasLooked && !isLooking && !error && !results.length" class="fm-tw-none">
        {{ $t('fileManager.title.none') }}
      </li>
    </ul>
    <template #actions>
      <MkButton v-if="canForget" variant="ghost" @click="choose(null)">
        {{ $t('fileManager.title.forget') }}
      </MkButton>
      <MkButton variant="ghost" :disabled="!words" @click="useTyped">
        {{ $t('fileManager.title.useTyped') }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { useTitleSearch } from '@/composables/file-manager/useTitleSearch'
import FmWindow from './FmWindow.vue'

/** ``paths``: the files to give a title to; without them, all those of the list. */
const props = defineProps({ paths: { type: Array, default: null } })
const emit = defineEmits(['close'])
const { proposal, wanted, wishes, wish, naming } = useFileManager()
const { t } = useI18n()

const concerned = computed(() => {
  const { files = [], titles = [] } = proposal.value ?? {}
  if (!props.paths) return titles.length === 1 ? titles[0] : null
  return titles[files.find(one => one.path === props.paths[0])?.title] ?? null
})
const scope = computed(() =>
  props.paths ? t('fileManager.title.forThese', { n: props.paths.length }, props.paths.length) : '',
)
const canForget = computed(() =>
  props.paths
    ? props.paths.some(path => wishes.value.get(path)?.title)
    : Boolean(wanted.value.title),
)

const isSeries = ref(concerned.value?.is_series ?? true)
const words = ref(concerned.value?.searched || concerned.value?.found?.title || '')
const year = ref('')
// Those found to name the files are shown at once.
const { results, wasLooked, isLooking, error, search } = useTitleSearch(
  concerned.value?.others ?? [],
  naming,
)

const look = () => search({ words: words.value, year: year.value, isSeries: isSeries.value })
function setKind(value) {
  isSeries.value = value
  results.value = []
  look()
}

function choose(found) {
  const title = found && {
    id: found.id ?? null,
    is_series: isSeries.value,
    title: found.title,
    year: found.year ? Number(found.year) : null,
    original: found.original ?? '',
    genre_ids: found.genre_ids ?? [],
    language: found.language ?? '',
  }
  if (props.paths) props.paths.forEach(path => wish(path, { title }))
  else wanted.value = { ...wanted.value, title }
  emit('close')
}
const useTyped = () =>
  choose({ title: words.value, year: /^\d{4}$/.test(year.value) ? year.value : '' })

onMounted(() => {
  if (!wasLooked.value) look()
})
</script>

<style scoped>
.fm-tw-scope {
  margin: 0 0 var(--space-3);
}

.fm-tw-search {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
}

.fm-tw-kinds {
  display: flex;
  gap: var(--space-half);
  padding: var(--space-half);
  background: var(--surface-2);
  border-radius: var(--radius-btn);
}

.fm-tw-kind {
  padding: 0 var(--space-3);
  color: var(--text-muted);
  font-size: var(--text-sm);
  background: none;
  border: 0;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.fm-tw-kind.on {
  color: var(--text-primary);
  background: var(--surface-3);
}

.fm-tw-input {
  flex: 1;
  min-width: 160px;
  height: 36px;
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-tw-input--year {
  flex: none;
  width: 90px;
  min-width: 0;
}

.fm-tw-error {
  color: var(--color-error);
}

.fm-tw-list {
  display: grid;
  gap: var(--space-1);
  min-height: 260px;
  margin: 0;
  padding: 0;
  list-style: none;
  align-content: start;
}

.fm-tw-list li {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.fm-tw-list a {
  color: var(--accent-300);
  font-size: var(--text-xs);
}

.fm-tw-one {
  display: flex;
  flex: 1;
  gap: var(--space-3);
  min-width: 0;
  padding: var(--space-2);
  color: inherit;
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-tw-one:hover {
    background: var(--surface-3);
  }
}

.fm-tw-one img,
.fm-tw-blank {
  flex: none;
  width: 44px;
  height: 66px;
  object-fit: cover;
  background: var(--surface-3);
  border-radius: var(--radius-input);
}

.fm-tw-about {
  display: grid;
  align-content: start;
  min-width: 0;
}

.fm-tw-about b {
  color: var(--text-primary);
  font-size: var(--text-base);
}

.fm-tw-about small {
  color: var(--text-muted);
}

.fm-tw-story {
  display: -webkit-box;
  overflow: hidden;
  font-size: var(--text-xs);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.fm-tw-none {
  padding: var(--space-4);
  color: var(--text-muted);
}

.fm-tw-kind:focus-visible,
.fm-tw-input:focus-visible,
.fm-tw-one:focus-visible {
  outline: var(--focus-ring);
  outline-offset: -2px;
}
</style>
