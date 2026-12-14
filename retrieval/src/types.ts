export type RagMode = 'auto' | 'on' | 'off';
export interface RetrievedChunk {
  sourceFile: string;
  pageStart: number;
  pageEnd: number;
  containsTable: number;
  text: string;
  distance: number;
  documentId?: string;
  scope?: 'shared' | 'personal';
  version?: number;
  effectiveDate?: string;
}
export interface RagMetadata {
  mode: RagMode;
  status: 'used' | 'off' | 'no_results' | 'unavailable';
  reason: string;
  sources: RetrievedChunk[];
}
