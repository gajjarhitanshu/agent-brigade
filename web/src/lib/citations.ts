export type Source = { chunk_id: string; document: string; heading?: string | null; page: number | null };

const CHUNK_TAG = /\[chunk:\s*([^\]]*?)\s*\]/gi;

/** [chunk:<uuid>] -> [n], n = position in the sources list. Unknown ids stay visible. Mirrors backend export.number_citations. */
export function numberCitations(answer: string, sources: Source[]): string {
  const index = new Map(sources.map((s, i) => [s.chunk_id.toLowerCase(), i + 1]));
  return answer.replace(CHUNK_TAG, (whole, id: string) => {
    const n = index.get(id.toLowerCase());
    return n ? `[${n}]` : whole;
  });
}

/** One line for a source: "northwind_msa.pdf, §6.1 Termination, page 2". */
export const describeSource = (s: Source, pageWord = "page") =>
  [s.document, s.heading, s.page ? `${pageWord} ${s.page}` : null].filter(Boolean).join(", ");
