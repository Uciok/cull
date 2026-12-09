import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, applyOverrides, loadAllPhotos, PAGE_SIZE } from './api'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('api', () => {
  it('loads all pages of a job in capture order and stops at a short page', async () => {
    const page = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `p${i}` }))
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(page(PAGE_SIZE)))
      .mockResolvedValueOnce(jsonResponse(page(3)))
    vi.stubGlobal('fetch', fetchMock)

    const photos = await loadAllPhotos('job-1')

    expect(photos).toHaveLength(PAGE_SIZE + 3)
    const urls = fetchMock.mock.calls.map((c) => String(c[0]))
    expect(urls).toEqual([
      `/api/photos?job_id=job-1&order=captured&limit=${PAGE_SIZE}&offset=0`,
      `/api/photos?job_id=job-1&order=captured&limit=${PAGE_SIZE}&offset=${PAGE_SIZE}`,
    ])
  })

  it('throws ApiError with the server detail on non-2xx', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ detail: 'photo not found' }, 404)),
    )

    const err = await applyOverrides([{ photo_id: 'x', label: 'keep' }]).catch((e: unknown) => e)

    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 404, detail: 'photo not found' })
  })

  it('posts overrides as one batch', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse([]))
    vi.stubGlobal('fetch', fetchMock)

    await applyOverrides([{ photo_id: 'a', label: null }])

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/overrides')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ changes: [{ photo_id: 'a', label: null }] })
  })
})
