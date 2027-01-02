<template>
  <div class="nau">
    <div class="nau-kinds" role="group" :aria-label="$t('portal.admin.news.audience.title')">
      <MkButton
        v-for="kind in KINDS"
        :key="kind"
        :variant="show === kind ? 'primary' : 'ghost'"
        size="sm"
        class="mk-touch-mobile"
        :aria-pressed="show === kind ? 'true' : 'false'"
        @click="pick(kind)"
      >
        {{ $t(`portal.admin.news.audience.${kind}`, { n: localizedNumber(countOf(kind)) }) }}
      </MkButton>
    </div>

    <p v-if="!items && !failed" class="nau-note">{{ $t('common.loading') }}</p>
    <p v-else-if="items && !items.length" class="nau-note">
      {{ none }}
    </p>
    <ul v-else-if="items" class="nau-list">
      <!-- A member may come twice, when somebody else opened it between two pages. -->
      <li v-for="(member, index) in items" :key="index" class="nau-row">
        <span class="nau-who">
          <span class="nau-name">{{ member.name ?? $t('portal.polls.deletedAccount') }}</span>
          <span v-if="member.username" class="nau-username">@{{ member.username }}</span>
        </span>
        <span class="nau-did">
          <span>{{ $t('portal.admin.news.audience.seenOn', { date: when(member.seen_at) }) }}</span>
          <span v-if="member.opens">{{ openings(member) }}</span>
          <span v-if="member.reaction">
            <span aria-hidden="true">{{ NEWS_REACTION_SMILEY[member.reaction] }}</span>
            {{
              $t('portal.admin.news.audience.reactedOn', {
                name: $t(`portal.news.reactions.names.${member.reaction}`),
                date: when(member.reacted_at),
              })
            }}
          </span>
        </span>
      </li>
    </ul>

    <p v-if="failed" class="nau-note" role="alert">
      {{ $t('common.apiError.loadFailed') }}
      <MkButton variant="ghost" size="sm" icon="refresh-cw" class="mk-touch-mobile" @click="retry">
        {{ $t('common.retry') }}
      </MkButton>
    </p>
    <MkButton
      v-else-if="hasMore"
      variant="ghost"
      size="sm"
      class="mk-touch-mobile"
      :loading="loading"
      @click="loadMore"
    >
      {{ $t('common.loadMore') }}
    </MkButton>
    <p v-if="!countedFromStart" class="nau-note">{{ $t('portal.admin.news.uncounted.why') }}</p>
    <p class="nau-note">{{ $t('portal.admin.news.audience.hint') }}</p>
  </div>
</template>

<script setup>
import { computed, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { useNewsAudience } from '@/composables/portal/useNewsAudience'
import { NEWS_AUDIENCE, NEWS_REACTION_SMILEY } from '@/constants/newsActivity'
import { localizedDateTime } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'
import { reactionsOf } from '@/utils/portal/newsStats'

const KINDS = Object.values(NEWS_AUDIENCE)

const props = defineProps({
  newsId: { type: Number, required: true },
  /** The numbers of the row it unfolds under, until its own are read. */
  stats: { type: Object, required: true },
  /** False for what was out before its views and openings were counted. */
  countedFromStart: { type: Boolean, required: true },
})
// The numbers of now, for that row.
const emit = defineEmits(['counted'])

const { t } = useI18n()
const { show, items, stats, loading, failed, hasMore, pick, loadMore, retry } = useNewsAudience(
  props.newsId,
)

const countOf = kind =>
  kind === NEWS_AUDIENCE.REACTED ? reactionsOf(props.stats) : props.stats[kind]

const none = computed(() => {
  const isKnown = props.countedFromStart || show.value === NEWS_AUDIENCE.REACTED
  return t(`portal.admin.news.${isKnown ? 'audience.none' : 'uncounted'}.${show.value}`)
})

const when = iso => localizedDateTime(iso, { dateStyle: 'medium', timeStyle: 'short' })

function openings({ opens, first_opened_at: first, last_opened_at: last }) {
  const named = { n: localizedNumber(opens), first: when(first), last: when(last) }
  return t('portal.admin.news.audience.openedOn', named, opens)
}

watch(stats, now => now && emit('counted', now))
onMounted(() => pick(NEWS_AUDIENCE.SEEN))
</script>

<style scoped>
.nau {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-3);
}
.nau-kinds {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.nau-list {
  align-self: stretch;
  margin: 0;
  padding: 0;
  list-style: none;
}
.nau-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: var(--space-1) var(--space-4);
  padding-block: var(--space-2);
  color: var(--text-primary);
  font-size: var(--text-sm);
}
.nau-row + .nau-row {
  border-top: var(--border-width-thin) solid var(--border-default);
}
.nau-who {
  flex: 1 1 160px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.nau-name {
  margin-right: var(--space-2);
  font-weight: var(--font-medium);
}
.nau-username {
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.nau-did {
  display: flex;
  flex: 2 1 260px;
  flex-direction: column;
  gap: var(--space-half);
  color: var(--text-secondary);
  font-size: var(--text-xs);
}
.nau-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
</style>
