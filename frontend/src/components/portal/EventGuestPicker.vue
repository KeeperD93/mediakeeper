<template>
  <div class="pt-evc-field">
    <label class="pt-evc-label" :for="inputId">
      {{ $t('portal.mkEvents.create.invitees') }}
    </label>
    <div class="pt-evc-search">
      <input
        :id="inputId"
        ref="inputRef"
        v-model="query"
        type="text"
        :placeholder="$t('portal.mkEvents.create.inviteesPlaceholder')"
        class="pt-evc-input"
        @input="$emit('search')"
      />
      <div v-if="results.length" class="pt-evc-search-results">
        <button
          v-for="u in results"
          :key="u.id"
          type="button"
          class="pt-evc-result"
          @click="pick(u)"
        >
          <MkAvatar
            :src="u.avatar_url"
            :name="u.display_name || ''"
            :size="24"
            :tier="u.tier || 'bronze'"
          />
          <span>{{ u.display_name }}</span>
        </button>
      </div>
    </div>
    <div v-if="selected.length" class="pt-evc-users">
      <div v-for="u in selected" :key="u.id" class="pt-evc-user-chip">
        <MkAvatar
          :src="u.avatar_url"
          :name="u.display_name || ''"
          :size="18"
          :tier="u.tier || 'bronze'"
        />
        {{ u.display_name }}
        <button
          type="button"
          class="pt-evc-chip-x"
          :aria-label="`${$t('common.remove')} ${u.display_name}`"
          @click="$emit('remove', u.id)"
        >
          ×
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
// The guests of a private movie night: a search and the ones already chosen. Its styles
// come with the window it belongs to (event-create-modal.css).
import { ref, useId } from 'vue'
import MkAvatar from '@/components/common/MkAvatar.vue'

const query = defineModel('query', { type: String, required: true })
defineProps({
  results: { type: Array, required: true },
  selected: { type: Array, required: true },
})
const emit = defineEmits(['search', 'add', 'remove'])

const inputId = useId()
const inputRef = ref(null)

function pick(user) {
  emit('add', user)
  // The suggestion leaves with the list: back to the search, for the next guest.
  inputRef.value.focus()
}
</script>
