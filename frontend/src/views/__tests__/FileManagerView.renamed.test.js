/** Folders in the new media manager: given another name, made, and put together with the one of their name. */
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import {
  ended,
  FOLDER,
  gestures,
  open,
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
  press,
} from './fileManagerPage'

useGestureBench()
const POST = `POST ${ROUTE}`
const SHOW = `${FOLDER}/Show`

/** A folder, and one it holds, over a server that renames without ":". */
const opened = (answers, query) =>
  open(
    {},
    {
      '/api/media/folder/downloads': asked =>
        asked.get('path')
          ? listing([file(`${FOLDER}/${asked.get('path')}/a.mkv`)], {
              here: `${FOLDER}/${asked.get('path')}`,
              siblings: [{ name: asked.get('path'), season: null }],
            })
          : listing([folder(SHOW), file(`${FOLDER}/b.mkv`)], { here: FOLDER }),
      [POST]: (_, body) => {
        server()[`${ROUTE}/${body.id}/lines`] = body.lines.map(one =>
          ended(one.path, { after: `${FOLDER}/${one.name?.replaceAll(':', '')}` }),
        )
        return told(body)
      },
      ...answers,
    },
    query,
  )
async function writeName(name) {
  const input = document.querySelector('.fm-folder-name')
  input.value = name
  input.dispatchEvent(new Event('input'))
  await flushPromises()
  input.form.dispatchEvent(new Event('submit'))
  await flushPromises()
}

describe('new media manager — folders', () => {
  it('a folder of the list takes another name with F2', async () => {
    await opened()
    line('Show').focus()
    await press('F2')
    expect(document.querySelector('.fm-folder-name').value).toBe('Show')
    await writeName('Show (2005)')
    expect(gestures()[0][2]).toMatchObject({
      kind: 'rename',
      lines: [{ path: SHOW, name: 'Show (2005)' }],
    })
  })

  it('the open folder stays open under the name it was given', async () => {
    const page = await opened({}, { place: 'downloads', path: 'Show' })
    await click(button('Rename this folder'))
    await writeName('Show: 2005')
    expect(page.router.currentRoute.value.query.path).toBe('Show 2005')
  })

  it('the open folder stays open though its former name is gone before the new one is known', async () => {
    let isRenamed = false
    const page = await opened({}, { place: 'downloads', path: 'Show' })
    const [lines, sayLines] = held([ended(SHOW, { after: `${FOLDER}/New` })])
    const read = server()['/api/media/folder/downloads']
    server()['/api/media/folder/downloads'] = asked =>
      isRenamed && asked.get('path') === 'Show' ? { error: 'directory_not_found' } : read(asked)
    server()[POST] = (_, body) => {
      isRenamed = true
      server()[`${ROUTE}/${body.id}/lines`] = lines
      return told(body)
    }
    await click(button('Rename this folder'))
    await writeName('New')
    await seconds(0.3)
    await sayLines()
    expect(page.router.currentRoute.value.query.path).toBe('New')
    expect(messages()).toEqual([])
  })

  it('a folder is made in the one that is open, and a refusal is told', async () => {
    const page = await opened({
      'POST /api/media/create-folders': (_, { folders: [one] }) => ({
        results: [
          one.folder_name === 'Bad' ? { error: 'create_folder_failed' } : { success: true },
        ],
      }),
    })
    await click(button('New folder'))
    await writeName('Season 04')
    await click(button('New folder'))
    await writeName('Bad')
    expect(page.sent.map(([, , body]) => body.folders?.[0]).filter(Boolean)).toEqual([
      { parent_path: FOLDER, folder_name: 'Season 04' },
      { parent_path: FOLDER, folder_name: 'Bad' },
    ])
    expect(messages().join()).toContain('could not be created')
  })

  it('a folder whose name is taken joins the other one, only when told to', async () => {
    await opened({
      '/api/media/folder/series': listing([], { here: '/media/series' }),
      [POST]: (_, body) => {
        if (body.lines[0].merges) return told(body)
        server()[`${ROUTE}/${body.id}/lines`] = body.lines.map(({ path }) =>
          ended(path, {
            after: path.replace('downloads', 'series'),
            result: 'destination_exists',
            can_join: path === SHOW,
            existing: path === SHOW ? null : { size: 1, mtime: 1 },
            was: path === SHOW ? null : { size: 2, mtime: 2 },
          }),
        )
        return told(body, { status: 'partial', done: 0 })
      },
    })
    await click(button('Tick all'))
    await click(button('Move…'))
    await click(
      [...document.querySelectorAll('.fm-where-place')].find(
        one => one.textContent.trim() === 'Series',
      ),
    )
    await click(button('Put it here'))
    const [first] = document.querySelectorAll('.fm-cmp-list li')
    expect(first.textContent).toContain('replaces nothing')
    // "Replace" for all says nothing of a folder.
    await click(button('Replace'))
    expect(first.querySelector('[aria-checked="true"]').textContent.trim()).toBe('Keep the old one')
    await click(
      [...first.querySelectorAll('button')].find(one => one.textContent.trim() === 'Put together'),
    )
    await click(button('Replace 1 file'))
    await seconds(0)
    expect(gestures().at(-1)[2]).toMatchObject({
      kind: 'move',
      lines: [
        { path: SHOW, folder: '/media/series', name: 'Show', merges: true },
        {
          path: `${FOLDER}/b.mkv`,
          folder: '/media/series',
          name: 'b.mkv',
          replaces: { size: 1, mtime: 1 },
        },
      ],
    })
  })

  it('tells the keys of the page', async () => {
    await opened()
    await click(button('Keyboard shortcuts'))
    expect(document.querySelectorAll('.fm-keys kbd')).toHaveLength(15)
    expect(document.querySelector('.fm-keys').textContent).not.toContain('fileManager.')
  })
})
