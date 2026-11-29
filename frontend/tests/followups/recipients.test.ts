// @vitest-environment jsdom
import '../support/browser'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import RecipientPicker from '../../src/components/followups/RecipientPicker.vue'
import RecipientPageReports from '../../src/components/followups/RecipientPageReports.vue'
import FollowUps from '../../src/FollowUps.vue'
import * as api from '../../src/api'
vi.mock('../../src/api',async original => ({...await original<typeof import('../../src/api')>(),getRecipientState:vi.fn(),fetchRecipients:vi.fn(),chooseRecipient:vi.fn(),updateApplication:vi.fn(),getRecipientPages:vi.fn(),getRecipientPage:vi.fn(),updateFollowUp:vi.fn(),getRecipientQueue:vi.fn(),pauseRecipientQueue:vi.fn(),resumeRecipientQueue:vi.fn(),pauseRecipientSearch:vi.fn(),prioritizeRecipientSearch:vi.fn(),fetchMissingRecipients:vi.fn(),getFollowUps:vi.fn(),getFollowUpNotices:vi.fn(),getOutcomeReviews:vi.fn()}))
enableAutoUnmount(afterEach)
const global = { plugins: [[PrimeVue, { unstyled: true }] as [typeof PrimeVue, { unstyled: boolean }]] }
const followup:api.RecipientFollowUp={id:'followup-1',sequence_number:1,revision:2,recipient_email:null,recipient_name:null}
const candidate:api.RecipientCandidate={id:'candidate-1',name:null,email:'jobs@example.com',kind:'recruiter_hr',role:null,source_url:'https://example.com/careers',evidence:'Public recruitment contact',company_match:'confirmed',contact_priority:{category:'recruitment_mailbox',score:300,recommended_action:'review',outreach_eligible:true},vacancy_match:'unconfirmed',email_status:'published',stale:false,context_current:true}
const state:api.RecipientState={application_revision:4,job:null,candidates:[candidate],missing_followups:1,followups:[followup]}
function button(w:ReturnType<typeof mount>,label:string){return w.findAll('button').find(b=>b.text()===label)!}
beforeEach(()=>{
 vi.clearAllMocks()
 vi.mocked(api.getRecipientState).mockResolvedValue(state)
 vi.mocked(api.fetchRecipients).mockResolvedValue({id:'job-1',state:'QUEUED',attempts:0,error:null,warnings:[]})
 vi.mocked(api.getRecipientQueue).mockResolvedValue({queued:0,running:0,failed:0,missing_followups:8,concurrency_limit:5,available:true})
 vi.mocked(api.getFollowUps).mockResolvedValue({items:[],total:0,page:1,page_size:20})
 vi.mocked(api.getFollowUpNotices).mockResolvedValue([])
 vi.mocked(api.getOutcomeReviews).mockResolvedValue({items:[],total:0,page:1,page_size:20})
 vi.mocked(api.getRecipientPages).mockResolvedValue({items:[],total:0,page:1,page_size:10})
 window.location.hash='#/followups'
})

it('retains the edited limit revision when another client invalidates the application',async()=>{
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,page_limit:6,application_revision:4})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 await wrapper.get('input[type="number"]').setValue('9')
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,page_limit:20,application_revision:5})
 window.dispatchEvent(new CustomEvent('tracker:invalidate',{detail:{application_id:'app-1'}}))
 await flushPromises()
 vi.mocked(api.updateApplication).mockRejectedValueOnce(new Error('The application changed. Review before retrying.'))
 await button(wrapper,'Save page limit').trigger('click')
 await flushPromises()
 expect(api.updateApplication).toHaveBeenLastCalledWith('app-1',{recipient_page_limit:9,expected_revision:4})
 expect((wrapper.get('input[type="number"]').element as HTMLInputElement).value).toBe('9')
 expect(wrapper.get('[role="alert"]').text()).toContain('Review before retrying')
})

