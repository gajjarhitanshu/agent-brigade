import ReactMarkdown from "react-markdown";
import { describeSource, numberCitations, type Source } from "@/lib/citations";
import { API } from "@/lib/api";
import { t } from "@/i18n";

type Props = { runId: string; raw: string; sources: Source[]; flagged: boolean; unverified: number; disclaimer?: string };

// react-markdown never renders raw HTML, so model output cannot inject markup; we only style the elements.
const components = {
  h2: (p: object) => <h3 className="mb-1 mt-4 text-sm font-semibold uppercase tracking-wide text-zinc-500" {...p} />,
  p: (p: object) => <p className="mb-2" {...p} />,
  ul: (p: object) => <ul className="mb-2 list-disc space-y-1 pl-5" {...p} />,
  blockquote: (p: object) => <blockquote className="my-1 border-l-4 border-zinc-400 pl-3 italic text-zinc-700 dark:text-zinc-300" {...p} />,
};

const linkClass = "rounded border border-zinc-300 px-3 py-1 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900";

export function Answer({ runId, raw, sources, flagged, unverified, disclaimer }: Props) {
  return (
    <section>
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.answer}</h2>
        <span className="ml-auto flex gap-2">
          <a className={linkClass} href={`${API}/runs/${runId}/export.md`} data-testid="download-md">{t.downloadMarkdown}</a>
          <a className={linkClass} href={`${API}/runs/${runId}/export.pdf`} data-testid="download-pdf">{t.downloadPdf}</a>
        </span>
      </div>
      {flagged && <p role="alert" className="mb-2 rounded border border-amber-400 p-2 text-sm">{t.flagged}</p>}
      {unverified > 0 && <p role="alert" className="mb-2 rounded border border-red-400 p-2 text-sm">{t.unverifiedWarning}</p>}
      <div data-testid="answer" className="rounded border border-zinc-200 p-4 text-sm dark:border-zinc-800">
        <ReactMarkdown components={components}>{numberCitations(raw, sources)}</ReactMarkdown>
      </div>
      <h3 className="mb-1 mt-4 text-sm font-semibold">{t.sources}</h3>
      {sources.length === 0 ? <p className="text-sm text-zinc-500">{t.noSources}</p> : (
        <ol className="space-y-0.5 text-sm" data-testid="sources">
          {sources.map((s, i) => (
            <li key={s.chunk_id}><span className="mr-1 font-semibold">[{i + 1}]</span>{describeSource(s, t.page)}
              <code className="ml-2 text-xs text-zinc-500">{s.chunk_id}</code></li>
          ))}
        </ol>
      )}
      {disclaimer && <p className="mt-4 text-xs italic text-zinc-500" data-testid="disclaimer">{disclaimer}</p>}
    </section>
  );
}
