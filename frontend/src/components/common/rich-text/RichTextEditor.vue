<template>
  <div class="rte" :class="{ 'rte--short': short }">
    <RichTextToolbar :editor="editor" :short="short" />
    <EditorContent class="rte-content" :editor="editor" />
  </div>
</template>

<script setup>
import { onBeforeUnmount, watch } from 'vue'
import { Editor, EditorContent } from '@tiptap/vue-3'
import { TextStyle, Color, FontSize } from '@tiptap/extension-text-style'
import Highlight from '@tiptap/extension-highlight'
import TextAlign from '@tiptap/extension-text-align'
import { Table, TableRow, TableCell, TableHeader } from '@tiptap/extension-table'

import RichTextToolbar from './RichTextToolbar.vue'
import { EditorKit, keepPaletteStyles, tablesToLines } from '@/utils/richText'
import '@/assets/styles/rich-text-editor.css'

const props = defineProps({
  modelValue: { type: String, default: '' },
  /** A few lines and not an article: no table, and what is pasted takes the colours here. */
  short: { type: Boolean, default: false },
  /** The id of the words naming this field. */
  labelledby: { type: String, default: null },
})
const emit = defineEmits(['update:modelValue'])

// The last HTML this editor gave: coming back from the parent, it changes nothing. Written
// again, the caret would jump to the start in the middle of the typing.
let given = null

const editor = new Editor({
  content: props.modelValue || '',
  extensions: [
    // StarterKit bundles Link and Underline since v3. The trailing empty
    // paragraph it adds by default is disabled to keep the stored HTML unchanged.
    EditorKit.configure({
      link: { openOnClick: false, autolink: true, linkOnPaste: true },
      trailingNode: false,
    }),
    TextStyle,
    Color,
    // The backend bleach pass already whitelists the font-size CSS property.
    FontSize,
    Highlight.configure({ multicolor: true }),
    TextAlign.configure({ types: ['heading', 'paragraph'] }),
    ...(props.short
      ? []
      : [Table.configure({ resizable: true }), TableRow, TableCell, TableHeader]),
  ],
  editorProps: {
    attributes: {
      class: 'rte-prose',
      ...(props.labelledby && { 'aria-labelledby': props.labelledby }),
    },
    ...(props.short && { transformPastedHTML: html => keepPaletteStyles(tablesToLines(html)) }),
  },
  onUpdate: ({ editor: e }) => {
    given = e.getHTML()
    emit('update:modelValue', given)
  },
})

watch(
  () => props.modelValue,
  next => {
    if (next === given || editor.getHTML() === next) return
    given = null
    // v3 emits an update by default; a parent-driven reset must stay silent.
    editor.commands.setContent(next || '', { emitUpdate: false })
  },
)

onBeforeUnmount(() => editor?.destroy())
</script>
