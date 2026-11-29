<script setup lang="ts">
import { t } from './i18n'
import { workspaceRoutes } from './navigation/workspaceRoutes'

defineProps<{ page: string }>()
const emit = defineEmits<{ navigate: [] }>()
const sections = [
  { area: 'primary', label: 'Primary', className: 'primary-nav' },
  { area: 'settings', label: 'Export and settings', className: 'settings-nav' },
] as const
</script>

<template>
  <aside id="workspace-sidebar" class="sidebar" :aria-label="t('Workspace navigation')">
    <a class="brand" href="#/dashboard" :aria-label="t('Application Tracker — My workspace')" :title="t('Application Tracker')" @click="emit('navigate')">
      <span class="app-mark" aria-hidden="true">{{ t('AT') }}</span><span class="nav-label"><strong>{{ t('Application Tracker') }}</strong></span>
    </a>
    <nav v-for="section in sections" :key="section.area" :class="section.className" :aria-label="t(section.label)">
      <a v-for="route in workspaceRoutes.filter(item => item.area === section.area)" :key="route.page"
        :href="route.href" :aria-label="t(route.label)" :title="t(route.label)"
        :class="{ active: page === route.page || (route.page === 'applications' && page === 'add-application') }"
        :aria-current="page === route.page ? 'page' : undefined" @click="emit('navigate')">
        <i :class="`pi ${route.icon}`" aria-hidden="true" /><span class="nav-label">{{ t(route.label) }}</span>
      </a>
    </nav>
  </aside>
</template>
