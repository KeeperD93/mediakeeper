<template>
  <FmWindow
    :title="$t(`fileManager.compare.${title}`, { n: lines.length }, lines.length)"
    is-wide
    @close="close"
  >
    <p v-if="title !== 'titleFolder'" class="fm-cmp-hint">
      {{ $t('fileManager.compare.hint') }}
      {{
        isForGood
          ? $t('fileManager.compare.forGood')
          : $t('fileManager.compare.inTrash', { days: trash?.days ?? 0 }, trash?.days ?? 0)
      }}
    </p>
    <div v-if="lines.length > 1" class="fm-cmp-all">
      <b>{{ $t('fileManager.compare.forAll') }}</b>
      <button
        v-for="one in lines.some(line => !line.can_join) ? FILE_CHOICES : FOLDER_CHOICES"
        :key="one"
        type="button"
        class="fm-cmp-choice"
        @click="chooseForAll(one)"
      >
        {{ $t(`fileManager.compare.${one}`) }}
      </button>
    </div>
    <label v-if="trash?.on && nReplaced" class="fm-cmp-option">
      <input v-model="isRightAway" type="checkbox" />
      {{ $t('duplicates.trash.rightAway') }}
    </label>
    <ul class="fm-cmp-list">
      <li v-for="(line, i) in lines" :key="line.path">
        <b>{{ nameOf(line.after) }}</b>
        <span v-if="line.can_join" class="fm-cmp-about">
          {{ $t('fileManager.compare.folder') }}
        </span>
        <span v-else class="fm-cmp-about fm-cmp-sides">
          <template v-if="line.existing">
            <span>
              {{ $t('fileManager.compare.newOne') }} : {{ about(line.was, line.existing) }}
              <em v-if="quality.get(line.path)">{{ quality.get(line.path) }}</em>
            </span>
            <span>
              {{ $t('fileManager.compare.oldOne') }} : {{ about(line.existing, line.was) }}
              <em v-if="quality.get(line.after)">{{ quality.get(line.after) }}</em>
            </span>
            <MkButton
              v-if="!quality.has(line.path) || !quality.has(line.after)"
              variant="ghost"
              size="sm"
              class="fm-cmp-across"
              @click="readQuality([line.path, line.after])"
            >
              {{ $t('fileManager.compare.quality') }}
            </MkButton>
          </template>
          <span v-if="line.existing_beside.length" class="fm-cmp-across">
            {{
              $t(
                line.existing
                  ? 'fileManager.compare.alsoReplaced'
                  : 'fileManager.compare.besideOnly',
                { names: line.existing_beside.map(one => one.name).join(', ') },
                line.existing_beside.length,
              )
            }}
          </span>
        </span>
        <span class="fm-cmp-choices" role="radiogroup" :aria-label="nameOf(line.after)">
          <button
            v-for="one in choicesOf(line)"
            :key="one"
            type="button"
            role="radio"
            class="fm-cmp-choice"
            :class="{ on: chosen[i] === one }"
            :aria-checked="chosen[i] === one"
            @click="chosen[i] = one"
          >
            {{ $t(`fileManager.compare.${one}`) }}
          </button>
        </span>
      </li>
    </ul>
    <template #actions>
      <MkButton variant="ghost" @click="close">{{ $t('common.cancel') }}</MkButton>
      <MkButton :variant="nReplaced ? 'danger' : 'primary'" :disabled="!trash" @click="apply">
        {{
          nReplaced
            ? $t('fileManager.compare.replace', { n: nReplaced }, nReplaced)
            : $t('fileManager.compare.apply')
        }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { extensionOf } from '@/composables/file-manager/useNames'
import { useQuality } from '@/composables/file-manager/useQuality'
import { GESTURE } from '@/constants/fileManager'
import { formatBytes } from '@/utils/bytes'
import { localizedDateTime } from '@/utils/datetime'
import FmWindow from './FmWindow.vue'

/** The file that comes takes the place of the other, stays where it is, or comes under another name. */
const FILE_CHOICES = ['new', 'old', 'both']
/** What a folder holds joins the one that has its name, file by file, or stays where it is. */
const FOLDER_CHOICES = ['join', 'old']
const choicesOf = line => (line.can_join ? FOLDER_CHOICES : FILE_CHOICES)
/** How many pairs are read without being asked: each makes a disk work. */
const READ_FIRST = 20
const { toCompare, run, readTrash } = useFileManager()
const { quality, readQuality } = useQuality()
const { t } = useI18n()
const { gesture, lines } = toCompare.value
const nFolders = lines.filter(line => line.can_join).length
const title = !nFolders ? 'title' : nFolders === lines.length ? 'titleFolder' : 'titleMixed'
// Nothing is replaced unless somebody says so.
const chosen = ref(lines.map(() => 'old'))
const nReplaced = computed(() => chosen.value.filter(one => one === 'new').length)

// Whether what is replaced waits in the trash. ``null`` until it is known.
const trash = ref(null)
const isRightAway = ref(false)
const isForGood = computed(() => isRightAway.value || trash.value?.on === false)
onMounted(async () => {
  trash.value = await readTrash()
  if (!trash.value) return close()
  const pairs = lines.filter(line => line.existing).slice(0, READ_FIRST)
  readQuality(pairs.flatMap(line => [line.path, line.after]))
})

/** To those it means something for. */
const chooseForAll = one =>
  (chosen.value = lines.map((line, i) => (choicesOf(line).includes(one) ? one : chosen.value[i])))

const nameOf = path => path.split('/').at(-1)
function about(one, other) {
  const marks = [
    one.size > other.size && t('fileManager.compare.heavier'),
    one.mtime > other.mtime && t('fileManager.compare.newer'),
  ].filter(Boolean)
  return [formatBytes(one.size), localizedDateTime(one.mtime * 1000), ...marks].join(' · ')
}
const close = () => (toCompare.value = null)

function apply() {
  const asked = lines.flatMap((line, i) => {
    if (chosen.value[i] === 'old') return []
    const at = line.after.lastIndexOf('/')
    const [folder, name] = [line.after.slice(0, at), line.after.slice(at + 1)]
    if (chosen.value[i] === 'join') return [{ path: line.path, folder, name, merges: true }]
    const extension = extensionOf(name)
    const both = `${name.slice(0, name.length - extension.length)} (2)${extension}`
    return [
      {
        path: line.path,
        folder,
        seen: line.was,
        ...(chosen.value[i] === 'new'
          ? { name, replaces: line.existing, replaces_beside: line.existing_beside }
          : { name: both }),
      },
    ]
  })
  close()
  // Its files go from a folder to another, whatever they were first asked for.
  const kind = asked.some(one => one.merges) ? GESTURE.MOVE : gesture.kind
  if (asked.length) run(kind, asked, nReplaced.value && isForGood.value ? { for_good: true } : {})
}
</script>

<style scoped>
.fm-cmp-hint {
  margin: 0 0 var(--space-3);
}

.fm-cmp-all,
.fm-cmp-choices {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}

.fm-cmp-option {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-3);
  color: var(--text-secondary);
  cursor: pointer;
}

.fm-cmp-list {
  display: grid;
  gap: var(--space-3);
  margin: var(--space-3) 0 0;
  padding: 0;
  list-style: none;
}

.fm-cmp-list li {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3);
  background: var(--surface-2);
  border-radius: var(--radius-card);
}

.fm-cmp-list b {
  overflow-wrap: anywhere;
  color: var(--text-primary);
}

.fm-cmp-about {
  color: var(--text-muted);
}

/* One beside the other, as they are compared. */
.fm-cmp-sides {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
  gap: var(--space-1) var(--space-4);
}

.fm-cmp-across {
  grid-column: 1 / -1;
  justify-self: start;
}

.fm-cmp-sides em {
  display: block;
  color: var(--text-secondary);
  font-style: normal;
}

.fm-cmp-choice {
  height: 30px;
  padding: 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  background: var(--surface-3);
  border: 1px solid transparent;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

.fm-cmp-choice.on {
  color: var(--text-primary);
  border-color: var(--accent-400);
}

.fm-cmp-choice:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
