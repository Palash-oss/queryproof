import { describe, expect, it, vi } from 'vitest'
import { Problem } from './api'
import { pack, whyNotCsv } from './upload'

/** jsdom's File has no stream(), so this adds the one a browser would have. */
const streamable = (text: string, name: string) =>
  Object.assign(new File([text], name), { stream: () => new Response(text).body })

describe('getting files ready to send', () => {
  it('compresses a file and adds .gz to its name', async () => {
    const text = 'city,amount\n' + 'Pune,100\n'.repeat(500)
    const [sent] = await pack([streamable(text, 'sales.csv')], null)
    expect(sent?.name).toBe('sales.csv.gz')
    expect(sent?.size).toBeLessThan(text.length / 10)
    const packed = new Response(await sent?.arrayBuffer()).body
    const unpacked = packed?.pipeThrough(new DecompressionStream('gzip'))
    expect(await new Response(unpacked).text()).toBe(text)
  })

  it('sends the file as it is when the browser cannot compress', async () => {
    vi.stubGlobal('CompressionStream', undefined)
    const file = new File(['a,b\n1,2'], 'small.csv')
    expect(await pack([file], 1000)).toEqual([file])
  })

  it('explains what is too big before anything is sent', async () => {
    vi.stubGlobal('CompressionStream', undefined)
    const big = new File(['x'.repeat(3 * 1024 * 1024)], 'big.csv')
    const failed = await pack([big, big], 4 * 1024 * 1024).catch((error: unknown) => error)
    expect(failed).toBeInstanceOf(Problem)
    expect((failed as Problem).message).toBe(
      'These files are 6 MB, and one upload can hold 4 MB. Nothing was sent.',
    )
    expect((failed as Problem).fix).toMatch(/one at a time/)
  })

  it('turns away other kinds of file', () => {
    expect(whyNotCsv(new File([''], 'sales.xlsx'))?.text).toBe("sales.xlsx isn't a CSV file.")
    expect(whyNotCsv(new File([''], 'sales.csv'))).toBeNull()
  })
})
