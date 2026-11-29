<script setup lang="ts">
import { t, messageText, errorText } from '../../i18n'

import MultiSelect from 'primevue/multiselect'
import Select from 'primevue/select'
import Button from 'primevue/button'
import { optionalColumns, resetTablePreferences, tablePreferences, tableSaveError, updateTablePreferences, type OptionalColumn } from '../../settings/tablePreferences'
</script>
<template>
  <details class="table-preferences"><summary class="mobile-icon-summary" :aria-label="t('Table preferences')" :title="t('Table preferences')"><i class="pi pi-sliders-h preference-icon" aria-hidden="true" /><span class="preference-label">{{ t("Table preferences") }}</span></summary>
    <div class="preferences-controls">
      <div><label for="table-columns">{{ t("Optional columns") }}</label><MultiSelect input-id="table-columns" :model-value="[...tablePreferences.columns]" :options="[...optionalColumns]" option-label="label" option-value="value" :placeholder="t('Core columns only')" :max-selected-labels="2" :selected-items-label="t('{p0} optional columns', { p0: '{0}' })" @update:model-value="updateTablePreferences({ columns: $event as OptionalColumn[] })" /></div>
      <div><label for="table-density">{{ t("Row density") }}</label><Select input-id="table-density" :model-value="tablePreferences.density" :options="[{ value: 'compact', get label() { return t('Compact') } }, { value: 'comfortable', get label() { return t('Comfortable') } }]" option-label="label" option-value="value" @update:model-value="updateTablePreferences({ density: $event })" /></div>
      <div><label for="table-page-size">{{ t("Default page size") }}</label><Select input-id="table-page-size" :model-value="tablePreferences.pageSize" :options="[10, 20, 50, 100]" @update:model-value="updateTablePreferences({ pageSize: $event })" /></div>
      <Button severity="secondary" outlined :label="t('Reset table')" @click="resetTablePreferences" />
    </div><p v-if="tableSaveError" class="at-message warning" role="status">{{ errorText(tableSaveError) }}</p>
  </details>
</template>
<style scoped>
.preference-icon { display:none; }
@media(max-width:760px) {
  .table-preferences > summary.mobile-icon-summary { display:flex; align-items:center; justify-content:center; list-style:none; width:44px; min-height:44px; padding:10px; }
  .mobile-icon-summary::-webkit-details-marker { display:none; }
  .preference-icon { display:inline-block; font-size:16px; }
  .preference-label { display:none; }
}
.table-preferences { margin:12px 0; background:var(--at-surface); border:1px solid var(--at-border); border-radius:8px; max-width:100%; }summary { cursor:pointer; font-size:14px; padding:12px 16px; font-weight:600; }.preferences-controls { display:flex; flex-wrap:wrap; gap:20px; padding:16px 24px 24px; align-items:flex-end; }label { display:block; font-size:14px; margin-bottom:8px; }.preferences-controls > div { min-width:0; flex:1 1 160px; }.preferences-controls :deep(.p-select), .preferences-controls :deep(.p-multiselect) { width:100%; }
</style>
