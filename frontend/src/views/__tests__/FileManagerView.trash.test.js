/** What the new media manager deletes waits in a trash: what it says of it, before and after. */
import { describe, expect, it } from 'vitest'
import {
  answerYes,
  bar,
  dialog,
  ended,
  FOLDER,
  open,
  ROUTE,
  server,
  told,
  useGestureBench,
} from './fileManagerGestures'
import { button, click, line, messages, press } from './fileManagerPage'

useGestureBench()

describe('new media manager — what waits in the trash', () => {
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

  it('says what an undo cannot take out of the trash any more', async () => {
    await open(
      { 'a.mkv': 'a.mkv' },
      {
        [`GET ${ROUTE}`]: [told({ id: 'one', kind: 'trash', lines: [1, 2] })],
        [`${ROUTE}/one/lines`]: [
          ended(`${FOLDER}/b.mkv`),
          ended(`${FOLDER}/c.mkv`, { lost: ['c.mkv'] }),
        ],
        [`POST ${ROUTE}/one/undo`]: (_, body) => {
          server()[`${ROUTE}/${body.id}/lines`] = [
            ended(`${FOLDER}/b.mkv`, { returns: true, left: ['b-poster.jpg'] }),
          ]
          return told({ ...body, kind: 'undo', lines: [1] }, { undoes: 'one', undoable: 0 })
        },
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
    // All of it is done, but for a picture: said at once, and not in the list of the last actions alone.
    expect(document.querySelector('.fm-gl').textContent).toContain(
      'Left in the trash: b-poster.jpg.',
    )
  })

  it('leads from what was deleted to the trash it waits in', async () => {
    const undone = told({ id: 'y', kind: 'undo', lines: [1] }, { status: 'partial' })
    await open({}, { [`GET ${ROUTE}`]: [told({ id: 'x', kind: 'trash', lines: [1] }), undone] })
    await click(button('Last actions'))
    // All of it was done, were there something to say of a line.
    expect(document.querySelector('.fm-his').textContent).not.toContain('0 failed')
    expect(document.querySelector('.fm-his').textContent).toContain('1 item moved to the trash.')
    expect(document.querySelector('.fm-his-trash')).not.toBeNull()
  })
})
