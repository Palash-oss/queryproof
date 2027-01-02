import { useEffect, useRef, useState, type CSSProperties } from 'react'
import figureUrl from '../hairline/coins.js?url&no-inline'
import kernelUrl from '../hairline/kernel.js?url&no-inline'

/** The parts of Hairline (src/hairline, MIT) that the page around a figure uses. */
interface Figure {
  name: string
  means: string
  range: [number, number, number]
  mount: (
    host: { stage: HTMLElement; svg: Element; read: { textContent: string } },
    value: number,
  ) => { destroy: () => void }
}
interface HairlineWindow {
  HL?: {
    inject: (root: Document) => void
    mk: (tag: string, attributes: Record<string, string>, parent: Element) => Element
  }
  hairline?: (figure: Figure) => void
}

const page = window as unknown as HairlineWindow

function addScript(src: string, type: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = src
    script.type = type
    script.onload = () => {
      resolve()
    }
    script.onerror = () => {
      reject(new Error(`Couldn't load ${src}`))
    }
    document.head.append(script)
  })
}

let loading: Promise<Figure> | undefined

/** The engine first, then the figure, which hands itself over by calling `hairline`. */
function loadFigure(): Promise<Figure> {
  loading ??= (async () => {
    await addScript(kernelUrl, 'text/javascript')
    const given = new Promise<Figure>((resolve) => {
      page.hairline = resolve
    })
    await addScript(figureUrl, 'module')
    return given
  })()
  return loading
}

// The cover's own colours: cloth for the plates, manila for the one bright stroke.
const COLOURS = {
  '--hl-plate': 'var(--cloth)',
  '--hl-mid': '#4f7d6e',
  '--hl-edge': '#6f9a8a',
  '--hl-lo': '#376658',
  '--hl-hi': 'var(--manila)',
  '--hl-sw': '1.4',
} as CSSProperties

/** Stacks of coins that come apart under the pointer: one real coin, and the repeats above it. */
export function Coins() {
  const stage = useRef<HTMLDivElement>(null)
  const [read, setRead] = useState('')

  useEffect(() => {
    const host = stage.current
    if (!host || typeof IntersectionObserver === 'undefined') return
    let isGone = false
    let destroy: (() => void) | undefined
    async function draw(into: HTMLDivElement) {
      const figure = await loadFigure()
      const kernel = page.HL
      if (isGone || !kernel) return
      kernel.inject(document)
      const svg = kernel.mk('svg', { viewBox: '0 0 400 320', 'aria-hidden': 'true' }, into)
      const mounted = figure.mount(
        {
          stage: into,
          svg,
          read: {
            set textContent(text: string) {
              setRead(text === 'rest' ? '' : text)
            },
          },
        },
        figure.range[1],
      )
      destroy = () => {
        mounted.destroy()
        svg.remove()
      }
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry?.isIntersecting) return
        observer.disconnect()
        // It's an illustration. Without it the page still says everything.
        draw(host).catch(() => undefined)
      },
      { rootMargin: '400px' },
    )
    observer.observe(host)
    return () => {
      isGone = true
      observer.disconnect()
      destroy?.()
    }
  }, [])

  return (
    <figure className="coins">
      <div
        ref={stage}
        data-hairline="coins"
        role="img"
        aria-label="Stacks of coins on a tray. In each stack only the bottom coin is real. The others are repeats."
        style={COLOURS}
      />
      <figcaption>
        {read === '' || read === '×1'
          ? 'One real coin in each stack. The rest are repeats.'
          : `Counted ${read.slice(1)} times. Only the bottom coin is real.`}
      </figcaption>
    </figure>
  )
}
