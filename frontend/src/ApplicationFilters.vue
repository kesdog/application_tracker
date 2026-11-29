<script setup lang="ts">
import { t, messageText } from './i18n'

import { computed } from 'vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import type { ApplicationFilters } from './api'
import { jobSources, remotePolicies } from './applicationOptions'
import { contractOptions, outcomeOptions, statusOptions } from './presentation/applicationPresentation'
import DatePicker from './DatePicker.vue'
const props = defineProps<{ filters: ApplicationFilters; loading?: boolean; embedded?: boolean }>()
defineEmits<{ apply: []; clear: [] }>()
const hasFilters = computed(() => Object.values(props.filters).some(Boolean))
const hasAdvancedFilters = computed(() => Object.entries(props.filters).some(([key, value]) => !['q', 'status'].includes(key) && Boolean(value)))
</script>
<template>
  <component :is="embedded ? 'div' : 'details'" class="filters" :class="{ 'filters-embedded': embedded }">
    <summary v-if="!embedded">{{ t("Filters") }} <span v-if="hasFilters">{{ t("· Filters selected") }}</span></summary>
    <form :aria-label="t('Application filters')" @submit.prevent="$emit('apply')"><fieldset :disabled="loading">
      <div class="filter-grid">
        <label class="search-field">{{ t("Search") }}<InputText v-model="filters.q" class="at-form-control" type="search" :placeholder="t('Company, title, description…')" /></label>
        <div><label for="filter-status">{{ t("Status") }}</label><Select input-id="filter-status" v-model="filters.status" class="at-form-control" :options="[{ value: '', get label() { return t('Any status') } }, ...statusOptions]" option-label="label" option-value="value" :disabled="loading" /></div>
      </div>
      <details class="advanced-filters" :open="hasAdvancedFilters"><summary>{{ t('More filters') }}</summary><div class="filter-grid">
        <div><label for="filter-outcome">{{ t("Outcome") }}</label><Select input-id="filter-outcome" v-model="filters.outcome" class="at-form-control" :options="[{ value: '', get label() { return t('Any outcome') } }, ...outcomeOptions]" option-label="label" option-value="value" :disabled="loading" /></div>
        <label>{{ t("Company") }}<InputText v-model="filters.company" class="at-form-control" /></label><label>{{ t("Position") }}<InputText v-model="filters.title" class="at-form-control" /></label><label>{{ t("Location") }}<InputText v-model="filters.location" class="at-form-control" /></label>
        <div><label for="filter-contract">{{ t("Contract type") }}</label><Select input-id="filter-contract" v-model="filters.contract_type" class="at-form-control" :options="[{ value: '', get label() { return t('Any contract') } }, ...contractOptions]" option-label="label" option-value="value" :disabled="loading" /></div>
        <div><label for="filter-source">{{ t("Source") }}</label><Select input-id="filter-source" v-model="filters.source" class="at-form-control" :options="[{ value: '', get label() { return t('Any source') } }, ...jobSources]" option-label="label" option-value="value" :disabled="loading" /></div>
        <div><label for="filter-remote">{{ t("Remote policy") }}</label><Select input-id="filter-remote" v-model="filters.remote_policy" class="at-form-control" :options="[{ value: '', get label() { return t('Any policy') } }, ...remotePolicies]" option-label="label" option-value="value" :disabled="loading" /></div>
        <label>{{ t("Document filename") }}<InputText v-model="filters.document_filename" class="at-form-control" :placeholder="t('CV or cover letter filename')" /></label>
        <DatePicker v-model="filters.date_from" :label="t('Applied from')" :max="filters.date_to || undefined" :disabled="loading" /><DatePicker v-model="filters.date_to" :label="t('Applied to')" :min="filters.date_from || undefined" :disabled="loading" />
      </div></details>
      <div class="filter-actions"><Button :label="t('Apply filters')" type="submit" :disabled="loading" /><Button v-if="hasFilters" :label="t('Clear filters')" severity="secondary" outlined :disabled="loading" @click="$emit('clear')" /></div>
    </fieldset></form>
  </component>
</template>
<style scoped>
@layer legacy {
.filters { background:var(--at-surface); border:1px solid var(--at-border); border-radius:8px; margin-bottom:16px; }
summary { padding:20px 24px; cursor:pointer; font-size:14px; font-weight:600; }summary span { color:var(--at-text-muted); font-size:14px; font-weight:400; }
form { padding:0 24px 24px; }fieldset { border:0; padding:0; margin:0; min-width:0; }
.filters-embedded form { padding-top:24px; }
.filter-grid { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:20px 24px; margin:0 0 24px; }.filter-actions { display:flex; flex-wrap:wrap; gap:12px; padding-top:4px; }label { display:block; font-size:14px; font-weight:600; }
.advanced-filters { border-top:1px solid var(--at-border); margin-bottom:18px; }
.advanced-filters > summary { padding:14px 0; color:var(--at-text-muted); }
.advanced-filters .filter-grid { padding-top:4px; }
@media (max-width:600px) { .filter-grid { grid-template-columns:1fr; gap:16px; }form { padding:0 18px 18px; }.filters-embedded form { padding-top:18px; }summary { padding:18px; } }
}
</style>
