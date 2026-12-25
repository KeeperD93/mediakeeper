<template>
  <p v-if="failed" class="tho-state">
    {{ $t('portal.admin.debug.holdersFailed') }}
    <MkButton variant="ghost" size="sm" icon="refresh-cw" class="mk-touch-mobile" @click="load">
      {{ $t('common.retry') }}
    </MkButton>
  </p>
  <p v-else-if="!holders" class="tho-state">{{ $t('common.loading') }}</p>
  <p v-else-if="!holders.length" class="tho-state">{{ $t('portal.admin.debug.holdersNone') }}</p>
  <ul v-else class="tho-list" tabindex="0" :aria-label="$t('portal.admin.debug.holders')">
    <li v-for="holder in holders" :key="holder.user_id" class="tho-row">
      <span class="tho-who">
        <span class="tho-name">{{ holder.display_name }}</span>
        <span class="tho-login">@{{ holder.username }}</span>
        <span v-if="!holder.counted" class="tho-out">
          {{ $t('portal.admin.debug.holderNotCounted') }}
        </span>
      </span>
      <span class="tho-date">
        {{
          holder.unlocked_at
            ? localizedDate(holder.unlocked_at)
            : $t('portal.admin.debug.holderNoDate')
        }}
      </span>
    </li>
  </ul>
</template>

<script setup>
import { ref, watch } from 'vue'
import MkButton from '@/components/common/MkButton.vue'
import { usePortalAdminDebug } from '@/composables/portal/usePortalAdminDebug'
import { localizedDate } from '@/utils/datetime'

const props = defineProps({
  trophy: { type: Object, required: true },
})

const { listHolders } = usePortalAdminDebug()
const holders = ref(null)
const failed = ref(false)

async function load() {
  const asked = props.trophy
  failed.value = false
  try {
    const found = await listHolders(asked.id)
    if (asked === props.trophy) holders.value = found
  } catch (err) {
    if (asked !== props.trophy) return
    console.error('[TrophyHolders.load]', err)
    failed.value = true
  }
}

// The catalogue read again is made of new objects: its holders may have changed as well.
watch(() => props.trophy, load, { immediate: true })
</script>

<style scoped>
.tho-state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.tho-list {
  display: flex;
  flex-direction: column;
  max-height: 320px;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}
.tho-list:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
.tho-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-3);
  padding-block: var(--space-1);
  font-size: var(--text-xs);
}
.tho-row + .tho-row {
  border-top: var(--border-width-thin) solid var(--border-default);
}
.tho-who {
  display: flex;
  flex-wrap: wrap;
  column-gap: var(--space-2);
  min-width: 0;
}
.tho-name {
  color: var(--text-primary);
  overflow-wrap: anywhere;
}
.tho-login {
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.tho-out {
  color: var(--color-warning);
}
.tho-date {
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}
</style>
