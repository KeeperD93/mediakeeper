<template>
  <div>
    <div class="mm-info-name">{{ file.name }}</div>
    <div class="mm-info-section-title">
      <FileText :size="11" />
      {{ $t('mediaManager.fileSection') }}
    </div>
    <div class="mm-info-grid">
      <span class="mm-info-label">{{ $t('mediaManager.fileSize') }}</span>
      <span class="mm-info-val">
        {{ formatBytes(data?.size_bytes || file.size) }}
      </span>
      <span class="mm-info-label">{{ $t('mediaManager.fileDuration') }}</span>
      <span class="mm-info-val">
        {{ formatDuration(data?.duration_seconds) || '—' }}
      </span>
      <span class="mm-info-label">{{ $t('mediaManager.fileBitrate') }}</span>
      <span class="mm-info-val">
        {{ formatBitrate(data?.overall_bitrate_bps, locale) || '—' }}
      </span>
      <span class="mm-info-label">{{ $t('mediaManager.fileModified') }}</span>
      <span class="mm-info-val">
        {{
          file.mtime
            ? localizedDate(new Date(file.mtime * 1000), {
                day: '2-digit',
                month: 'long',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
              })
            : '—'
        }}
      </span>
      <span class="mm-info-label">{{ $t('mediaManager.filePath') }}</span>
      <span class="mm-info-val mm-info-path">{{ file.path }}</span>
    </div>
    <template v-if="data?.video_tracks?.length">
      <div class="mm-info-section-title">
        <Video :size="11" />
        {{ $t('mediaManager.videoSection') }}
      </div>
      <div v-for="(t, ti) in data.video_tracks" :key="'v' + ti" class="mm-track-card">
        <div class="mm-track-badges">
          <span v-if="t.codec" class="mm-track-badge mm-badge-codec">{{ t.codec }}</span>
          <span v-if="t.hdr_type" class="mm-track-badge mm-badge-hdr">
            {{ hdrLabel(t.hdr_type) }}
          </span>
          <span v-if="t.resolution" class="mm-track-badge">{{ t.resolution }}</span>
          <span v-if="t.fps" class="mm-track-badge">{{ t.fps }}</span>
          <span v-if="t.bitrate_bps" class="mm-track-badge">
            {{ formatBitrate(t.bitrate_bps, locale) }}
          </span>
          <span v-if="t.profile" class="mm-track-badge mm-badge-dim">{{ t.profile }}</span>
        </div>
        <div v-if="t.title" class="mm-track-title">{{ t.title }}</div>
      </div>
    </template>
    <template v-if="data?.audio_tracks?.length">
      <div class="mm-info-section-title">
        <Volume2 :size="11" />
        {{
          $t('mediaManager.audioTracksWithCount', {
            count: data.audio_tracks.length,
          })
        }}
      </div>
      <div
        v-for="(t, ti) in data.audio_tracks"
        :key="'a' + ti"
        class="mm-track-card"
        :class="{ 'mm-track-default': t.is_default }"
      >
        <div class="mm-track-badges">
          <span v-if="t.language_code" class="mm-track-badge mm-badge-lang">
            {{ languageLabel(t.language_code, $t) }}
          </span>
          <span v-if="t.codec" class="mm-track-badge mm-badge-codec">{{ t.codec }}</span>
          <span v-if="t.channels" class="mm-track-badge">
            {{ channelsLabel(t.channels, $t) }}
          </span>
          <span v-if="t.bitrate_bps" class="mm-track-badge">
            {{ formatBitrate(t.bitrate_bps, locale) }}
          </span>
          <span v-if="t.is_default" class="mm-track-badge mm-badge-default">
            {{ $t('mediaManager.trackDefault') }}
          </span>
          <span v-if="t.is_commentary" class="mm-track-badge mm-badge-dim">
            {{ $t('mediaManager.trackComment') }}
          </span>
        </div>
        <div v-if="t.title" class="mm-track-title">{{ t.title }}</div>
      </div>
    </template>
    <template v-if="data?.subtitle_tracks?.length">
      <div class="mm-info-section-title">
        <Captions :size="11" />
        {{
          $t('mediaManager.subtitleTracksWithCount', {
            count: data.subtitle_tracks.length,
          })
        }}
      </div>
      <div
        v-for="(t, ti) in data.subtitle_tracks"
        :key="'s' + ti"
        class="mm-track-card"
        :class="{ 'mm-track-default': t.is_default }"
      >
        <div class="mm-track-badges">
          <span v-if="t.language_code" class="mm-track-badge mm-badge-lang">
            {{ languageLabel(t.language_code, $t) }}
          </span>
          <span v-if="t.codec" class="mm-track-badge mm-badge-dim">{{ t.codec }}</span>
          <span v-if="t.is_forced" class="mm-track-badge mm-badge-warn">
            {{ $t('mediaManager.trackForced') }}
          </span>
          <span v-if="t.is_hearing_impaired" class="mm-track-badge mm-badge-dim">SDH</span>
          <span v-if="t.is_default" class="mm-track-badge mm-badge-default">
            {{ $t('mediaManager.trackDefault') }}
          </span>
        </div>
        <div v-if="t.title" class="mm-track-title">{{ t.title }}</div>
      </div>
    </template>
    <template v-if="parsed && Object.keys(parsed).length">
      <div class="mm-info-section-title">{{ $t('mediaManager.detectedFromName') }}</div>
      <div class="mm-info-grid">
        <template v-for="(val, key) in parsed" :key="key">
          <span class="mm-info-label">{{ metaKeyLabel(key) }}</span>
          <span class="mm-info-val">
            <span v-if="key === 'langues'" class="mm-info-tags">
              <span v-for="tag in val.split(', ')" :key="tag" class="mm-lang-tag mm-lang-tag-sm">
                {{ tag }}
              </span>
            </span>
            <span v-else-if="key === 'team'" class="mm-info-team">{{ val }}</span>
            <span v-else>{{ val }}</span>
          </span>
        </template>
      </div>
    </template>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { Captions, FileText, Video, Volume2 } from 'lucide-vue-next'
import { formatBytes } from '@/utils/bytes'
import { localizedDate } from '@/utils/datetime'
import {
  formatDuration,
  formatBitrate,
  hdrLabel,
  channelsLabel,
  languageLabel,
} from '@/utils/mediaMeta'

/** All that is known of a file: what it holds, once it was read, and what its name says. */
defineProps({
  file: { type: Object, required: true },
  data: { type: Object, default: null },
  parsed: { type: Object, default: null },
})
// Aliased: the template uses ``t`` as the per-track v-for variable.
const { t: translate, locale } = useI18n()

function metaKeyLabel(key) {
  // Labels for the filename-parsed metadata grid, localized per viewer.
  // Unknown keys (no i18n entry) fall back to the raw key.
  const k = `mediaManager.detectedFields.${key}`
  const label = translate(k)
  return label === k ? key : label
}
</script>

<style scoped>
/* The sign of a section stays on the line of its words. */
.mm-info-section-title {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}
/* File path: multiline wrap + muted small text */
.mm-info-path {
  font-size: 0.63rem;
  word-break: break-all;
  color: var(--text-muted);
}
/* Smaller size for language tags inside the metadata grid */
.mm-lang-tag-sm {
  font-size: 0.6rem;
}
</style>
