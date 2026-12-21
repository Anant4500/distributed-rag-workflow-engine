/** What people must know about each company that can receive their questions. */
const PROVIDERS: Record<string, { name: string; freeTier: string }> = {
  gemini: {
    name: 'Google',
    freeTier:
      'Google may use your questions, the document passages sent with them, and the answers to improve its products, and people may review them.',
  },
  groq: {
    name: 'Groq',
    freeTier:
      'Groq says that it normally does not keep your questions, the document passages sent with them, or the answers. It may store them for up to 30 days to investigate errors or misuse, unless this is switched off in its settings.',
  },
}

export function providerInfo(id: string) {
  return (
    PROVIDERS[id] ?? {
      name: id,
      freeTier: `${id} may store or use your questions, the document passages sent with them, and the answers.`,
    }
  )
}

const MODELS: Record<string, string> = {
  'gemini-3.5-flash-lite': 'Gemini 3.5 Flash-Lite',
  'gemini-3.8-flash': 'Gemini 3.8 Flash',
  'openai/gpt-oss-120b': 'GPT-OSS 120B',
}

export const modelName = (id: string) => MODELS[id] ?? id
