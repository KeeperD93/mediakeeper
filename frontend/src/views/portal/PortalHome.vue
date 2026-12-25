<template>
  <div class="pt-home">
    <HeroBanner
      v-if="heroItems.length"
      :item="heroItems[heroIndex]"
      :next-item="heroItems[(heroIndex + 1) % heroItems.length]"
      :current-index="heroIndex"
      :total-items="heroItems.length"
      :rank="heroIndex >= featuredCount ? heroIndex - featuredCount + 1 : 0"
      :is-featured="heroIndex < featuredCount"
      @request="handleRequest(heroItems[heroIndex])"
      @detail="showDetail(heroItems[heroIndex])"
      @goto="gotoHero"
      @trailer-open="heroPaused = true"
      @trailer-close="heroPaused = false"
    />
    <!-- Holds the banner's place while it loads. Same class, so the same
         height — which depends on the window only, never on the content —
         and the rows below never get pushed down when the banner lands.
         Empty space, not a grey slab: the banner fades into it. -->
    <div v-else-if="heroExpected" class="pt-hero" aria-hidden="true" />

    <div class="pt-home-body">
      <PortalSetupNotice />

      <!-- Every row that has not answered yet holds its own place, so each
           one lands without pushing the others down. A row the server
           answered with nothing simply leaves, once. -->

      <!-- 1. Top 20 du mois sur Emby — NON cliquable -->
      <Top20Carousel
        v-if="top20.length"
        :title="$t('portal.sections.top20')"
        :items="top20.slice(0, 20)"
        @select="showDetail"
      />
      <PortalRowSkeleton v-else-if="!answered.top20" />

      <!-- 2. Recommended for you -->
      <PortalHomeRow
        :title="$t('portal.sections.recommended')"
        :items="recommended"
        :answered="answered.recommended"
        :title-route="{ name: 'portal-category', params: { type: 'recommended-full' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 3. Films populaires -->
      <PortalHomeRow
        :title="$t('portal.sections.popularMovies')"
        :items="popularMovies"
        :answered="answered.popularMovies"
        :title-route="{ name: 'portal-category', params: { type: 'popular-movies' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 4. Popular series -->
      <PortalHomeRow
        :title="$t('portal.sections.popularTv')"
        :items="popularTv"
        :answered="answered.popularTv"
        :title-route="{ name: 'portal-category', params: { type: 'popular-tv' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 5. Because you watched X — NOT clickable (personal pivot) -->
      <PortalHomeRow
        :title="becauseYouWatchedTitle"
        :items="becauseYouWatchedItems"
        :answered="answered.becauseYouWatched"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 6. Genre categories — plain heading, clickable cards -->
      <CategoryCards
        v-if="!catalogMissing"
        :title="$t('portal.sections.genres')"
        :items="genres"
        @select="goGenre"
      />

      <!-- 7. Recently added to Emby — scroll-triggered hero. Poster clicks
             are handled internally (they move the hero strip), so the hero
             exposes no navigation emit; the "Plus d'infos" button emits
             @detail, the only thing routed to the detail page. The 21st card
             is an Emby-branded "See more" shortcut to the full paginated
             recently-added list. -->
      <EmbyRecentHero
        v-if="recentEmby.length"
        :items="recentEmby"
        @detail="showDetail"
        @request="handleRequest"
      />

      <!-- 8. Prochainement -->
      <PortalHomeRow
        :title="$t('portal.sections.upcoming')"
        :items="upcoming"
        :answered="answered.upcoming"
        :title-route="{ name: 'portal-category', params: { type: 'upcoming' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 9. Top rated this year -->
      <PortalHomeRow
        :title="topRatedYearTitle"
        :items="topRatedYear"
        :answered="answered.topRatedYear"
        :title-route="{ name: 'portal-category', params: { type: 'top-rated-year' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 10. Platforms of the country of the instance -->
      <CategoryCards
        v-if="shownPlatforms.length || !answered.platforms"
        :title="$t('portal.sections.platforms')"
        :items="shownPlatforms"
        @select="goPlatform"
      />

      <!-- 11. Oscars & award winners -->
      <PortalHomeRow
        :title="$t('portal.sections.oscars')"
        :items="oscars"
        :answered="answered.oscars"
        :title-route="{ name: 'portal-category', params: { type: 'oscars' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 12. Family-friendly -->
      <PortalHomeRow
        :title="$t('portal.sections.family')"
        :items="family"
        :answered="answered.family"
        :title-route="{ name: 'portal-category', params: { type: 'family' } }"
        @select="showDetail"
        @request="handleRequest"
      />

      <!-- 13. Animation — series only -->
      <PortalHomeRow
        :title="$t('portal.sections.animation')"
        :items="animation"
        :answered="answered.animation"
        :title-route="{ name: 'portal-category', params: { type: 'animation' } }"
        @select="showDetail"
        @request="handleRequest"
      />
    </div>

    <RequestModal
      v-if="requestItem"
      :item="requestItem"
      :is-admin="isAdmin"
      @close="requestItem = null"
      @done="onRequestDone"
    />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onActivated } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { usePortalHomeData } from '@/composables/portal/usePortalHomeData'
