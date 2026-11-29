import { expect, it } from 'vitest'
import { SessionManager, createSessionState } from '../../src/session/manager'

it('runs in another host without Vue, tracker endpoints or localization', () => {
  const hostState = createSessionState()
  const session = new SessionManager(hostState, {
    invalidResponse: () => 'Host validation message', expired: () => 'Host expired message',
  })
  session.accept({ enabled: true, authenticated: true, csrf_token: 'host-csrf' })
  expect(session.state).toBe(hostState)
  const original = { method: 'POST', headers: new Headers({ 'X-Host': 'preserved' }) }
  const protectedRequest = session.withHeaders(original)
  expect(new Headers(protectedRequest.headers).get('X-CSRF-Token')).toBe('host-csrf')
  expect(new Headers(protectedRequest.headers).get('X-Host')).toBe('preserved')
  expect(original.headers.has('X-CSRF-Token')).toBe(false)
  const previous = session.snapshot()
  session.expire()
  session.accept({ enabled: true, authenticated: true, csrf_token: 'stale' }, previous)
  expect(hostState.authenticated).toBe(false)
  expect(hostState.csrf).toBe('')
  expect(hostState.error).toBe('Host expired message')
  expect(() => session.accept({ enabled: true, authenticated: true, csrf_token: '' })).toThrow('Host validation message')
})
