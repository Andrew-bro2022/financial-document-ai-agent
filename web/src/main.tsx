import { StrictMode, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Corpus = 'demo' | 'official';
type Mode = 'keyword' | 'vector' | 'hybrid';
type ExampleLanguage = 'en' | 'fr';
type InputFact = { amount: string; period: string; evidence_id: string };
type Calculation = {
  institution: string; currency: string; unit: string; current: InputFact; prior: InputFact;
  delta: string; note: string | null;
} & (
  { comparison_type: 'year_over_year'; yoy_pct: string | null }
  | { comparison_type: 'cross_quarter'; change_pct: string | null }
);
type Evidence = {
  id: string; institution: string; title: string; body: string; page: number;
  printed_page: number; pdf_url: string; report_period: string; report_date: string;
  quarter_end: string; location: { row_label?: string; column_label?: string; header_page?: number };
};
type Report = {
  id: string; institution: string; title: string; period: string; quarter_end: string;
  report_date: string; pdf_url: string;
};
type Catalog = { status: 'loading' } | { status: 'ready'; reports: Report[] }
  | { status: 'error'; message: string };
type Answer = {
  status: 'answered' | 'partial' | 'insufficient_evidence' | 'error';
  mode: Mode; mode_reason?: string; calculations: Calculation[]; evidence: Evidence[];
  missing: {
    institution?: string; report_period?: string; required_periods?: string[];
    reason: string; needed?: string; evidence_ids?: string[];
  }[];
  claims: {
    institution: string; text?: string; amount?: string; currency?: string; unit?: string;
    evidence_ids: string[];
  }[];
};

const bankNames: Record<Corpus, string[]> = {
  demo: ['Maple Bank', 'Harbour Bank'],
  official: ['RBC', 'Scotiabank'],
};

const defaultQuarter = 'FY2025 Q2';
const frenchQuarter = (period: string) => period.replace(/^FY(\d{4}) Q([1-4])$/, 'T$2 $1');

function examples(corpus: Corpus, reports: Report[] = [], bank = '', quarter = '', baseline = '') {
  const bankReports = reports.filter((report) => !bank || report.institution === bank);
  const period = quarter || (bankReports.some((report) => report.period === defaultQuarter)
    ? defaultQuarter : bankReports[0]?.period ?? defaultQuarter);
  const periodBanks = new Set(bankReports.filter((report) => report.period === period)
    .map((report) => report.institution));
  const preferredOrder = bankNames[corpus];
  const presentBanks = [...new Set([...preferredOrder, ...periodBanks])]
    .filter((name) => periodBanks.has(name));
  const availableBanks = presentBanks.length ? presentBanks : preferredOrder;
  const names = bank ? [bank] : availableBanks;
  const banks = names.join(' and ');
  const frenchBanks = names.join(' et ');
  const frenchPeriod = frenchQuarter(period);
  const questions = [
    {
      label: 'Net income YoY',
      en: `How did reported net income change year over year for ${banks} in ${period}?`,
      fr: `Comment le bénéfice net déclaré a-t-il évolué sur un an pour ${frenchBanks} au ${frenchPeriod} ?`,
    },
    {
      label: 'Revenue YoY',
      en: `How did total revenue change year over year for ${banks} in ${period}?`,
      fr: `Comment les revenus totaux ont-ils évolué sur un an pour ${frenchBanks} au ${frenchPeriod} ?`,
    },
    {
      label: 'Management explanation',
      en: `What did management attribute the change in reported net income for ${banks} in ${period} to?`,
      fr: `Comment la direction a-t-elle expliqué la variation du bénéfice net déclaré pour ${frenchBanks} au ${frenchPeriod} ?`,
    },
    {
      label: 'Uncovered quarter',
      en: `How did reported net income change year over year for ${banks} in FY2026 Q4?`,
      fr: `Comment le bénéfice net déclaré a-t-il évolué sur un an pour ${frenchBanks} au T4 2026 ?`,
    },
  ];
  if (baseline) {
    const frenchBaseline = frenchQuarter(baseline);
    questions.push(
      {
        label: 'Net income across quarters',
        en: `How did reported net income change for ${banks} from ${baseline} to ${period}?`,
        fr: `Comment le bénéfice net déclaré a-t-il évolué pour ${frenchBanks} du ${frenchBaseline} au ${frenchPeriod} ?`,
      },
      {
        label: 'Revenue across quarters',
        en: `How did total revenue change for ${banks} from ${baseline} to ${period}?`,
        fr: `Comment les revenus totaux ont-ils évolué pour ${frenchBanks} du ${frenchBaseline} au ${frenchPeriod} ?`,
      },
    );
  }
  return questions;
}

const apiUnavailable = 'Cannot reach FastAPI. Start the local API on 127.0.0.1:8000, then retry.';
const readme = 'https://github.com/Andrew-bro2022/financial-document-ai-agent#';
const importInstructions: Record<Corpus, string> = {
  demo: readme + 'run-locally',
  official: readme + 'add-the-official-reports',
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api' + path, init);
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new Error(apiUnavailable);
  }
  if (response.status === 502 || response.status === 504) throw new Error(apiUnavailable);
  const body: unknown = await response.json().catch(() => undefined);
  if (response.ok && body != null) return body as T;
  if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
    throw new Error(body.detail);
  }
  throw new Error('The local API returned an unexpected response. Check the FastAPI terminal.');
}

