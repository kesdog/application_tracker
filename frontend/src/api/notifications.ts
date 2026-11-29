/** Notifications API adapter. */
import type { PhoneDevice, PhoneNotificationStatus } from './types'
import { request } from './client'

export const getPhoneNotificationStatus = () => request<PhoneNotificationStatus>('/api/settings/notifications')

export const registerPhoneDevice = (subscription: PushSubscriptionJSON, label: string) => request<PhoneDevice>('/api/settings/notifications/devices', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...subscription, label }) })

export const removePhoneDevice = (id: string) => request<void>('/api/settings/notifications/devices/' + encodeURIComponent(id), { method: 'DELETE' })

export const testPhoneDevice = (id: string) => request<{ message: string }>('/api/settings/notifications/devices/' + encodeURIComponent(id) + '/test', { method: 'POST' })
