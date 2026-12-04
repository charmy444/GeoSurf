import { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { checkHealth, createJob, getJob, getResult, imageUrl, retryJob, syntheticFile, type Field, type Job, type Point, type Result, type Hint } from './api';
import './style.css';
import Editor from './workbench/Editor';
import Scene from './viewer3d/Scene';
import Regions from './workbench/Regions';

const healthMessages = { checking: 'Проверяем локальный API…', available: 'Локальный API доступен', unavailable: 'Локальный API недоступен' };
const stages: Record<string, string> = { queued: 'В очереди', geometry: 'Извлекаем геометрию', recognition: 'Распознаём подписи', resolve: 'Сверяем данные', review: 'Требуется проверка', complete: 'Готово', failed: 'Ошибка обработки', interrupted: 'Обработка прервана' };
function App() {
  const [health, setHealth] = useState<keyof typeof healthMessages>('checking');
  const [job, setJob] = useState<Job>();
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const [selection, setSelection] = useState<{profile: string; well?: string; points?: Point[]; interval?: string; label: string}>();
  const generation = useRef(0);
  const original = useRef<File | undefined>(undefined);
  const [dirty, setDirty] = useState(false);
  const [legend, setLegend] = useState<File>();
  const [preview, setPreview] = useState('');
  const [resultAttempt, setResultAttempt] = useState(0);
  const [view, setView] = useState<'review' | 'source'>('review');
  useEffect(() => { checkHealth().then(ok => setHealth(ok ? 'available' : 'unavailable')).catch(() => setHealth('unavailable')); }, []);
  useEffect(() => {
    if (!job || !['queued', 'running'].includes(job.status)) return;
    let active = true;
    const timer = window.setTimeout(() => { getJob(job.job_id).then(next => { if (active) setJob(next); }).catch(e => { if (active) setError(e.message); }); }, 1000);
    return () => { active = false; clearTimeout(timer); };
  }, [job]);
  useEffect(() => {
    if (!job || !['ready', 'needs_input'].includes(job.status)) return;
    let active = true;
    getResult(job.job_id).then(data => { if (active) setResult(data); }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [job, resultAttempt]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  async function start(file: File, hints?: Hint[]) {
    if (dirty && !window.confirm('В результате есть несохранённые изменения. Создать новое задание и отбросить их?')) return;
    setDirty(false);
    const current = ++generation.current; original.current = file;
    setBusy(true); setError(''); setResult(undefined); setJob(undefined); setSelection(undefined); setName(file.name); setPreview(URL.createObjectURL(file));
    try { const next = await createJob(file, hints, legend); if (generation.current === current) setJob(next); } catch (e) { if (generation.current === current) setError(e instanceof Error ? e.message : 'Не удалось создать задание.'); } finally { if (generation.current === current) setBusy(false); }
  }
  async function sample() { setBusy(true); setError(''); try { await start(await syntheticFile()); } catch (e) { setError(e instanceof Error ? e.message : 'Не удалось открыть пример.'); } finally { setBusy(false); } }
  async function retry() { if (!job) return; setBusy(true); setError(''); try { setJob(await retryJob(job.job_id)); } catch (e) { setError(e instanceof Error ? e.message : 'Не удалось повторить обработку.'); } finally { setBusy(false); } }
  function selectWarning(warning: Result['warnings'][number], source = result) {
    if (!source) return;
    for (const profile of source.draft.profiles) {
      for (const well of profile.wells) {
        const entities = [well, ...well.layers, ...((well as unknown as {ore_intervals?: object[]}).ore_intervals || [])] as Record<string, unknown>[];
        const entity = entities.find(item => (item.well_id || item.layer_id || item.interval_id) === warning.target.entity_id);
        if (entity) {
          const field = warning.target.field ? (entity as unknown as Record<string, Field>)[warning.target.field] : undefined;
          setSelection({ profile: profile.profile_id, well: well.well_id, points: field?.evidence?.flatMap(e => e.points_px || []) || [], label: warning.message });
          setView('source'); return;
        }
      }
      if (profile.profile_id === warning.target.entity_id) { const field = warning.target.field ? (profile as unknown as Record<string, Field>)[warning.target.field] : undefined; setSelection({ profile: profile.profile_id, label: warning.message, points: field?.evidence?.flatMap(e => e.points_px || []) || [] }); setView('source'); return; }
    }
    setSelection({ profile: '', label: warning.message, points: [] }); setView('source');
  }
  const selectFromScene = useCallback((profile: string, well: string, interval?: string) => { const p = result?.draft.profiles.find(item => item.profile_id === profile); const w = p?.wells.find(item => item.well_id === well); if (w) { const i = (w as unknown as {ore_intervals?: {interval_id: string; grade: Field}[]}).ore_intervals?.find(item => item.interval_id === interval); setSelection({ profile, well, interval, points: i ? i.grade.evidence.flatMap(e => e.points_px || []) : w.axis_px, label: i ? `Интервал ${interval}` : `Скважина ${w.number.value || well}` }); } }, [result]);
  const currentGeneration = generation.current;
  return <main>
    <header><div><span className="eyebrow">РАБОЧЕЕ МЕСТО ГИДРОГЕОЛОГА</span><h1>GeoSurf</h1></div><p className="health" data-health={health} role="status">{healthMessages[health]}</p></header>
    <section className="intro"><div><span className="eyebrow">01 / ИСХОДНЫЙ РАЗРЕЗ</span><h2>Загрузите разрез</h2><p>Выберите JPG или PNG, чтобы перейти к сверке профилей и скважин.</p><p className="muted">Если сервер работает в mock-режиме, он возвращает синтетический разрез и данные независимо от выбранного файла.</p></div><div className="actions"><label className="file-button">Выбрать файл<input type="file" accept="image/jpeg,image/png" disabled={busy || health !== 'available'} onChange={e => { const file = e.target.files?.[0]; if (file) void start(file); e.currentTarget.value = ''; }} /></label><label className="legend-label">Легенда JSON (необязательно)<input type="file" accept="application/json,.json" onChange={e => setLegend(e.target.files?.[0])} /></label><p>Синтетический разрез доступен в режиме mock.</p><button className="secondary" onClick={sample} disabled={busy || health !== 'available'}>Открыть синтетический пример</button></div></section>
    {(job || busy || error) && <section aria-label="Состояние задания" className="job"><div><span className="eyebrow">ОБРАБОТКА</span><h2>{name || 'Подготовка задания'}</h2>{busy && <p>Загружаем результат…</p>}{job && <><p>{stages[job.progress.stage] || job.progress.stage} · {job.progress.percent}% · попытка {job.attempt}</p>{['queued','running'].includes(job.status) && <progress max="100" value={job.progress.percent} />}{job.error && <p role="alert">{job.error.message}</p>}{['failed','interrupted'].includes(job.status) && <button onClick={retry} disabled={busy}>Повторить обработку</button>}</>}</div>{preview && !result && <img className="preview" src={preview} alt="Выбранное изображение до обработки" />}{error && <div><p role="alert">{error}</p>{job && ['ready','needs_input'].includes(job.status) && <button onClick={() => { setError(''); setResultAttempt(n => n + 1); }}>Повторить загрузку результата</button>}{job && ['queued','running'].includes(job.status) && <button onClick={() => { setError(''); const current = generation.current; getJob(job.job_id).then(next => { if (generation.current === current) setJob(next); }).catch(e => { if (generation.current === current) setError(e.message); }); }}>Повторить проверку состояния</button>}</div>}</section>}
    {result && job && <section className="workspace" aria-labelledby="sample-result"><div className="workspace-title"><div><span className="eyebrow">02 / СВЕРКА ДАННЫХ</span><h2 id="sample-result">{name === 'synthetic-section.png' ? 'Синтетический результат' : 'Результат обработки'}</h2><p><span>Профили — {result.draft.profiles.length}</span> <span className="separator">/</span> <span>Скважины — {result.draft.profiles.reduce((sum, p) => sum + p.wells.length, 0)}</span></p></div><div className="tabs"><button className={view === 'review' ? 'active' : ''} onClick={() => setView('review')}>Сверка</button><button className={view === 'source' ? 'active' : ''} onClick={() => setView('source')}>Источник</button></div></div>
      <div className={"layout " + (view === "source" ? "source-view" : "")}><div className="list"><h3>Профили и скважины</h3>{result.draft.profiles.map(profile => <div className="profile" key={profile.profile_id}><button className={selection?.profile === profile.profile_id && !selection.well ? 'selected' : ''} onClick={() => setSelection({profile: profile.profile_id, label: profile.name.value || profile.profile_id})}>{profile.name.value || 'Профиль без названия'}</button>{profile.wells.map(well => <button key={well.well_id} className={'well ' + (selection?.well === well.well_id ? 'selected' : '')} onClick={() => setSelection({ profile: profile.profile_id, well: well.well_id, points: well.axis_px, label: `Скважина ${well.number.value || well.well_id}` })}><strong>{well.number.value || 'Номер не определён'}</strong><span>Устье {well.mouth_elevation_m.value ?? '—'} м · глубина {well.total_depth_m.value ?? '—'} м</span></button>)}</div>)}<h3>Предупреждения <span className="badge">{result.warnings.length}</span></h3>{result.warnings.length ? [...result.warnings].sort((a,b) => Number(b.severity === 'blocking') - Number(a.severity === 'blocking')).map((w, index) => <button className="warning" key={`${w.target.entity_id}-${w.target.field}-${index}`} onClick={() => selectWarning(w)}><strong>{w.severity === 'blocking' ? 'Требует проверки' : 'Информация'}</strong><span>{w.message} →</span></button>) : <p>Предупреждений нет.</p>}</div>
      <div className="source"><div className="source-heading"><div><span className="eyebrow">ИСХОДНЫЙ РАСТР</span><h3>{selection?.label || 'Выберите профиль или скважину'}</h3></div><span>{result.draft.source.width_px} × {result.draft.source.height_px} px</span></div><div className="raster"><img src={imageUrl(job.job_id)} alt="Разрез, возвращённый сервером" /><svg viewBox={`0 0 ${result.draft.source.width_px} ${result.draft.source.height_px}`} aria-label="Выделение на разрезе">{result.draft.profiles.filter(p => p.profile_id === selection?.profile).map(p => <rect key={p.profile_id} x={p.rect_px.x} y={p.rect_px.y} width={p.rect_px.width} height={p.rect_px.height} />)}{selection?.points?.map((point, i) => <circle key={i} cx={point.x} cy={point.y} r="9" />)}</svg></div>{selection?.points && selection.points.length > 0 && <div className="evidence"><h3>Фрагмент источника</h3><p className="muted">Увеличена область вокруг первой точки; все точки отмечены на полном разрезе.</p><svg viewBox={`${Math.max(0, selection.points[0].x - 75)} ${Math.max(0, selection.points[0].y - 55)} 150 110`} role="img" aria-label="Увеличенный фрагмент источника"><image href={imageUrl(job.job_id)} width={result.draft.source.width_px} height={result.draft.source.height_px} /><circle cx={selection.points[0].x} cy={selection.points[0].y} r="5" /></svg></div>}{selection?.points?.length === 0 && <p>Для этого предупреждения координаты источника не указаны.</p>}<p className="muted">Контур показывает выбранный профиль; точки отмечают координаты источника.</p></div></div>
    </section>}
    {result && <><Editor result={result} wellId={selection?.well} onDirtyChange={setDirty} onSaved={updated => { if (job?.job_id !== updated.job_id || generation.current !== currentGeneration) return; setResult(current => current?.job_id === updated.job_id ? updated : current); if (updated.warnings.length) { const next = [...updated.warnings].sort((a,b) => Number(b.severity === 'blocking') - Number(a.severity === 'blocking'))[0]; selectWarning(next,updated); setView('review'); requestAnimationFrame(() => document.querySelector<HTMLButtonElement>('.warning')?.focus()); } }} onSelectInterval={(id, points) => { if (selection) { setSelection({ ...selection, interval: id, points, label: `Интервал ${id}` }); setView('source'); } }} /><Scene result={result} wellId={selection?.well} intervalId={selection?.interval} onSelect={selectFromScene} />{original.current && <Regions width={result.draft.source.width_px} height={result.draft.source.height_px} image={preview} disabled={busy} onSubmit={hints => { if (original.current) void start(original.current, hints); }} />}</>}
  </main>;
}
createRoot(document.getElementById('root')!).render(<App />);
