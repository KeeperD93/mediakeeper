<template>
  <div class="tab-panel">
    <div class="tools-grid">
      <div class="glass-card tool-card">
        <div class="tool-head">
          <Upload :size="18" class="tool-ico-accent" />
          <h3 class="tool-title">{{ $t('stats.importJellystats') }}</h3>
        </div>
        <p class="tool-desc">{{ $t('stats.importBackupDesc') }}</p>
        <div role="status">
          <div v-if="importStatus" class="tool-status" :class="importStatus.type">
            {{ importStatus.text }}
          </div>
        </div>
        <label class="tool-btn-accent tool-action">
          <Plus :size="14" />
          {{ $t('stats.chooseFile') }}
          <input
            type="file"
            accept=".json,.jsonl"
            class="sr-only"
            :disabled="importing"
            @change="onFilePicked"
          />
        </label>
      </div>
      <div class="glass-card tool-card">
        <div class="tool-head">
          <Trash2 :size="18" class="tool-ico-danger" />
          <h3 class="tool-title">{{ $t('stats.purge') }}</h3>
        </div>
        <p class="tool-desc">{{ $t('stats.purgeDesc') }}</p>
        <div role="status">
          <div v-if="purgeStatus" class="tool-status" :class="purgeStatus.type">
            {{ purgeStatus.text }}
          </div>
        </div>
        <MkButton
          class="tool-action"
          variant="danger"
          icon="trash-2"
          :disabled="importing"
          @click="purgeJellystats"
        >
          {{ $t('stats.purgeBtn') }}
        </MkButton>
      </div>
      <div class="glass-card tool-card">
        <div class="tool-head">
          <RefreshCw :size="18" class="tool-ico-accent" />
          <h3 class="tool-title">{{ $t('stats.migration') }}</h3>
        </div>
        <p class="tool-desc">{{ $t('stats.migrationDesc') }}</p>
        <MkButton
          class="tool-action"
          variant="primary"
          icon="refresh-cw"
          @click="repairLibraryNames"
        >
          {{ $t('stats.launch') }}
        </MkButton>
      </div>
      <div class="glass-card tool-card">
        <div class="tool-head">
          <Tags :size="18" class="tool-ico-accent" />
          <h3 class="tool-title">{{ $t('stats.episodeGenres.title') }}</h3>
        </div>
        <p class="tool-desc">{{ $t('stats.episodeGenres.desc') }}</p>
        <div role="status">
          <div v-if="genresStatus" class="tool-status" :class="genresStatus.type">
            {{ genresStatus.text }}
          </div>
        </div>
        <MkButton
          class="tool-action"
          variant="primary"
          icon="refresh-cw"
          :loading="genresRunning"
          @click="repairEpisodeGenres"
        >
          {{ $t('stats.launch') }}
        </MkButton>
      </div>
    </div>
    <div class="glass-card tool-card tool-card-excl">
      <div class="tool-head">
        <Ban :size="18" class="tool-ico-accent" />
        <h3 class="tool-title">{{ $t('stats.exclusions') }}</h3>
      </div>
      <p class="tool-desc">{{ $t('stats.exclusionsDesc') }}</p>
      <StatsExclusions />
    </div>

    <StatsRecreatedCard />

    <StatsRepairOverlay
      :open="repairOpen"
      :running="repairRunning"
      :result="repairResult"
      :error="repairError"
      @close="repairOpen = false"
    />
  </div>
</template>

<script setup>
import { Ban, Plus, RefreshCw, Tags, Trash2, Upload } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import StatsExclusions from '@/components/stats/StatsExclusions.vue'
import StatsRecreatedCard from '@/components/stats/StatsRecreatedCard.vue'
import StatsRepairOverlay from '@/components/stats/StatsRepairOverlay.vue'
import { useStatsTools } from '@/composables/useStatsTools'

const {
  importing,
  importStatus,
  purgeStatus,
  repairOpen,
  repairRunning,
  repairResult,
  repairError,
  importJellystats,
  purgeJellystats,
  repairLibraryNames,
  genresRunning,
  genresStatus,
  repairEpisodeGenres,
} = useStatsTools()

// Cleared once the import ends: the same file can then be imported again, but
// picking it again mid-upload starts no second import.
async function onFilePicked(e) {
  const file = e.target.files[0]
  if (file) await importJellystats(file)
  e.target.value = ''
}
</script>
