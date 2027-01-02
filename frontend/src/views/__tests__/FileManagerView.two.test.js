/** Two folders side by side in the new media manager, and the ways to send files from one to the other. */
import { beforeEach, describe, expect, it } from 'vitest'
import {
  bar,
  FOLDER,
  gestures,
  open,
  seconds,
  server,
  useGestureBench,
} from './fileManagerGestures'
import { button, click, file, folder, listing, press, tickedNames } from './fileManagerPage'

useGestureBench()

const SERIES = '/media/series'
const SHOW = `${SERIES}/Show`
const series = query =>
  query.get('path') === 'Show'
    ? listing([file(`${SHOW}/x.mkv`)], { here: SHOW })
    : listing([folder(SHOW), file(`${SERIES}/loose.mkv`)], { here: SERIES })
const panes = () => [...document.querySelectorAll('.fm-pane')]
const namesIn = pane => [...pane.querySelectorAll('.fm-name')].map(one => one.title)
const lineIn = (pane, name) =>
  [...pane.querySelectorAll('.fm-line')].find(one => one.querySelector('.fm-name').title === name)
const moved = () =>
  gestures().map(([, , { kind, lines }]) => [kind, lines.map(one => [one.path, one.folder])])

/** What a browser sends while something is dragged from an element to another. */
function dragged(type, element) {
  const event = new Event(type, { bubbles: true, cancelable: true })
  event.dataTransfer = { setData() {}, setDragImage() {} }
  element.dispatchEvent(event)
  return event
}
async function drag(from, to) {
  dragged('dragstart', from.querySelector('.fm-name'))
  const isTaken = dragged('dragover', to).defaultPrevented
  dragged(isTaken ? 'drop' : 'dragend', isTaken ? to : from)
  await seconds(0)
  return isTaken
}

let page
beforeEach(async () => {
  page = await open(
    { 'a.mkv': 'Show - 01.mkv', 'b.mkv': 'Show - 02.mkv' },
    { '/api/media/folder/series': series },
  )
})
const twoFolders = () => click(button('Two folders'))

describe('new media manager — two folders', () => {
  it('opens another place beside the first one, and goes back to one', async () => {
    await twoFolders()
    expect(panes().map(namesIn)).toEqual([
      ['a.mkv', 'b.mkv'],
      ['Show', 'loose.mkv'],
    ])
    // Files are moved there, not named: nothing is ticked that somebody did not tick.
    expect(document.querySelector('.fm-new-input')).toBeNull()
    expect(tickedNames()).toEqual([])
    await click(lineIn(panes()[1], 'Show').querySelector('.fm-open'))
    expect(panes().map(namesIn)).toEqual([['a.mkv', 'b.mkv'], ['x.mkv']])
    expect(page.router.currentRoute.value.query).toEqual({
      place: 'downloads',
      place2: 'series',
      path2: 'Show',
    })
    await twoFolders()
    await seconds(0.3)
    expect(page.router.currentRoute.value.query).toEqual({ place: 'downloads' })
    expect(tickedNames()).toEqual(['a.mkv', 'b.mkv'])
  })

  it('keeps what is ticked in a folder while the other one is looked through', async () => {
    await click(lineIn(panes()[0], 'b.mkv'))
    await twoFolders()
    await click(lineIn(panes()[1], 'Show').querySelector('.fm-open'))
    expect(tickedNames()).toEqual(['b.mkv'])
  })

  it('sends what is ticked to the folder across, from the one that is being used', async () => {
    await twoFolders()
    await click(lineIn(panes()[0], 'a.mkv'))
    await click(button('Move across (1)'))
    panes()[1].dispatchEvent(new Event('pointerdown', { bubbles: true }))
    await click(lineIn(panes()[1], 'loose.mkv'))
    await click(button('Move across (1)'))
    expect(moved()).toEqual([
      ['move', [[`${FOLDER}/a.mkv`, SERIES]]],
      ['move', [[`${SERIES}/loose.mkv`, FOLDER]]],
    ])
  })

  it('the keys are those of the folder that is being used', async () => {
    await page.go({ place: 'series', path: 'Show', place2: 'series' })
    lineIn(panes()[1], 'Show').focus()
    lineIn(panes()[1], 'Show').dispatchEvent(new Event('focusin', { bubbles: true }))
    await press('Enter')
    expect(panes().map(namesIn)).toEqual([['x.mkv'], ['x.mkv']])
    await press('Backspace', {}, document.body)
    expect(panes().map(namesIn)).toEqual([['x.mkv'], ['Show', 'loose.mkv']])
    await click(lineIn(panes()[1], 'loose.mkv'))
    panes()[0].dispatchEvent(new Event('pointerdown', { bubbles: true }))
    await click(lineIn(panes()[0], 'x.mkv'))
    await press('x', { ctrlKey: true }, document.body)
    const cut = [...document.querySelectorAll('.fm-line--cut .fm-name')].map(one => one.title)
    expect(cut).toEqual(['x.mkv'])
  })

  it('reads both folders again once the files are moved', async () => {
    await twoFolders()
    server()['/api/media/folder/series'] = listing([file(`${SERIES}/a.mkv`)], { here: SERIES })
    server()['/api/media/folder/downloads'] = listing([file(`${FOLDER}/b.mkv`)], { here: FOLDER })
    await click(lineIn(panes()[0], 'a.mkv'))
    await click(button('Move across (1)'))
    expect(panes().map(namesIn)).toEqual([['b.mkv'], ['a.mkv']])
  })
})

