/** Read PDF text in a worker; rebuild text-only PDFs without retaining PDF actions. */
import { decodeStandard64, standard64 } from './core/letterSync'
import { hasNativeServices, nativeCall } from './nativeBridge'
export const MAX_LETTER_FILE = 2 * 1024 * 1024
export function cleanLetterText(value: string) {
  value = value.normalize('NFC').replace(/\r\n?/g, '\n').replace(/[\p{Cc}\p{Cf}\p{Cs}]/gu, c => c === '\n' || c === '\t' ? c : '').trim()
  if (!value || value.length > 30000) throw new Error('Letters must contain 1–30,000 characters of readable text.')
  return value
}
export async function letterPdf(body: string): Promise<Uint8Array<ArrayBuffer>> {
  body = cleanLetterText(body)
  // Match the explicit desktop fallback: never silently replace unsupported glyphs.
  if (/[^\u0009\u000a\u0020-\u00ff\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013-\u2014\u2018-\u201a\u201c-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]/.test(body)) throw new Error('This PDF font does not support some characters. Save as text instead.')
  const { jsPDF } = await import('jspdf')
  const pdf = new jsPDF({ unit: 'mm', format: 'a4' }); pdf.setFont('helvetica'); pdf.setFontSize(11)
  let y = 22
  for (const paragraph of body.split('\n\n')) {
    for (const line of pdf.splitTextToSize(paragraph, 166) as string[]) {
      if (y > 274) { pdf.addPage(); y = 22 }
      pdf.text(line, 22, y); y += 6
    }
    y += 5
  }
  pdf.setProperties({ title: 'Motivation letter', author: '' })
  return new Uint8Array(pdf.output('arraybuffer'))
}
export async function readLetter(raw: Uint8Array<ArrayBuffer>, filename: string): Promise<string> {
  if (!raw.length || raw.length > MAX_LETTER_FILE) throw new Error('Upload a non-empty PDF or UTF-8 TXT letter no larger than 2 MiB.')
  if (/\.txt$/i.test(filename)) return cleanLetterText(new TextDecoder('utf-8', { fatal: true }).decode(raw))
  if (!/\.pdf$/i.test(filename) || new TextDecoder().decode(raw.slice(0, 5)) !== '%PDF-') throw new Error('Upload a readable PDF or UTF-8 TXT letter.')
  const pdfjs = await import('pdfjs-dist')
  pdfjs.GlobalWorkerOptions.workerSrc = (await import('pdfjs-dist/build/pdf.worker.min.mjs?url')).default
  const task = pdfjs.getDocument({ data: raw.slice(), useSystemFonts: false, disableFontFace: true, stopAtErrors: true })
  task.onPassword = () => { void task.destroy() }
  try {
    const pdf = await task.promise
    if (pdf.numPages > 12) throw new Error('Use an unencrypted PDF with at most 12 pages.')
    const pages: string[] = []; let length = 0
    for (let index = 1; index <= pdf.numPages; index++) {
      const page = await pdf.getPage(index), content = await page.getTextContent()
      const text = content.items.map(item => 'str' in item ? item.str + (item.hasEOL ? '\n' : ' ') : '').join('')
      length += text.length
      if (length > 30000) throw new Error('Letters must contain at most 30,000 characters.')
      pages.push(text); page.cleanup()
    }
    return cleanLetterText(pages.join('\n\n'))
  } finally { await task.destroy() }
}
export async function uploadLetter(file: File) {
  if (file.size > MAX_LETTER_FILE) throw new Error('Upload a non-empty PDF or UTF-8 TXT letter no larger than 2 MiB.')
  const text = await readLetter(new Uint8Array(await file.arrayBuffer()), file.name)
  const pdf = /\.pdf$/i.test(file.name)
  return { text, filename: 'motivation-letter.' + (pdf ? 'pdf' : 'txt'), content_base64: standard64(pdf ? await letterPdf(text) : new TextEncoder().encode(text)) }
}
export async function exportLetter(body: string, format: 'txt' | 'pdf') {
  const bytes = format === 'pdf' ? await letterPdf(body) : new TextEncoder().encode(cleanLetterText(body)), filename = 'motivation-letter.' + format
  if (hasNativeServices()) { await nativeCall('save-file', { filename, content_base64: standard64(bytes), mime: format === 'pdf' ? 'application/pdf' : 'text/plain' }); return }
  const url = URL.createObjectURL(new Blob([bytes as BlobPart], { type: format === 'pdf' ? 'application/pdf' : 'text/plain;charset=utf-8' }))
  const anchor = document.createElement('a'); anchor.href = url; anchor.download = filename; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 30000)
}
export const readAttachedLetter = (file: { filename: string; content_base64: string }) => readLetter(decodeStandard64(file.content_base64), file.filename)
