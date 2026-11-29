import { t } from '../i18n'
import { reactive, readonly, ref } from 'vue'
import { readPreference, writePreference } from './localPreferences'

export const optionalColumns = [
  { value: 'location', get label() { return t("Location") } }, { value: 'contract', get label() { return t("Contract") } },
  { value: 'outcome', get label() { return t("Outcome") } }, { value: 'nextAction', get label() { return t("Next action") } },
  { value: 'source', get label() { return t("Source") } },
] as const
export type OptionalColumn = typeof optionalColumns[number]['value']
export interface TablePreferences { version: 1; columns: OptionalColumn[]; density: 'compact' | 'comfortable'; pageSize: number; mobileLayout: 'cards' | 'table' }
export const tablePreferencesKey = 'application-tracker:table-preferences'
export const defaultTablePreferences = (): TablePreferences => ({ version: 1, columns: ['nextAction'], density: 'compact', pageSize: 20, mobileLayout: 'cards' })
export function parseTablePreferences(value: unknown): TablePreferences {
  const result = defaultTablePreferences()
  if (!value || typeof value !== 'object' || Array.isArray(value)) return result
  const stored = value as Record<string, unknown>
  if (stored.version !== undefined && stored.version !== 1) return result
  if (Array.isArray(stored.columns)) result.columns = optionalColumns.filter(c => (stored.columns as unknown[]).includes(c.value)).map(c => c.value)
  if (stored.density === 'comfortable') result.density = 'comfortable'
  if (stored.mobileLayout === 'table') result.mobileLayout = 'table'
  if (typeof stored.pageSize === 'number' && [10, 20, 50, 100].includes(stored.pageSize)) result.pageSize = stored.pageSize
  return result
}
const state = reactive(parseTablePreferences(readPreference(tablePreferencesKey)))
export const tablePreferences = readonly(state)
export const tableSaveError = ref('')
export function updateTablePreferences(value: Partial<TablePreferences>): void {
  Object.assign(state, parseTablePreferences({ ...state, ...value }))
  tableSaveError.value = writePreference(tablePreferencesKey, state) ? '' : t("Table preferences apply for this session. Your browser could not save them.")
}
export function resetTablePreferences(): void { updateTablePreferences(defaultTablePreferences()) }