import { usePortalSetup } from '@/composables/portal/usePortalSetup'
import { useRequestStatus } from '@/composables/portal/useRequestStatus'
import { usePortalRequestFeedback } from '@/composables/portal/usePortalRequestFeedback'
import HeroBanner from '@/components/portal/HeroBanner.vue'
import Top20Carousel from '@/components/portal/Top20Carousel.vue'
import EmbyRecentHero from '@/components/portal/EmbyRecentHero.vue'
import CategoryCards from '@/components/portal/CategoryCards.vue'
import PortalHomeRow from '@/components/portal/PortalHomeRow.vue'
import PortalRowSkeleton from '@/components/portal/PortalRowSkeleton.vue'
import PortalSetupNotice from '@/components/portal/PortalSetupNotice.vue'
import RequestModal from '@/components/portal/RequestModal.vue'
import { buildGenres, PLATFORMS } from '@/constants/portal-home'
import { MEDIA_TYPE, isTv } from '@/constants/media'
import { USER_ROLE } from '@/constants/auth'

import '@/assets/styles/portal/home.css'

const router = useRouter()
const { t } = useI18n()
const { apiPost } = useApi()
const { profile } = usePortalAuth()
const { catalogMissing } = usePortalSetup()

const { markRequested } = useRequestStatus()
const { presentRequestResult } = usePortalRequestFeedback()
const isAdmin = computed(() => profile.value?.role === USER_ROLE.ADMIN)
const requestItem = ref(null)

const {
  top20,
  popularMovies,
  popularTv,
  recentEmby,
  upcoming,
  topRatedYear,
  recommended,
  oscars,
  family,
  animation,
  becauseYouWatched,
  platforms,
  answered,
  heroItems,
  heroExpected,
  heroIndex,
  heroPaused,
  featuredCount,
  gotoHero,
  loadAllData,
} = usePortalHomeData()

const currentYear = new Date().getFullYear()
const topRatedYearTitle = computed(() => t('portal.sections.topRatedYear', { year: currentYear }))
const becauseYouWatchedTitle = computed(() =>
  t('portal.sections.becauseYouWatched', { title: becauseYouWatched.value.pivot?.title || '' }),
)
// Titles picked from what the reader watched only mean something next to
// the title they were picked from: no pivot, no row.
const becauseYouWatchedItems = computed(() =>
  becauseYouWatched.value.pivot ? becauseYouWatched.value.items || [] : [],
)

const genres = computed(() => buildGenres(t))
const shownPlatforms = computed(() => PLATFORMS.filter(({ key }) => platforms.value.includes(key)))

function showDetail(item) {
  const type = item.media_type || MEDIA_TYPE.MOVIE
  const id = item.tmdb_id || item.id
  router.push({ name: 'portal-media-detail', params: { type, id } })
}

// Genre card click → paginated discover page. The backend recognises
// slugs prefixed with "genre-" and applies the per-media-type genre
// filters registered in CATEGORY_FILTERS.
function goGenre(g) {
  router.push({ name: 'portal-category', params: { type: `genre-${g.key}` } })
}

function goPlatform(plat) {
  router.push({ name: 'portal-provider', params: { slug: plat.key } })
}

function onRequestDone(payload) {
  if (requestItem.value) {
    markRequested(requestItem.value.tmdb_id || requestItem.value.id, {
      retry_count: payload?.retry_count || 0,
      request_id: payload?.id || null,
    })
  }
  requestItem.value = null
}

async function handleRequest(item) {
  if (isAdmin.value) {
    requestItem.value = item
    return
  }
  if (isTv(item)) {
    requestItem.value = item
    return
  }
  let res = null
  let errorCode = null
  try {
    res = await apiPost('/api/portal/requests', {
      tmdb_id: item.tmdb_id || item.id,
      media_type: MEDIA_TYPE.MOVIE,
      title: item.title,
      year: item.year ? parseInt(item.year) : null,
      poster_url: item.poster_url || item.poster || '',
    })
  } catch (e) {
    errorCode = e?.message || null
  }
  if (res?.success) {
    markRequested(item.tmdb_id || item.id)
  }
  presentRequestResult(res, errorCode)
}

onMounted(loadAllData)
onActivated(loadAllData)
</script>
