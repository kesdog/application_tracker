/** Shared wire contracts. Runtime API clients are grouped by feature. */
export interface PhoneDevice { id: string; label: string; active: boolean; reason: string | null; created_at: string; latest: null | { state: string; attempts: number; error: string | null; accepted_at: string | null } }

export interface PhoneNotificationStatus { configured: boolean; public_key: string | null; devices: PhoneDevice[] }

export interface Health {
  status: 'ok'
  version: string
  database: 'connected'
}

export type FollowUpTargetStatus = 'UNKNOWN' | 'POTENTIAL' | 'CONFIRMED' | 'SENT'

export interface ApplicationCreate {
  job_title: string
  company: string
  intermediary?: string | null
  date_applied: string
  job_url: string | null
  email_reference: string | null
  phone_number: string | null
  contact_email?: string | null
  contact_name?: string | null
  deadline?: string | null
  deadline_kind?: 'APPLICATION_CLOSING' | 'FIRST_ROUND' | null
  contact_type?: 'EMAIL' | 'PHONE'
  location?: string | null
  remote_policy?: string | null
  contract_type?: string | null
  source?: string | null
  description?: string | null
  requirements?: string | null
  followup_delay_days?: number | null
  recipient_page_limit?: number | null
  max_followup_suggestions?: number | null
  followup_instructions?: string
  followup_customization?: Customization
  followup_paused?: boolean
}

export interface Application extends ApplicationCreate {
  revision: number
  id: string
  contact_type: 'EMAIL' | 'PHONE'
  status: 'SUBMITTED' | 'INTERVIEW' | 'CLOSED'
  outcome: 'SUCCESSFUL' | 'UNSUCCESSFUL' | 'WITHDRAWN' | 'JOB_CANCELLED' | 'GHOSTED' | null
  location: string | null
  remote_policy: string | null
  contract_type: string | null
  source: string | null
  description: string | null
  requirements: string | null
  posting_status: 'UNKNOWN' | 'LIVE' | 'CLOSED'
  posting_last_checked_at: string | null
  posting_http_status: number | null
  posting_final_url: string | null
  posting_check_method: string | null
  posting_check_reason: string | null
  posting_check_failures: number
  followup_delay_days: number | null
  max_followup_suggestions: number | null
  deleted_at: string | null
  duplicate_warnings: DuplicateMatch[]
  completed_followup_count?: number
  has_potential_recipients?: boolean
  followup_target_status?: FollowUpTargetStatus
}

export interface DuplicateMatch { id: string; job_title: string; company: string; date_applied: string; reasons: string[] }

export interface ApplicationFilters {
  q?: string; status?: Application['status'] | ''; outcome?: NonNullable<Application['outcome']> | ''
  company?: string; title?: string; location?: string; contract_type?: string; source?: string
  remote_policy?: string; date_from?: string; date_to?: string; document_filename?: string
}

export type NoteType = 'GENERAL' | 'ASSESSMENT' | 'EMAIL_DRAFT' | 'INTERVIEW' | 'AGENT'

export interface NoteInput { content: string; type: NoteType; employer_reply?: boolean }

export interface Note extends NoteInput { id: string; application_id: string; created_by: string; created_at: string; updated_at: string }

export interface TaskInput { title: string; description: string | null; due_at: string | null }

export interface Task extends TaskInput { id: string; application_id: string; status: 'PENDING' | 'COMPLETED' | 'CANCELLED'; completed_at: string | null }

export type FollowUpChannel = 'EMAIL' | 'PHONE' | 'BOTH'

export interface FollowUpInput { due_at: string | null; template_reference: string | null; channel: FollowUpChannel }

export interface Customization { language?: string | null; tone?: string | null; signature?: string | null }

export interface FollowUp extends FollowUpInput {
  message_language?: string
  content_available?: boolean
  id: string; application_id: string; sequence_number: number; status: 'PREPARED' | 'READY' | 'SENT'; is_automatic: boolean; sent_at: string | null
  subject: string; body: string; instructions: string; customization: Customization; revision: number; approved_revision: number | null
  template_snapshot: Record<string, unknown>; variable_snapshot: Record<string, string>; prepared_at: string | null; updated_at: string
  snoozed_until: string | null; archived_at: string | null
  recipient_email?: string | null; recipient_name?: string | null; recipient_source_url?: string | null
}

export interface FollowUpChanges { recipient_email?: string | null; recipient_name?: string | null; recipient_source_url?: string | null; subject?: string; body?: string; instructions?: string; customization?: Customization; expected_revision?: number; status?: FollowUp['status']; sent_at?: string | null; due_at?: string; snoozed_until?: string | null; archived?: boolean }

export interface TemplateVariable { key: string; label: string; group: string; aliases: string[] }

export interface GeneralSettings {
  motivation_letter_template?: string
  subject_template: string; body_template: string; signature: string; language: string; tone: string; instructions: string
  followup_delay_days: number; max_followup_suggestions: number; timezone: string; reminder_time: string
  notifications_enabled: boolean; quiet_start: string; quiet_end: string; daily_digest: boolean; revision: number
  unsuccessful_review_after: number
  recipient_page_limit: number
  mail_sync_max_messages: number
  mail_sync_not_before?: string
}

