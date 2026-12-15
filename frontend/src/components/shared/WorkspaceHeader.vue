<script setup lang="ts">
import { computed } from 'vue'
import Button from 'primevue/button'
import ToggleSwitch from 'primevue/toggleswitch'
import { t } from '../../i18n'
import { workspaceRoute } from '../../navigation/workspaceRoutes'

const props = defineProps<{
  mobile: boolean
  collapsed: boolean
  hosted: boolean
  title: string
  href: string
  company: string
  companyHref?: string
  section?: string
}>()
const dark = defineModel<boolean>('dark', { required: true })
const emit = defineEmits<{ toggleNavigation: []; signout: []; resetSection: [] }>()
const navigationLabel = computed(() => t(props.mobile ? (props.collapsed ? 'Open navigation' : 'Close navigation') : props.collapsed ? 'Expand sidebar' : 'Collapse sidebar'))
const pageIcon = computed(() => workspaceRoute(props.href).icon)
</script>

<template>
  <header class="topbar">
    <Button
      type="button"
      class="sidebar-toggle"
      :icon="mobile || collapsed ? 'pi pi-bars' : 'pi pi-angle-double-left'"
      severity="secondary"
      text
      :aria-label="navigationLabel"
      :title="navigationLabel"
      :aria-expanded="!collapsed"
      aria-controls="workspace-sidebar"
      @click="emit('toggleNavigation')"
    />
    <nav class="page-context breadcrumbs" :aria-label="t('Breadcrumb')">
      <a class="breadcrumb-page" :href="href" :title="t(title)" :aria-label="t(title)" :aria-current="company || section ? undefined : 'page'" @click="emit('resetSection')">
        <i v-if="mobile" :class="['pi', pageIcon]" aria-hidden="true" />
        <span :class="{ 'sr-only': mobile }">{{ t(title) }}</span>
      </a>
      <template v-if="company">
        <span class="separator" aria-hidden="true">/</span>
        <a v-if="section && companyHref" class="current-company" :href="companyHref" :title="company" :aria-label="company" @click="emit('resetSection')"><span>{{ company }}</span></a>
        <span v-else class="current-company" :title="company" :aria-label="company" :aria-current="section ? undefined : 'page'">
          <span>{{ company }}</span>
        </span>
      </template>
      <template v-if="section">
        <span class="separator" aria-hidden="true">/</span>
        <span class="current-section" :title="section" :aria-label="section" aria-current="page"><span>{{ section }}</span></span>
      </template>
    </nav>
    <div v-if="!mobile" class="theme-control">
      <label for="workspace-theme">
        <i :class="dark ? 'pi pi-moon' : 'pi pi-sun'" aria-hidden="true" />
        <span>{{ dark ? t('Dark · Midnight') : t('Light · Paper') }}</span>
      </label>
      <ToggleSwitch input-id="workspace-theme" v-model="dark" :aria-label="t('Dark theme')" />
    </div>
    <Button v-if="hosted" type="button" severity="secondary" text @click="emit('signout')">
      {{ t('Sign out') }}
    </Button>
  </header>
</template>
