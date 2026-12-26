// Pictures made of pixels, as the real ones are: a drawing in SVG never shows that it is stretched.

import { Buffer } from 'node:buffer'
import { crc32, deflateSync } from 'node:zlib'

function chunk(type, data) {
  const body = Buffer.concat([Buffer.from(type, 'latin1'), data])
  const ends = Buffer.alloc(8)
  ends.writeUInt32BE(data.length)
  ends.writeUInt32BE(crc32(body), 4)
  return Buffer.concat([ends.subarray(0, 4), body, ends.subarray(4)])
}

/** A PNG: a light disc on a ground whose colour follows `seed`. */
export function picture(width, height, seed = 0) {
  const header = Buffer.alloc(13)
  header.writeUInt32BE(width)
  header.writeUInt32BE(height, 4)
  // Eight bits a pixel, each the number of a colour of the palette.
  header.set([8, 3], 8)
  const ground = [47, 89, 151].map(step => 30 + ((seed * step) % 90))
  const radius = Math.round(width * 0.3)
  const lines = Array.from({ length: height }, (_, y) => {
    const half = Math.round(Math.sqrt(Math.max(0, radius ** 2 - (y - 1.2 * radius) ** 2)))
    // The first byte of a line says how it is packed: it is not.
    return Buffer.alloc(1 + width).fill(1, 1 + radius - half, 1 + radius + half)
  })
  return Buffer.concat([
    Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'),
    chunk('IHDR', header),
    chunk('PLTE', Buffer.from([...ground, ...ground.map(part => part + 110)])),
    chunk('IDAT', deflateSync(Buffer.concat(lines))),
    chunk('IEND', Buffer.alloc(0)),
  ])
}
