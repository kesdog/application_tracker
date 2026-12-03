<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { t } from '../i18n'

const props = defineProps<{ client: 'desktop' | 'android' }>()
const version = ref<string | null>(null), busy = ref(false), error = ref('')
interface NativePort { postMessage(message: string): void; onmessage: ((event: MessageEvent<string>) => void) | null }
const native = props.client === 'android' ? (window as Window & { trackerPhoneUpdates?: NativePort }).trackerPhoneUpdates : undefined
let poll: ReturnType<typeof setInterval> | undefined
function receive(value: any) {
  if (!value || !(value.version === null || typeof value.version === 'string') || typeof value.busy !== 'boolean' || typeof value.error !== 'string') return
  version.value = value.version; busy.value = value.busy; error.value = value.error
}
async function status() {
  if (native) { native.postMessage(JSON.stringify({ action: 'status' })); return }
  if (props.client !== 'desktop') return
  try {
    const response = await fetch('/api/desktop-update', { credentials: 'same-origin', cache: 'no-store' })
    if (response.status === 404) { clearInterval(poll); return }
    if (response.ok) receive(await response.json())
  } catch { /* Local/offline use must stay available if an update check cannot complete. */ }
}
async function choose(action: 'install' | 'later' | 'skip') {
  if (!version.value || busy.value) return
  const selected = version.value
  if (native) { native.postMessage(JSON.stringify({ action, version: selected })); return }
  if (props.client !== 'desktop') return
  try {
    const response = await fetch('/api/desktop-update', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, version: selected }) })
    if (!response.ok) throw new Error()
    receive(await response.json())
  } catch { error.value = 'The update could not be installed. Your data was preserved.' }
}
onMounted(() => {
  if (native) native.onmessage = event => { try { receive(JSON.parse(event.data)) } catch { /* Ignore malformed native responses. */ } }
  if (props.client === 'desktop') poll = setInterval(() => { void status() }, 15000)
  void status()
})
onUnmounted(() => { clearInterval(poll); if (native) native.onmessage = null })
</script>

<template>
  <aside v-if="version || error" class="update-notice" :aria-label="t('Application update')">
    <p v-if="version">{{ t('Version {p0} is available.', { p0: version }) }}</p>
    <p v-if="error" role="alert">{{ t(error) }}</p>
    <p v-if="busy" role="status">{{ t('Installing the update. The app will restart.') }}</p>
    <div v-if="version" class="update-actions">
      <button type="button" :disabled="busy" @click="choose('install')">{{ t('Update') }}</button>
      <button type="button" :disabled="busy" @click="choose('later')">{{ t('Later') }}</button>
      <button type="button" :disabled="busy" @click="choose('skip')">{{ t('Skip this version') }}</button>
    </div>
  </aside>
</template>

<style scoped>
.update-notice { position:fixed; bottom:20px; right:20px; z-index:2000; box-sizing:border-box; width:min(420px,calc(100vw - 40px)); padding:18px; border:1px solid var(--at-border,#b7c8c0); border-radius:12px; background:var(--at-surface,#fff); color:var(--at-text,#182923); box-shadow:0 6px 24px #0002; }
.update-notice p { margin:0 0 12px; }
.update-actions { display:flex; flex-wrap:wrap; gap:8px; }
button { font:inherit; min-height:44px; padding:8px 12px; border:1px solid currentColor; border-radius:6px; cursor:pointer; }
button:focus-visible { outline:3px solid var(--at-focus,#176f59); outline-offset:3px; }
</style>
