import { inject, onBeforeUnmount, provide, shallowRef, watchEffect, type InjectionKey, type ShallowRef } from 'vue'

interface BreadcrumbSection { owner: symbol; label: string; reset: () => void }
const sectionKey: InjectionKey<ShallowRef<BreadcrumbSection | null>> = Symbol('breadcrumb-section')

/** The shell owns this state; page tabs supply their current, localized section. */
export function provideBreadcrumbSection() {
  const section = shallowRef<BreadcrumbSection | null>(null)
  provide(sectionKey, section)
  return section
}

export function useBreadcrumbSection(label: () => string | undefined, reset: () => void) {
  const section = inject(sectionKey, null)
  if (!section) return
  const owner = Symbol('page-tabs')
  watchEffect(() => {
    const text = label()
    if (text) section.value = { owner, label: text, reset }
    else if (section.value?.owner === owner) section.value = null
  })
  onBeforeUnmount(() => { if (section.value?.owner === owner) section.value = null })
}
