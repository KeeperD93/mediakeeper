/** What is done to the files in the new media manager: asked once, followed, told, and taken back. */
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import {
  answerYes,
  bar,
  dialog,
  ended,
  FOLDER,
  gestures,
  open,
  POST,
  proposing,
  ROUTE,
  seconds,
  server,
  told,
  useGestureBench,
} from './fileManagerGestures'
import {
  button,
  click,
  file,
  folder,
  held,
  line,
  listing,
  messages,
  names,
  press,
  refusal,
  tickedNames,
} from './fileManagerPage'

useGestureBench()

describe('new media manager — gestures', () => {
  it('renames the ticked files that change name, as they were seen', async () => {
    await open({
      'a.mkv': 'Show - 01.mkv',
      'Show - 02.mkv': 'Show - 02.mkv',
      'c.mkv': 'Show - 03.mkv',
    })
    await click(button('Rename here (2)'))
    const [[, , body]] = gestures()
    expect(body).toMatchObject({
      kind: 'rename',
      lines: [
        { path: `${FOLDER}/a.mkv`, name: 'Show - 01.mkv', seen: { size: 1024, mtime: 1 } },
        { path: `${FOLDER}/c.mkv`, name: 'Show - 03.mkv', seen: { size: 1024, mtime: 1 } },
      ],
    })
    expect(body.id).toMatch(/^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/)
    expect(bar()).toContain('2 files renamed.')
  })

  it('does not give a name typed for a file to the one that takes its place', async () => {
    const files = { 'a.mkv': 'Show - 01.mkv', 'b.mkv': 'Show - 02.mkv' }
    await open(files)
    const input = line('a.mkv').querySelector('.fm-new-input')
    input.focus()
    input.value = 'Mine'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    await click(button('Rename here (2)'))
    await seconds(0.3)
    expect(line('a.mkv').querySelector('.fm-new-input').value).toBe('Show - 01')
  })

  it('follows a long gesture to its end, and stops it when asked', async () => {
    let at = { status: 'running', done: 1, undoable: 0 }
    let asked
    await open(
      { 'a.mkv': 'A.mkv', 'b.mkv': 'B.mkv', 'c.mkv': 'C.mkv' },
      {
        [POST]: (_, body) => {
          asked = body
          server()[`${ROUTE}/${body.id}`] = () => told(asked, at)
          server()[`POST ${ROUTE}/${body.id}/stop`] = { is_stopping: true }
          server()[`${ROUTE}/${body.id}/lines`] = asked.lines.map(({ path }, i) =>
            ended(path, { result: i < 2 ? 'done' : 'not_done' }),
          )
          return told(asked, at)
        },
      },
    )
    await click(button('Rename here (3)'))
    expect(bar()).toContain('Renaming: 1 of 3')
    await click(button('Stop'))
    at = { status: 'stopped', done: 2 }
    await seconds(1)
    expect(bar()).toContain('2 files renamed. Stopped before 1 other.')
    expect(document.querySelector('.fm-gl').textContent).toContain('c.mkv')
    expect(gestures().map(([method, address]) => `${method} ${address}`)).toEqual([
      POST,
      `POST ${ROUTE}/${asked.id}/stop`,
    ])
  })

  it('looks for a gesture whose answer was lost, and never sends it twice', async () => {
    let looks = 0
    await open(
      { 'a.mkv': 'A.mkv' },
      {
        [POST]: (_, body) => {
          // It gets there a second later.
          server()[`${ROUTE}/${body.id}`] = () =>
            ++looks < 2 ? refusal(404, 'gesture_not_found') : told(body)
          return new TypeError('Failed to fetch')
        },
      },
    )
    await click(button('Rename here (1)'))
    await seconds(1)
    expect(bar()).toContain('1 file renamed.')
    expect(gestures()).toHaveLength(1)
  })

  it('says that the answer was lost when the server never heard of it', async () => {
    await open(
      { 'a.mkv': 'A.mkv' },
      {
        [POST]: (_, { id }) => {
          server()[`${ROUTE}/${id}`] = () => refusal(404, 'gesture_not_found')
          return new TypeError('Failed to fetch')
        },
      },
    )
    await click(button('Rename here (1)'))
    await seconds(10)
    expect(messages().join()).toContain(i18n.global.t('mediaManager.errors.no_answer'))
    expect(button('Rename here (1)')).toBeTruthy()
  })

  it('says what could not be done, and why', async () => {
    await open(
      { 'a.mkv': 'A.mkv', 'b.mkv': 'B.mkv' },
      {
        [POST]: (_, body) => {
          server()[`${ROUTE}/${body.id}/lines`] = [
            ended(`${FOLDER}/a.mkv`, { after: `${FOLDER}/A.mkv` }),
            ended(`${FOLDER}/b.mkv`, {
              after: `${FOLDER}/B.mkv`,
              result: 'destination_exists',
              blocker: 'B.srt',
            }),
          ]
          return told(body, { status: 'partial', done: 1 })
        },
      },
    )
    await click(button('Rename here (2)'))
    const shown = document.querySelector('.fm-gl').textContent
    expect(shown).toContain('b.mkv')
    expect(shown).toContain('In the way: B.srt.')
    expect(shown).not.toContain('a.mkv')
    expect(bar()).toContain('1 file renamed. 1 could not be.')
  })

  it('takes the videos out of a folder, once they were shown', async () => {
    const inside = ['one', 'two'].map(name => ({
      ...file(`${FOLDER}/Show/${name}.mkv`),
      folder: 'Show',
    }))
    let after = []
    await open(
      { 'one.mkv': 'Show - 01.mkv' },
      {
        '/api/media/folder/downloads': query =>
          query.getAll('open').length
            ? listing(inside, {
                // The subtitle goes with its video: only the other one stays.
                others: ['one.fr.srt', 'one.sfv'].map(name => ({ name, path: '', size: 1 })),
              })
            : listing([folder(`${FOLDER}/Show`), ...after], { here: FOLDER }),
      },
    )
    // Ticked by hand: the page ticks nothing more by itself, until the files are out.
    await click(line('Show'))
    await click(line('Show').querySelector('.fm-extract button'))
    expect(dialog().textContent).toContain('Extract 2 files?')
    expect(dialog().textContent).toContain('Show/one.mkv')
    expect(dialog().textContent).toContain('1 other item may stay')
    after = [file(`${FOLDER}/one.mkv`)]
    await answerYes()
    expect(gestures()[0][2]).toMatchObject({
      kind: 'extract',
      lines: [
        { path: `${FOLDER}/Show/one.mkv`, folder: FOLDER },
        { path: `${FOLDER}/Show/two.mkv`, folder: FOLDER },
      ],
    })
    await seconds(0.3)
    expect(tickedNames()).toEqual(['one.mkv'])
  })

  it('leaves alone what somebody unticked', async () => {
    const files = { 'a.mkv': 'A.mkv', 'b.mkv': 'B.mkv' }
    await open(files)
    await click(line('b.mkv').querySelector('.fm-box'))
    delete files['a.mkv']
    await click(button('Rename here (1)'))
    await seconds(0.3)
    expect(names()).toEqual(['b.mkv'])
    expect(tickedNames()).toEqual([])
  })

  it('puts in the trash only after a yes, and only what was counted', async () => {
    const counted = {
      files: 3,
      beside: 2,
      folders: 0,
      hidden: 0,
      links: 0,
      complete: true,
      left: ['a.nfo.bak'],
    }
    await open({ 'a.mkv': 'a.mkv' }, { [`POST ${ROUTE}/count`]: counted })
    await click(line('a.mkv'))
    await press('Delete')
    expect(dialog().textContent).toContain('Move 1 item to the trash?')
    expect(dialog().textContent).toContain('In the trash for 30 days.')
    expect(dialog().textContent).toContain('With 2 subtitles and pictures')
    expect(dialog().textContent).toContain('1 file that starts with the same name will stay')
    await click(document.querySelector('.mk-confirm-btn-cancel'))
    expect(gestures().map(([, address]) => address)).toEqual([`${ROUTE}/count`])
    await press('Delete')
    await answerYes()
    expect(gestures().at(-1)[2]).toMatchObject({
      kind: 'trash',
      expected_files: 3,
      lines: [{ path: `${FOLDER}/a.mkv` }],
    })
    expect(bar()).toContain('1 item moved to the trash.')
    expect(button('Undo this action')).toBeTruthy()
  })

  it.each([
    ['when somebody asks for it', { on: true, days: 30 }, 'Move 1 item to the trash?'],
    ['when the trash is off', { on: false, days: 30 }, 'Delete 1 item?'],
  ])('deletes for good %s, and says so', async (_, settings, title) => {
    await open(
      { 'a.mkv': 'a.mkv' },
      {
        '/api/duplicates/trash/settings': settings,
        [`POST ${ROUTE}/count`]: { files: 1, beside: 0, folders: 0, left: [], complete: true },
      },
    )
    await click(line('a.mkv'))
    await press('Delete')
    expect(dialog().querySelector('.mk-confirm-title').textContent.trim()).toBe(title)
    const box = dialog().querySelector('.mk-confirm-option input')
    expect(Boolean(box)).toBe(settings.on)
    if (box) await click(box)
    expect(dialog().querySelector('.mk-confirm-title').textContent.trim()).toBe('Delete 1 item?')
    expect(dialog().textContent).toContain(i18n.global.t('fileManager.delete.message'))
    await answerYes()
    expect(gestures().at(-1)[2].kind).toBe('delete')
  })

  it('deletes nothing while nobody knows whether the trash is on', async () => {
    await open(
      { 'a.mkv': 'a.mkv' },
      {
        '/api/duplicates/trash/settings': new Error(),
        [`POST ${ROUTE}/count`]: { files: 1, beside: 0, folders: 0, left: [], complete: true },
      },
    )
    await click(line('a.mkv'))
    await press('Delete')
    expect(dialog()).toBeNull()
    expect(messages().at(-1)).toContain('The settings of the trash could not be read')
  })

  it('takes the last gesture back with Ctrl and Z, after a yes', async () => {
    await open({ 'a.mkv': 'A.mkv' })
    await click(button('Rename here (1)'))
    const { id } = gestures()[0][2]
    server()[`${ROUTE}/${id}/lines`] = [ended(`${FOLDER}/a.mkv`, { after: `${FOLDER}/A.mkv` })]
    server()[`POST ${ROUTE}/${id}/undo`] = (_, body) =>
      told({ ...body, kind: 'undo', lines: [1] }, { undoes: id, undoable: 0 })
    await press('z', { ctrlKey: true }, document.body)
    expect(dialog().textContent).toContain('1 file takes its former name back.')
    await answerYes()
    expect(bar()).toContain('1 item put back.')
    expect(button('Undo this action')).toBeUndefined()
  })

  it('says what an undo cannot take out of the trash any more', async () => {
    await open(
      { 'a.mkv': 'a.mkv' },
      {
        [`GET ${ROUTE}`]: [told({ id: 'one', kind: 'trash', lines: [1, 2] })],
        [`${ROUTE}/one/lines`]: [
          ended(`${FOLDER}/b.mkv`),
          ended(`${FOLDER}/c.mkv`, { lost: ['c.mkv'] }),
        ],
        [`POST ${ROUTE}/one/undo`]: (_, body) =>
          told({ ...body, kind: 'undo', lines: [1] }, { undoes: 'one', undoable: 0 }),
      },
    )
    await click(button('Last actions'))
    await click(button('Undo this action'))
    expect(dialog().textContent).toContain('1 item comes back from the trash, to its place.')
    expect(dialog().textContent).toContain(
      '1 item does not come back: it is no longer in the trash.',
    )
    await answerYes()
    expect(bar()).toContain('1 item put back.')
  })

  const BESIDE = [{ name: 'A.fr.srt', size: 1, mtime: 3 }]
  /** A name that is taken until what bears it is agreed to. ``lost``: what was replaced for good. */
  const openOnTaken = (taken, lost = []) =>
    open(
      { 'a.mkv': 'A.mkv' },
      {
        [`POST ${ROUTE}`]: (_, body) => {
          const isAgreed = Boolean(body.lines[0].replaces_beside)
          server()[`${ROUTE}/${body.id}/lines`] = [
            ended(`${FOLDER}/a.mkv`, {
              after: '/media/series/A.mkv',
              was: { size: 2, mtime: 2 },
              ...(isAgreed
                ? { replaced: ['A.mkv', 'A.fr.srt'], lost }
                : { ...taken, existing_beside: BESIDE, result: 'destination_exists' }),
            }),
          ]
          return told(body, isAgreed ? {} : { status: 'partial', done: 0, undoable: 0 })
        },
      },
    )

  it('says before a replacement what goes to the trash, then that it comes back', async () => {
    const existing = { size: 1, mtime: 1 }
    await openOnTaken({ existing })
    await click(button('Rename here (1)'))
    expect(document.querySelector('.fm-window').textContent).toContain(
      'Replaced with it: A.fr.srt.',
    )
    expect(document.querySelector('.fm-window').textContent).toContain(
      'A replaced file goes to the trash for 30 days',
    )
    await click(button('Replace'))
    await click(button('Replace 1 file'))
    const replacing = gestures().at(-1)[2]
    expect(replacing.for_good).toBeUndefined()
    expect(replacing.lines[0]).toMatchObject({ replaces: existing, replaces_beside: BESIDE })
    await press('z', { ctrlKey: true }, document.body)
    expect(dialog().textContent).toContain('2 replaced files come back from the trash too.')
    expect(dialog().textContent).not.toContain('for good')
    await click(document.querySelector('.mk-confirm-btn-cancel'))
    expect(gestures().at(-1)[2]).toBe(replacing)
  })

  it('replaces for good when somebody asks for it, and says that nothing comes back', async () => {
    await openOnTaken({ existing: { size: 1, mtime: 1 } }, ['A.mkv', 'A.fr.srt'])
    await click(button('Rename here (1)'))
    expect(document.querySelector('.fm-cmp-option')).toBeNull()
    await click(button('Replace'))
    await click(document.querySelector('.fm-cmp-option input'))
    expect(document.querySelector('.fm-window').textContent).toContain(
      'A replaced file is deleted for good.',
    )
    await click(button('Replace 1 file'))
    expect(gestures().at(-1)[2].for_good).toBe(true)
    await press('z', { ctrlKey: true }, document.body)
    expect(dialog().textContent).toContain('2 replaced files do not come back')
    expect(dialog().textContent).not.toContain('from the trash')
    await click(document.querySelector('.mk-confirm-btn-cancel'))
  })

  it('compares too when only a subtitle is in the way', async () => {
    await openOnTaken({ existing: null })
    await click(button('Rename here (1)'))
    const { textContent } = document.querySelector('.fm-window')
    expect(textContent).toContain('that of a file that goes with it is taken: A.fr.srt.')
    expect(textContent).not.toContain('undefined')
    await click(button('Replace'))
    await click(button('Replace 1 file'))
    const [line] = gestures().at(-1)[2].lines
    expect(line.replaces).toBeNull()
    expect(line.replaces_beside).toEqual(BESIDE)
  })

  it('deletes by the key only what somebody ticked', async () => {
    await open(
      { 'a.mkv': 'A.mkv', 'b.mkv': 'B.mkv' },
      { [`POST ${ROUTE}/count`]: new TypeError('Failed to fetch') },
    )
    expect(tickedNames()).toEqual(['a.mkv', 'b.mkv'])
    await press('Delete')
    expect(dialog()).toBeNull()
    expect(messages().at(-1)).toContain('The page ticked these files.')
    await click(line('b.mkv'), { ctrlKey: true })
    await press('Delete')
    expect([...dialog().querySelectorAll('li')].map(one => one.textContent)).toEqual(['a.mkv'])
    await click(document.querySelector('.mk-confirm-btn-cancel'))
  })

  it('leaves nothing of a file to the one that takes its name', async () => {
    const asked = []
    let slow = null
    await open(
      { 'a.mkv': 'Show - 01.mkv', 'b.mkv': 'Show - 02.mkv' },
      {
        '/api/media/naming/propose': async (_, body) => {
          asked.push(body.files)
          await slow
          return proposing({ 'a.mkv': 'Show - 01.mkv', 'b.mkv': 'Show - 02.mkv' })
        },
      },
    )
    await click(line('a.mkv').querySelector('.fm-line-more'))
    await click(
      [...document.querySelectorAll('[role="menuitem"]')].find(one =>
        one.textContent.includes('Two episodes'),
      ),
    )
    await seconds(0.3)
    expect(asked.at(-1)[0]).toEqual({ path: `${FOLDER}/a.mkv`, holds_two: true })
    let answer
    slow = new Promise(resolve => (answer = resolve))
    await click(button('Rename here (2)'))
    await seconds(0.3)
    // The same names, other files: what was said of the former ones is not shown, nor asked again.
    expect(asked.at(-1)).toEqual([{ path: `${FOLDER}/a.mkv` }, { path: `${FOLDER}/b.mkv` }])
    expect(line('a.mkv').querySelector('.fm-state').textContent).toContain('Looking')
    expect(button('Rename here (2)')).toBeUndefined()
    answer()
    await seconds(0.3)
    expect(line('a.mkv').querySelector('.fm-state').textContent).toContain('Recognized')
  })

  it('lists the last gestures, with what became of each file', async () => {
    const one = told({ id: 'x', kind: 'move', lines: [1, 2] }, { by: null })
    await open(
      {},
      {
        [`GET ${ROUTE}`]: [one],
        [`${ROUTE}/x/lines`]: [
          ended('/media/downloads/a.mkv', { after: '/media/series/a.mkv', is_undone: true }),
          ended('/media/downloads/b.mkv', { returns: true, left: ['b-poster.jpg'] }),
        ],
        [`DELETE ${ROUTE}`]: { forgotten: 1 },
      },
    )
    await click(button('Last actions'))
    expect(document.querySelector('.fm-his').textContent).toContain('deleted account')
    await click(document.querySelector('.fm-his-open'))
    expect(document.querySelector('.fm-gl').textContent).toContain('Undone since.')
    expect(document.querySelector('.fm-gl').textContent).toContain(
      'Left in the trash: b-poster.jpg.',
    )
    server()[`GET ${ROUTE}`] = []
    expect(document.querySelector('.fm-his-trash')).toBeNull()
    await click(button('Empty the list'))
    await answerYes()
    expect(document.querySelector('.fm-window').textContent).toContain('No action yet')
  })

  it('leads from what was deleted to the trash it waits in', async () => {
    await open({}, { [`GET ${ROUTE}`]: [told({ id: 'x', kind: 'trash', lines: [1] })] })
    await click(button('Last actions'))
    expect(document.querySelector('.fm-his').textContent).toContain('1 item moved to the trash.')
    expect(document.querySelector('.fm-his-trash')).not.toBeNull()
  })

  it('shows a gesture that began before the page was opened, and refuses another meanwhile', async () => {
    const one = told(
      { id: 'x', kind: 'move', lines: [1, 2] },
      { status: 'running', done: 1, undoable: 0 },
    )
    let now = one
    await open({ 'a.mkv': 'A.mkv' }, { [`GET ${ROUTE}`]: [one], [`${ROUTE}/x`]: () => now })
    expect(bar()).toContain('Moving: 1 of 2')
    await press('Delete')
    expect(dialog()).toBeNull()
    expect(messages()).toContain('An action is under way: wait for its end.')
    now = { ...one, status: 'done', done: 2 }
    await seconds(1)
    expect(bar()).toContain('2 items moved.')
    expect(names()).toEqual(['a.mkv'])
  })

  it('refuses what was being prepared when another gesture is found under way', async () => {
    const one = told({ id: 'x', kind: 'move', lines: [1, 2] }, { status: 'running' })
    const [late, release] = held([one])
    await open({ 'a.mkv': 'A.mkv' }, { [`GET ${ROUTE}`]: late, [`${ROUTE}/x`]: one })
    await click(button('Move…'))
    await release()
    await click(button('Put it here'))
    expect(gestures()).toEqual([])
    expect(messages()).toContain('An action is under way: wait for its end.')
  })
})
