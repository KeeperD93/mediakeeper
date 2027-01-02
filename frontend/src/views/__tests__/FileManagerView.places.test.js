/** Where the files of the new media manager go: a folder chosen, the one of their title, or one that has their name. */
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import {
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
import { button, click, file, folder, line, listing, tickedNames } from './fileManagerPage'

useGestureBench()

describe('new media manager — where files go', () => {
  it('says what each of the two files holds', async () => {
    const moved = { existing: { size: 9, mtime: 9 }, was: { size: 5, mtime: 1 } }
    const inSeries = path => path.replace('downloads', 'series')
    const films = {
      [`${FOLDER}/a.mkv`]: {
        duration_seconds: 5400,
        video_tracks: [{ resolution: '2160p', codec: 'HEVC', hdr_type: 'HDR10' }],
        audio_tracks: [
          { language_code: 'fr' },
          { language_code: 'fr' },
          { language_code: 'en', is_commentary: true },
        ],
      },
      '/media/series/a.mkv': { error: 'file_not_found' },
    }
    let isDown = true
    await open(
      { 'a.mkv': 'a.mkv', 'b.mkv': 'b.mkv' },
      {
        '/api/media/folder/series': listing([], { here: '/media/series' }),
        '/api/media/metadata': query =>
          films[query.get('path')] ?? (isDown ? new TypeError('Failed to fetch') : {}),
        [POST]: (_, body) => {
          server()[`${ROUTE}/${body.id}/lines`] = body.lines.map(({ path }) =>
            ended(path, { after: inSeries(path), result: 'destination_exists', ...moved }),
          )
          return told(body, { status: 'partial', done: 0, undoable: 0 })
        },
      },
    )
    await click(button('Tick all'))
    await click(button('Move…'))
    await click(
      [...document.querySelectorAll('.fm-where-place')].find(
        one => one.textContent.trim() === 'Series',
      ),
    )
    await click(button('Put it here'))
    await flushPromises()
    const said = () =>
      [...document.querySelectorAll('.fm-cmp-list li')].map(row =>
        [...row.querySelectorAll('em')].map(one => one.textContent),
      )
    expect(said()[0]).toEqual(['2160p · HEVC · HDR10 · French · 1h 30m 00s', expect.any(String)])
    // What could not be read is asked again on demand.
    expect(said()[1]).toEqual([])
    isDown = false
    films[`${FOLDER}/b.mkv`] = { video_tracks: [{ resolution: '720p' }] }
    await click(button('Compare the quality'))
    await flushPromises()
    expect(said()[1]).toEqual(['720p'])
    expect(button('Compare the quality')).toBeUndefined()
  })

  it('compares a file with the one that has its place, and replaces it only when told to', async () => {
    const existing = { size: 512, mtime: 9 }
    const was = { size: 1024, mtime: 1 }
    await open(
      { 'a.mkv': 'a.mkv', 'b.mkv': 'b.mkv', 'c.mkv': 'c.mkv' },
      {
        '/api/media/folder/series': listing([folder('/media/series/Show')], {
          here: '/media/series',
        }),
        [POST]: (_, body) => {
          if (body.lines.some(one => one.replaces)) return told(body)
          server()[`${ROUTE}/${body.id}/lines`] = [
            ...body.lines.map(({ path }) =>
              ended(path, {
                after: path.replace('downloads', 'series'),
                result: 'destination_exists',
                was,
                existing,
              }),
            ),
            ended(`${FOLDER}/gone.mkv`, { result: 'source_not_found' }),
          ]
          return told(body, { status: 'partial', done: 0, undoable: 0 })
        },
      },
    )
    await click(button('Tick all'))
    await click(button('Move…'))
    await click(
      [...document.querySelectorAll('.fm-where-place')].find(
        one => one.textContent.trim() === 'Series',
      ),
    )
    await click(button('Put it here'))
    const rows = [...document.querySelectorAll('.fm-cmp-list li')]
    expect(rows[0].textContent).toContain('heavier')
    // As it opens, nothing is replaced.
    expect(rows.map(one => one.querySelector('[aria-checked="true"]').textContent.trim())).toEqual(
      Array(3).fill('Keep the old one'),
    )
    const pick = (row, label) =>
      click([...row.querySelectorAll('button')].find(one => one.textContent.trim() === label))
    await pick(rows[0], 'Replace')
    await pick(rows[1], 'Keep both')
    await click(button('Replace 1 file'))
    expect(gestures().at(-1)[2]).toMatchObject({
      kind: 'move',
      lines: [
        {
          path: `${FOLDER}/a.mkv`,
          folder: '/media/series',
          name: 'a.mkv',
          seen: was,
          replaces: existing,
        },
        { path: `${FOLDER}/b.mkv`, folder: '/media/series', name: 'b (2).mkv', seen: was },
      ],
    })
    expect(gestures().at(-1)[2].lines[1].replaces).toBeUndefined()
    // What no choice can settle is told apart.
    const rest = document.querySelector('.fm-gl').textContent
    expect(rest).toContain('gone.mkv')
    expect(rest).not.toContain('a.mkv')
  })

  it('moves to a folder chosen, or made on the way, and remembers it', async () => {
    const places = {
      '': listing([folder('/media/series/Show')], { here: '/media/series' }),
      Show: listing([file('/media/series/Show/x.mkv')], { here: '/media/series/Show' }),
    }
    await open(
      { 'a.mkv': 'a.mkv' },
      {
        '/api/media/folder/series': query =>
          places[query.get('path')] ?? { error: 'directory_not_found' },
      },
    )
    await click(line('a.mkv'))
    await click(button('Move…'))
    const typed = async (label, value) => {
      const input = document.querySelector(`[aria-label="${label}"]`)
      input.value = value
      input.dispatchEvent(new Event('input'))
      await flushPromises()
      return input
    }
    const paste = await typed('Paste a path, then Enter', '/elsewhere/x')
    paste.form.dispatchEvent(new Event('submit'))
    await flushPromises()
    expect(document.querySelector('.fm-where-error').textContent).toContain('none of your places')
    await typed('Paste a path, then Enter', '/media/series/Show/')
    paste.form.dispatchEvent(new Event('submit'))
    await flushPromises()
    await typed('Make a folder here', 'Season 01')
    expect(document.querySelector('.fm-where-aim').textContent).toContain(
      'Series › Show › Season 01',
    )
    await click(button('Put it here'))
    expect(gestures()[0][2].lines[0]).toMatchObject({
      path: `${FOLDER}/a.mkv`,
      folder: '/media/series/Show/Season 01',
    })
    expect(gestures()[0][2].lines[0].name).toBeUndefined()
    await click(line('a.mkv'), { ctrlKey: true })
    if (!tickedNames().length) await click(line('a.mkv'))
    await click(button('Move…'))
    expect([...document.querySelectorAll('.fm-where-place')].at(-1).textContent).toContain(
      'Season 01',
    )
  })

  it('puts each file away where its title is, and asks only where a new one goes', async () => {
    const asked = []
    const answer = is_known => (_, body) => {
      asked.push(body)
      return body.titles.map(({ place }) => ({
        place: is_known ? 'series' : (place ?? 'series'),
        folder: `/media/${is_known ? 'series' : (place ?? 'series')}/Show/S01`,
        inside: 'Show/S01',
        is_there: is_known,
        is_known,
      }))
    }
    await open(
      { 'a.mkv': 'Show - 01.mkv', 'Show - 02.mkv': 'Show - 02.mkv' },
      { '/api/media/homes': answer(true) },
    )
    await click(button('Tick all'))
    await click(button('Rename and put away…'))
    expect(asked[0]).toEqual({
      // One season, one folder: the language is said once, by the first file that tells it.
      titles: [
        {
          title: 'Show',
          original: 'Show',
          year: 2005,
          is_series: true,
          season: 1,
          audio: 'MULTI',
          place: null,
        },
      ],
      here: 'downloads',
      language: '',
    })
    expect(document.querySelector('.fm-pa-list').textContent).toContain('Series › Show › S01')
    expect(document.querySelector('.fm-pa-select')).toBeNull()
    await click(button('Close'))
    server()['/api/media/homes'] = answer(false)
    await click(button('Rename and put away…'))
    expect(document.querySelector('.fm-pa-list').textContent).toContain('to be made')
    const select = document.querySelector('.fm-pa-select')
    select.value = 'downloads'
    select.dispatchEvent(new Event('change'))
    await flushPromises()
    await click(button('Put away 2 files'))
    expect(gestures()[0][2]).toMatchObject({
      kind: 'move',
      lines: [
        { path: `${FOLDER}/a.mkv`, folder: '/media/downloads/Show/S01', name: 'Show - 01.mkv' },
        {
          path: `${FOLDER}/Show - 02.mkv`,
          folder: '/media/downloads/Show/S01',
          name: 'Show - 02.mkv',
        },
      ],
    })
    // The place said for new series is the one shown next time.
    expect(localStorage.getItem('mk_file_manager_series')).toBe('downloads')
  })

  it('asks where the new titles of each kind go, and remembers it for that kind alone', async () => {
    const files = { 'a.mkv': 'Show - 01.mkv', 'b.mkv': 'Anime - 01.mkv', 'c.mkv': 'Film.mkv' }
    const asked = []
    const titles = [
      { is_series: true, title: 'Show' },
      { is_series: true, title: 'Anime', genre_ids: [10765, 16], language: 'ja' },
      { is_series: false, title: 'Film', genre_ids: [99], language: 'fr' },
    ]
    await open(files, {
      '/api/media/naming/propose': () => ({
        ...proposing(files),
        files: proposing(files).files.map((one, title) => ({ ...one, title })),
        titles: titles.map(({ is_series, ...one }) => ({
          is_series,
          found: { year: '2005', original: '', ...one },
          others: [],
          is_sure: true,
          seasons: [],
          missing: [],
        })),
      }),
      '/api/media/homes': (_, body) => {
        asked.push(body.titles.map(one => one.place))
        return body.titles.map(({ title, place }) => ({
          place: place ?? 'series',
          folder: `/media/${place ?? 'series'}/${title}`,
          inside: title,
          is_there: false,
          is_known: false,
        }))
      },
    })
    await click(button('Rename and put away…'))
    const choices = () => [...document.querySelectorAll('.fm-pa-place')]
    expect(choices().map(one => one.firstChild.textContent.trim())).toEqual([
      'New series in:',
      'New anime in:',
      'New documentary films in:',
    ])
    const select = choices()[1].querySelector('select')
    select.value = 'downloads'
    select.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(asked).toEqual([
      [null, null, null],
      ['series', 'downloads', 'series'],
    ])
    await click(button('Put away 3 files'))
    const kept = ['series', 'series_anime', 'films_documentary', 'films']
    expect(kept.map(kind => localStorage.getItem(`mk_file_manager_${kind}`))).toEqual([
      'series',
      'downloads',
      'series',
      null,
    ])
  })

  it('forgets that a file was ticked for its typed name, once it has it', async () => {
    const unsure = proposing({ 'a.mkv': 'Show - 01.mkv' })
    unsure.files[0].state = 'check'
    await open({ 'a.mkv': 'Show - 01.mkv' }, { '/api/media/naming/propose': () => unsure })
    const input = line('a.mkv').querySelector('.fm-new-input')
    input.focus()
    input.value = 'Mine'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(tickedNames()).toEqual(['a.mkv'])
    await click(button('Rename here (1)'))
    await seconds(0.3)
    // It is back, as after an undo: the name proposed is still to be checked.
    expect(line('a.mkv').querySelector('.fm-new-input').value).toBe('Show - 01')
    expect(tickedNames()).toEqual([])
  })

  it.each([
    ['leaves where they are', null, ['b.mkv']],
    ['puts away too, once told to,', 'both', ['a.mkv', 'b.mkv']],
  ])('%s the files that are in their place under another name', async (_, choice, going) => {
    const home = { place: 'series', folder: '/media/series/Show/S01', inside: 'Show/S01' }
    const asked = []
    await open(
      { 'a.mkv': 'Show - 01.mkv', 'b.mkv': 'Show - 02.mkv' },
      {
        '/api/media/homes': (query, { titles }) =>
          titles.map(() => ({ ...home, is_there: true, is_known: true })),
        '/api/media/already': (query, { files }) => {
          asked.push(...files)
          return files.map(({ path }) =>
            path.endsWith('/a.mkv') ? [{ name: 'old 01.avi', size: 2048, mtime: 1 }] : [],
          )
        },
      },
    )
    await click(button('Rename and put away…'))
    expect(asked[0]).toMatchObject({
      path: `${FOLDER}/a.mkv`,
      folder: '/media/series/Show/S01',
      name: 'Show - 01.mkv',
    })
    const there = document.querySelector('.fm-pa-already')
    expect(there.textContent).toContain('You already have 1 of these files, under another name')
    expect(there.textContent).toContain('Already there: old 01.avi')
    if (choice) {
      const radio = there.querySelector(`input[value="${choice}"]`)
      radio.checked = true
      radio.dispatchEvent(new Event('change'))
      await flushPromises()
    }
    await click(button(going.length > 1 ? 'Put away 2 files' : 'Put away 1 file'))
    expect(
      gestures()
        .at(-1)[2]
        .lines.map(one => one.path),
    ).toEqual(going.map(name => `${FOLDER}/${name}`))
  })

  it('says so when nothing could tell what is there already', async () => {
    await open(
      { 'a.mkv': 'Show - 01.mkv' },
      {
        '/api/media/homes': [
          {
            place: 'series',
            folder: '/media/series/S',
            inside: 'S',
            is_there: true,
            is_known: true,
          },
        ],
        '/api/media/already': () => Promise.reject(new TypeError('Failed to fetch')),
      },
    )
    await click(button('Rename and put away…'))
    expect(document.querySelector('.fm-window').textContent).toContain('Could not check whether')
    expect(button('Put away 1 file').disabled).toBe(false)
  })
})
