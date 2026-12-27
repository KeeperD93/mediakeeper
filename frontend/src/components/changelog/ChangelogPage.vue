<template>
  <div class="clg clg-page mk-page-root">
    <MkSpinner v-if="loading" class="clg-wait" size="md" />
    <p v-else-if="!version" class="clg-empty">
      {{ failed ? $t('changelog.loadError') : $t('changelog.empty') }}
    </p>
    <template v-else>
      <ChangelogHeader
        :version="version"
        :browser="browser"
        :eyebrow="title || $t(at ? 'changelog.earlierVersion' : 'changelog.lastVersion')"
        :is-latest="Boolean(title) && !at"
      />
      <ChangelogVersions v-model="at" :versions="versions" />
      <ChangelogBrowser :browser="browser" :level="2" />
    </template>
  </div>
</template>

<script setup>
// The changelog of a side as a page: every version, one at a time.
import { computed, reactive, ref } from 'vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import ChangelogBrowser from './ChangelogBrowser.vue'
import ChangelogHeader from './ChangelogHeader.vue'
import ChangelogVersions from './ChangelogVersions.vue'
import { useChangelogBrowser } from '@/composables/useChangelogBrowser'
import '@/assets/styles/changelog-looks.css'

const props = defineProps({
  // `{ version, date, admin, portal }`, the last one first.
  versions: { type: Array, required: true },
  sides: { type: Array, required: true },
  loading: { type: Boolean, required: true },
  failed: { type: Boolean, required: true },
  // Name of the page, where no bar above says it already.
  title: { type: String, default: '' },
})

const at = ref(0)
const version = computed(() => props.versions[at.value])
const browser = reactive(useChangelogBrowser(version, props.sides))
</script>

<style scoped>
.clg-page {
  --clg-edge: max(var(--clg-sp-4), (100% - var(--clg-width)) / 2);

  position: relative;
  isolation: isolate;
  min-height: 100%;
  background: var(--clg-page);
}
.clg-wait,
.clg-empty {
  margin: calc(var(--clg-sp-8) * 2) auto;
}
.clg-empty {
  padding: 0 var(--clg-edge);
  font-size: var(--clg-fs-base);
  color: var(--clg-text-muted);
  text-align: center;
}
</style>
