/** Shared route metadata for the shell and its navigation. */
export const workspaceRoutes = [
  { page: 'dashboard', href: '#/dashboard', label: 'Dashboard', icon: 'pi-home', area: 'primary' },
  { page: 'applications', href: '#/applications', label: 'All applications', icon: 'pi-briefcase', area: 'primary' },
  { page: 'add-application', href: '#/applications/new', label: 'Add application', icon: 'pi-plus-circle', area: 'action' },
  { page: 'interviews', href: '#/interviews', label: 'Interviews', icon: 'pi-calendar', area: 'primary' },
  { page: 'tasks', href: '#/tasks', label: 'Tasks', icon: 'pi-check-square', area: 'primary' },
  { page: 'followups', href: '#/followups', label: 'Follow-ups', icon: 'pi-envelope', area: 'primary' },
  { page: 'documents', href: '#/documents', label: 'Documents', icon: 'pi-folder', area: 'primary' },
  { page: 'export', href: '#/export', label: 'Export', icon: 'pi-download', area: 'settings' },
  { page: 'settings', href: '#/settings', label: 'Settings', icon: 'pi-cog', area: 'settings' },
] as const
export type WorkspacePage = typeof workspaceRoutes[number]['page']

export function workspaceRoute(hash: string) {
  const path = hash.split('?')[0]
  if (path === '#/applications/new') return workspaceRoutes.find(route => route.page === 'add-application')!
  return workspaceRoutes.find(route => route.area !== 'action' && (path === route.href || path?.startsWith(route.href + '/')))
    ?? workspaceRoutes[0]
}
