/** Portable browser session state machine. No framework, HTTP endpoints or project imports. */
export interface SessionState {
  enabled: boolean
  authenticated: boolean
  checking: boolean
  loaded: boolean
  csrf: string
  error: string
}
export const createSessionState = (): SessionState => ({ enabled: false, authenticated: false, checking: true, loaded: false, csrf: '', error: '' })
export const defaultSessionMessages = {
  invalidResponse: () => 'Unexpected sign-in response. Try again.',
  expired: () => 'Your session ended. Sign in again to continue.',
}

export interface SessionStatus { enabled: boolean; authenticated: boolean; csrf_token: string | null }

/** One in-memory session shared by the root, API client and event stream. */
export class SessionManager {
  readonly state: SessionState
  constructor(state = createSessionState(), private readonly messages = defaultSessionMessages) { this.state = state }
  private revision = 0

  snapshot() { return this.revision }
  beginTransition() { this.state.checking = false; return ++this.revision }
  isCurrent(revision: number) { return revision === this.revision }

  accept(body: SessionStatus, revision = this.revision) {
    if (!this.isCurrent(revision)) return
    if (typeof body?.enabled !== 'boolean' || typeof body?.authenticated !== 'boolean' || (body.enabled && body.authenticated && (typeof body.csrf_token !== 'string' || !body.csrf_token))) throw new Error(this.messages.invalidResponse())
    Object.assign(this.state, { enabled: body.enabled, authenticated: body.authenticated, csrf: body.csrf_token ?? '', loaded: true, checking: false, error: '' })
  }

  withHeaders(options: RequestInit): RequestInit {
    if (!this.state.csrf || ['GET', 'HEAD', 'OPTIONS'].includes((options.method ?? 'GET').toUpperCase())) return options
    const headers = new Headers(options.headers)
    headers.set("X-CSRF-Token", this.state.csrf)
    return { ...options, headers }
  }

  expire() {
    this.beginTransition()
    if (this.state.enabled) Object.assign(this.state, { authenticated: false, csrf: '', checking: false, error: this.messages.expired() })
  }

  confirmSignOut(revision: number) {
    if (!this.isCurrent(revision)) return
    this.beginTransition()
    Object.assign(this.state, { authenticated: false, csrf: '', checking: false, error: '' })
  }
}
