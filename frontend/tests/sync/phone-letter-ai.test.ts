// @vitest-environment jsdom
import '../support/browser'
import { afterEach, expect, it, vi } from 'vitest'
import { generatePhoneLetter, phoneAIModels } from '../../src/phone/letterAi'

afterEach(() => { delete (window as any).trackerPhoneNative; vi.restoreAllMocks() })
it.each(['chatgpt', 'claude'] as const)('generates independently using the %s phone provider adapter', async provider => {
  const sent: any[] = []
  const bridge = { onmessage: null as any, postMessage(text: string) {
    const request = JSON.parse(text); sent.push(request)
    const result = request.action === 'models' ? { data: [{ id: 'gpt-test' }] } : provider === 'chatgpt'
      ? { status: 'completed', output: [{ content: [{ type: 'output_text', text: JSON.stringify({ body: 'Bonjour,\nAlex' }) }] }] }
      : { stop_reason: 'end_turn', content: [{ type: 'text', text: JSON.stringify({ body: 'Bonjour,\nAlex' }) }] }
    queueMicrotask(() => bridge.onmessage({ data: JSON.stringify({ id: request.id, result }) }))
  } }
  ;(window as any).trackerPhoneNative = bridge
  const settings = { provider, apiKey: 'synthetic-phone-only-key', model: 'gpt-test' }
  expect(await phoneAIModels(settings)).toEqual(['gpt-test'])
  expect(await generatePhoneLetter(settings, { application: { requirements: 'Python' }, resume: 'Python developer' })).toBe('Bonjour,\nAlex')
  expect(sent[1].operation).toBe('ai')
  expect(JSON.stringify(sent[1].body)).toContain('Python developer')
  expect(JSON.stringify(sent[1].body)).not.toContain('synthetic-phone-only-key')
})
