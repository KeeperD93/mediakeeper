<template>
  <section ref="list" class="clg-list" :aria-labelledby="titleId">
    <header class="clg-list-head">
      <div>
        <component :is="`h${level}`" :id="titleId" class="clg-list-title">{{ title }}</component>
        <p class="clg-list-sum" aria-live="polite">
          {{
            isTodo
              ? $t('changelog.todoHint')
              : $t('changelog.changes', { n: browser.shownCount }, browser.shownCount)
          }}
        </p>
      </div>
      <div v-if="browser.isNarrowed" class="clg-filters">
        <button
          v-if="browser.kind"
          type="button"
          class="clg-filter"
          :class="`clg-is-${browser.kind}`"
          :aria-label="removes($t(`changelog.kinds.${browser.kind}`))"
          @click="drop(() => browser.toggleKind(browser.kind))"
        >
          {{ $t(`changelog.kinds.${browser.kind}`) }}
          <X :size="14" aria-hidden="true" />
        </button>
        <button
          v-if="browser.isSearched"
          type="button"
          class="clg-filter clg-filter--words"
          :aria-label="removes(browser.search.trim())"
          @click="drop(() => browser.find(''))"
        >
          <span>{{ browser.search.trim() }}</span>
          <X :size="14" aria-hidden="true" />
        </button>
        <button type="button" class="clg-whole" @click="drop(() => browser.pickTopic(TOPIC_ALL))">
          {{ $t('changelog.showAll') }}
        </button>
      </div>
    </header>

    <ol v-if="isTodo" class="clg-todo">
      <li v-for="(line, n) in browser.todo" :key="n">
        <p>
          <b v-if="line.page">{{ line.page }}</b>
          <ChangelogText :text="line.text" />
        </p>
      </li>
    </ol>
    <template v-else>
      <section v-for="{ kind, lines } in browser.groups" :key="kind" :class="`clg-is-${kind}`">
        <component :is="`h${level + 1}`" v-if="kind !== browser.kind" class="clg-kind">
          {{ $t(`changelog.kinds.${kind}`) }}
        </component>
        <ul class="clg-lines">
          <li v-for="(line, n) in lines" :key="n">
            <span class="clg-mark" aria-hidden="true">
              <component :is="KIND_ICONS[kind]" :size="16" />
            </span>
            <p>
              <template v-if="line.page">
                <b>{{ line.page }}</b>
                ·
              </template>
              <ChangelogText :text="line.text" />
            </p>
          </li>
        </ul>
      </section>
      <p v-if="!browser.groups.length" class="clg-none">{{ $t('changelog.noMatch') }}</p>
    </template>
  </section>
</template>

<script setup>
// The lines of the topic picked, kind by kind; or, numbered, what the admin has to do.
import { computed, nextTick, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { RefreshCw, Sparkles, Trash2, TriangleAlert, Wrench, X } from 'lucide-vue-next'
import ChangelogText from './ChangelogText.vue'
import { CHANGELOG_KIND, TOPIC_ALL, TOPIC_TODO } from '@/constants/changelog'
import '@/assets/styles/changelog-lines.css'

const KIND_ICONS = {
  [CHANGELOG_KIND.ACTION]: TriangleAlert,
  [CHANGELOG_KIND.ADDED]: Sparkles,
  [CHANGELOG_KIND.CHANGED]: RefreshCw,
  [CHANGELOG_KIND.FIXED]: Wrench,
  [CHANGELOG_KIND.REMOVED]: Trash2,
}

const props = defineProps({
  browser: { type: Object, required: true },
  level: { type: Number, required: true },
})

const { t } = useI18n()
const titleId = useId()
const isTodo = computed(() => props.browser.topic === TOPIC_TODO)
const title = computed(() => {
  const { topic, isSearched, kind } = props.browser
  if (topic !== TOPIC_ALL) return t(`changelog.topics.${topic}`)
  if (isSearched) return t('changelog.found')
  return t(kind ? `changelog.kinds.${kind}` : `changelog.topics.${TOPIC_ALL}`)
})
const removes = name => t('changelog.removeFilter', { name })

const list = ref(null)
/** The button goes away with its filter: the keyboard carries on from the list. */
async function drop(filter) {
  filter()
  await nextTick()
  list.value.focus({ preventScroll: true })
}
</script>
