import { t } from './i18n'
import { reactive } from 'vue'

import { SessionManager, createSessionState } from './session/manager'
import type { SessionStatus } from './session/manager'
export type { SessionStatus } from './session/manager'

/** Vue and localization adapter for the portable session core. */
export class BrowserSessionManager extends SessionManager {
  constructor() {
    super(reactive(createSessionState()), {
      invalidResponse: () => t('Unexpected sign-in response. Try again.'),
      expired: () => 'Your session ended. Sign in again to continue.',
    })
  }
}

/** Auth HTTP orchestration is replaceable without changing session consumers. */
export class WorkspaceLoginClient {
  constructor(readonly sessions: BrowserSessionManager, private readonly request: typeof fetch = (input, options) => fetch(input, options)) {}

  private async authRequest(path: string, options: RequestInit = {}): Promise<SessionStatus> {
    const response = await this.request(path, { ...options, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(8000) })
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      throw new Error(typeof body?.detail === 'string' ? body.detail : t("Sign-in request failed ({p0})", { p0: response.status }))
    }
    return response.json()
  }

  async check() {
    const revision = this.sessions.snapshot()
    this.sessions.state.checking = true
    try { this.sessions.accept(await this.authRequest('/api/auth/session'), revision) }
    catch (error) {
      if (this.sessions.isCurrent(revision)) {
        this.sessions.state.error = error instanceof Error ? error.message : t("Unable to reach your workspace.")
        this.sessions.state.checking = false
      }
    }
  }

  async signIn(password: string) {
    const revision = this.sessions.beginTransition()
    this.sessions.accept(await this.authRequest('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) }), revision)
  }

  async signInGoogle(credential: string, state: string) {
    const revision = this.sessions.beginTransition()
    this.sessions.accept(await this.authRequest('/api/auth/google/credential', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ credential, state }) }), revision)
  }

  async signOut() {
    const revision = this.sessions.beginTransition()
    const result = await this.authRequest('/api/auth/logout', this.sessions.withHeaders({ method: 'POST' }))
    if (result?.authenticated !== false) throw new Error(t("Unable to confirm sign-out. Try again."))
    this.sessions.confirmSignOut(revision)
  }
}

export const browserSession = new BrowserSessionManager()
export const workspaceLogin = new WorkspaceLoginClient(browserSession)
// Compatibility exports share the same instances and state.
export const humanSession = browserSession.state
export const checkHumanSession = () => workspaceLogin.check()
export const signIn = (password: string) => workspaceLogin.signIn(password)
export const signOut = () => workspaceLogin.signOut()
export const withSessionHeaders = (options: RequestInit) => browserSession.withHeaders(options)
export const expireHumanSession = () => browserSession.expire()
