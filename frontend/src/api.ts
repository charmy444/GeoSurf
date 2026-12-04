const API_ROOT = '/api/v1';

type Job = {
  job_id: string;
  status: 'queued' | 'running' | 'needs_input' | 'ready' | 'failed' | 'interrupted';
  error?: { message: string } | null;
};

type Result = {
  draft: { profiles: { wells: unknown[] }[] };
};

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    throw new Error(`Локальный API вернул ошибку HTTP ${response.status}.`);
  }
  return response.json();
}

export async function checkHealth(): Promise<boolean> {
  const response = await fetch(`${API_ROOT}/health`, { signal: AbortSignal.timeout(5_000) });
  const health = await readJson<{ status: string }>(response);
  return health.status === 'ok';
}

export async function loadSyntheticResult(): Promise<Result> {
  const signal = AbortSignal.timeout(30_000);
  const imageResponse = await fetch(`${API_ROOT}/demo/image`, { signal });
  if (imageResponse.status === 404) {
    throw new Error('Для синтетического примера запустите сервер в режиме mock.');
  }
  if (!imageResponse.ok) {
    throw new Error(`Не удалось получить синтетический растр (HTTP ${imageResponse.status}).`);
  }

  const image = await imageResponse.blob();
  const upload = new FormData();
  const extension = image.type === 'image/jpeg' ? 'jpg' : 'png';
  upload.append('image', image, `synthetic-section.${extension}`);
  let job = await readJson<Job>(
    await fetch(`${API_ROOT}/jobs`, { method: 'POST', body: upload, signal }),
  );
  const jobUrl = `${API_ROOT}/jobs/${encodeURIComponent(job.job_id)}`;

  while (job.status === 'queued' || job.status === 'running') {
    await new Promise((resolve) => setTimeout(resolve, 1_000));
    job = await readJson<Job>(await fetch(jobUrl, { signal }));
  }

  if (job.status === 'failed' || job.status === 'interrupted') {
    throw new Error(job.error?.message ?? 'Сервер прервал обработку задания.');
  }

  return readJson<Result>(await fetch(`${jobUrl}/result`, { signal }));
}
