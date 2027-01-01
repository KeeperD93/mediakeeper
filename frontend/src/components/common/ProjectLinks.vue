<template>
  <div class="mk-project-links" :class="{ 'mk-project-links--stacked': stacked }">
    <a
      v-for="{ name, href, icon } in LINKS"
      :key="name"
      :href="href"
      :title="name"
      :aria-label="name"
      target="_blank"
      rel="noopener noreferrer"
      class="mk-project-link"
    >
      <component :is="icon" :size="18" :stroke-width="1.8" aria-hidden="true" />
    </a>
  </div>
</template>

<script setup>
import { BookOpen, Github } from 'lucide-vue-next'
import IconDiscord from '@/components/icons/IconDiscord.vue'
import { PROJECT_LINK } from '@/constants/links'

// One above the other, for a place too narrow for a row.
defineProps({ stacked: Boolean })

// Names of places, the same in every language.
const LINKS = [
  { name: 'Discord', href: PROJECT_LINK.DISCORD, icon: IconDiscord },
  { name: 'GitHub', href: PROJECT_LINK.REPOSITORY, icon: Github },
  { name: 'Wiki', href: PROJECT_LINK.WIKI, icon: BookOpen },
]
</script>

<style scoped>
.mk-project-links {
  display: flex;
  justify-content: center;
}
.mk-project-links--stacked {
  flex-direction: column;
  align-items: center;
}
.mk-project-link {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--touch-target);
  height: var(--touch-target);
  border-radius: var(--radius-btn);
  color: var(--text-muted);
  transition: var(--transition-color), var(--transition-transform);
}
/* Inside its square: the collapsed sidebar cuts what goes past its edge. */
.mk-project-link:focus-visible {
  outline: var(--focus-ring);
  outline-offset: calc(-1 * var(--focus-ring-width));
}
@media (hover: hover) {
  .mk-project-link:hover {
    color: var(--text-secondary);
    transform: translateY(-1px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .mk-project-link {
    transition: none;
  }
  .mk-project-link:hover {
    transform: none;
  }
}
</style>
