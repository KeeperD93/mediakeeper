<template>
  <div class="msu">
    <p class="msu-who">
      <span class="msu-name">{{ user.display_name }}</span>
      <span class="msu-login">@{{ user.username }}</span>
    </p>
    <dl class="msu-facts">
      <div>
        <dt>{{ $t('portal.admin.debug.levelSection') }}</dt>
        <dd>{{ member.level }}</dd>
      </div>
      <div>
        <dt>{{ $t('portal.admin.debug.xpTotal') }}</dt>
        <dd>{{ localizedNumber(member.xp) }}</dd>
      </div>
      <div>
        <dt>{{ $t('portal.admin.debug.achievementSection') }}</dt>
        <dd>{{ held }} / {{ member.items.length }}</dd>
      </div>
    </dl>
    <div class="msu-bar" aria-hidden="true">
      <span class="msu-fill" :style="{ width: `${levelBarPercent(member.level, member.xp)}%` }" />
    </div>
    <p class="pt-debug-sub">
      {{
        member.level >= MAX_LEVEL
          ? $t('portal.admin.debug.levelMax')
          : $t('portal.admin.debug.levelNext', {
              n: localizedNumber(xpForLevel(member.level + 1) - member.xp),
              level: member.level + 1,
            })
      }}
    </p>
    <p v-if="!member.earns" class="pt-debug-warn">{{ $t('portal.admin.debug.memberEarnsNone') }}</p>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { levelBarPercent, xpForLevel } from '@/composables/portal/useProfileXp'
import { MAX_LEVEL } from '@/constants/portal'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  user: { type: Object, required: true },
  /** Their XP, their level, whether they earn, and how far they are on each trophy. */
  member: { type: Object, required: true },
})

const held = computed(() => props.member.items.filter(standing => standing.unlocked).length)
</script>

<style scoped>
.msu {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.msu-who {
  display: flex;
  flex-wrap: wrap;
  gap: 0 var(--space-2);
  align-items: baseline;
  margin: 0;
}
.msu-name {
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  color: var(--text-primary);
  overflow-wrap: anywhere;
}
.msu-login {
  font-size: var(--text-xs);
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.msu-facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-2);
  margin: 0;
}
.msu-facts > div {
  padding: var(--space-2) var(--space-3);
  background: var(--bg-tertiary);
  border-radius: var(--radius-sm);
}
.msu-facts dt {
  font-size: var(--text-2xs);
  color: var(--text-muted);
}
.msu-facts dd {
  margin: 0;
  font-size: var(--text-md);
  font-weight: var(--font-bold);
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}
.msu-bar {
  height: 4px;
  overflow: hidden;
  background: var(--border-intense);
  border-radius: var(--radius-pill);
}
.msu-fill {
  display: block;
  height: 100%;
  background: var(--accent-400);
}
</style>
