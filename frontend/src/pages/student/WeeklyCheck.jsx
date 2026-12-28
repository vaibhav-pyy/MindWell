import { useState } from 'react';
import { GetHelpButton } from '../../components/SupportPanel';
import { Alert, ConfirmButton, ErrorState, Loading, useToast } from '../../components/ui';
import { api } from '../../lib/api';
import { formatDate, useApi } from '../../lib/hooks';
import { ScaleQuestion } from './CheckIn';

const QUESTIONS = [
  { key: 'mood', short: 'Mood', q: 'Over the last 7 days, how has your mood been?', ends: ['Very low', 'Very good'] },
  { key: 'worry', short: 'Worry', q: 'How often have you felt worried or on edge?', ends: ['Hardly ever', 'Almost always'] },
  { key: 'coping', short: 'Coping', q: 'How well have you been able to cope with things?', ends: ['Not at all', 'Very well'] },
  { key: 'supported', short: 'Supported', q: 'How supported have you felt by the people around you?', ends: ['Not at all', 'Very'] },
];

export default function WeeklyCheck() {
  const toast = useToast();
  const checks = useApi('/api/weekly-checks');
  const [edits, setEdits] = useState({});
  const [busy, setBusy] = useState(false);

  if (checks.loading && !checks.data) return <Loading />;
  if (checks.error) return <ErrorState error={checks.error} onRetry={checks.reload} />;
  const { this_week: saved, history } = checks.data;
  const values = Object.fromEntries(QUESTIONS.map(({ key }) => [key, key in edits ? edits[key] : saved?.[key] ?? null]));

  async function run(action, message) {
    setBusy(true);
    try {
      await action();
      setEdits({});
      toast(message);
      checks.reload();
      window.scrollTo(0, 0);
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack" style={{ maxWidth: 720, margin: '0 auto' }}>
      <div className="page-header">
        <div>
          <h1>Weekly check</h1>
          <p>A short look back at your week. Skip anything you like. Only you can see this: it isn't shared with teachers or the AI, and it isn't a diagnosis.</p>
        </div>
      </div>

      {saved?.show_support && (
        <Alert kind="warn">
          <p style={{ marginTop: 0 }}>It sounds like this week has been heavy. You don't have to handle it alone. Talking to someone you trust or a free helpline can help.</p>
          <GetHelpButton />
        </Alert>
      )}
      {saved && !saved.show_support && (
        <Alert kind="success">This week's check is saved. You can change your answers until Sunday.</Alert>
      )}

      <form className="stack" onSubmit={(e) => {
        e.preventDefault();
        run(() => api.post('/api/weekly-checks', values), 'Weekly check saved.');
      }}>
        {QUESTIONS.map((q) => (
          <ScaleQuestion key={q.key} q={q} value={values[q.key]}
            onToggle={(v) => setEdits((s) => ({ ...s, [q.key]: values[q.key] === v ? null : v }))} />
        ))}
        <button className="btn btn-primary btn-lg" disabled={busy}>
          {busy ? 'Saving…' : saved ? 'Update weekly check' : 'Save weekly check'}
        </button>
      </form>

      {history.length > 0 && (
        <section className="card" aria-labelledby="weeks-h">
          <h2 id="weeks-h">Your past weeks</h2>
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Week of</th>
                  {QUESTIONS.map((q) => <th scope="col" key={q.key}>{q.short}</th>)}
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {history.map((w) => (
                  <tr key={w.id}>
                    <td>{formatDate(w.week_start)}</td>
                    {QUESTIONS.map((q) => <td key={q.key}>{w[q.key] ?? '—'}</td>)}
                    <td>
                      <ConfirmButton confirmText="Delete?" onConfirm={() => run(() => api.del(`/api/weekly-checks/${w.id}`), 'Weekly check deleted.')}>Delete</ConfirmButton>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
