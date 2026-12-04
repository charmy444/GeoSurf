import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { checkHealth, loadSyntheticResult } from './api';
import './style.css';

const healthMessages = {
  checking: 'Проверяем локальный API…',
  available: 'Локальный API доступен',
  unavailable: 'Локальный API недоступен',
};

function App() {
  const [health, setHealth] = useState<keyof typeof healthMessages>('checking');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string>();
  const [result, setResult] = useState<Awaited<ReturnType<typeof loadSyntheticResult>>>();

  useEffect(() => {
    checkHealth()
      .then((available) => setHealth(available ? 'available' : 'unavailable'))
      .catch(() => setHealth('unavailable'));
  }, []);

  async function openExample() {
    setLoading(true);
    setError(undefined);
    setResult(undefined);
    try {
      setResult(await loadSyntheticResult());
    } catch (error) {
      if (error instanceof DOMException && error.name === 'TimeoutError') {
        setError('Сервер не успел обработать синтетический пример.');
      } else if (error instanceof Error && !(error instanceof TypeError)) {
        setError(error.message);
      } else {
        setError('Связь с локальным API потеряна.');
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <h1>GeoSurf</h1>
      <p className="health" data-health={health} role="status">{healthMessages[health]}</p>
      <section aria-label="Синтетический пример">
        <p>Синтетический разрез доступен в режиме mock.</p>
        <button type="button" onClick={openExample} disabled={loading || health !== 'available'}>
          Открыть синтетический пример
        </button>
        {loading && <p aria-live="polite">Загружаем результат…</p>}
        {error && <p role="alert">{error}</p>}
      </section>
      {result && (
        <section aria-labelledby="sample-result" aria-live="polite">
          <h2 id="sample-result">Синтетический результат</h2>
          <ul>
            <li>Профили — {result.draft.profiles.length}</li>
            <li>Скважины — {result.draft.profiles.reduce((sum, profile) => sum + profile.wells.length, 0)}</li>
          </ul>
        </section>
      )}
    </main>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
