const GeoSurfJobs = (() => {
  const jobsUrl = '/api/v1/jobs';
  const stages = {
    queued: 'Ожидает обработки',
    geometry: 'Поиск скважин на изображении',
    recognition: 'Распознавание подписей',
    polza_preparation: 'Проверяем легенду и подготавливаем фрагменты скважин',
    polza_request: 'Идёт обработка файла и формирование .xlsx',
    resolve: 'Сверка данных и масштаба',
    review: 'Требуется проверка данных',
    complete: 'Разрез обработан',
    failed: 'Обработка не завершилась',
    interrupted: 'Обработка прервана',
  };

  async function json(url, options) {
    let response;
    try {
      response = await fetch(url, { cache: 'no-store', ...options });
    } catch (error) {
      if (options?.signal?.aborted) throw error;
      throw new Error('Сервер GeoSurf недоступен. Проверьте запуск приложения.');
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
      const message = data?.error?.message ?? data?.detail;
      throw new Error(typeof message === 'string' ? displayMessage(message) : 'Сервер GeoSurf не вернул данные разреза.');
    }
    return data;
  }

  function endpoint(id) {
    if (!id || !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id)) {
      throw new Error('Откройте 3D-модель из карточки загруженного разреза.');
    }
    return `${jobsUrl}/${id}`;
  }

  async function start(image, { workbook, recognition, legend, signal }) {
    const form = new FormData();
    form.append('image', image, geosurfFilename(image.name));
    if (workbook) form.append('workbook', workbook);
    if (recognition === 'polza') {
      form.append('recognition', recognition);
      if (legend) form.append('legend', legend, geosurfFilename(legend.name));
    }
    const job = await json(jobsUrl, { method: 'POST', body: form, signal });
    endpoint(job.job_id);
    return job.job_id;
  }

  async function result(id, { onProgress, signal } = {}) {
    const url = endpoint(id);
    let job = await json(url, { signal });
    while (job.status === 'queued' || job.status === 'running') {
      onProgress?.('Идёт обработка файла и формирование .xlsx', job.progress?.percent);
      await new Promise(resolve => setTimeout(resolve, 750));
      job = await json(url, { signal });
    }
    if (job.status !== 'ready' && job.status !== 'needs_input') {
      throw new Error(displayMessage(job.error?.message ?? stages[job.status] ?? 'Не удалось подготовить данные.'));
    }
    return json(`${url}/result`, { signal });
  }

  function health(signal) {
    return json('/api/v1/health', { signal });
  }

  function displayMessage(message) {
    return String(message).replace(/Polza\s*AI|polza\.ai|Польза\s*AI/gi, 'сервис обработки');
  }

  return { start, result, endpoint, health, displayMessage };
})();
