import { GoogleAuthorization, loadGoogleOAuth, type Authorization } from './core/auth'
import { GoogleDriveTransport } from './core/drive'
import { PhoneSyncEngine } from './core/engine'
import type { ReplicaStore } from './core/storage'
import { PhoneLetterSync, LETTER_PREFIX } from './core/letterSync'
import { hasNativeServices, nativeGoogleToken, invalidateNativeGoogleToken } from './nativeBridge'
export interface PhoneRuntime { auth: Authorization; engine: PhoneSyncEngine; letters?: PhoneLetterSync; preload(): Promise<unknown> }
export function createRuntime(store: ReplicaStore, clientId: string, suppliedAuthorization?: Authorization): PhoneRuntime {
  const native = hasNativeServices()
  const auth = suppliedAuthorization ?? new GoogleAuthorization(clientId, native ? nativeGoogleToken : undefined, undefined, undefined, undefined, undefined, !native, native ? invalidateNativeGoogleToken : undefined)
  const engine = new PhoneSyncEngine(store, new GoogleDriveTransport(auth))
  return { auth, engine, letters: new PhoneLetterSync(store, engine, new GoogleDriveTransport(auth, undefined, undefined, LETTER_PREFIX, 'tracker-letters-v1')),
    preload: native ? async () => {} : loadGoogleOAuth }
}
