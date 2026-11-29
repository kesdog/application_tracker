# Front-end design choices

## Design direction

The interface should feel like a calm, practical workspace. Prioritize readable information, fast scanning, and clear next actions. Use restrained decoration so application lists remain easy to work through.

Light and dark themes should have separate visual identities while keeping the same layout, control placement, and meaning of status colors.

## Layout and spacing

Use a sidebar for navigation and a slim header for the current page, navigation collapse control, and theme switch. Keep these controls in predictable positions so users can change the workspace appearance without interrupting their work.

Center page content within a maximum width of 1280 px. Use 32 px side padding on desktop, with smaller padding on narrow screens. Group related content into bordered panels with generous internal spacing; avoid placing a border around every individual value.

Use modest rounded corners: approximately 8 px for ordinary panels and 14 px for the creation wizard. The wizard has a narrower, 960 px maximum width to keep fields and instructions comfortable to scan.

## Typography

Use the system sans-serif stack, including Segoe UI on Windows. Keep body and control text around 13–14 px, page headings around 28 px, and wizard screen headings around 22 px.

Establish hierarchy with size, weight, and spacing before adding color. Supporting text uses a muted color with sufficient contrast; it should never become faint decoration. Short uppercase eyebrow labels help orient the user without competing with the main heading.

## Theme identities

| Visual role | Light: Paper | Dark: Midnight |
| --- | --- | --- |
| Character | Warm paper with forest-green navigation | Midnight navy with lavender actions and cyan links |
| Page background | `#f7f6f2` | `#0c1222` |
| Panels and fields | `#fffefb` | `#17213a` |
| Secondary surfaces | `#eeeee7` | `#25324d` |
| Main text | `#24352f` | `#f0f3ff` |
| Supporting text | `#526257` | `#b9c5df` |
| Primary action | `#1c5b53` | `#c3b2ff` |
| Links | `#1b625b` | `#8fe3dd` |

**Paper** pairs warm, almost-white panels with a filled forest-green sidebar and white navigation text. Borders are quiet and shadows are minimal. This creates a light, familiar workspace without relying on a stark white background.

**Midnight** separates the navy page background from lighter blue panels. Lavender identifies primary actions and active navigation, while cyan distinguishes links. Soft shadows give panels depth without brightening the entire screen.

The theme switch shows a sun or moon alongside the current theme name. Switching themes preserves the current page and unfinished form entries. Remember each theme's customized colors independently so switching does not erase the user's visual preferences.

## Navigation design

Pair each navigation label with a recognizable icon. Active destinations use both a background highlight and an edge indicator so selection does not depend on text color alone.

The expanded desktop sidebar is 238 px wide. Collapsing it produces a 76 px icon rail, giving more room to the main content. Keep every destination accessible in the collapsed state, with hover titles and accessible names. The expand/collapse control remains in the header.

On narrow windows, navigation opens in a drawer from the left. Keep it closed initially, retain an obvious menu button, and close it after choosing a screen. A backdrop, Escape key, and close control make dismissal predictable. Keep transitions brief and respect reduced-motion preferences.

## Information density and emphasis

Use compact table rows, aligned headings, and consistent spacing to support comparison between applications. Allow optional columns and row-density choices. Place secondary information below the main value in smaller, readable text.

Use alternating, theme-colored gradients on table rows so the eye can follow a record across columns. Keep overdue and closed markers at the edge of the row. Place Filters next to the application count and table preferences, with the filter form opening below that toolbar.

Keep All applications and Add application as distinct navigation choices. Use the briefcase icon for the list. Make each application row clickable, with a visible keyboard focus, while preserving the behavior of posting and other links inside it. Display contract information in its own optional column, without repeating it in the position title. Use a checked-file icon for Submitted.

Breadcrumbs show the current screen and the application's company. On mobile, use recognizable icons with accessible names to keep the header compact.

Use colored badges with explicit labels for statuses and outcomes. Keep meanings consistent across themes: blue for submitted or upcoming items, purple for interviews, green for successful outcomes, red for unsuccessful or overdue items, amber for near-term urgency, and neutral tones for inactive states.

Beside an application's status, show a light blue check and the completed follow-up count when contact has happened. Count sent messages and completed calls, including archived history. Keep prepared messages separate from this indicator. Use a compact badge with a readable number and a descriptive tooltip in both themes.

Use a compact envelope to show follow-up contact readiness in application lists and the follow-up queue: orange for an unknown target, light blue for potential contacts that need review, light green for an assigned recipient, and dark green for a sent email follow-up. Give each icon a descriptive tooltip and accessible label. Phone-only follow-ups keep their phone label. A sent indicator on an application describes its history; each queue item shows its own state.

On an application, keep the posting link, copy action, applied date, deadline, and numbered email references visible. Label the link “Job posting” rather than showing its URL. Keep contact details, role descriptions, posting research, and recipient research behind short, closed disclosures. Within recipient search settings, show one editable page-limit field and a Save page limit action.

Expanded disclosures use their existing title and border; avoid a second copy of the heading inside. Timeline events use a single left-aligned column with fixed, 32 px circular markers and centered icons. Give event text room to wrap, and show dates and actors once in supporting text. Collapse equivalent mailbox IDs and links into one email reference while preserving separate messages. Show a recipient address once per contact card, and offer a follow-up selector only when there is a choice.

Apply subtle row tints and edge accents for urgency rather than filling entire rows with saturated color. Keep the next action easy to find. Empty states should use a short explanation and a relevant action, without large decorative illustrations.

