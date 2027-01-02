<template>
  <FmWindow :title="$t('fileManager.model.window')" is-wide @close="emit('close')">
    <form :id="formId" class="fm-mw" @submit.prevent="save">
      <fieldset v-for="kind in KINDS" :key="kind.key" class="fm-mw-kind">
        <legend>{{ $t(`fileManager.model.${kind.key}`) }}</legend>
        <input
          :ref="element => (inputs[kind.key] = element)"
          v-model="models[kind.key]"
          class="fm-mw-input"
          maxlength="200"
          required
          :aria-label="$t(`fileManager.model.${kind.key}`)"
        />
        <div class="fm-mw-words">
          <button
            v-for="word in kind.words"
            :key="word"
            type="button"
            class="fm-mw-word"
            :title="$t('fileManager.model.insert')"
            @click="insert(kind.key, word)"
          >
            {{ $t(`fileManager.model.words.${word}`) }}
          </button>
        </div>
        <p class="fm-mw-example">{{ examples[kind.key] }}</p>
      </fieldset>

      <fieldset class="fm-mw-kind">
        <legend>{{ $t('fileManager.model.saved') }}</legend>
        <ul v-if="saved.length" class="fm-mw-saved">
          <li v-for="(one, i) in saved" :key="one.name">
            <button type="button" class="fm-mw-word" @click="use(one)">{{ one.name }}</button>
            <MkButton
              variant="icon"
              size="sm"
              icon="trash-2"
              :aria-label="$t('fileManager.model.forgetSaved', { name: one.name })"
              @click="saved.splice(i, 1)"
            />
          </li>
        </ul>
        <div class="fm-mw-add">
          <input
            v-model.trim="newName"
            class="fm-mw-input"
            maxlength="60"
            :aria-label="$t('fileManager.model.savedName')"
            :placeholder="$t('fileManager.model.savedName')"
            @keydown.enter.prevent="keep"
          />
          <MkButton variant="ghost" size="sm" :disabled="!newName" @click="keep">
            {{ $t('fileManager.model.keep') }}
          </MkButton>
        </div>
      </fieldset>

      <FmRules v-model="rules" />
    </form>
    <template #actions>
      <MkButton variant="ghost" @click="emit('close')">{{ $t('common.cancel') }}</MkButton>
      <MkButton type="submit" :form="formId" :loading="isSaving">
        {{ $t('fileManager.model.save') }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import FmRules from './FmRules.vue'
import FmWindow from './FmWindow.vue'
import { exampleOf, MOVIE_WORDS, SERIES_WORDS, toKept, toShown } from './models'

const props = defineProps({ isSeries: { type: Boolean, default: true } })
const emit = defineEmits(['close'])
const { naming, saveNaming } = useFileManager()
const { t } = useI18n()
const formId = useId()

const KINDS = [
  { key: 'series', words: SERIES_WORDS },
  { key: 'movie', words: MOVIE_WORDS },
]
// A copy, in the words of the page: nothing changes until it is saved.
const models = reactive({
  series: toShown(naming.value.series, t),
  movie: toShown(naming.value.movie, t),
})
const saved = ref(naming.value.saved.map(one => ({ ...one })))
const rules = ref(naming.value.rules.map(one => ({ ...one })))
const newName = ref('')
const isSaving = ref(false)
const inputs = {}

const asKept = computed(() => ({
  series: toKept(models.series, t),
  movie: toKept(models.movie, t),
}))
const examples = computed(() => {
  const settings = { ...asKept.value, digits: naming.value.digits }
  return { series: exampleOf(settings, true, t), movie: exampleOf(settings, false, t) }
})

async function insert(kind, word) {
  const input = inputs[kind]
  const [start, end] = [input.selectionStart, input.selectionEnd]
  const text = `{${t(`fileManager.model.words.${word}`)}}`
  models[kind] = models[kind].slice(0, start) + text + models[kind].slice(end)
  await nextTick()
  input.focus()
  input.setSelectionRange(start + text.length, start + text.length)
}
function use(one) {
  models.series = toShown(one.series, t)
  models.movie = toShown(one.movie, t)
}
function keep() {
  if (!newName.value) return
  const language = naming.value.language
  saved.value = [
    ...saved.value.filter(one => one.name !== newName.value),
    { name: newName.value, ...asKept.value, language },
  ]
  newName.value = ''
}
async function save() {
  isSaving.value = true
  const isSaved = await saveNaming({
    ...asKept.value,
    saved: saved.value,
    // A line left empty is no replacement.
    rules: rules.value.filter(one => one.find),
  })
  isSaving.value = false
  if (isSaved) emit('close')
}
onMounted(() => inputs[props.isSeries ? 'series' : 'movie'].focus())
</script>

<style scoped>
.fm-mw {
  display: grid;
  gap: var(--space-5);
}

.fm-mw-kind {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  border: 0;
}

.fm-mw-kind legend {
  margin-bottom: var(--space-2);
  color: var(--text-primary);
  font-weight: var(--font-bold);
}

.fm-mw-input {
  width: 100%;
  height: 36px;
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-mw-words,
.fm-mw-saved {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin: 0;
  padding: 0;
  list-style: none;
}

.fm-mw-saved li,
.fm-mw-add {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}

.fm-mw-word {
  height: 26px;
  padding: 0 var(--space-2);
  color: var(--accent-300);
  font-size: var(--text-xs);
  background: rgb(var(--accent-rgb), 0.14);
  border: 0;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.fm-mw-example {
  margin: 0;
  color: var(--text-muted);
}

.fm-mw-input:focus-visible,
.fm-mw-word:focus-visible {
  outline: var(--focus-ring);
  outline-offset: -2px;
}
</style>
