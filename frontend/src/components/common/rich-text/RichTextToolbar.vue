<template>
  <div class="rte-toolbar">
    <template v-for="(group, index) in groups" :key="group.name">
      <span v-if="index" class="rte-sep" />
      <template v-if="group.name === 'colors'">
        <RichTextPalette
          :title="$t('richText.highlight')"
          :colors="HIGHLIGHT_COLORS"
          :active="editor.isActive('highlight')"
          @pick="highlight"
        >
          <Highlighter :size="16" />
        </RichTextPalette>
        <RichTextPalette
          :title="$t('richText.color')"
          :colors="TEXT_COLORS"
          :active="editor.isActive('textStyle', { color: /.*/ })"
          @pick="color"
        >
          <Palette :size="16" />
        </RichTextPalette>
        <select
          class="rte-select"
          :class="{ 'mk-select-chevron': short }"
          :title="$t('richText.size')"
          :aria-label="$t('richText.size')"
          :value="editor.getAttributes('textStyle').fontSize ?? ''"
          @change="resize($event.target.value)"
        >
          <option value="">{{ $t('richText.sizeDefault') }}</option>
          <option v-for="size in TEXT_SIZES" :key="size.value" :value="size.value">
            {{ $t(`richText.${size.label}`) }}
          </option>
        </select>
      </template>
      <button
        v-for="tool in group.tools"
        :key="tool.name"
        type="button"
        class="rte-btn"
        :class="{ active: tool.active && editor.isActive(...tool.active) }"
        :title="$t(`richText.${tool.name}`)"
        :aria-pressed="tool.active && editor.isActive(...tool.active)"
        @click="tool.run()"
      >
        <component :is="tool.icon" :size="16" />
      </button>
    </template>
  </div>
</template>

<script setup>
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  Bold,
  Heading2,
  Heading3,
  Highlighter,
  Italic,
  Link,
  List,
  ListOrdered,
  Palette,
  Quote,
  Strikethrough,
  Table,
  Underline,
} from 'lucide-vue-next'

import RichTextPalette from './RichTextPalette.vue'
import { HIGHLIGHT_COLORS, TEXT_COLORS, TEXT_SIZES } from '@/constants/richText'

const props = defineProps({
  editor: { type: Object, required: true },
  short: { type: Boolean, default: false },
})

/** Every command first gives the focus back to the text it acts on. */
const command = () => props.editor.chain().focus()
const button = (name, icon, active, run) => ({ name, icon, active, run })

const groups = [
  {
    name: 'headings',
    tools: [
      button('h2', Heading2, ['heading', { level: 2 }], () =>
        command().toggleHeading({ level: 2 }).run(),
      ),
      button('h3', Heading3, ['heading', { level: 3 }], () =>
        command().toggleHeading({ level: 3 }).run(),
      ),
    ],
  },
  {
    name: 'marks',
    tools: [
      button('bold', Bold, ['bold'], () => command().toggleBold().run()),
      button('italic', Italic, ['italic'], () => command().toggleItalic().run()),
      button('underline', Underline, ['underline'], () => command().toggleUnderline().run()),
      button('strike', Strikethrough, ['strike'], () => command().toggleStrike().run()),
    ],
  },
  { name: 'colors' },
  {
    name: 'lists',
    tools: [
      button('bulletList', List, ['bulletList'], () => command().toggleBulletList().run()),
      button('orderedList', ListOrdered, ['orderedList'], () =>
        command().toggleOrderedList().run(),
      ),
    ],
  },
  {
    name: 'alignment',
    tools: [
      ['alignLeft', AlignLeft, 'left'],
      ['alignCenter', AlignCenter, 'center'],
      ['alignRight', AlignRight, 'right'],
    ].map(([name, icon, textAlign]) =>
      button(name, icon, [{ textAlign }], () => command().setTextAlign(textAlign).run()),
    ),
  },
  {
    name: 'inserts',
    tools: [
      button('link', Link, ['link'], setLink),
      button('quote', Quote, ['blockquote'], () => command().toggleBlockquote().run()),
      !props.short &&
        button('table', Table, null, () =>
          command().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run(),
        ),
    ].filter(Boolean),
  },
]

function highlight(value) {
  if (value) command().toggleHighlight({ color: value }).run()
  else command().unsetHighlight().run()
}

function color(value) {
  if (value) command().setColor(value).run()
  else command().unsetColor().run()
}

function resize(value) {
  if (value) command().setFontSize(value).run()
  else command().unsetFontSize().run()
}

function setLink() {
  const previous = props.editor.getAttributes('link').href
  // eslint-disable-next-line no-alert
  const url = window.prompt('URL', previous || 'https://')
  if (url === null) return
  if (url === '') command().extendMarkRange('link').unsetLink().run()
  else command().extendMarkRange('link').setLink({ href: url }).run()
}
</script>