Use “Sync applications” as the application list's explicit update action. Show one busy state while checking Gmail and then syncing Drive. Report new and updated application counts, keep ambiguous emails behind a review disclosure, and make partial completion and connection setup needs visible. Preserve active list filters when synchronization finishes.

## Form and wizard interactions

Divide application creation into four short screens: Role, Posting, Contact & extras, and Review. This reduces the amount of information presented at once and gives users a clear sense of progress.

Show required fields first. Place less-used fields behind checkboxes or expandable sections. Keep optional sections visually separate from the main task, and preserve their entries when users move between screens.

Use a three-way segmented control for remote policy so all choices can be compared immediately. Use clear Email and Phone choices for contact method, with the relevant field visible and labeled. Present the optional deadline with a date picker and a plain-language choice of what the date means.

Offer autocomplete for short text and explicit previous-value choices for dates, numbers, and longer notes. Suggestions should support free entry rather than force users to select an existing value.

Place validation messages beside the affected field. Explain the correction in plain language and keep invalid entries available for editing. Back preserves the draft; Review provides edit links and a clearly labeled final save action. Keep the primary action in a consistent position at the end of each screen.

In the follow-up editor, keep customization focused on language and signature. Language is a free-entry textbox with suggestions. Typing an opening brace in the subject or message opens matching variables; arrow keys navigate, Enter or Tab inserts, and Escape dismisses. Copy uses resolved values and explains any missing data. Write to draft adds an agent task; show a grey disabled button when the agent is unavailable. Avoid a separate sent/completed-time entry in this editor.

## Readability and accessibility

Target at least 4.5:1 contrast for normal text and 3:1 for large text. Include supporting text, placeholders, links, status text, and tinted rows in this requirement. Solid badges and selected controls use whichever black or white text provides stronger contrast against their fill.

Apply the theme consistently to fields, menus, calendars, dialogs, table headings, buttons, and validation messages. Disabled controls retain readable text while clearly communicating that they are unavailable.

Provide visible keyboard focus in both themes, including inside the sidebar. Labels remain available to assistive technology when their visible text is hidden in compact layouts. Pair color with text, icons, or shape, and provide a skip link to the main content.

## Responsive presentation

At widths of 760 px and below, use a drawer from the left, reduce outer padding, and allow the header controls to wrap. Stack form fields and detail groups when horizontal space becomes limited. Wide tables may scroll horizontally rather than compressing their text into unreadable columns.

On very narrow screens, the theme's sun or moon can replace its visible name while the switch retains an accessible label. Preserve comfortable control spacing and avoid horizontal overflow in forms and panels.


## Focused page views and short paths

Show one working area at a time. Keep the page title, relevant status, errors and primary navigation visible; use labeled tabs for peer activities and closed disclosures for supporting detail. Tabs wrap on narrow screens so all destinations remain available without a separate menu. Selected tabs use a surface change and an accessible selected state, with readable theme colors and keyboard navigation. Switching tabs preserves unfinished entries.

| Page | Initial focus | Other accessible views |
| --- | --- | --- |
| Dashboard | Four summary metrics and recent activity | Upcoming work and follow-ups |
| All applications | Core identity, state, outcome, next action and sync | Filters, Simple view and extra columns under Table preferences, and mail scan history under Sync details |
| Application | Posting, applied date and essential evidence | Direct Follow-ups, Notes, Tasks, Interviews, Documents and Timeline tabs |
| Add application | The four existing wizard screens | Optional details open directly, without a second opt-in checkbox for notes or reminder overrides |
| Follow-ups | Message queue | Recipient discovery and attention items; an open message takes the queue's place |
| Follow-up message | Subject, body, recipient summary, copy and draft actions | Recipient, Schedule and Notes tabs; language versions, customization and template replacement open on request |
| Tasks | To do | Completed and cancelled history |
| Interviews | Upcoming conversations | Previous conversations; optional conversation details stay collapsed |
| Documents | Reusable files and their follow-up readiness | Add a file on request; manage the shared CV in a separate panel |
| Export | Format and download for all applications | Filtered selection with the familiar filter controls |
| Settings | Appearance presets and preview | Follow-ups, Google & sync, Phone, Data & recovery, Agent & system |
| Standalone phone | Pair or unlock, then see records and sync status | Sync details, advanced recovery and storage help open on request |

Keep normal controls within one or two clicks of their page, and supporting controls within three; allow four for a rare review path. For example: application row → Notes → Add note is three clicks from the application list. Settings → Data & recovery → Deleted applications reaches restore controls in three; Settings → Agent & system → Agent connection help → a client guide is four. Contextual sync links open the appropriate Settings category directly. Tabs themselves must not contain further tab hierarchies.

Prefer concise defaults over removing information. Saved table choices remain respected; Simple view and Reset table expose the calmer default. Appearance shows presets first and individual colors on request. Follow-up defaults show the editable message first, with schedule rules, recipient research, customization and preview separated. Connection setup, device sync, agent permissions and system diagnostics remain available without dominating Settings.

Follow-up queue titles open the message directly; do not repeat the same destination as a second generic Review message link in each row. Manual send/completion actions stay under an explicit disclosure beside the main editing flow.

In document lists, lead with the filename and put type, size, and date or reference type on a quieter line. Pair file and action icons with text, and distinguish ready, locked, and unreadable documents with explicit status labels. Use one short hint and the Add a file action when the library is empty. Give the shared CV a single row with its filename and actions. Reveal the file picker and format guidance when adding or replacing it. Let long filenames wrap and actions move below the file details on phones.

Write hints in English and French, and display the version that matches the selected interface language. Put a short hint beside the field or action it explains. Keep longer explanations about permissions, scan limits and recovery under descriptive headings that open on request.
