/** A window over the page, for what must hold still behind one. */
import { ref } from 'vue'
import { mount } from '@vue/test-utils'
import { useFocusTrap } from '@/composables/useFocusTrap'

/** Opens one and gives back how to close it. */
export function openWindow() {
  const wrapper = mount({
    template: '<div ref="panel" role="dialog" />',
    setup() {
      const panel = ref(null)
      useFocusTrap({ active: ref(true), containerRef: panel })
      return { panel }
    },
  })
  return () => wrapper.unmount()
}
