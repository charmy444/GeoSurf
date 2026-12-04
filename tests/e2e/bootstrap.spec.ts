import { expect, test } from '../../frontend/playwright-test';

test('loads the synthetic result from the local mock API', async ({ page }) => {
  const pageOrigin = new URL(test.info().project.use.baseURL!).origin;
  const externalRequests: string[] = [];
  page.on('request', (request) => {
    if (new URL(request.url()).origin !== pageOrigin) {
      externalRequests.push(request.url());
    }
  });

  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'GeoSurf' })).toBeVisible();
  await expect(page.getByRole('status')).toHaveText('Локальный API доступен');
  await expect(page.getByText('Синтетический разрез доступен в режиме mock.')).toBeVisible();

  const sampleImage = page.waitForResponse('**/api/v1/demo/image');
  const submittedJob = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/v1/jobs' && response.request().method() === 'POST',
  );
  const runningJob = page.waitForResponse(async (response) =>
    response.request().method() === 'GET'
    && /^\/api\/v1\/jobs\/[^/]+$/.test(new URL(response.url()).pathname)
    && (await response.json()).status === 'running',
  );
  const jobResult = page.waitForResponse('**/api/v1/jobs/*/result');
  await page.getByRole('button', { name: 'Открыть синтетический пример' }).click();

  expect((await sampleImage).status()).toBe(200);
  expect((await submittedJob).status()).toBe(202);
  expect((await runningJob).status()).toBe(200);
  expect((await jobResult).status()).toBe(200);
  await expect(page.getByRole('heading', { name: 'Синтетический результат' })).toBeVisible();
  await expect(page.getByText('Профили — 2', { exact: true })).toBeVisible();
  await expect(page.getByText('Скважины — 3', { exact: true })).toBeVisible();
  expect(externalRequests).toEqual([]);
});

test('communicates an unavailable API', async ({ page }) => {
  await page.route('**/api/v1/health', (route) => route.abort());
  await page.goto('/');

  await expect(page.getByRole('status')).toHaveText('Локальный API недоступен');
  await expect(page.getByRole('button', { name: 'Открыть синтетический пример' })).toBeDisabled();
});
