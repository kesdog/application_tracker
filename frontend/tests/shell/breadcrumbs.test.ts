// @vitest-environment jsdom
import '../support/browser'
import { afterEach, expect, it } from 'vitest'
import { computed, defineComponent, ref } from 'vue'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import PageTabs from '../../src/components/shared/PageTabs.vue'
import WorkspaceHeader from '../../src/components/shared/WorkspaceHeader.vue'
import { provideBreadcrumbSection } from '../../src/navigation/breadcrumbs'
import { setLocale, t } from '../../src/i18n'

enableAutoUnmount(afterEach)
afterEach(() => { setLocale('en') })

it('reflects a deep-linked settings tab, translates its label and clears it when the page unmounts', async () => {
  const Harness = defineComponent({
    components: { PageTabs, WorkspaceHeader },
    setup() {
      const section = provideBreadcrumbSection()
      const tab = ref('connections'), show = ref(true)
      const tabs = computed(() => [{ value: 'appearance', label: t('Appearance') }, { value: 'connections', label: t('Connections') }])
      return { section, tab, tabs, show }
    },
    template: `<WorkspaceHeader :mobile="false" :collapsed="false" :hosted="false" title="Settings" href="#/settings" company="" :dark="false" :section="section?.label" @reset-section="section?.reset()" /><button class="close" @click="show=false">Close</button><PageTabs v-if="show" v-model="tab" label="Settings categories" :tabs="tabs" />`,
  })
  const wrapper = mount(Harness, { global: { plugins: [[PrimeVue, { unstyled: true }]] } })
  await flushPromises()
  expect(wrapper.get('.current-section').text()).toBe('Connections')
  setLocale('fr')
  await wrapper.vm.$nextTick()
  expect(wrapper.get('.current-section').text()).toBe(t('Connections'))
  wrapper.get('.breadcrumbs a').element.addEventListener('click', event => event.preventDefault(), { once: true })
  await wrapper.get('.breadcrumbs a').trigger('click')
  expect(wrapper.get('.current-section').text()).toBe(t('Appearance'))
  await wrapper.get('button.close').trigger('click')
  expect(wrapper.find('.current-section').exists()).toBe(false)
  expect(wrapper.get('.breadcrumbs a').attributes('aria-current')).toBe('page')
})
