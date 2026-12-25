<template>
  <ul class="pt-help-list">
    <li
      v-for="a in articles"
      :key="a.id"
      class="pt-help-card"
      :class="{ 'pt-help-card--open': expandedId === a.id }"
    >
      <button type="button" class="pt-help-card-main" @click="$emit('toggle', a.id)">
        <span class="pt-help-card-icon">
          <component :is="helpIconFor(a.icon)" :size="18" />
        </span>
        <span class="pt-help-card-body">
          <span v-if="showCategory" class="pt-help-card-cat">
            {{ $t('portal.help.categories.' + a.category) }}
            <em v-if="a.is_draft" class="pt-help-card-draft">
              {{ $t('portal.help.admin.draft') }}
            </em>
          </span>
          <span class="pt-help-card-title">
            {{ a.title }}
            <em v-if="!showCategory && a.is_draft" class="pt-help-card-draft">
              {{ $t('portal.help.admin.draft') }}
            </em>
          </span>
          <span v-if="expandedId !== a.id" class="pt-help-card-excerpt">
            {{ excerpt(a.body_html) }}
          </span>
        </span>
        <ChevronDown :size="18" class="pt-help-card-chev" />
      </button>

      <button
        v-if="canEdit"
        type="button"
        class="pt-help-card-edit"
        :title="$t('portal.help.admin.edit')"
        @click.stop="$emit('edit', a)"
      >
        <Pencil :size="14" />
      </button>

      <transition name="pt-help-accordion">
        <!-- Body sanitised by the server on write, then again here as
             defence in depth. -->
        <!-- eslint-disable vue/no-v-html -->
        <div
          v-if="expandedId === a.id"
          class="pt-help-card-content pt-help-article-body"
          v-html="unbroken(sanitizeHtml(a.body_html))"
        />
        <!-- eslint-enable vue/no-v-html -->
      </transition>
    </li>
  </ul>
</template>

<script setup>
import { ChevronDown, Pencil } from 'lucide-vue-next'
import { helpIconFor } from '@/utils/portal/helpIconMap'
import { sanitizeHtml } from '@/utils/sanitizeHtml'

defineProps({
  articles: { type: Array, default: () => [] },
  expandedId: { type: [Number, null], default: null },
  canEdit: { type: Boolean, default: false },
  showCategory: { type: Boolean, default: false },
})
defineEmits(['toggle', 'edit'])

// « Suivre » and its quotes, or « prévient : », never part at the end of a line.
function unbroken(html) {
  return html.replace(/« /g, '«\u00a0').replace(/ ([»:;!?])/g, '\u00a0$1')
}

// The first words of the text, whole, without a space where only a tag was.
function excerpt(html) {
  const blocks = String(html || '').replace(/<\/(?:p|li|h\d|t[dhr]|div|blockquote)>|<br>/g, '$& ')
  const { textContent } = new DOMParser().parseFromString(blocks, 'text/html').body
  const text = textContent.replace(/\s+/g, ' ').trim()
  return unbroken(text.length > 140 ? text.slice(0, 140).replace(/\s+\S*$/, '') + '…' : text)
}
</script>