it('edits the effective page limit directly, validates it and explicitly requests page refresh',async()=>{
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,page_limit:12,default_page_limit:12,page_limit_override:null})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 expect(wrapper.text()).toContain('Saved limit: 12')
 expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
 const limit=wrapper.get('input[type="number"]')
 expect(limit.attributes('disabled')).toBeUndefined()
 expect((limit.element as HTMLInputElement).value).toBe('12')
 await limit.setValue('0')
 expect(button(wrapper,'Save page limit').attributes('disabled')).toBeDefined()
 await limit.setValue('9')
 expect(button(wrapper,'Fetch recipients').attributes('disabled')).toBeDefined()
 vi.mocked(api.updateApplication).mockResolvedValue({} as api.Application)
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,page_limit:9,default_page_limit:12,page_limit_override:9})
 await button(wrapper,'Save page limit').trigger('click')
 await flushPromises()
 expect(api.updateApplication).toHaveBeenLastCalledWith('app-1',{recipient_page_limit:9,expected_revision:4})
 await limit.setValue('12')
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,page_limit:12,default_page_limit:12,page_limit_override:12})
 await button(wrapper,'Save page limit').trigger('click')
 await flushPromises()
 expect(api.updateApplication).toHaveBeenLastCalledWith('app-1',{recipient_page_limit:12,expected_revision:4})
 await button(wrapper,'Refresh saved pages').trigger('click')
 await flushPromises()
 expect(api.fetchRecipients).toHaveBeenCalledWith('app-1',true)
})

it('loads scoped page reports on demand with source age, failures, safe rendering and pagination',async()=>{
 const page:api.RecipientPageSummary={id:'report-1',url:'https://example.com/contact',resolved_url:null,title:'Example <script>notice</script>',outcome:'blocked',fetched_at:'2026-10-01T10:00:00Z',stale:true,candidate_count:1}
 vi.mocked(api.getRecipientPages).mockResolvedValue({items:[page],total:11,page:1,page_size:10})
 const report:api.RecipientPageDetail={...page,report:{summary:'<img src=x onerror=alert(1)>',error:'Forbidden',candidates:[{email:'jobs@example.com',exclusion_reason:'privacy'}],contact_links:[]}}
 vi.mocked(api.getRecipientPage).mockResolvedValue(report)
 const wrapper=mount(RecipientPageReports,{props:{applicationId:'app-1'},global})
 expect(api.getRecipientPages).not.toHaveBeenCalled()
 const details=wrapper.get('details')
 ;(details.element as HTMLDetailsElement).open=true
 await details.trigger('toggle')
 await flushPromises()
 expect(api.getRecipientPages).toHaveBeenCalledWith('app-1',1)
 expect(wrapper.text()).toContain('blocked')
 expect(wrapper.text()).toContain('Older evidence')
 expect(wrapper.get('a').attributes('href')).toBe(page.url)
 await button(wrapper,'Read report').trigger('click')
 await flushPromises()
 expect(api.getRecipientPage).toHaveBeenCalledWith('report-1','app-1')
 expect(wrapper.text()).toContain('Excluded: privacy')
 expect(wrapper.find('img').exists()).toBe(false)
 expect(wrapper.find('script').exists()).toBe(false)
 await button(wrapper,'Next reports').trigger('click')
 await flushPromises()
 expect(api.getRecipientPages).toHaveBeenLastCalledWith('app-1',2)

 let resolvePrevious!: (value: api.RecipientPageDetail) => void
 vi.mocked(api.getRecipientPage).mockReturnValueOnce(new Promise(resolve=>{resolvePrevious=resolve}))
 await button(wrapper,'Read report').trigger('click')
 vi.mocked(api.getRecipientPages).mockResolvedValueOnce({items:[],total:0,page:1,page_size:10})
 await wrapper.setProps({applicationId:'app-2'})
 resolvePrevious(report)
 await flushPromises()
 expect(api.getRecipientPages).toHaveBeenLastCalledWith('app-2',1)
 expect(wrapper.text()).toContain('No saved research pages for this application.')
 expect(wrapper.text()).not.toContain('jobs@example.com')
 expect(wrapper.find('article').exists()).toBe(false)
})
afterEach(()=>{vi.useRealTimers();vi.restoreAllMocks()})

