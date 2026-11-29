import { createApp } from 'vue'
import PhoneApp from './PhoneApp.vue'
import './phone.css'
import { loadLocale } from '../i18n'
import { installValidationLocale } from '../i18n/validation'
import { consumePairing, type PairingHandoff } from './core/pairing'
let handoff: PairingHandoff | undefined, pairingError = ''
try { handoff = consumePairing(window.location, window.history) }
catch (error) { pairingError = error instanceof Error ? error.message : 'Invalid pairing code' }
loadLocale()
installValidationLocale()
createApp(PhoneApp, { takeHandoff: () => { const value = handoff; handoff = undefined; return value }, pairingError }).mount('#phone-app')