export interface RenderedTemplate { text: string; missing: string[]; unknown: string[] }

export interface TemplatePreview { subject: RenderedTemplate; body: RenderedTemplate; variables: Record<string, string> }

export interface MessageProposal { subject: RenderedTemplate; body: RenderedTemplate; expected_revision: number }

export interface FollowUpMessageVersion { id: string; language: string; subject: string; body: string; source_revision: number; created_at: string; active: boolean }

export interface FollowUpMessageVersions { current_language: string; versions: FollowUpMessageVersion[] }

export interface FollowUpRow extends FollowUp { application: Application }

export interface FollowUpPage { items: FollowUpRow[]; total: number; page: number; page_size: number }

export interface OutcomeReview { threshold: number; unanswered_sent_count: number; last_reply_at: string | null; needs_review: boolean }

export interface OutcomeReviewPage { items: (OutcomeReview & { application: ApplicationSummary })[]; total: number; page: number; page_size: number }

export interface FollowUpAIResult { operation_id: string; expected_revision: number; status: 'revised_message' | 'mailbox_draft_created' | 'skipped' | 'needs_clarification' | 'failure'; agent_name: string; details: string; draft_reference: string | null; accepted_revision: number; recorded_at: string; reported_by: string }

export interface ApplicationWork { notes: Note[]; tasks: Task[]; followups: FollowUp[]; followup_delay_days: number; max_followup_suggestions: number; outcome_review?: OutcomeReview }

export type InterviewType = 'PHONE' | 'HR' | 'TECHNICAL' | 'ONSITE' | 'FINAL' | 'OTHER'

export interface InterviewInput {
  type: InterviewType
  scheduled_at: string
  duration: number | null
  location: string | null
  meeting_url: string | null
  interviewer: string | null
  email_reference: string | null
  notes: string | null
  result: string | null
}

export interface Interview extends InterviewInput {
  id: string
  application_id: string
  created_at: string
  updated_at: string
}

export interface ApplicationSummary { id: string; job_title: string; company: string }

export interface InterviewListItem extends Interview { application: ApplicationSummary }

export interface TaskListItem extends Task { application: ApplicationSummary }

export interface InterviewContext {
  interview: Interview
  application: Application
  notes: Note[]
  tasks: Task[]
  documents: ApplicationDocument[]
}

export type ActorType = 'HUMAN' | 'AGENT' | 'SYSTEM'

