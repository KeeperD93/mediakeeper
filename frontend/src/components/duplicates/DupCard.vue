<template>
  <div class="doub-card">
    <div class="doub-poster">
      <img
        v-if="item.poster"
        :src="item.poster"
        class="doub-poster-img"
        @error="e => (e.target.style.display = 'none')"
      />
      <div v-else class="doub-poster-ph"><Film class="w-8 h-8" :stroke-width="1.5" /></div>
      <span v-if="item.year" class="doub-year">{{ item.year }}</span>
    </div>
    <div class="doub-info">
      <div class="doub-info-header">
        <div>
          <h3 class="doub-title">{{ item.title }}</h3>
          <p class="doub-versions">
            {{ item.sources.length }} {{ $t('duplicates.versions') }} · {{ reclaimableFor(item) }}
            {{ $t('duplicates.reclaimable') }}
          </p>
        </div>
        <div class="doub-info-btns">
          <button
            v-if="bestSource(item) && !item.differs_by"
            class="doub-suggest-btn"
            :title="$t('duplicates.keepBest')"
            @click="emit('keep', item, bestSource(item))"
          >
            <Zap class="ic-sm" />
            {{ $t('duplicates.keepBestBtn') }}
          </button>
          <button
            class="doub-compare-btn"
            :class="{ active: isCompareOpen }"
            @click="emit('toggle-compare', item.id)"
          >
            <Files class="ic-sm" />
            {{ $t('duplicates.compare') }}
          </button>
          <button class="doub-ignore-btn" @click="emit('ignore', item)">
            <EyeOff class="ic-sm" />
            {{ $t('duplicates.ignore') }}
          </button>
        </div>
      </div>

      <p v-if="item.differs_by" class="doub-notice">
        {{ $t(`duplicates.differs.${item.differs_by}`) }} {{ $t('duplicates.rulesLeaveThem') }}
      </p>

      <!-- Compare panel -->
      <div v-if="isCompareOpen" class="doub-compare">
        <table class="cmp-table">
          <thead>
            <tr>
              <th>{{ $t('duplicates.file') }}</th>
              <th>{{ $t('duplicates.resolution') }}</th>
              <th>{{ $t('duplicates.codec') }}</th>
              <th>{{ $t('duplicates.size') }}</th>
              <th>{{ $t('subtitles.languages') }}</th>
              <th>{{ $t('duplicates.score') }}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(src, si) in item.sources"
              :key="si"
              :class="{ 'cmp-best': isBest(item, src) }"
            >
              <td class="cmp-file" :title="names[si]">{{ names[si] }}</td>
              <td>{{ src.resolution }}</td>
              <td>{{ src.codec }}</td>
              <td>{{ fmtSize(src.size_bytes) }}</td>
              <td class="cmp-languages">
                <p v-for="line in spoken(src, Infinity)" :key="line">{{ line }}</p>
              </td>
              <td>
                <span class="cmp-score" :style="{ color: scoreColor(srcScore(src)) }">
                  {{ srcScore(src) }}
                </span>
              </td>
              <td class="cmp-actions">
                <button class="doub-keep-btn" @click="emit('keep', item, src)">
                  {{ $t('duplicates.keep') }}
                </button>
                <button class="doub-delete-btn" @click="emit('delete', item, src)">
                  {{ $t('duplicates.delete') }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Sources (default view) -->
      <div v-else class="doub-sources">
        <div
          v-for="(src, si) in item.sources"
          :key="si"
          class="doub-source"
          :class="{ 'doub-source-best': isBest(item, src) }"
        >
          <div class="doub-source-info">
            <p class="doub-filename" :title="names[si]">{{ names[si] }}</p>
            <div class="doub-tags">
              <span class="doub-tag">{{ src.resolution || 'N/A' }}</span>
              <span class="doub-tag">{{ src.codec || 'N/A' }}</span>
              <span class="doub-tag">{{ fmtSize(src.size_bytes) }}</span>
              <span v-for="line in spoken(src)" :key="line" class="doub-tag">{{ line }}</span>
              <span v-if="item.differs_by && apart(src)" class="doub-tag doub-tag-apart">
                {{ apart(src) }}
              </span>
              <span
                v-if="src.shared"
                class="doub-tag doub-tag-apart"
                :title="$t('duplicates.sharedWarning')"
              >
                {{ $t('duplicates.shared') }}
              </span>
              <span v-if="isBest(item, src)" class="doub-tag doub-tag-best">
                ★ {{ $t('duplicates.best') }}
              </span>
            </div>
          </div>
          <div class="doub-source-acts">
            <button class="doub-keep-btn" @click="emit('keep', item, src)">
              {{ $t('duplicates.keep') }}
            </button>
            <button class="doub-delete-btn" @click="emit('delete', item, src)">
              {{ $t('duplicates.deleteFile') }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { EyeOff, Files, Film, Zap } from 'lucide-vue-next'
import { fmtSize } from '@/utils/statsFormat'
import {
  bestSource,
  formatDuration,
  isBest,
  languageNames,
  reclaimableFor,
  scoreColor,
  srcScore,
  tellApart,
} from '@/utils/duplicates'

const props = defineProps({
  item: { type: Object, required: true },
  isCompareOpen: { type: Boolean, default: false },
})
const emit = defineEmits(['keep', 'delete', 'ignore', 'toggle-compare'])
const { t, locale } = useI18n()

// Two files of one name are told apart by their folders.
const names = computed(() => {
  const { sources } = props.item
  const own = sources.map(src => src.name)
  return new Set(own).size === own.length ? own : tellApart(sources.map(src => src.path))
})

// A disc may hold thirty subtitles: a tag names the first ones.
const MOST_NAMED = 3
function named(codes, most) {
  const names = languageNames(codes, locale.value, t('duplicates.unknownLanguage'))
  const more = names.length - most
  return names.slice(0, most).join(', ') + (more > 0 ? ` +${more}` : '')
}
const spoken = (src, most = MOST_NAMED) =>
  [
    t('duplicates.audioIn', { languages: named(src.audio, most) }),
    src.subtitles.length && t('duplicates.subtitlesIn', { languages: named(src.subtitles, most) }),
  ].filter(Boolean)

// What sets a file apart from the others of its title: its episodes and its length.
const apart = src =>
  [src.episodes, src.duration_s && formatDuration(src.duration_s)].filter(Boolean).join(' · ')
</script>