it('keeps polling after a lead-only crawler completion while an agent investigates',async()=>{
 vi.useFakeTimers()
 const investigation={id:'investigation-1',application_id:'app-1',state:'WAITING_AGENT',attempts:0,error:null,result:null}
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,job:{id:'job-1',state:'COMPLETED',attempts:1,error:null,warnings:[]},investigation})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 expect(wrapper.text()).toContain('Waiting for an agent')
 expect(button(wrapper,'Pause search').exists()).toBe(true)
 expect(button(wrapper,'Run next').exists()).toBe(true)
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,investigation:{...investigation,state:'VERIFIED',attempts:1,result:{outcome:'verified',summary:'The employer explicitly publishes this application address.'}}})
 await vi.advanceTimersByTimeAsync(2000)
 await flushPromises()
 expect(wrapper.text()).toContain('An agent found a source-backed recipient')
 expect(api.chooseRecipient).not.toHaveBeenCalled()
})

it('shows a verified portal route without choosing an email recipient',async()=>{
 const investigation={id:'investigation-1',application_id:'app-1',state:'PORTAL_ONLY',attempts:1,error:null,
  result:{outcome:'portal_only',summary:'The employer publishes this application portal.',portal_url:'https://careers.employer.com/apply'}}
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,investigation,candidates:[]})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 expect(wrapper.findAll('a').find(a=>a.text()==='Open application portal')?.attributes('href')).toBe(investigation.result.portal_url)
 expect(api.chooseRecipient).not.toHaveBeenCalled()
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,investigation:{...investigation,result:{...investigation.result,portal_url:'javascript:alert(1)'}}})
 await wrapper.setProps({applicationId:'app-2'})
 await flushPromises()
 expect(wrapper.findAll('a').some(a=>a.text()==='Open application portal')).toBe(false)
})

it('shows a single global mailbox connection issue while keeping public agent investigations available',async()=>{
 vi.mocked(api.getRecipientQueue).mockResolvedValue({queued:0,running:0,failed:0,missing_followups:100,concurrency_limit:5,available:true,
  investigations:{counts:{WAITING_AGENT:100},concurrency_limit:2,executor:{mode:'external_agent',configured:true,state:'waiting_for_agent'},mailbox:{available:false,message:'Reconnect Google',settings_url:'#/settings?tab=connections'}}})
 const wrapper=mount(FollowUps,{global})
 await flushPromises()
 await wrapper.findAll('[role=tab]').find(tab=>tab.text().includes('Recipients'))!.trigger('click')
 await flushPromises()
 expect(wrapper.text()).toContain('Public investigation remains available')
 expect(wrapper.findAll('a').filter(a=>a.text()==='Review connections')).toHaveLength(1)
 expect(wrapper.text()).toContain('100 waiting')
})

it('shows the actual connected Codex agent even when the fallback queue is empty',async()=>{
 vi.mocked(api.getRecipientQueue).mockResolvedValue({queued:0,running:0,failed:0,missing_followups:0,concurrency_limit:5,available:true,
  investigations:{counts:{},concurrency_limit:2,executor:{mode:'codex',configured:true,connected:true,name:'Codex · ChatGPT',state:'ready'},mailbox:{available:false,message:null,settings_url:'#/settings?tab=connections'}}})
 const wrapper=mount(FollowUps,{global})
 await flushPromises()
 await wrapper.findAll('[role=tab]').find(tab=>tab.text().includes('Recipients'))!.trigger('click')
 await flushPromises()
 expect(wrapper.text()).toContain('Codex · ChatGPT')
 expect(wrapper.text()).toContain('Connected · investigates only unresolved crawler results.')
})

it('shows missing-recipient state, sources and a queued spinner without selecting automatically',async()=>{
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 expect(wrapper.text()).toContain('still need a recipient')
 expect(wrapper.get('a').attributes('href')).toBe(candidate.source_url)
 expect(api.chooseRecipient).not.toHaveBeenCalled()
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,job:{id:'job-1',state:'QUEUED',attempts:0,error:null,warnings:[]}})
 await button(wrapper,'Fetch recipients').trigger('click')
 await flushPromises()
 expect(api.fetchRecipients).toHaveBeenCalledWith('app-1')
 expect(wrapper.get('[role="status"]').text()).toContain('queued')
 expect(button(wrapper,'Fetch recipients again').attributes('disabled')).toBeDefined()
})

