/** Generic preprocessing hook; never inserts domain-specific terms or facts. */
export function expandSearchQuery(query: string): string {
  return query.normalize('NFKC').trim();
}
