/** Documents API adapter. */
import type { DocumentType, ApplicationDocument, LibraryDocument } from './types'
import { request } from './client'

export const listLibraryDocuments = () => request<LibraryDocument[]>('/api/documents')

export const uploadLibraryDocument = (type: DocumentType, file: File) => {
  const body = new FormData()
  body.set('document_type', type)
  body.set('file', file)
  return request<LibraryDocument>('/api/documents', { method: 'POST', body }, 30000)
}

const libraryDocumentUrl = (id: string) => '/api/documents/' + encodeURIComponent(id)

export const libraryDocumentContentUrl = (id: string) => libraryDocumentUrl(id) + '/content'

export const deleteLibraryDocument = (id: string) => request<void>(libraryDocumentUrl(id), { method: 'DELETE' })

export function listDocuments(applicationId: string): Promise<ApplicationDocument[]> {
  return request(`/api/applications/${encodeURIComponent(applicationId)}/documents`)
}

export function createDocument(
  applicationId: string,
  data: { document_type: DocumentType; file?: File; filename?: string; external_reference?: string },
): Promise<ApplicationDocument> {
  const body = new FormData()
  body.set('document_type', data.document_type)
  if (data.file) body.set('file', data.file)
  if (data.filename) body.set('filename', data.filename)
  if (data.external_reference) body.set('external_reference', data.external_reference)
  return request(`/api/applications/${encodeURIComponent(applicationId)}/documents`, { method: 'POST', body })
}