describe('new media manager — dragged, cut and pasted', () => {
  it('drops the ticked files together, or the one that is held when it is not ticked', async () => {
    await twoFolders()
    const [first, second] = panes()
    await click(lineIn(first, 'a.mkv'))
    await drag(lineIn(first, 'b.mkv'), lineIn(second, 'Show'))
    await click(lineIn(first, 'b.mkv'), { ctrlKey: true })
    await drag(lineIn(first, 'b.mkv'), second.querySelector('.fm-list'))
    expect(moved()).toEqual([
      ['move', [[`${FOLDER}/b.mkv`, SHOW]]],
      [
        'move',
        [
          [`${FOLDER}/a.mkv`, SERIES],
          [`${FOLDER}/b.mkv`, SERIES],
        ],
      ],
    ])
  })

  it('takes nothing where it would change nothing, nor a folder in itself', async () => {
    await twoFolders()
    const [first, second] = panes()
    expect(await drag(lineIn(first, 'a.mkv'), first.querySelector('.fm-list'))).toBe(false)
    expect(await drag(lineIn(second, 'Show'), lineIn(second, 'Show'))).toBe(false)
    await click(lineIn(second, 'Show').querySelector('.fm-open'))
    expect(await drag(lineIn(second, 'x.mkv'), second.querySelector('.fm-crumb'))).toBe(true)
    expect(moved()).toEqual([['move', [[`${SHOW}/x.mkv`, SERIES]]]])
  })

  it('drops in a folder that is empty', async () => {
    server()['/api/media/folder/series'] = listing([], { here: SERIES })
    await twoFolders()
    const empty = panes()[1].querySelector('.mk-empty, [class*="empty"]')
    dragged('dragstart', lineIn(panes()[0], 'a.mkv').querySelector('.fm-name'))
    dragged('dragover', empty)
    await seconds(0)
    expect(panes().map(one => one.classList.contains('fm-pane--target'))).toEqual([false, true])
    expect(await drag(lineIn(panes()[0], 'a.mkv'), empty)).toBe(true)
    expect(moved()).toEqual([['move', [[`${FOLDER}/a.mkv`, SERIES]]]])
  })

  it('drops on a place, and on the title to give another one', async () => {
    await click(lineIn(document, 'a.mkv'))
    await drag(lineIn(document, 'a.mkv'), [...document.querySelectorAll('.fm-tab')][1])
    expect(moved()).toEqual([['move', [[`${FOLDER}/a.mkv`, SERIES]]]])
    await drag(lineIn(document, 'b.mkv'), document.querySelector('.fm-title'))
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
  })

  it('moves what was cut once it is pasted, and not before', async () => {
    await click(lineIn(document, 'a.mkv'))
    await press('x', { ctrlKey: true }, document.body)
    expect(bar()).toContain('1 item cut')
    expect(lineIn(document, 'a.mkv').classList).toContain('fm-line--cut')
    await page.go({ place: 'series', path: 'Show' })
    expect(gestures()).toEqual([])
    await press('v', { ctrlKey: true }, document.body)
    expect(moved()).toEqual([['move', [[`${FOLDER}/a.mkv`, SHOW]]]])
    // Once only.
    await press('v', { ctrlKey: true }, document.body)
    expect(gestures()).toHaveLength(1)
  })

  it('forgets what was cut with Escape, after what is ticked', async () => {
    await click(lineIn(document, 'a.mkv'))
    await press('x', { ctrlKey: true }, document.body)
    lineIn(document, 'a.mkv').focus()
    await press('Escape')
    expect(tickedNames()).toEqual([])
    expect(bar()).toContain('1 item cut')
    await press('Escape')
    expect(bar()).toBe('')
  })
})
