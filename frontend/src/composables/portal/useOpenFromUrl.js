import { watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

/**
 * Runs `open` whenever the address asks for `overlay` (`?open=…`), then takes the
 * request out of the address: a reload or a step back must not open it again.
 * An overlay about one thing gets which one, under its own name (`?open=event&event=3`).
 */
export function useOpenFromUrl(overlay, open) {
  const route = useRoute()
  const router = useRouter()

  watch(
    () => route.query.open,
    asked => {
      if (asked !== overlay) return
      open(route.query[overlay])
      const query = { ...route.query }
      delete query.open
      delete query[overlay]
      router.replace({ path: route.path, query, hash: route.hash })
    },
    { immediate: true },
  )
}
