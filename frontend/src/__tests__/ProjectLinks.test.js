import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import ProjectLinks from '@/components/common/ProjectLinks.vue'
import { PROJECT_LINK } from '@/constants/links'

// A link that leaves the application leads to one of these hosts, nowhere else.
const KNOWN_HOSTS = ['discord.gg', 'github.com']

const links = (props = {}) => mount(ProjectLinks, { props }).findAll('a')

describe('ProjectLinks', () => {
  it('leads to the Discord, the repository and its GitHub wiki', () => {
    expect(links().map(link => [link.attributes('aria-label'), link.attributes('href')])).toEqual([
      ['Discord', 'https://discord.gg/A2hyNUUn6a'],
      ['GitHub', 'https://github.com/KeeperD93/mediakeeper'],
      ['Wiki', 'https://github.com/KeeperD93/mediakeeper/wiki'],
    ])
  })

  it('opens each one apart, without saying where the reader comes from', () => {
    for (const link of links()) {
      expect(link.attributes('target')).toBe('_blank')
      expect(link.attributes('rel').split(' ').sort()).toEqual(['noopener', 'noreferrer'])
    }
  })

  it('hides the drawing from a screen reader, which reads the name', () => {
    for (const link of links()) expect(link.get('svg').attributes('aria-hidden')).toBe('true')
  })

  it('stacks them where a row does not fit', () => {
    const classes = stacked => mount(ProjectLinks, { props: { stacked } }).classes()
    expect(classes(true)).toContain('mk-project-links--stacked')
    expect(classes(false)).not.toContain('mk-project-links--stacked')
  })
})

describe('the addresses of the project', () => {
  it.each(Object.entries(PROJECT_LINK))('%s leads to a known host, over HTTPS', (_, address) => {
    const { protocol, hostname } = new URL(address)
    expect(protocol).toBe('https:')
    expect(KNOWN_HOSTS).toContain(hostname)
  })
})
