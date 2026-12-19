import { getJson, mapRegions } from './download';

afterEach(() => {
  jest.restoreAllMocks();
  jest.useRealTimers();
});

it('aborts stalled downloads even if the body reader ignores abort', async () => {
  jest.useFakeTimers();
  const json = jest.fn(() => new Promise(() => {}));
  const request = jest.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json } as unknown as Response);
  const result = expect(getJson('test')).rejects.toThrow('timed out');
  await Promise.resolve();
  expect(json).toHaveBeenCalled();
  jest.advanceTimersByTime(20_000);
  await result;
  expect(request.mock.calls[0][1]?.signal?.aborted).toBe(true);
});

it('limits regional downloads and preserves order when the first one finishes last', async () => {
  let release!: () => void;
  const first = new Promise<void>((resolve) => { release = resolve; });
  const urls = ['a', 'b', 'c', 'd', 'e', 'f'];
  const load = jest.fn(async (url: string) => {
    if (url === 'a') await first;
    return url;
  });
  const result = mapRegions(urls, load);
  expect(load).toHaveBeenCalledTimes(4);
  await Promise.resolve();
  expect(load).toHaveBeenCalledTimes(6);
  release();
  expect(await result).toEqual(urls);
});
