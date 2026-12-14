import type { RagMode } from './types';

/** Optional generic routing helper; explicit retrieval is recommended for integration. */
export function needsRag(mode: RagMode, question: string): { use: boolean; reason: string } {
  if (mode === 'on') return { use: true, reason: 'Retrieval explicitly enabled' };
  if (mode === 'off') return { use: false, reason: 'Retrieval explicitly disabled' };
  const use = /документ|файл|источник|инструкци|стать[еяию]|руководств|document|file|source|manual|article/iu.test(question);
  return { use, reason: use ? 'Document question' : 'No explicit document reference' };
}

export function retrievalQuery(question: string, history: { role: string; content: string }[]): string {
  const q = question.trim().slice(-6000);
  const followup = q.length < 160 && /^(?:а |и |подробнее|уточни|продолжи|почему|what about|and |why)/iu.test(q);
  const previous = history.filter(m => m.role === 'user').at(-1)?.content.slice(0,2000);
  return followup && previous ? previous + '\n' + q : q;
}
