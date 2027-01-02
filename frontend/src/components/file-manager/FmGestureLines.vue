<template>
  <ul class="fm-gl">
    <li v-for="line in lines" :key="line.path" :class="{ 'fm-gl--failed': !isOver(line) }">
      <span class="fm-gl-names">
        {{ nameOf(line.path) }}
        <template v-if="line.after && line.after !== line.path">
          <ArrowRight :size="13" aria-hidden="true" />
          {{ placeOf(line) }}
        </template>
      </span>
      <small>
        {{ isOver(line) ? '' : mediaManagerErrorMessage(line.result) }}
        {{
          line.blocker && line.blocker !== nameOf(line.after ?? '') && !isOver(line)
            ? $t('fileManager.failures.blocker', { name: line.blocker })
            : ''
        }}
        {{ line.beside ? $t('fileManager.failures.beside', { n: line.beside }, line.beside) : '' }}
        {{
          line.left.length
            ? $t(
                `fileManager.failures.${line.returns ? 'leftInTrash' : 'left'}`,
                { names: line.left.join(', ') },
                line.left.length,
              )
            : ''
        }}
        {{
          line.replaced.length
            ? $t(
                `fileManager.failures.${isOver(line) || line.lost.length ? 'replaced' : 'replacedInTrash'}`,
                {
                  names: line.replaced.join(', '),
                },
              )
            : ''
        }}
        {{ line.is_undone ? $t('fileManager.failures.undone') : '' }}
      </small>
    </li>
  </ul>
</template>

<script setup>
import { ArrowRight } from 'lucide-vue-next'
import { mediaManagerErrorMessage } from '@/composables/mediaManagerErrors'
import { LINE_OVER } from '@/constants/fileManager'

defineProps({ lines: { type: Array, required: true } })

const isOver = line => LINE_OVER.includes(line.result)
const nameOf = path => path.split('/').at(-1)
const folderOf = path => path.slice(0, path.lastIndexOf('/'))
/** Its new name, or its new folder when it changed that. */
const placeOf = ({ path, after }) =>
  folderOf(path) === folderOf(after) ? nameOf(after) : after.split('/').slice(-3).join(' › ')
</script>

<style scoped>
.fm-gl {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.fm-gl li {
  display: grid;
  padding: var(--space-2) var(--space-3);
  background: var(--surface-2);
  border-radius: var(--radius-btn);
}

.fm-gl-names {
  overflow-wrap: anywhere;
  color: var(--text-primary);
}

.fm-gl-names svg {
  display: inline;
  vertical-align: -2px;
}

.fm-gl small {
  color: var(--text-muted);
}

.fm-gl--failed small {
  color: var(--color-warning);
}
</style>
