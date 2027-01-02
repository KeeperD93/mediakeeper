<template>
  <section :aria-label="$t('portal.dailyDigest.sections.news')">
    <article class="ddc-news" :class="{ 'dd-news--new': main.isNew }">
      <div class="ddc-thumb">
        <img
          v-if="main.imageUrl && !imageFailed"
          :src="main.imageUrl"
          alt=""
          @error="imageFailed = true"
        />
        <Megaphone v-else :size="24" :stroke-width="1.8" aria-hidden="true" />
      </div>
      <div class="dd-grow">
        <div class="ddc-meta">
          <span v-if="main.isNew" class="dd-new-pill">
            <span class="dd-new-dot" />
            {{ $t('portal.dailyDigest.news.new') }}
          </span>
          <span class="dd-badge" :class="main.badgeClass">{{ $t(main.typeKey) }}</span>
          <span class="ddc-when">{{ main.date }}</span>
        </div>
        <h2 class="ddc-news-title">{{ main.title }}</h2>
        <div
          v-if="main.lead"
          ref="firstRef"
          class="ddc-text"
          :class="{ 'ddc-text--clamp': !mainOpen, 'ddc-text--cut': !mainOpen && clamped }"
          @focusin="revealFocus"
        >
          <NewsText :html="main.lead" />
        </div>
        <NewsText v-if="mainOpen && main.rest" class="ddc-text" :html="main.rest" />
      </div>
      <NewsReactions
        v-if="hasMore || main.reactions"
        :reactions="main.reactions"
        :over="main.over"
        @react="$emit('react', main.id, $event)"
      >
        <button
          v-if="hasMore"
          type="button"
          class="ddc-link-button"
          :aria-expanded="mainOpen ? 'true' : 'false'"
          @click="toggleMain"
        >
          {{
            $t(mainOpen ? 'portal.dailyDigest.news.readLess' : 'portal.dailyDigest.news.readMore')
          }}
        </button>
      </NewsReactions>
    </article>

    <div v-if="rows.length" class="ddc-box ddc-morelist">
      <template v-for="row in shownRows" :key="row.key">
        <DigestReleaseRow
          v-if="row.kind === DIGEST_ROW_KIND.RELEASE"
          :view="row.view"
          :open="openId === row.key"
          compact
          @toggle="toggleRow(row)"
        />
        <DigestBoostRow
          v-else-if="row.kind === DIGEST_ROW_KIND.BOOST"
          :boost="row.view"
          :open="openId === row.key"
          compact
          @toggle="toggleRow(row)"
        />
        <template v-else>
          <button
            type="button"
            class="ddc-row ddc-row-item"
            :aria-expanded="openId === row.key ? 'true' : 'false'"
            @click="toggleRow(row)"
          >
            <span
              v-if="row.view.isNew"
              class="dd-new-mini"
              role="img"
              :aria-label="$t('portal.dailyDigest.news.new')"
            />
            <span class="dd-badge" :class="row.view.badgeClass">{{ $t(row.view.typeKey) }}</span>
            <span class="ddc-row-title">{{ row.view.title }}</span>
            <span class="ddc-when">{{ row.view.date }}</span>
          </button>
          <div v-if="openId === row.key" class="ddc-rowbody">
            <NewsText :html="row.view.html" />
            <NewsReactions
              v-if="row.view.reactions"
              :reactions="row.view.reactions"
              :over="row.view.over"
              @react="$emit('react', row.view.id, $event)"
            />
          </div>
        </template>
      </template>
      <button
        v-if="readCount"
        type="button"
        class="ddc-row ddc-row-more"
        :aria-expanded="moreOpen ? 'true' : 'false'"
        @click="moreOpen = !moreOpen"
      >
        {{
          moreOpen
            ? $t('portal.dailyDigest.news.hideMore')
            : $t('portal.dailyDigest.news.moreCount', { n: readCount }, readCount)
        }}
      </button>
    </div>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Megaphone } from 'lucide-vue-next'
import { DIGEST_ROW_KIND } from '@/constants/dailyDigest'
import { newsLayout } from '@/utils/portal/dailyDigest'
import DigestBoostRow from './DigestBoostRow.vue'
import DigestReleaseRow from './DigestReleaseRow.vue'
import NewsReactions from './NewsReactions.vue'
import NewsText from './NewsText.vue'
import '@/assets/styles/portal/daily-digest-compact-news.css'

const props = defineProps({
  // Pinned first, then newest; newsLayout picks the card and orders the rows by kind.
  news: { type: Array, required: true },
  // The new Portal version, as a row of the list.
  release: { type: Object, default: null },
  // The XP boosts running now, a row each, always in sight.
  boosts: { type: Array, default: () => [] },
})
// `shown`: the news whose title is on screen. `seen`: the one whose whole text is.
const emit = defineEmits(['shown', 'read', 'seen', 'react', 'open-release'])

const layout = computed(() => newsLayout(props.news, props.release, props.boosts))
const main = computed(() => layout.value.main)
const rows = computed(() => layout.value.rows)

// Unread at opening stay in view; reading one must not hide it behind « +N ».
const unreadAtOpen = new Set(props.news.filter(item => item.is_new).map(item => item.id))
const isRead = row => row.kind === DIGEST_ROW_KIND.NEWS && !unreadAtOpen.has(row.key)
const readCount = computed(() => rows.value.filter(isRead).length)
const moreOpen = ref(false)
// « +N » shows the read items in their place in the list.
const shownRows = computed(() =>
  moreOpen.value ? rows.value : rows.value.filter(row => !isRead(row)),
)

function tellShown() {
  const inList = shownRows.value.filter(row => row.kind === DIGEST_ROW_KIND.NEWS)
  emit('shown', [main.value.id, ...inList.map(row => row.key)])
}
watch(moreOpen, tellShown)

const mainOpen = ref(false)
const openId = ref(null)
const imageFailed = ref(false)
const firstRef = ref(null)
const clamped = ref(false)
const hasMore = computed(() => Boolean(main.value.rest) || clamped.value)

function toggleMain() {
  mainOpen.value = !mainOpen.value
  if (mainOpen.value) emit('read', main.value.id)
}

// The keyboard on a link past the cut would be nowhere to be seen: the text opens.
function revealFocus({ target }) {
  if (mainOpen.value) return
  const cut = firstRef.value.getBoundingClientRect().bottom
  if (target.getBoundingClientRect().top >= cut) toggleMain()
}

// One row open at a time, under itself; a click anywhere on it closes it.
function toggleRow(row) {
  openId.value = openId.value === row.key ? null : row.key
  if (openId.value !== row.key) return
  if (row.kind === DIGEST_ROW_KIND.RELEASE) emit('open-release')
  else if (row.kind === DIGEST_ROW_KIND.NEWS) emit('read', row.key)
}

// The first block stops at two lines: « Read more » shows when it is cut.
function measure() {
  const el = firstRef.value
  if (el && !mainOpen.value) clamped.value = el.scrollHeight > el.clientHeight + 1
}

let observer = null
onMounted(() => {
  tellShown()
  measure()
  if (!hasMore.value) emit('seen', main.value.id)
  if (firstRef.value) {
    observer = new ResizeObserver(measure)
    observer.observe(firstRef.value)
  }
})
onBeforeUnmount(() => observer?.disconnect())
</script>
