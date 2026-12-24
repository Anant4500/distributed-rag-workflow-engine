import type { Color } from '../../colors'

export interface Example {
  organization: string
  color: Color
  question: string
  answer: string
  filename: string
  passage: string
}

/** From the documents of a made-up company, which are in backend/scripts/eval/documents. */
export const EXAMPLES: Example[] = [
  {
    organization: 'Acme Corp',
    color: 'green',
    question: 'How long is the warranty on a probe?',
    answer:
      'Probes and replaceable sensor modules are covered for 12 months. Batteries are excluded.',
    filename: 'warranty-and-returns.txt',
    passage:
      'Warranty. Loggers are covered for 36 months from the date of delivery. Probes and replaceable sensor modules are covered for 12 months. Batteries are excluded.',
  },
  {
    organization: 'Globex',
    color: 'blue',
    question: 'How much may a hotel cost per night?',
    answer: 'The limit is 140 pounds per night, or 190 pounds in London, Munich and Zurich.',
    filename: 'expenses-policy.txt',
    passage:
      'Hotels. The limit is 140 pounds per night, or 190 pounds in London, Munich and Zurich. Breakfast may be added if it is not included in the rate.',
  },
  {
    organization: 'Larkfield',
    color: 'berry',
    question: 'How many days of leave do employees in Germany get?',
    answer:
      'Full-time employees receive 30 days of annual leave per calendar year, plus the public holidays of the federal state in which they work.',
    filename: 'leave-policy-germany.txt',
    passage:
      'Annual leave. Full-time employees receive 30 days of annual leave per calendar year, plus the public holidays of the federal state in which they work. Part-time employees receive a proportional amount based on their working days per week.',
  },
  {
    organization: 'Harbor Labs',
    color: 'teal',
    question: 'How long does the battery last?',
    answer: 'One coin cell lasts about 18 months at one reading every ten minutes.',
    filename: 'hx200-manual.txt',
    passage:
      'Battery. The HX-200 runs on one CR2477 coin cell, which lasts about 18 months at one reading every ten minutes. Replace it when the battery symbol blinks.',
  },
]
