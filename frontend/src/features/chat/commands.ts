import type { Schema } from '../../api/client'

export type Command = Schema<'Command'>

/** The type makes sure that every command the server knows is described here. */
export const COMMANDS: Record<Command, { label: string; description: string }> = {
  compare: { label: 'Compare', description: 'Compare two or more things, point by point' },
  summarize: { label: 'Summarize', description: 'The main points about a topic' },
  reason: { label: 'Reason', description: 'An answer with an explanation of how it was reached' },
}

/** A first word that starts with "/". Same rule as `split_command` on the server. */
const FIRST_WORD = /^\s*\/([^\s/]*)(?=\s|$)/

function split(text: string): { typed: string; command: Command | null; rest: string } | null {
  const match = FIRST_WORD.exec(text)
  if (!match) return null
  const typed = match[1] ?? ''
  const name = typed.toLowerCase().replace(/:$/, '')
  const command = (Object.keys(COMMANDS) as Command[]).find((c) => c === name) ?? null
  return { typed, command, rest: text.slice(match[0].length).trim() }
}

export const commandOf = (text: string) => split(text)?.command ?? null

/** Why this text cannot be sent, or null. The server checks again and has the final say. */
export function commandProblem(text: string): string | null {
  const parts = split(text)
  if (!parts) return null
  if (!parts.command) {
    const known = Object.keys(COMMANDS).map((command) => `/${command}`)
    return `There is no command "/${parts.typed}". You can use ${known.join(', ')}.`
  }
  return parts.rest ? null : `Please write a question or topic after /${parts.command}.`
}

/** The text with this command in front, or without any. */
export function withCommand(text: string, command: Command | null): string {
  const rest = split(text)?.rest ?? text.trimStart()
  return command ? `/${command} ${rest}` : rest
}

/** Commands for the menu: only while the first word is being typed. */
export function suggestions(text: string, available: Command[]): Command[] {
  const typed = /^\/([a-z]*)$/i.exec(text)?.[1]?.toLowerCase()
  return typed === undefined ? [] : available.filter((command) => command.startsWith(typed))
}
