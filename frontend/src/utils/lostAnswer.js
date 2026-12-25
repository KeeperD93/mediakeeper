// No answer, or a relay's in place of the server's: its wait ran out (504, 524), or the
// server's answer failed or came empty (502, 503, 520). What was asked for may be done all the same.
const RELAY_ERRORS = new Set(['http_502', 'http_503', 'http_504', 'http_520', 'http_524'])

export const answerLost = err => err instanceof TypeError || RELAY_ERRORS.has(err?.message)