const labels: Record<Answer['status'], string> = {
  answered: 'Answered', partial: 'Partial answer', insufficient_evidence: 'Insufficient evidence', error: 'Error',
};

const amount = (value: string, minimumFractionDigits = 0) =>
  Number(value).toLocaleString('en-CA', { minimumFractionDigits, maximumFractionDigits: 2 });
const pdfLink = (path: string) => path.startsWith('/') ? '/api' + path : path;

function App() {
  const [corpus, setCorpus] = useState<Corpus>('demo');
  const [mode, setMode] = useState<Mode>('keyword');
  const [exampleLanguage, setExampleLanguage] = useState<ExampleLanguage>('en');
  const [question, setQuestion] = useState(examples('demo')[0].en);
  const [catalog, setCatalog] = useState<Catalog>({ status: 'loading' });
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [bank, setBank] = useState('');
  const [quarter, setQuarter] = useState('');
  const [baseline, setBaseline] = useState('');
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [selected, setSelected] = useState<Evidence | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const latestAsk = useRef<AbortController | null>(null);
  const latestCitation = useRef<AbortController | null>(null);
  const reports = catalog.status === 'ready' ? catalog.reports : [];
  const noReports = catalog.status === 'ready' && reports.length === 0;
  const banks = [...new Set(reports.map((report) => report.institution))].sort();
  const quarters = [...new Set(reports.map((report) => report.period))];
  const filteredReports = reports.filter((report) =>
    (!bank || report.institution === bank) && (!quarter || report.period === quarter || report.period === baseline));
  const earlierQuarters = quarters.filter((period) => quarter && period < quarter);
  const suggestions = examples(corpus, reports, bank, quarter, baseline);
  const comparesQuarters = answer?.calculations[0]?.comparison_type === 'cross_quarter';
  const evidenceById = new Map(answer?.evidence.map((item) => [item.id, item]));

  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      try {
        const rows = await request<Report[]>('/documents?corpus=' + corpus, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setCatalog({ status: 'ready', reports: rows });
        const initial = examples(corpus)[0];
        const loaded = examples(corpus, rows)[0];
        setQuestion((current) => {
          if (current === initial.en) return loaded.en;
          if (current === initial.fr) return loaded.fr;
          return current;
        });
      } catch (err) {
        if (!controller.signal.aborted) setCatalog({ status: 'error', message: (err as Error).message });
      }
    };
    void load();
    return () => controller.abort();
  }, [corpus, catalogAttempt]);

  function changeCorpus(next: Corpus) {
    if (next === corpus) return;
    latestAsk.current?.abort();
    latestCitation.current?.abort();
    setCorpus(next);
    setQuestion(examples(next)[0][exampleLanguage]);
    setAnswer(null);
    setSelected(null);
    setCatalog({ status: 'loading' });
    setBank('');
    setQuarter('');
    setBaseline('');
    setError('');
    setLoading(false);
  }

  function reloadReports() {
    setCatalog({ status: 'loading' });
    setCatalogAttempt((attempt) => attempt + 1);
  }

  function changeExampleLanguage(next: ExampleLanguage) {
    const currentExample = suggestions.find((item) => item[exampleLanguage] === question);
    setExampleLanguage(next);
    if (currentExample) setQuestion(currentExample[next]);
  }

  function changeFilters(nextBank: string, nextQuarter: string) {
    const currentExample = suggestions.findIndex((item) => item[exampleLanguage] === question);
    const nextBaseline = nextQuarter && baseline < nextQuarter ? baseline : '';
    setBank(nextBank);
    setQuarter(nextQuarter);
    setBaseline(nextBaseline);
    if (currentExample !== -1) {
      const choices = examples(corpus, reports, nextBank, nextQuarter, nextBaseline);
      setQuestion((choices[currentExample] ?? choices[0])[exampleLanguage]);
    }
  }

  function changeBaseline(next: string) {
    setBaseline(next);
    const choices = examples(corpus, reports, bank, quarter, next);
    const previous = suggestions.find((item) => item[exampleLanguage] === question);
    const label = previous?.label === 'Revenue YoY' || previous?.label === 'Revenue across quarters'
      ? 'Revenue across quarters' : 'Net income across quarters';
    setQuestion((choices.find((item) => item.label === label) ?? choices[0])[exampleLanguage]);
  }

  async function inspect(id: string) {
    latestCitation.current?.abort();
    const controller = new AbortController();
    latestCitation.current = controller;
    setError('');
    try {
      const citation = await request<Evidence>('/evidence/' + id + '?corpus=' + corpus, { signal: controller.signal });
      setSelected(citation);
    } catch (err) {
      if (!controller.signal.aborted) setError((err as Error).message);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!reports.length) return;
    latestAsk.current?.abort();
    latestCitation.current?.abort();
    const controller = new AbortController();
    latestAsk.current = controller;
    setLoading(true);
    setError('');
    setAnswer(null);
    setSelected(null);
    try {
      const next = await request<Answer>('/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, corpus, mode }),
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setAnswer(next);
        setSelected(next.evidence[0] ?? null);
      }
    } catch (err) {
      if (!controller.signal.aborted) setError((err as Error).message);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  function cite(id: string, label: string) {
    return <button className="citation" type="button" onClick={() => void inspect(id)}>{label}</button>;
  }

  return (
    <main>
      <header>
        <div><p className="kicker">Quarterly reporting</p><h1>Financial Document Explorer</h1></div>
        <div className="corpus" role="group" aria-label="Report corpus">
          <button type="button" aria-pressed={corpus === 'demo'} onClick={() => changeCorpus('demo')}>Fictional banks</button>
          <button type="button" aria-pressed={corpus === 'official'} onClick={() => changeCorpus('official')}>Official reports</button>
        </div>
      </header>

      <div className="layout">
        <div>
          <form className="panel ask" onSubmit={submit}>
            {reports.length > 0 && (
              <div className="report-filters" role="group" aria-label="Report filters">
                <div>
                  <label htmlFor="bank-filter">Bank</label>
                  <select id="bank-filter" value={bank} onChange={(event) => changeFilters(event.target.value, quarter)}>
                    <option value="">All banks</option>
                    {banks.map((name) => <option key={name}>{name}</option>)}
                  </select>
                </div>
                <div>
                  <label htmlFor="quarter-filter">Fiscal quarter</label>
                  <select id="quarter-filter" value={quarter} onChange={(event) => changeFilters(bank, event.target.value)}>
                    <option value="">All quarters</option>
                    {quarters.map((period) => <option key={period}>{period}</option>)}
                  </select>
                </div>
                {earlierQuarters.length > 0 && <div>
                  <label htmlFor="baseline-filter">Compare with</label>
                  <select id="baseline-filter" value={baseline} onChange={(event) => changeBaseline(event.target.value)}>
                    <option value="">Select a baseline quarter</option>
                    {earlierQuarters.map((period) => <option key={period}>{period}</option>)}
                  </select>
                </div>}
              </div>
            )}
            <label htmlFor="question">Ask about a quarterly report</label>
            <textarea id="question" maxLength={600} required rows={3} value={question} onChange={(event) => setQuestion(event.target.value)} />
            <div className="example-controls">
              <label htmlFor="example-language">Example language</label>
              <select id="example-language" value={exampleLanguage} onChange={(event) => changeExampleLanguage(event.target.value as ExampleLanguage)}>
                <option value="en">English</option>
                <option value="fr" lang="fr">Français</option>
              </select>
            </div>
            <div className="samples" role="group" aria-label="Example questions">
              {suggestions.map((item) => <button type="button" key={item.label} onClick={() => setQuestion(item[exampleLanguage])}>{item.label}</button>)}
            </div>
            <div className="actions">
              <label>Search mode <select value={mode} onChange={(event) => setMode(event.target.value as Mode)}><option value="keyword">Keyword</option><option value="vector">Vector</option><option value="hybrid">Hybrid</option></select></label>
              <button className="primary" disabled={loading || !reports.length || !question.trim()}>{loading ? 'Checking reports…' : 'Run question'}</button>
            </div>
          </form>
          {catalog.status === 'loading' && <p className="message muted" role="status">Loading available reports…</p>}
          {(catalog.status === 'error' || noReports) && <section className="message" aria-label="Report setup">
            {catalog.status === 'error'
              ? <p className="error" role="alert">{catalog.message}</p>
              : <p role="status">{corpus === 'demo' ? 'Generate and import the fictional reports to run this demo.' : 'Download and import the official reports to query this corpus.'}</p>}
            <div className="setup-actions">
              <button type="button" onClick={reloadReports}>Reload reports</button>
              <a className="source-link" href={importInstructions[corpus]} target="_blank" rel="noreferrer">Local setup instructions ↗</a>
            </div>
          </section>}
          {error && <p className="message error" role="alert">{error}</p>}
          {answer && <section className="panel results" aria-live="polite">
            <div className="section-head"><h2>{labels[answer.status]}</h2><span className="mode">{answer.mode} search</span></div>
            {answer.mode_reason && <p className="message">{answer.mode_reason}</p>}
            {answer.calculations.length > 0 && <div className="table-wrap"><table>
              <thead><tr><th>Institution</th><th>Current</th><th>{comparesQuarters ? 'Baseline quarter' : 'Prior year'}</th><th>Change</th><th>{comparesQuarters ? 'Change (%)' : 'YoY'}</th></tr></thead>
              <tbody>{answer.calculations.map((row) => {
                const percent = row.comparison_type === 'cross_quarter' ? row.change_pct : row.yoy_pct;
                return <tr key={row.institution}>
                <th scope="row">{row.institution}<small>{row.currency} {row.unit}</small></th>
                <td>{cite(row.current.evidence_id, amount(row.current.amount))}<small>{row.current.period}</small></td>
                <td>{cite(row.prior.evidence_id, amount(row.prior.amount))}<small>{row.prior.period}</small></td>
                <td>{Number(row.delta) > 0 && '+'}{amount(row.delta, 2)}{row.note && <small>{row.note}</small>}</td>
                <td className={percent?.startsWith('-') ? 'negative' : 'positive'}>{percent === null ? '—' : percent + '%'}</td>
              </tr>;
              })}</tbody>
            </table></div>}
            {answer.claims.filter((claim) => claim.text || claim.amount).map((claim) => (
              <article className="claim" key={claim.institution}>
                <h3>{claim.institution}</h3>
                <p>{claim.text ?? `${amount(claim.amount!)} ${claim.currency} ${claim.unit}`}</p>
                {claim.evidence_ids.map((id) => <span key={id}>{cite(id, 'View citation')}</span>)}
              </article>
            ))}
            {answer.missing.map((item, index) => <div className="message" key={index}>
              <strong>{item.institution ?? labels[answer.status]}</strong>
              {item.report_period && <small>{item.required_periods?.join(' · ') || item.report_period}</small>}
              <p>{item.reason}</p>
              {item.needed && <small>Needed: {item.needed}</small>}
              {item.evidence_ids && <div className="issue-citations">
                {item.evidence_ids.map((id) => {
                  const source = evidenceById.get(id);
                  return source && <span key={id}>{cite(id, `${source.report_period} · PDF page ${source.page}`)}</span>;
                })}
              </div>}
            </div>)}
          </section>}
        </div>

        <aside className="panel sources" aria-label="Sources and evidence">
          <h2>Source evidence</h2>
          {selected ? (
            <article>
              <p className="kicker">{selected.institution} · {selected.report_period}</p>
              <h3>{selected.title}</h3>
              <dl>
                <dt>PDF page</dt><dd>{selected.page} <span className="muted">· Printed {selected.printed_page}</span></dd>
                <dt>Quarter ended</dt><dd>{selected.quarter_end}</dd>
                <dt>Report date</dt><dd>{selected.report_date}</dd>
                {selected.location.column_label && <><dt>Column</dt><dd>{selected.location.column_label}</dd></>}
                {selected.location.header_page && selected.location.header_page !== selected.page && <><dt>Table header</dt><dd>PDF page {selected.location.header_page}</dd></>}
              </dl>
              <blockquote>{selected.body}</blockquote>
              <a className="source-link" href={pdfLink(selected.pdf_url)} rel="noreferrer" target="_blank">Open PDF page ↗</a>
            </article>
          ) : reports.length > 0 && <p className="muted">Run a question to inspect the report page behind an answer.</p>}
          {reports.length > 0 && <div className="report-list">
            <h3>Available reports</h3>
            {!filteredReports.length && <p className="muted">No reports match these filters.</p>}
            {filteredReports.map((report) => (
              <article className="report" key={report.id}>
                <a className="source-link" href={pdfLink(report.pdf_url)} rel="noreferrer" target="_blank">
                  {report.institution} · {report.period} ↗
                </a>
                <small>Quarter ended {report.quarter_end}</small>
                <small>Published {report.report_date}</small>
              </article>
            ))}
          </div>}
        </aside>
      </div>
    </main>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
