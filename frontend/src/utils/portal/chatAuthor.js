import { getLocale } from '@/i18n'

/**
 * Who wrote a chat message, in the reader's language: a generated pseudo comes in each
 * one (`user_names`), a chosen one in none. The same whether the message was received
 * live or loaded, and right away after a change of language.
 */
export const chatAuthorName = message =>
  message.user_names?.[getLocale()] || message.user_name || `#${message.user_id}`
