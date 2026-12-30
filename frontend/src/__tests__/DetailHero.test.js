import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'

vi.mock('vue-i18n', async importOriginal => {
  const actual = await importOriginal()
  return { ...actual, useI18n: () => ({ t: key => key, locale: ref('fr') }) }
})

import DetailHero from '@/components/portal/detail/DetailHero.vue'
import PremiumRibbon from '@/components/portal/PremiumRibbon.vue'
import { REQUEST_STATUS } from '@/constants/requests'

function mountHero(props) {
  return mount(DetailHero, {
    props: { media: { title: 'Show', media_type: 'tv' }, ...props },
    global: { stubs: { PremiumRibbon: true } },
  })
}

const REQUEST_LABELS = ['portal.detail.request', 'portal.detail.reRequest']

function requestButton(w) {
  return w.findAll('button').find(b => REQUEST_LABELS.includes(b.text()))
}

describe('DetailHero request button', () => {
  it('is hidden when the page says the title cannot be requested', () => {
    expect(
      requestButton(mountHero({ showRequestBtn: false, reqStatus: 'pending' })),
    ).toBeUndefined()
  })

  it('shows Request for a served series that still misses episodes', () => {
    const btn = requestButton(mountHero({ showRequestBtn: true, reqStatus: 'available' }))
    expect(btn.text()).toBe('portal.detail.request')
  })

  it('reads Request again after a rejection', () => {
    const btn = requestButton(mountHero({ showRequestBtn: true, reqStatus: 'rejected' }))
    expect(btn.text()).toBe('portal.detail.reRequest')
  })

  it('emits request on click', async () => {
    const w = mountHero({ showRequestBtn: true })
    await requestButton(w).trigger('click')
    expect(w.emitted('request')).toHaveLength(1)
  })

  it('disables the button and shows why when the request is blocked, whatever the status', () => {
    const w = mountHero({
      showRequestBtn: true,
      reqStatus: 'rejected',
      requestBlockedReason: 'Blocked',
    })

    expect(requestButton(w).attributes('disabled')).toBeDefined()
    expect(w.find('.dh-request-blocked').text()).toBe('Blocked')
  })
})

describe('DetailHero status ribbon', () => {
  // The ribbon sits on the poster: give the title one.
  const withPoster = props =>
    mountHero({ media: { title: 'Show', media_type: 'tv', poster: '/poster.jpg' }, ...props })
  const ribbon = w => w.findComponent(PremiumRibbon)

  it("shows a refused request with the poster cards' colour and label", () => {
    const w = withPoster({
      reqStatus: REQUEST_STATUS.REJECTED,
      reqStatusTooltip: 'Refused on day one',
    })

    expect(ribbon(w).props()).toMatchObject({
      label: 'PORTAL.POSTERCARD.STATUSREJECTED',
      bg: 'var(--portal-color-error)',
      title: 'Refused on day one',
    })
  })

  it('shows no ribbon once the title is available, nor without a request', () => {
    expect(ribbon(withPoster({ reqStatus: REQUEST_STATUS.AVAILABLE })).exists()).toBe(false)
    expect(ribbon(withPoster({})).exists()).toBe(false)
  })
})

describe('DetailHero runtime', () => {
  it.each([
    [128, '• 2h08'],
    [120, '• 2h'],
    [45, '• 45min'],
  ])('writes %i minutes « %s »', (runtime, label) => {
    const w = mountHero({ media: { title: 'Film', media_type: 'movie', runtime } })
    expect(w.find('.vmd2-facts').text()).toBe(label)
  })
})

describe('DetailHero viewers', () => {
  it('starts over for each title, a film and a series of the same number included', async () => {
    const opened = []
    const TitleViewers = {
      props: ['media'],
      setup: ({ media }) => void opened.push(`${media.media_type} ${media.tmdb_id}`),
      template: '<i />',
    }
    const film = { title: 'Film', media_type: 'movie', tmdb_id: 100 }
    const w = mount(DetailHero, {
      props: { media: film },
      global: { stubs: { PremiumRibbon: true, TitleViewers } },
    })
    // The same title, reported as adult meanwhile: the faces stay.
    await w.setProps({ media: { ...film, is_adult: true } })
    expect(opened).toEqual(['movie 100'])

    await w.setProps({ media: { ...film, media_type: 'tv' } })
    await w.setProps({ media: { ...film, tmdb_id: 200 } })
    expect(opened).toEqual(['movie 100', 'tv 100', 'movie 200'])
  })
})

describe('DetailHero without a poster', () => {
  it('gives its place to the text', () => {
    const wide = media => mountHero({ media }).find('.vmd2-hero-content--no-poster').exists()
    expect(wide({ title: 'Show', media_type: 'tv' })).toBe(true)
    expect(wide({ title: 'Show', media_type: 'tv', poster: '/poster.jpg' })).toBe(false)
  })
})