it('avoids repeated embedded headings, addresses and a selector with only one follow-up',async()=>{
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1',embedded:true},global})
 await flushPromises()
 expect(wrapper.find('h3').exists()).toBe(false)
 expect(wrapper.find('select').exists()).toBe(false)
 expect(wrapper.get('.candidates strong').text()).toBe(candidate.email)
 expect(wrapper.findAll('.candidates article > p').some(p=>p.text()===candidate.email)).toBe(false)
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,followups:[followup,{...followup,id:'followup-2',sequence_number:2}]})
 await wrapper.setProps({applicationId:'app-2'})
 await flushPromises()
 expect(wrapper.get('select').findAll('option')).toHaveLength(2)
})

it('chooses a published candidate with the loaded revision and rejects unavailable email choices',async()=>{
 const person={...candidate,id:'person',name:'Damien Mat',email:null,kind:'technical_lead' as const}
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,candidates:[candidate,person]})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 const actions=wrapper.findAll('button').filter(b=>b.text()==='Use this recipient')
 expect(actions[1]!.attributes('disabled')).toBeDefined()
 await actions[0]!.trigger('click')
 await flushPromises()
 expect(api.chooseRecipient).toHaveBeenCalledWith('app-1','followup-1','candidate-1',2)
 expect(wrapper.emitted('changed')).toHaveLength(1)
})

it('preserves manual entries when a search finishes and when a conflicting save fails',async()=>{
 vi.useFakeTimers()
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,job:{id:'job-1',state:'RUNNING',attempts:1,error:null,warnings:[]}})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 await wrapper.get('input[type="email"]').setValue('mine@example.com')
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,job:{id:'job-1',state:'COMPLETED',attempts:1,error:null,warnings:[]}})
 await vi.advanceTimersByTimeAsync(2000)
 await flushPromises()
 expect((wrapper.get('input[type="email"]').element as HTMLInputElement).value).toBe('mine@example.com')
 vi.mocked(api.updateFollowUp).mockRejectedValue(new Error('Message changed. Reload.'))
 await wrapper.get('form').trigger('submit')
 await flushPromises()
 expect((wrapper.get('input[type="email"]').element as HTMLInputElement).value).toBe('mine@example.com')
 expect(wrapper.text()).toContain('Message changed')
})

it('queues all missing jobs once and displays the five-at-a-time progress',async()=>{
 vi.mocked(api.fetchMissingRecipients).mockResolvedValue({queued:8,applications:8,concurrency_limit:5})
 const wrapper=mount(FollowUps,{global})
 await flushPromises()
 vi.mocked(api.getRecipientQueue).mockResolvedValue({queued:3,running:5,failed:0,missing_followups:8,concurrency_limit:5,available:true})
 await button(wrapper,'Fetch missing recipients').trigger('click')
 await flushPromises()
 expect(api.fetchMissingRecipients).toHaveBeenCalledTimes(1)
 expect(wrapper.text()).toContain('5 finding recipients · 3 queued · maximum 5 running')
 expect(wrapper.text()).toContain('8 recipient searches queued')
 await wrapper.get('.queue-filters').findAll('label').find(label=>label.text().startsWith('Recipient'))!.get('select').setValue('missing')
 await flushPromises()
 expect(api.getFollowUps).toHaveBeenLastCalledWith(expect.stringContaining('recipient=missing'))
})

it('shows ranked categories, vacancy evidence and profile leads without implying verified delivery',async()=>{
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,candidates:[
  {...candidate,company_match:'unknown',kind:'general_contact',contact_priority:{category:'general_company_mailbox',score:120,recommended_action:'verify_recruitment_purpose',outreach_eligible:false}},
  {...candidate,id:'named',name:'Jane Recruiter',email:null,vacancy_match:'published_for_vacancy',profile_urls:[{url:'https://example.com/profile/jane',label:'Jane profile'}],contact_priority:{category:'named_recruiter',score:400,recommended_action:'find_contact_method',outreach_eligible:false}},
 ]})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 expect(wrapper.text()).toContain('General mailbox · verify recruitment purpose')
 expect(wrapper.text()).toContain('Named recruiter')
 expect(wrapper.text()).toContain('Source names this contact for the vacancy')
 expect(wrapper.text()).toContain('Employer identity needs verification')
 expect(wrapper.text()).toContain('deliverability has not been checked')
 expect(wrapper.findAll('a').some(a=>a.attributes('href')==='https://example.com/profile/jane')).toBe(true)
 expect(api.chooseRecipient).not.toHaveBeenCalled()
})

