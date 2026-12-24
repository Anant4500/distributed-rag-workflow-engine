import { type FormEvent, type KeyboardEvent, type ReactNode, useId, useRef, useState } from 'react'

import { Icon } from '../../components/Icon'
import { COMMANDS, type Command, commandOf, commandProblem, suggestions, withCommand } from './commands'
import type { AIInfo } from './queries'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

/** A free AI may keep what it gets. This stands wherever a question can be asked. */
export function FreeAIWarning({ info }: { info: AIInfo }) {
  if (!info.is_external || !info.is_free_tier) return null
  return <strong>Do not enter confidential or personal information. </strong>
}

/**
 * The question box, with a menu that opens after typing "/" and buttons that do the same. A new chat
 * has the most space, so its buttons also explain what they are for.
 */
export function QuestionForm({
  info,
  question,
  onChange,
  onSubmit,
  isBusy,
  place,
  hint,
}: {
  info: AIInfo
  question: string
  onChange: (question: string) => void
  onSubmit: () => void
  isBusy: boolean
  place: 'overview' | 'new chat' | 'chat'
  hint: ReactNode
}) {
  const isStart = place === 'new chat'
  const isLarge = place !== 'chat'
  const field = useRef<HTMLTextAreaElement>(null)
  const id = useId()
  const [problem, setProblem] = useState<string | null>(null)
  const [selected, setSelected] = useState(0)
  const [isDismissed, setIsDismissed] = useState(false)

  const options = isDismissed ? [] : suggestions(question, info.commands)
  const isOpen = options.length > 0 && !isBusy
  const current = commandOf(question)

  function change(text: string) {
    onChange(text)
    setProblem(null)
    setSelected(0)
    setIsDismissed(false)
  }

  function choose(command: Command | null) {
    change(withCommand(question, command))
    field.current?.focus()
  }

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (isBusy || !question.trim()) return
    const found = commandProblem(question)
    setProblem(found)
    if (found) field.current?.focus()
    else onSubmit()
  }

  function handleKey(event: KeyboardEvent) {
    // While somebody writes Japanese, for example, Enter only chooses the characters.
    if (event.nativeEvent.isComposing) return
    if (isOpen) {
      const steps: Record<string, number> = { ArrowDown: 1, ArrowUp: options.length - 1 }
      const step = steps[event.key]
      if (step !== undefined) setSelected((selected + step) % options.length)
      else if (event.key === 'Escape') setIsDismissed(true)
      else if (event.key === 'Enter' || event.key === 'Tab') choose(options[selected] ?? null)
      else return
    } else if (event.key === 'Enter' && !event.shiftKey && hasKeyboard()) {
      submit()
    } else {
      return
    }
    event.preventDefault()
  }

  const commands = (look: string, content: (command: Command) => ReactNode) =>
    info.commands.map((command) => (
      <button
        key={command}
        type="button"
        title={COMMANDS[command].description}
        aria-pressed={command === current}
        disabled={isBusy}
        onClick={() => choose(command === current ? null : command)}
        className={`cursor-pointer disabled:cursor-default ${FOCUS} ${look}`}
      >
        {content(command)}
      </button>
    ))

  return (
    <form onSubmit={submit} className="shrink-0">
      <div className="relative rounded-[1.125rem] bg-brand-tint pt-3.5 pb-3 has-[textarea:focus]:outline-2 has-[textarea:focus]:outline-brand">
        <label htmlFor={`${id}-field`} className="sr-only">
          Your question
        </label>
        <textarea
          ref={field}
          id={`${id}-field`}
          rows={isLarge ? 2 : 1}
          maxLength={2000}
          required
          placeholder="Ask a question about your documents"
          value={question}
          readOnly={isBusy}
          onChange={(event) => change(event.target.value)}
          onKeyDown={handleKey}
          onBlur={() => setIsDismissed(true)}
          aria-autocomplete="list"
          aria-controls={isOpen ? `${id}-menu` : undefined}
          aria-activedescendant={isOpen ? `${id}-${selected}` : undefined}
          aria-invalid={problem !== null}
          aria-describedby={problem ? `${id}-problem` : undefined}
          className={`block field-sizing-content max-h-40 w-full resize-none bg-transparent px-5 outline-none placeholder:text-quiet read-only:text-quiet ${isLarge ? 'min-h-14.5' : 'min-h-7'}`}
        />
        {isOpen && (
          <ul
            id={`${id}-menu`}
            role="listbox"
            aria-label="Commands"
            className={`absolute left-0 z-10 w-full max-w-110 rounded-2xl bg-white p-1.5 text-[0.9rem] shadow-[0_0.5rem_2rem_rgb(36_32_43/0.18)] ${isLarge ? 'top-full mt-2' : 'bottom-full mb-2'}`}
          >
            {options.map((command, index) => (
              <li
                key={command}
                id={`${id}-${index}`}
                role="option"
                aria-selected={index === selected}
                // Not "click": the field would lose the focus first, which closes the menu.
                onMouseDown={(event) => {
                  event.preventDefault()
                  choose(command)
                }}
                onMouseEnter={() => setSelected(index)}
                className="cursor-pointer rounded-xl px-3 py-2 aria-selected:bg-brand-tint"
              >
                <strong className="text-brand">/{command}</strong>{' '}
                <span className="text-quiet">{COMMANDS[command].description}</span>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-2 flex items-end gap-2 px-3">
          {!isStart && (
            <div role="group" aria-label="Commands" className="flex flex-wrap gap-2">
              {commands(
                'flex h-8.5 items-center gap-1.75 rounded-[0.625rem] bg-white px-3 text-[0.84rem] font-semibold text-ink/85 hover:text-brand aria-pressed:bg-brand aria-pressed:text-white',
                (command) => (
                  <>
                    <Icon
                      name={command}
                      className={`size-4.25 max-sm:hidden ${command === current ? '' : 'text-brand'}`}
                    />
                    {COMMANDS[command].label}
                  </>
                ),
              )}
            </div>
          )}
          <button
            type="submit"
            aria-label="Ask"
            title="Ask"
            aria-disabled={isBusy}
            className={`ml-auto grid size-10 shrink-0 cursor-pointer place-items-center rounded-xl bg-brand text-white hover:bg-brand-deep aria-disabled:cursor-default aria-disabled:opacity-50 ${FOCUS}`}
          >
            <Icon name="send" />
          </button>
        </div>
      </div>
      {problem && (
        <p id={`${id}-problem`} role="alert" className="mt-2 pl-0.5 text-sm font-semibold text-danger">
          {problem}
        </p>
      )}
      <p className="mt-2.5 pl-0.5 text-[0.81rem] text-pretty text-quiet empty:hidden">{hint}</p>
      {isStart && (
        <div role="group" aria-label="Commands" className="mt-6 grid gap-3 sm:grid-cols-3">
          {commands(
            'flex flex-col items-start rounded-2xl p-4 text-left inset-ring-[1.5px] inset-ring-brand/20 hover:bg-brand-tint aria-pressed:bg-brand-tint aria-pressed:inset-ring-brand',
            (command) => (
              <>
                <Icon name={command} className="mb-2 size-5 text-brand" />
                <strong className="block text-[0.94rem]">{COMMANDS[command].label}</strong>
                <span className="block text-[0.84rem] leading-normal text-quiet">
                  {COMMANDS[command].description}
                </span>
              </>
            ),
          )}
        </div>
      )}
    </form>
  )
}

/** On a phone, Enter begins a new line, as people know it there. */
const hasKeyboard = () => window.matchMedia('(pointer: fine)').matches
