/** Gets files ready to send: checks them, and compresses them when the browser can. */
import { Problem } from './api'
import { formatNumber } from './format'

/** The server's limit on one file, once it's unpacked. */
const MAX_FILE_BYTES = 20 * 1024 * 1024

export function whyNotCsv(file: File): { text: string; fix: string } | null {
  if (!/\.csv$/i.test(file.name)) {
    return {
      text: `${file.name} isn't a CSV file.`,
      fix: 'In Excel or Google Sheets, save or download it as CSV, or paste the cells instead.',
    }
  }
  if (file.size > MAX_FILE_BYTES) {
    return { text: `${file.name} is over 20 MB.`, fix: 'Split it, or remove columns you don’t need.' }
  }
  return null
}

async function compress(file: File): Promise<File> {
  if (typeof CompressionStream === 'undefined' || typeof file.stream !== 'function') return file
  try {
    const packed = file.stream().pipeThrough(new CompressionStream('gzip'))
    const blob = await new Response(packed).blob()
    // A tiny file can grow. Then the original is the better one to send.
    return blob.size < file.size
      ? new File([blob], `${file.name}.gz`, { type: 'application/gzip' })
      : file
  } catch {
    return file
  }
}

/** The files as they will be sent. Throws a Problem when they're too big together. */
export async function pack(files: File[], maxBytes: number | null): Promise<File[]> {
  const packed = await Promise.all(files.map(compress))
  const total = packed.reduce((sum, file) => sum + file.size, 0)
  if (maxBytes !== null && total > maxBytes) {
    const isPacked = packed.some((file) => file.name.endsWith('.gz'))
    throw new Problem(
      'too_large',
      `${files.length === 1 ? 'This file is' : 'These files are'} ${megabytes(total)}${
        isPacked ? ' even after compressing' : ''
      }, and one upload can hold ${megabytes(maxBytes)}. Nothing was sent.`,
      files.length === 1
        ? 'Remove columns or rows you don’t need, then try again.'
        : 'Add the files one at a time, or remove columns you don’t need.',
    )
  }
  return packed
}

const megabytes = (bytes: number) =>
  `${formatNumber(Math.max(0.1, Math.round(bytes / 1024 / 102.4) / 10))} MB`