it('shows source context and blocks choosing stale or region-conflicting leads',async()=>{
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,candidates:[
  {...candidate,requires_review:true,source_region:'USA',fit:{region:{state:'mismatch',requested:'France',observed:'USA'}}},
  {...candidate,id:'stale',stale:true},
 ]})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 expect(wrapper.text()).toContain('Source context: USA')
 expect(wrapper.text()).toContain('Verify the hiring employer, recruitment purpose and team')
 for (const action of wrapper.findAll('button').filter(b=>b.text()==='Use this recipient')) expect(action.attributes('disabled')).toBeDefined()
 expect(api.chooseRecipient).not.toHaveBeenCalled()
})

it('requires manual verification of employer identity or recruiting purpose on older candidates too',async()=>{
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,candidates:[
  {...candidate,company_match:'unknown'},
  {...candidate,id:'general',contact_priority:{category:'general_company_mailbox',score:120,recommended_action:'verify_recruitment_purpose',outreach_eligible:false}},
  {...candidate,id:'missing-purpose',contact_priority:undefined},
 ]})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global})
 await flushPromises()
 for (const action of wrapper.findAll('button').filter(b=>b.text()==='Use this recipient')) expect(action.attributes('disabled')).toBeDefined()
 expect(api.chooseRecipient).not.toHaveBeenCalled()
})

it('interrupts a running recipient search and can put the paused job first',async()=>{
 const running:api.RecipientJob={id:'job-1',state:'RUNNING',attempts:1,error:null,warnings:[]}
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,job:running})
 const wrapper=mount(RecipientPicker,{props:{applicationId:'app-1'},global});await flushPromises()
 vi.mocked(api.pauseRecipientSearch).mockResolvedValue({...running,state:'PAUSED'})
 vi.mocked(api.getRecipientState).mockResolvedValue({...state,job:{...running,state:'PAUSED'}})
 await button(wrapper,'Pause search').trigger('click');await flushPromises()
 expect(api.pauseRecipientSearch).toHaveBeenCalledWith('app-1')
 vi.mocked(api.prioritizeRecipientSearch).mockResolvedValue({...running,state:'QUEUED'})
 await button(wrapper,'Run next').trigger('click');await flushPromises()
 expect(api.prioritizeRecipientSearch).toHaveBeenCalledWith('app-1')
})

it('pauses the recipient queue and exposes per-application priority controls',async()=>{
 const queue:api.RecipientQueue={queued:1,running:0,failed:0,missing_followups:1,concurrency_limit:5,available:true,paused:false,jobs:[{id:'job-1',state:'QUEUED',attempts:0,error:null,warnings:[],application_id:'app-1',company:'Example',job_title:'Engineer',date_applied:'2026-10-27'}]}
 vi.mocked(api.getRecipientQueue).mockResolvedValue(queue)
 const wrapper=mount(FollowUps,{global});await flushPromises()
 expect(wrapper.text()).toContain('Newest applications first')
 vi.mocked(api.pauseRecipientQueue).mockResolvedValue({...queue,paused:true})
 vi.mocked(api.getRecipientQueue).mockResolvedValue({...queue,paused:true})
 await button(wrapper,'Pause all searches').trigger('click');await flushPromises()
 expect(api.pauseRecipientQueue).toHaveBeenCalledTimes(1)
 expect(wrapper.text()).toContain('Queue paused')
 await button(wrapper,'Run next').trigger('click');await flushPromises()
 expect(api.prioritizeRecipientSearch).toHaveBeenCalledWith('app-1')
 await button(wrapper,'Resume searches').trigger('click');await flushPromises()
 expect(api.resumeRecipientQueue).toHaveBeenCalledTimes(1)
})
