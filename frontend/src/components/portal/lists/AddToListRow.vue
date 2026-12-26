<template>
  <button type="button" :title="lst.can_add ? '' : $t('portal.lists.addTo.readOnlyHint')">
    <span class="atl-row-name">
      {{ lst.name }}
      <span v-if="!lst.is_owner" class="atl-row-owner">
        {{ $t('portal.lists.ownedBy', { name: lst.owner_username }) }}
      </span>
    </span>
    <span v-if="!lst.can_add" class="atl-row-readonly">
      {{ $t('portal.lists.addTo.readOnly') }}
    </span>
    <span class="atl-row-priv" :class="`atl-row-priv--${lst.privacy}`">
      {{ $t(`portal.lists.privacy.${lst.privacy}`) }}
    </span>
    <span class="atl-row-count">{{ lst.item_count }}</span>
  </button>
</template>

<script setup>
defineProps({
  lst: { type: Object, required: true },
})
</script>

<style scoped>
/* The row itself is styled by the window: its last one, "create a list", is alike. */
.atl-row-name {
  flex: 1;
  min-width: 0;
  font-weight: var(--portal-font-medium);
}
.atl-row-owner {
  display: block;
  color: var(--portal-text-secondary);
  font-size: var(--portal-text-2xs);
}
.atl-row-readonly {
  font-size: var(--portal-text-4xs);
  font-weight: var(--portal-font-extrabold);
  padding: 2px 6px;
  border-radius: var(--portal-radius-xs);
  background: var(--portal-surface-4);
  color: var(--portal-text-muted-solid);
  text-transform: uppercase;
  letter-spacing: var(--portal-tracking-caps);
  flex-shrink: 0;
}
.atl-row-priv {
  font-size: var(--portal-text-4xs);
  font-weight: var(--portal-font-extrabold);
  padding: 2px 6px;
  border-radius: var(--radius-sm);
  text-transform: uppercase;
  letter-spacing: var(--portal-tracking-caps);
  flex-shrink: 0;
}
.atl-row-priv--private {
  background: var(--portal-surface-4);
  color: var(--portal-text-tertiary-solid);
}
.atl-row-priv--public_readonly {
  background: rgb(var(--portal-color-info-rgb), 0.18);
  color: var(--portal-color-info-soft);
}
.atl-row-priv--collaborative {
  background: rgb(var(--portal-color-premium-rgb), 0.18);
  color: var(--portal-color-premium-soft);
}
.atl-row-count {
  font-size: var(--portal-text-2xs);
  color: var(--text-muted);
  font-weight: var(--portal-font-bold);
  flex-shrink: 0;
}
</style>
