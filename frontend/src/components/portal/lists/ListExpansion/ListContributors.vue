<template>
  <div class="ale-side-block">
    <div class="ale-col-head">
      <h4>{{ $t('portal.lists.contributors') }}</h4>
    </div>
    <ul v-if="contributors.length" class="ale-contributors">
      <li
        v-for="c in contributors"
        :key="c.id"
        class="ale-contrib"
        :class="{ 'ale-contrib--out': c.muted }"
      >
        <MkAvatar
          :name="nameOf(c)"
          :src="c.avatar_url || null"
          :size="26"
          :tier="c.tier || 'bronze'"
          class="ale-contrib-avatar"
        />
        <span class="ale-contrib-name">
          {{ nameOf(c) }}
          <StaffBadge :badge="c.badge" />
        </span>
        <span v-if="c.is_owner_row" class="ale-contrib-owner">
          {{ $t('portal.lists.ownerBadge') }}
        </span>
        <template v-else-if="isOwner">
          <button
            v-if="c.muted"
            class="ale-contrib-btn"
            type="button"
            :title="$t('portal.lists.contributor.restore', { name: nameOf(c) })"
            :aria-label="$t('portal.lists.contributor.restore', { name: nameOf(c) })"
            @click="$emit('restore', c)"
          >
            <UserPlus :size="16" />
          </button>
          <button
            v-else
            class="ale-contrib-btn ale-contrib-btn--remove"
            type="button"
            :title="$t('portal.lists.contributor.remove', { name: nameOf(c) })"
            :aria-label="$t('portal.lists.contributor.remove', { name: nameOf(c) })"
            @click="$emit('remove', c)"
          >
            <UserX :size="16" />
          </button>
        </template>
      </li>
    </ul>
    <p v-else class="ale-empty">—</p>
    <p v-if="more > 0" class="ale-contrib-more">
      {{ $t('portal.lists.contributor.more', { n: more }, more) }}
    </p>
  </div>
</template>

<script setup>
import { UserPlus, UserX } from 'lucide-vue-next'
import { useListMemberName } from '@/composables/portal/useListMemberName'
import MkAvatar from '@/components/common/MkAvatar.vue'
import StaffBadge from '@/components/common/StaffBadge.vue'

const props = defineProps({
  contributors: { type: Array, required: true },
  // How many there are beyond those shown.
  more: { type: Number, default: 0 },
  isOwner: { type: Boolean, default: false },
})
defineEmits(['remove', 'restore'])

const memberName = useListMemberName()
// Only the owner, who may take one off, has to tell two nameless ones apart.
const nameOf = ({ username, id }) => memberName({ username, id: props.isOwner && id })
</script>

<style scoped>
.ale-side-block {
  margin-bottom: 16px;
}
.ale-col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.ale-col-head h4 {
  font-size: var(--portal-text-3xs);
  font-weight: var(--portal-font-black);
  color: rgb(255, 255, 255, 0.5);
  text-transform: uppercase;
  letter-spacing: var(--portal-tracking-eyebrow);
  margin: 0;
}
.ale-empty {
  color: rgb(255, 255, 255, 0.3);
  font-size: var(--portal-text-xs);
  padding: 12px 0;
  text-align: center;
}
.ale-contributors {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 320px;
  overflow-y: auto;
}
.ale-contrib {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  background: rgb(255, 255, 255, 0.03);
  font-size: var(--portal-text-sm);
}
.ale-contrib-avatar {
  flex-shrink: 0;
}
.ale-contrib-name {
  flex: 1;
  color: var(--portal-text-body);
  font-weight: var(--portal-font-medium);
  min-width: 0;
}
.ale-contrib--out .ale-contrib-avatar,
.ale-contrib--out .ale-contrib-name {
  opacity: 0.45;
}
.ale-contrib-more {
  margin: 6px 0 0;
  font-size: var(--portal-text-xs);
  color: var(--portal-text-secondary);
}
.ale-contrib-owner {
  font-size: var(--portal-text-4xs);
  font-weight: var(--portal-font-extrabold);
  padding: 2px 6px;
  border-radius: var(--portal-radius-xs);
  background: rgb(var(--accent-rgb), 0.18);
  color: var(--accent-300);
  text-transform: uppercase;
  letter-spacing: var(--portal-tracking-caps);
  flex-shrink: 0;
}
.ale-contrib-btn {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 44px;
  height: 44px;
  margin: -6px -8px -6px 0;
  background: transparent;
  border: none;
  border-radius: var(--portal-radius-md);
  color: var(--portal-text-secondary);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
@media (hover: hover) {
  .ale-contrib-btn:hover {
    color: var(--portal-text-primary);
  }
  .ale-contrib-btn--remove:hover {
    color: var(--portal-color-error-soft);
  }
}
.ale-contrib-btn:focus-visible {
  outline: var(--portal-focus-ring);
}
</style>
