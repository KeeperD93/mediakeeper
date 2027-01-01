<template>
  <div class="rte" :class="{ 'rte--short': short }">
    <RichTextToolbar :editor="editor" :short="short" />
    <EditorContent class="rte-content" :editor="editor" />
  </div>
</template>

<script setup>
import { onBeforeUnmount, watch } from 'vue'
import { Editor, EditorContent } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import { TextStyle, Color, FontSize } from '@tiptap/extension-text-style'
import Highlight from '@tiptap/extension-highlight'
import TextAlign from '@tiptap/extension-text-align'
import { Table, TableRow, TableCell, TableHeader } from '@tiptap/extension-table'

import RichTextToolbar from './RichTextToolbar.vue'
import { keepPaletteStyles } from '@/utils/richText'
import '@/assets/styles/rich-text-editor.css'

const props = defineProps({
  modelValue: { type: String, default: '' },
  /** A few lines and not an article: no table, and what is pasted takes the colours here. */
  short: { type: Boolean, default: false },
  /** The id of the words naming this field. */
  labelledby: { type: String, default: null },
})
const emit = defineEmits(['update:modelValue'])

// `isEmittingFromEditor` short-circuits the modelValue watcher when the
// HTML coming back from the parent originates from this editor's own
// `onUpdate`. Without it, TipTap's internal HTML serialisation may differ
// from what we just emitted (whitespace, attribute order…), the watcher
// then calls `setContent` and the caret jumps to the start mid-typing —
// which the user perceives as "my edit was reverted".
let isEmittingFromEditor = false

const editor = new Editor({
  content: props.modelValue || '',
  extensions: [
    // StarterKit bundles Link and Underline since v3. The trailing empty
    // paragraph it adds by default is disabled to keep the stored HTML unchanged.
    StarterKit.configure({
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
    ...(props.short && { transformPastedHTML: keepPaletteStyles }),
  },
  onUpdate: ({ editor: e }) => {
    isEmittingFromEditor = true
    emit('update:modelValue', e.getHTML())
  },
})

watch(
  () => props.modelValue,
  next => {
    if (!editor) return
    if (isEmittingFromEditor) {
      isEmittingFromEditor = false
      return
    }
    if (editor.getHTML() === next) return
    // v3 emits an update by default; a parent-driven reset must stay silent.
    editor.commands.setContent(next || '', { emitUpdate: false })
  },
)

onBeforeUnmount(() => editor?.destroy())
</script>
