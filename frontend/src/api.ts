const ROOT = '/api/v1';
export type Point = { x: number; y: number };
export type Field<T = string | number> = { value: T | null; status: string; evidence: { points_px?: Point[]; raw_text?: string; legend_ref?: string }[] };
export type Layer = { layer_id: string; lithology_class_id: Field<string>; bottom_elevation_m: Field<number> };
export type Well = { well_id: string; number: Field<string>; mouth_elevation_m: Field<number>; total_depth_m: Field<number>; axis_px: Point[]; layers: Layer[] };
export type Profile = { profile_id: string; name: Field<string>; rect_px: { x: number; y: number; width: number; height: number }; wells: Well[] };
export type Result = { job_id: string; revision: number; draft: { source: { filename: string; width_px: number; height_px: number }; profiles: Profile[]; classes: { lithology_class_id: string; label: string }[] }; warnings: { code: string; severity: string; message: string; target: { entity_id: string; field?: string } }[]; can_export: boolean };
export type Job = { job_id: string; status: 'queued' | 'running' | 'needs_input' | 'ready' | 'failed' | 'interrupted'; progress: { stage: string; percent: number }; attempt: number; error: { message: string } | null };
async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.error?.message || `Локальный API вернул ошибку HTTP ${response.status}.`);
  }
  return response.json();
}
export async function checkHealth(): Promise<boolean> { return (await readJson<{status: string}>(await fetch(`${ROOT}/health`, { signal: AbortSignal.timeout(5000) }))).status === 'ok'; }
export async function syntheticFile(): Promise<File> {
  const response = await fetch(`${ROOT}/demo/image`);
  if (response.status === 404) throw new Error('Для синтетического примера запустите сервер в режиме mock.');
  if (!response.ok) throw new Error('Не удалось получить синтетический разрез.');
  return new File([await response.blob()], 'synthetic-section.png', { type: 'image/png' });
}
export type Hint = { name?: string; rect_px: { x:number; y:number; width:number; height:number } };
export async function createJob(file: File, hints?: Hint[], legend?: File): Promise<Job> { const body = new FormData(); body.append('image', file); if (hints?.length) body.append('profile_hints', JSON.stringify(hints)); if (legend) body.append('legend', legend); return readJson(await fetch(`${ROOT}/jobs`, { method: 'POST', body })); }
export async function getJob(id: string): Promise<Job> { return readJson(await fetch(`${ROOT}/jobs/${encodeURIComponent(id)}`)); }
export async function getResult(id: string): Promise<Result> { return readJson(await fetch(`${ROOT}/jobs/${encodeURIComponent(id)}/result`)); }
export async function retryJob(id: string): Promise<Job> { return readJson(await fetch(`${ROOT}/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' })); }
export function imageUrl(id: string): string { return `${ROOT}/jobs/${encodeURIComponent(id)}/image`; }
export class ApiError extends Error { constructor(message: string, public status: number, public code: string) { super(message); } }
async function readAction<T>(response: Response): Promise<T> {
  if (!response.ok) { const data = await response.json().catch(() => null); throw new ApiError(data?.error?.message || `Ошибка HTTP ${response.status}`, response.status, data?.error?.code || ''); }
  return response.json();
}
export async function saveResult(id: string, revision: number, draft: Result['draft']): Promise<Result> { return readAction(await fetch(`${ROOT}/jobs/${encodeURIComponent(id)}/result`, { method: 'PATCH', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ revision, draft }) })); }
export async function exportResult(id: string, revision: number): Promise<void> {
  const response = await fetch(`${ROOT}/jobs/${encodeURIComponent(id)}/export.xlsx?revision=${revision}`);
  if (!response.ok) { await readAction(response); return; }
  const url = URL.createObjectURL(await response.blob()); const a = document.createElement('a'); a.href = url; a.download = 'geosurf.xlsx'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
