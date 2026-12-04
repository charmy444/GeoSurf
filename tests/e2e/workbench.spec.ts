import { expect, test } from '../../frontend/playwright-test';

test('links warnings to their evidence and keeps selection across views', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  await expect(page.getByText('Требуется проверка')).toBeVisible();
  await page.getByRole('button', { name: /Сверьте класс породы с легендой/ }).click();
  await expect(page.getByRole('heading', { name: 'Фрагмент источника' })).toBeVisible();
  await expect(page.locator('.raster circle')).toHaveCount(1);
  await page.getByRole('button', { name: 'Сверка', exact: true }).click();
  await expect(page.getByRole('button', { name: /DEMO-2/ })).toHaveClass(/selected/);
  await page.getByRole('button', { name: 'Источник', exact: true }).click();
  await expect(page.locator('.raster circle')).toHaveCount(1);
});

test('reports invalid image upload without losing the choice to retry', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('status')).toHaveText('Локальный API доступен');
  await page.locator('input[accept="image/jpeg,image/png"]').setInputFiles({ name: 'broken.png', mimeType: 'image/png', buffer: Buffer.from('not an image') });
  await expect(page.getByRole('alert')).toContainText('читаемый JPG или PNG');
  await expect(page.getByText('broken.png')).toBeVisible();
  await expect(page.locator('input[accept="image/jpeg,image/png"]')).toBeEnabled();
});

test('retries a failed job and returns to the result', async ({ page }) => {
  let failed = false;
  await page.route(/\/api\/v1\/jobs\/[^/]+$/, async route => {
    if (route.request().method() === 'GET' && !failed) {
      failed = true;
      const response = await route.fetch();
      const job = await response.json();
      await route.fulfill({ json: { ...job, status: 'failed', progress: { stage: 'failed', percent: 50 }, error: { code: 'test_failure', message: 'Пробный сбой' } } });
    } else await route.continue();
  });
  await page.route(/\/api\/v1\/jobs\/[^/]+\/retry$/, async route => {
    const id = route.request().url().split('/').at(-2);
    await route.fulfill({ json: { job_id: id, status: 'queued', progress: { stage: 'queued', percent: 0 }, attempt: 2, error: null } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  await expect(page.getByRole('alert')).toHaveText('Пробный сбой');
  await page.getByRole('button', { name: 'Повторить обработку' }).click();
  await expect(page.getByRole('heading', { name: 'Синтетический результат' })).toBeVisible();
});

test('confirms a candidate, saves the revision and reports the unavailable export', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  await page.getByRole('button', { name: /DEMO-2/ }).click();
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click();
  await expect(page.getByText('есть несохранённые изменения')).toBeVisible();
  await page.getByRole('button', { name: 'Сохранить изменения' }).click();
  await expect(page.getByText('Изменения сохранены.')).toBeVisible();
  await expect(page.getByText('Ревизия 1', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Выгрузить XLSX' }).click();
  await expect(page.getByRole('alert')).toContainText('Экспорт XLSX относится к задаче');
});

test('draws two profile regions and submits a new job', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  const svg = page.getByLabel('Выделение областей профилей');
  await expect(svg).toBeVisible();
  await svg.scrollIntoViewIfNeeded();
  const box = (await svg.boundingBox())!;
  for (const [a,b] of [[0.05,0.4],[0.55,0.9]]) {
    await page.mouse.move(box.x + box.width*a, box.y + box.height*0.1);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width*b, box.y + box.height*0.4);
    await page.mouse.up();
  }
  await expect(page.getByText('Областей: 2')).toBeVisible();
  const response = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/v1/jobs');
  await page.getByRole('button', { name: 'Создать задание с областями' }).click();
  expect((await response).status()).toBe(202);
  await expect(page.getByText('В очереди', { exact: false })).toBeVisible();
});

test('keeps unsaved input visible after a revision conflict', async ({ page }) => {
  await page.route('**/api/v1/jobs/*/result', async route => {
    if (route.request().method() === 'PATCH') await route.fulfill({ status: 409, json: { error: { code:'revision_conflict', message:'Результат уже изменён', details:{revision:1} } } });
    else await route.continue();
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  await page.getByRole('button', { name: /DEMO-2/ }).click();
  await page.getByLabel('Подошва слоя 1').fill('122');
  await page.getByRole('button', { name: 'Сохранить изменения' }).click();
  await expect(page.getByRole('alert')).toHaveText('Результат уже изменён');
  await expect(page.getByLabel('Подошва слоя 1')).toHaveValue('122');
  await expect(page.getByRole('button', { name: 'Загрузить актуальную ревизию' })).toBeVisible();
});

test('saves a decimal entered with a comma', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  await page.getByRole('button', { name: /DEMO-2/ }).click();
  await page.getByLabel('Подошва слоя 1').fill('122,5');
  const patch = page.waitForRequest(r => r.method() === 'PATCH' && /\/result$/.test(new URL(r.url()).pathname));
  await page.getByRole('button', { name: 'Сохранить изменения' }).click();
  const payload = (await patch).postDataJSON();
  expect(payload.draft.profiles[1].wells[0].layers[0].bottom_elevation_m.value).toBe(122.5);
  await expect(page.getByText('Изменения сохранены.')).toBeVisible();
});

test('blocks saving an invalid numeric value', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  await page.getByRole('button', { name: /DEMO-2/ }).click();
  await page.getByLabel('Подошва слоя 1').fill('-');
  await expect(page.getByText('Введите корректное число.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Сохранить изменения' })).toBeDisabled();
});

test('shows profile axes, geology legend and confirmed water without mixing profiles', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  const model = page.getByRole('region', { name: '3D модель' });
  await expect(model.getByText('Отметка, м', { exact: true })).toBeVisible();
  await expect(model.getByText('Расстояние вдоль профиля, м')).toBeVisible();
  await expect(model.getByLabel('Условные обозначения').getByText('Пески разнозернистые')).toBeVisible();
  await expect(model.getByText('Уровень воды', { exact: true })).toBeVisible();
  await model.getByText('Данные модели в таблице').click();
  await expect(model.getByRole('button', { name: 'DEMO-1' })).toBeVisible();
  await expect(model.getByText('108', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: /DEMO-1 Устье/ }).click();
  await model.getByLabel('Профиль модели').selectOption({ label: 'Демонстрационный профиль 2' });
  await expect(model.getByRole('button', { name: 'DEMO-2' })).toBeVisible();
  await expect(model.getByRole('button', { name: 'DEMO-1' })).toHaveCount(0);
  await expect(model.getByText('Неизвестный или непроверенный слой')).toBeVisible();
});

test('marks unconfirmed stations and water without inventing metric coordinates', async ({ page }) => {
  await page.route('**/api/v1/jobs/*/result', async route => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch(); const data = await response.json();
    data.draft.profiles[0].wells[0].station_m.status = 'unknown';
    data.draft.profiles[0].wells[0].station_m.value = null;
    for (const well of data.draft.profiles[0].wells) { well.groundwater_elevation_m.status = 'candidate'; }
    await route.fulfill({ json: data });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();
  const model = page.getByRole('region', { name: '3D модель' });
  await expect(model.getByText('Порядок скважин', { exact: true })).toBeVisible();
  await expect(model.getByText(/условный порядок, не метры/)).toBeVisible();
  await expect(model.getByText('Уровень воды', { exact: true })).toHaveCount(0);
});
