import { beforeEach, expect, it, vi } from 'vitest'

const platform = vi.hoisted(() => ({ android: false }))
vi.mock('../../src/android/nativeApi', () => ({ isAndroidWorkspace: () => platform.android }))
vi.mock('../../src/api', () => ({ request: vi.fn().mockResolvedValue({ authorization_url: 'https://auth.openai.com/' }) }))

import { request } from '../../src/api'
import { startChatGPT } from '../../src/aiConnections'

beforeEach(() => { vi.clearAllMocks(); platform.android = false })

it('starts the native callback flow on Android and keeps desktop routing separate', async () => {
  platform.android = true
  await startChatGPT(null)
  expect(request).toHaveBeenLastCalledWith('/api/android/chatgpt/start', expect.objectContaining({ method: 'POST', body: '{"account":null}' }))
  platform.android = false
  await startChatGPT('existing-account')
  expect(request).toHaveBeenLastCalledWith('/api/connections/ai/chatgpt/start', expect.objectContaining({ method: 'POST', body: '{"account":"existing-account"}' }))
})
