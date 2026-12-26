/** Scenes of the year in review mounted one at a time, on what the stage lends them. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'

const h = vi.hoisted(() => ({ profile: null }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: h.profile }),
}))

import i18n, { applyLocaleEphemeral } from '@/i18n'
import SceneFavorites from '@/components/portal/wrapped/scenes/SceneFavorites.vue'
import SceneMonths from '@/components/portal/wrapped/scenes/SceneMonths.vue'
import SceneOpening from '@/components/portal/wrapped/scenes/SceneOpening.vue'
import SceneRival from '@/components/portal/wrapped/scenes/SceneRival.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { BOB, FULL, lent } from './_year'

let wrapper

async function show(scene, review = FULL, stage = {}) {
  wrapper = mount(scene, {
    props: { title: 'Test', review },
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      provide: { [YEAR_STAGE]: lent(stage) },
      stubs: { RouterLink: { props: ['to'], template: '<a><slot /></a>' } },
    },
  })
  await nextTick()
}
const pictures = () => wrapper.findAll('img').map(image => image.attributes('src'))

beforeEach(async () => {
  await applyLocaleEphemeral('fr')
  h.profile = ref({ display_name: 'Alice', tier: 'gold', avatar_url: null })
})
afterEach(() => wrapper.unmount())

describe('the pictures of the scenes', () => {
  it('are large where they fill the scene, and those of a card on the wall of the opening', async () => {
    for (const scene of [SceneMonths, SceneFavorites]) {
      await show(scene)
      expect(pictures().length).toBeGreaterThan(0)
      expect(pictures().every(src => src.endsWith('?type=Primary&large=true'))).toBe(true)
      wrapper.unmount()
    }

    await show(SceneOpening)
    expect(pictures().length).toBeGreaterThan(0)
    expect(pictures().every(src => src.endsWith('?type=Primary'))).toBe(true)
  })

  it('are large for two faces, one sent by its member being kept as it is', async () => {
    h.profile.value.avatar_url = '/api/portal/avatars/alice.webp'
    const rival = ref({ ...BOB, avatar_url: '/api/emby/user-image/7' })
    await show(SceneRival, FULL, { rival: { rival } })

    expect(pictures()).toEqual([
      '/api/portal/avatars/alice.webp',
      '/api/emby/user-image/7?large=true',
    ])
  })
})
