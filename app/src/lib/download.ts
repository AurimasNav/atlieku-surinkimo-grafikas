/** Keep the deadline active until the response body has been consumed. */
export async function readResponse<T>(
  url: string,
  read: (response: Response) => Promise<T>,
  headers?: Record<string, string>,
): Promise<T> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error('Download timed out'));
      controller.abort();
    }, 20_000);
  });
  try {
    return await Promise.race([fetch(url, { signal: controller.signal, headers }).then(read), deadline]);
  } finally {
    clearTimeout(timer);
  }
}

export function getJson<T>(url: string): Promise<T> {
  return readResponse(url, async (response) => {
    if (!response.ok) throw new Error(`Download failed: HTTP ${response.status}`);
    return (await response.json()) as T;
  });
}

/** Limit simultaneous regional downloads while preserving the published order. */
export async function mapRegions<T>(urls: string[], load: (url: string) => Promise<T>): Promise<T[]> {
  const results: T[] = [];
  let next = 0;
  async function worker() {
    while (next < urls.length) {
      const index = next++;
      results[index] = await load(urls[index]);
    }
  }
  await Promise.all(Array.from({ length: Math.min(4, urls.length) }, worker));
  return results;
}
