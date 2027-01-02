/** The folders left without any video once files went: offered to be deleted, with what they still hold. */
import { describe, expect, it } from 'vitest'
import {
  answerYes,
  bar,
  dialog,
  FOLDER,
  gestures,
  open,
  POST,
  ROUTE,
  seconds,
  server,
  told,
  useGestureBench,
} from './fileManagerGestures'
import { button, click } from './fileManagerPage'

useGestureBench()

const EMPTIED = [
  { path: `${FOLDER}/Show.S01-TEAM`, left: ['proof.jpg', 'release.nfo'] },
  { path: `${FOLDER}/Show.S02-TEAM`, left: [] },
]
/** Move a file while the server says which folders it left without any video. */
async function moveLeaving(emptied) {
  const asked = []
  await open(
    { 'a.mkv': 'Show - 01.mkv' },
    {
      [POST]: (_, body) => {
        server()[`${ROUTE}/${body.id}/emptied`] = () => {
          asked.push(body.kind)
          return body.kind === 'move' ? emptied() : []
        }
        return told(body)
      },
    },
  )
  return asked
}
const sendAway = async () => {
  await click(button('Move…'))
  await click(button('Put it here'))
}

describe('new media manager — emptied folders', () => {
  it('offers to delete them, and says what goes too', async () => {
    await moveLeaving(() => EMPTIED)
    await sendAway()
    await click(button('Delete 2 emptied folders…'))
    expect(dialog().textContent).toContain('Delete these 2 emptied folders?')
    expect(dialog().textContent).toContain('What remains goes too: 2 files.')
    expect(dialog().textContent).toContain('In the trash for 30 days.')
    expect(dialog().textContent).toContain('downloads › Show.S01-TEAM · proof.jpg · release.nfo')
    await answerYes()
    expect(gestures().findLast(([method]) => method === 'POST')[2]).toMatchObject({
      kind: 'trash',
      lines: EMPTIED,
      expected_files: 2,
    })
    // They are gone: nothing is offered twice.
    expect(bar()).not.toContain('emptied')
  })

  it('says that subtitles are among what goes too', async () => {
    await moveLeaving(() => [{ path: `${FOLDER}/Lot`, left: ['French.srt', 'notes.nfo'] }])
    await sendAway()
    await click(button('Delete the emptied folder…'))
    expect(dialog().textContent).toContain(
      'What remains goes too: 2 files. Among them, 1 subtitle: nothing tells which video it is of.',
    )
  })

  it('offers nothing after a new name', async () => {
    const asked = await moveLeaving(() => EMPTIED)
    await click(button('Rename here (1)'))
    expect(asked).toEqual([])
    expect(bar()).not.toContain('emptied')
  })

  it('offers nothing when the server could not say', async () => {
    const asked = await moveLeaving(() => Promise.reject(new TypeError('Failed to fetch')))
    await sendAway()
    await seconds(0.3)
    expect(asked).toEqual(['move'])
    expect(bar()).not.toContain('emptied')
  })
})