export interface TimelineEvent {
  id: string
  application_id: string
  event_type: string
  actor_type: ActorType
  actor_reference: string | null
  summary: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface TimelineEntryInput { summary: string; occurred_at: string }

export interface Timeline { events: TimelineEvent[]; undo_available: boolean }

export interface UndoResult { audit_id: string; entity_type: string; entity_id: string; fields: string[] }

export interface DashboardCounts { active_applications: number; followups_due: number; followups_overdue: number; tasks_due: number; tasks_overdue: number; upcoming_interviews: number }

export interface UpcomingItem { id: string; kind: 'TASK' | 'FOLLOWUP' | 'INTERVIEW' | 'DEADLINE'; title: string; due_at: string; status: string; application: ApplicationSummary }

export interface RecentActivity { id: string; event_type: string; summary: string; actor_type: ActorType; created_at: string; application: ApplicationSummary }

export interface DashboardData { counts: DashboardCounts; upcoming: UpcomingItem[]; due_followups: UpcomingItem[]; overdue_followups: UpcomingItem[]; recent_activity: RecentActivity[] }

export type DocumentType = 'CV' | 'COVER_LETTER'

export interface ApplicationDocument {
  id: string; application_id: string; type: DocumentType; filename: string
  storage_path: string | null; external_reference: string | null
  created_at: string; updated_at: string
}

export interface AgentPermissions { read: boolean; create: boolean; edit: boolean; draft: boolean; tasks: boolean; interviews: boolean }

export interface AgentSettings { configured: boolean; permissions: AgentPermissions }

export interface AgentTokenCreated extends AgentSettings { token: string }

export interface PostingCheckResult { status: Application['posting_status']; checked_at: string; http_status: number | null; final_url: string | null; method: string; reason: string; failures: number }

export interface PostingReviewPlan { application_id: string; job_url: string | null; searches: { label: string; url: string }[]; search_query: string; agent_search_prompt: string; instructions: string }

export interface PostingReviewInput { status: Application['posting_status']; evidence_url: string; notes: string; checked_at: string; same_position: boolean; replace_job_url: boolean }

export interface AgentConnectionInfo { local_mcp_command: string; rest_endpoint: string; mcp_transport: 'stdio' | 'streamable-http'; remote_mcp_endpoint: string | null }

export interface IntegrationStatus { mail: { connected: boolean }; calendar: { connected: boolean }; google?: GoogleConnection }

export type GoogleCapability = 'drive' | 'gmail_read' | 'gmail_drafts'

export interface GoogleConnection { configured: boolean; status: string; email: string | null; capabilities: Record<GoogleCapability, boolean>; reconnect_capabilities?: GoogleCapability[]; updated_at: string | null; verified_at: string | null; message: string | null }

export interface GoogleClientSetup { configured: boolean; origin: string; redirect_uri: string; hosted: boolean }

export interface ApplicationSyncStatus {
  id: string | null; state: 'IDLE' | 'RUNNING' | 'COMPLETED' | 'PARTIAL'; phase: 'GMAIL' | 'DRIVE' | null
  checked: number; created: number; updated: number; review_count: number
  publicity_count?: number; include_publicity?: boolean
  gmail: string; drive: string; warnings: string[]; finished_at: string | null
  gmail_ready?: boolean; gmail_message?: string | null
  gmail_checked_through?: string | null
  mail_limit?: number | null; limit_reached?: boolean
  initial_scan_required?: boolean; gmail_scan_from?: string | null; lookback_months?: number | null; gmail_account?: string | null
  reviews?: { message_id: string; subject: string; reason: string; url: string }[]
}

export interface DraftResult { location: 'LOCAL_NOTE' | 'MAILBOX'; note_id: string | null; message_reference: string | null; message: string }

export interface FollowUpNotice { id: string; followup: FollowUp; application: Pick<Application, 'id' | 'company' | 'job_title'> }

export interface GeneratedFollowUp { subject: string; body: string; operation_id: string; expected_revision: number; provider: 'chatgpt' | 'claude'; model: string; library_document_ids?: string[]; email_evidence?: 'none' | 'available' | 'partial'; email_count?: number }

export interface LibraryDocument { id: string; type: DocumentType; filename: string; size_bytes: number; status: 'available' | 'no_text' | 'encrypted'; truncated: boolean; created_at: string }

export interface GeneralResume { filename: string; status: string; truncated: boolean }

export interface RecipientJob { id: string; state: 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'NO_RESULTS' | 'FAILED' | 'CANCELLED' | 'PAUSED'; attempts: number; error: string | null; warnings: string[]; page_limit?: number; refresh_pages?: boolean; page_counts?: { fetched_pages?: number; reused_pages?: number; posting_search?: { completion: string; matches: Array<{ posting_url: string; title: string; company: string }> } } }

export interface RecipientCandidate { id: string; name: string | null; email: string | null; kind: 'recruiter_hr' | 'technical_lead' | 'general_contact'; role: string | null; source_url: string; evidence: string; company_match: string; vacancy_match: string; email_status: string; stale: boolean; context_current: boolean; excluded?: boolean;
  contact_priority?: { category: string; score: number; recommended_action: string; outreach_eligible: boolean };
  profile_urls?: { url: string; label: string }[];
  emails?: { email: string; purpose: string; exclusion_reason?: string | null }[];
  deliverability?: string; personal_ownership?: string; requires_review?: boolean;
  source_region?: string; source_sector?: string;
  fit?: { region?: { state: string; requested?: string | null; observed?: string | null }; sector?: { state: string; requested?: string | null; observed?: string | null } };
}

export interface RecipientFollowUp { id: string; sequence_number: number; revision: number; recipient_email: string | null; recipient_name: string | null }

export interface RecipientInvestigation { id: string; application_id: string; state: string; attempts: number; error: string | null; result: { outcome: string; summary: string; portal_url?: string } | null }

export interface RecipientState { investigation?: RecipientInvestigation | null; queue_paused?: boolean; application_revision?: number; job: RecipientJob | null; candidates: RecipientCandidate[]; missing_followups: number; followups: RecipientFollowUp[]; page_limit?: number; page_limit_override?: number | null; default_page_limit?: number }

export interface RecipientQueue { queued: number; running: number; failed: number; missing_followups: number; concurrency_limit: number; available: boolean; paused?: boolean; paused_jobs?: number; jobs?: Array<RecipientJob & { application_id: string; company: string; job_title: string; date_applied: string }>;
  investigations?: { counts: Record<string, number>; concurrency_limit: number; executor: { mode: string; configured: boolean; state: string; connected?: boolean; name?: string; model?: string | null; error?: string | null; connection_state?: string }; mailbox: { available: boolean; message: string | null; settings_url: string } };
}

export interface RecipientPageSummary { id: string; url: string; resolved_url: string | null; title: string; outcome: string; fetched_at: string | null; stale: boolean; candidate_count: number }

export interface RecipientPageDetail extends RecipientPageSummary { report: { summary: string; candidates: Array<{ name?: string | null; email?: string | null; role?: string | null; purpose?: string; exclusion_reason?: string | null }>; contact_links: string[]; error?: string; rendering_signals?: string[] } }

export interface RecipientPageList { items: RecipientPageSummary[]; total: number; page: number; page_size: number }

export type ApplicationUpdate = Partial<Omit<Application, 'id' | 'revision' | 'completed_followup_count' | 'has_potential_recipients' | 'followup_target_status'>> & { expected_revision?: number }
