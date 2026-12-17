import { beforeEach, expect, it, vi } from 'vitest'
import { openDefaultBrowserSignIn } from '../../src/browserSignIn'
import { request } from '../../src/api'

vi.mock('../../src/api', () => ({ request: vi.fn() }))
beforeEach(() => vi.resetAllMocks())

it('requests the OS browser with the chosen provider and permissions', async () => {
  vi.mocked(request).mockResolvedValue({ browser_opened: true })
  expect(await openDefaultBrowserSignIn('google', { capabilities: ['drive'] })).toBe(true)
  expect(request).toHaveBeenCalledWith('/api/connections/browser/start', expect.objectContaining({
    method: 'POST', body: JSON.stringify({ provider: 'google', capabilities: ['drive'] }),
  }))
})

it('allows hosted navigation and preserves browser launch errors', async () => {
  vi.mocked(request).mockResolvedValueOnce({ browser_opened: false })
  expect(await openDefaultBrowserSignIn('chatgpt', { account: 'chosen' })).toBe(false)
  vi.mocked(request).mockRejectedValueOnce(new Error('Default browser unavailable'))
  await expect(openDefaultBrowserSignIn('google')).rejects.toThrow('Default browser unavailable')
})
