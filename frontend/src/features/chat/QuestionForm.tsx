import { type FormEvent, type KeyboardEvent, useId, useRef, useState } from 'react'

import { Button } from '../../components/ui'
import { COMMANDS, type Command, commandOf, commandProblem, suggestions, withCommand } from './commands'
import { modelName } from './providers'
import type { AIInfo } from './queries'

/** The question box, with a menu that opens after typing "/" and buttons that do the same. */
export function QuestionForm({
  info,
  question,
  onChange,
  onSubmit,
  isBusy,
}: {
  info: AIInfo
  question: string
  onChange: (question: string) => void
  onSubmit: () => void
  isBusy: boolean
}) {
  const field = useRef<HTMLTextAreaElement>(null)
  const menuId = useId()
  const problemId = useId()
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

  function handleKey(event: KeyboardEvent) {
    if (!isOpen) return
    const steps: Record<string, number> = { ArrowDown: 1, ArrowUp: options.length - 1 }
    const step = steps[event.key]
    if (step !== undefined) setSelected((selected + step) % options.length)
    else if (event.key === 'Escape') setIsDismissed(true)
    else if (event.key === 'Enter' || event.key === 'Tab') choose(options[selected] ?? null)
    else return
    event.preventDefault()
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (isBusy || !question.trim()) return
    const found = commandProblem(question)
    setProblem(found)
    if (found) field.current?.focus()
    else onSubmit()
  }

  return (
    <form className="space-y-2 border-t border-slate-200 px-6 py-4" onSubmit={submit}>
      <div className="flex items-end gap-3">
        <div className="relative grow">
          <label className="block space-y-1">
            <span className="text-sm font-medium text-slate-700">Your question</span>
            <textarea
              ref={field}
              rows={2}
              maxLength={2000}
              required
              value={question}
              disabled={isBusy}
              onChange={(event) => change(event.target.value)}
              onKeyDown={handleKey}
              onBlur={() => setIsDismissed(true)}
              aria-autocomplete="list"
              aria-controls={isOpen ? menuId : undefined}
              aria-activedescendant={isOpen ? `${menuId}-${selected}` : undefined}
              aria-invalid={problem !== null}
              aria-describedby={problem ? problemId : undefined}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-2 focus:outline-blue-600"
            />
          </label>
          {isOpen && (
            <div className="absolute bottom-full left-0 z-10 mb-1 w-full max-w-md rounded-lg border border-slate-200 bg-white p-1 text-sm shadow-lg">
              <ul id={menuId} role="listbox" aria-label="Commands">
                {options.map((command, index) => (
                  <li
                    key={command}
                    id={`${menuId}-${index}`}
                    role="option"
                    aria-selected={index === selected}
                    // Not "click": the field would lose the focus first, which closes the menu.
                    onMouseDown={(event) => {
                      event.preventDefault()
                      choose(command)
                    }}
                    onMouseEnter={() => setSelected(index)}
                    className={`cursor-pointer rounded-md px-3 py-2 ${index === selected ? 'bg-slate-100' : ''}`}
                  >
                    <span className="font-medium">/{command}</span>{' '}
                    <span className="text-slate-600">{COMMANDS[command].description}</span>
                  </li>
                ))}
              </ul>
              {info.second_model && (
                <p className="px-3 py-1 text-xs text-slate-500">
                  Commands are answered by {modelName(info.second_model)}.
                </p>
              )}
            </div>
          )}
        </div>
        <Button type="submit" disabled={isBusy}>
          Ask
        </Button>
      </div>
      {problem && (
        <p id={problemId} role="alert" className="text-sm text-red-700">
          {problem}
        </p>
      )}
      <div role="group" aria-label="Commands" className="flex flex-wrap gap-2">
        {info.commands.map((command) => (
          <button
            key={command}
            type="button"
            title={COMMANDS[command].description}
            aria-pressed={command === current}
            disabled={isBusy}
            onClick={() => choose(command === current ? null : command)}
            className={`rounded-full border px-3 py-1 text-xs font-medium disabled:opacity-50 ${
              command === current
                ? 'border-slate-900 bg-slate-900 text-white'
                : 'border-slate-300 text-slate-700 hover:bg-slate-100'
            }`}
          >
            {COMMANDS[command].label}
          </button>
        ))}
      </div>
    </form>
  )
}
