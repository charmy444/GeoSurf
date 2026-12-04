import { useEffect, useState } from 'react';
import { ApiError, exportResult, getResult, saveResult, type Field, type Result } from '../api';

type Interval = { interval_id: string; grade: Field<string>; top_depth_m: Field<number>; bottom_depth_m: Field<number> };
type EditableWell = Result['draft']['profiles'][number]['wells'][number] & { ore_intervals: Interval[] };
type Props = { result: Result; wellId?: string; onDirtyChange: (value: boolean) => void; onSaved: (r: Result) => void; onSelectInterval: (id: string, points: { x:number; y:number }[]) => void };
function hasPoints(field: Field<unknown>) { return field.evidence.some(e => (e.points_px?.length || 0) > 0); }
function confirmed<T>(field: Field<T>, value: T, fallback?: {x:number;y:number}): Field<T> { const points = field.evidence.flatMap(e => e.points_px || []); if (!points.length && fallback) points.push(fallback); return { ...field, value, status: 'confirmed', evidence: [...field.evidence, { source: 'manual', points_px: points, note: 'Подтверждено пользователем' } as Field<T>['evidence'][number]] }; }
function NumberInput({label, value, disabled, nonnegative, onValue, onPending, onInvalid}: {label: string; value: number | null; disabled: boolean; nonnegative?: boolean; onValue: (n:number) => void; onPending: () => void; onInvalid: (invalid: boolean) => void}) {
  const [text, setText] = useState(value == null ? '' : String(value)); const [invalid, setInvalid] = useState(false);
  useEffect(() => { setText(value == null ? '' : String(value)); setInvalid(false); }, [value]);
  function parse(input: string) { const normalized = input.trim().replace(',', '.'); const num = Number(normalized); return /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(normalized) && Number.isFinite(num) && (!nonnegative || num >= 0) ? num : undefined; }
  return <span><input aria-label={label} aria-invalid={invalid} type="text" inputMode="decimal" disabled={disabled} value={text} onChange={e => { const val=e.target.value; setText(val); onPending(); const bad=parse(val) === undefined; setInvalid(bad); onInvalid(bad); }} onBlur={() => { const parsed=parse(text); if(parsed !== undefined) onValue(parsed); }} />{invalid && <span className="field-error">Введите корректное число.</span>}</span>;
}
export default function Editor({ result, wellId, onDirtyChange, onSaved, onSelectInterval }: Props) {
  const [draft, setDraft] = useState(result.draft);
  const [dirty, setDirty] = useState(false);
  const [invalidFields, setInvalidFields] = useState<Record<string, boolean>>({});
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [pointX, setPointX] = useState(''); const [pointY, setPointY] = useState('');
  const fallback = pointX !== '' && pointY !== '' && Number.isInteger(Number(pointX)) && Number.isInteger(Number(pointY)) && Number(pointX) >= 0 && Number(pointY) >= 0 && Number(pointX) < result.draft.source.width_px && Number(pointY) < result.draft.source.height_px ? {x:Number(pointX),y:Number(pointY)} : undefined;
  useEffect(() => { setDraft(result.draft); setDirty(false); setError(''); setConflict(false); }, [result]);
  useEffect(() => { onDirtyChange(dirty); }, [dirty, onDirtyChange]);
  useEffect(() => { setPointX(''); setPointY(''); setInvalidFields({}); }, [wellId]);
  const setInvalid = (key:string, invalid:boolean) => setInvalidFields(old => ({...old, [key]:invalid}));
  const well = draft.profiles.flatMap(p => p.wells).find(w => w.well_id === wellId) as EditableWell | undefined;
  function update(mutator: (well: EditableWell) => void) {
    if (!wellId) return;
    const next = structuredClone(draft);
    const item = next.profiles.flatMap(p => p.wells).find(w => w.well_id === wellId) as EditableWell | undefined;
    if (item) { mutator(item); setDraft(next); setDirty(true); setMessage(''); }
  }
  async function save() {
    if (draft.profiles.some(p => p.wells.some(w => ((w as EditableWell).ore_intervals || []).some(i => i.top_depth_m.value != null && i.bottom_depth_m.value != null && i.top_depth_m.value >= i.bottom_depth_m.value)))) { setError('Начало интервала должно быть выше его конца.'); return; }
    setBusy(true); setError(''); setMessage('');
    try { onSaved(await saveResult(result.job_id, result.revision, draft)); setMessage('Изменения сохранены.'); }
    catch (e) { setError(e instanceof Error ? e.message : 'Не удалось сохранить изменения.'); if (e instanceof ApiError && e.code === 'revision_conflict') setConflict(true); }
    finally { setBusy(false); }
  }
  async function reload() { setBusy(true); try { onSaved(await getResult(result.job_id)); setMessage('Загружена актуальная ревизия.'); } catch (e) { setError(e instanceof Error ? e.message : 'Не удалось загрузить результат.'); } finally { setBusy(false); } }
  async function download() { setBusy(true); setError(''); try { await exportResult(result.job_id, result.revision); setMessage('Скачивание XLSX началось.'); } catch (e) { setError(e instanceof Error ? e.message : 'Не удалось выгрузить XLSX.'); } finally { setBusy(false); } }
  return <section className="editor" aria-label="Редактор результата"><div className="editor-title"><div><span className="eyebrow">03 / ПРАВКА РЕЗУЛЬТАТА</span><h2>Проверка скважины</h2><p>Ревизия {result.revision}{dirty ? ' · есть несохранённые изменения' : ''}</p></div><div className="editor-actions"><button onClick={save} disabled={!dirty || busy || conflict || Object.values(invalidFields).some(Boolean)}>Сохранить изменения</button><button className="secondary" onClick={download} disabled={busy || dirty || !result.can_export}>Выгрузить XLSX</button></div></div>
    {!result.can_export && <p className="muted">Экспорт станет доступен после устранения блокирующих предупреждений.</p>}
    {dirty && <p className="muted">Сначала сохраните изменения, чтобы выгрузить текущую ревизию.</p>}
    {message && <p className="notice" role="status">{message}</p>}{error && <p role="alert">{error}</p>}{conflict && <div className="conflict"><p>Сервер содержит более новую ревизию. Ваши правки пока остаются на экране. Загрузите актуальную версию, чтобы продолжить; текущие несохранённые правки будут потеряны.</p><button className="secondary" onClick={reload} disabled={busy}>Загрузить актуальную ревизию</button></div>}
    {!well ? <p>Выберите скважину в списке выше.</p> : <><p className="muted">Для поля без координат укажите точку подтверждения на исходном разрезе в пикселях.</p><div className="source-coordinates"><label>Источник X <input type="number" min="0" value={pointX} onChange={e => setPointX(e.target.value)} /></label><label>Источник Y <input type="number" min="0" value={pointY} onChange={e => setPointY(e.target.value)} /></label></div><fieldset disabled={busy} key={well.well_id}><h3>{well.number.value || well.well_id}</h3><div className="table-wrap"><table><thead><tr><th>Слой</th><th>Класс породы</th><th>Подошва, м</th><th>Состояние</th></tr></thead><tbody>{well.layers.map((layer, i) => <tr key={layer.layer_id}><td>{i+1}</td><td><select disabled={(!(hasPoints(layer.lithology_class_id) || fallback) && !fallback)} aria-label={`Класс слоя ${i+1}`} value={layer.lithology_class_id.value || ''} onChange={e => update(w => { w.layers[i].lithology_class_id = confirmed(w.layers[i].lithology_class_id, e.target.value, fallback); })}><option value="" disabled>Не определён</option>{draft.classes.map(c => <option value={c.lithology_class_id} key={c.lithology_class_id}>{c.label}</option>)}</select>{layer.lithology_class_id.value && (hasPoints(layer.lithology_class_id) || fallback) && layer.lithology_class_id.status !== 'confirmed' && <button className="small secondary" onClick={() => update(w => { const f=w.layers[i].lithology_class_id; if(f.value) w.layers[i].lithology_class_id=confirmed(f,f.value,fallback); })}>Подтвердить</button>}</td><td><NumberInput onInvalid={bad => setInvalid(`layer-${layer.layer_id}`,bad)} onPending={() => setDirty(true)} disabled={!hasPoints(layer.bottom_elevation_m) && !fallback} label={`Подошва слоя ${i+1}`} value={layer.bottom_elevation_m.value} onValue={v => update(w => { w.layers[i].bottom_elevation_m = confirmed(w.layers[i].bottom_elevation_m, v, fallback); })} /></td><td>{layer.lithology_class_id.status === 'candidate' || layer.lithology_class_id.status === 'unknown' ? 'Требует проверки' : 'Проверено / распознано'}</td></tr>)}</tbody></table></div>
    <h3>Рудные интервалы</h3>{!well.ore_intervals?.length ? <p>Интервалы отсутствуют.</p> : <div className="table-wrap"><table><thead><tr><th>Интервал</th><th>Категория</th><th>От, м</th><th>До, м</th></tr></thead><tbody>{well.ore_intervals.map((interval, i) => <tr key={interval.interval_id}><td><button className="link" onClick={() => onSelectInterval(interval.interval_id, interval.grade.evidence.flatMap(e => e.points_px || []))}>Интервал {i+1}</button></td><td><select disabled={(!hasPoints(interval.grade) && !fallback)} aria-label={`Категория интервала ${i+1}`} value={interval.grade.value || ''} onChange={e => update(w => { w.ore_intervals[i].grade=confirmed(w.ore_intervals[i].grade,e.target.value,fallback); })}><option value="" disabled>Не определена</option><option value="below_0_01">Менее 0,01</option><option value="gte_0_01">От 0,01</option></select></td>{(['top_depth_m','bottom_depth_m'] as const).map((field) => <td key={field}><NumberInput onInvalid={bad => setInvalid(`${interval.interval_id}-${field}`,bad)} onPending={() => setDirty(true)} disabled={!hasPoints(interval[field]) && !fallback} label={`${field === 'top_depth_m' ? 'Начало' : 'Конец'} интервала ${i+1}`} nonnegative value={interval[field].value} onValue={v => update(w => { w.ore_intervals[i][field]=confirmed(w.ore_intervals[i][field],v,fallback); const item=w.ore_intervals[i] as Interval & {thickness_m: Field<number>}; const top=item.top_depth_m.value, bottom=item.bottom_depth_m.value; if (top != null && bottom != null && bottom >= top && hasPoints(item.thickness_m)) item.thickness_m=confirmed(item.thickness_m,bottom-top); })} /></td>)}</tr>)}</tbody></table></div>}</fieldset></>}
  </section>;
}
