<script setup lang="ts">
import { t } from '../../i18n'
import type { RecipientQueue } from '../../api'
defineProps<{ investigations?: RecipientQueue['investigations'] }>()
</script>

<template>
  <div v-if="investigations?.executor.mode === 'codex'" role="status" class="at-message" :class="investigations.executor.connected ? 'success' : 'warning'">
    <strong>{{ t('Investigation agent:') }} {{ investigations.executor.name }}</strong>
    <p v-if="investigations.executor.connected">{{ t('Connected · investigates only unresolved crawler results.') }}</p>
    <p v-else>{{ investigations.executor.error || t('Connecting the investigation agent…') }}</p>
  </div>
</template>

<style scoped>
.at-message { display:grid; gap:12px; }
.at-message > * { margin:0; }
</style>
