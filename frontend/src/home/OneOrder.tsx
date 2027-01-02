import { useEffect, useRef, useState } from 'react'
import { formatNumber, LABEL_WORDS } from '../format'
import { StampMark } from '../paper/Stamp'
import {
  EXAMPLE,
  EXAMPLE_ANSWER,
  findRepeatedOrder,
  inWords,
  wholeShop,
  type RepeatedOrder,
  type WholeShop,
} from './example'

const STEP_MS = 2600
const LAST = 4

const wantsStill = () =>
  typeof IntersectionObserver === 'undefined' ||
  matchMedia('(prefers-reduced-motion: reduce)').matches

const SHOP = wholeShop(EXAMPLE_ANSWER)
const ORDER = findRepeatedOrder(EXAMPLE.counted_twice)

/** The home page's demonstration. Every value in it comes from a real run on the sample shop. */
export function OneOrder() {
  return SHOP && ORDER && <Steps order={ORDER} shop={SHOP} />
}

function Steps({ order, shop }: { order: RepeatedOrder; shop: WholeShop }) {
  const [isStill] = useState(wantsStill)
  const [step, setStep] = useState(isStill ? LAST : 0)
  const [playing, setPlaying] = useState(!isStill)
  const [inView, setInView] = useState(false)
  const box = useRef<HTMLElement>(null)

  useEffect(() => {
    if (isStill || !box.current) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        setInView(entry?.isIntersecting ?? false)
      },
      { threshold: 0.45 },
    )
    observer.observe(box.current)
    return () => {
      observer.disconnect()
    }
  }, [isStill])

  useEffect(() => {
    if (!playing || !inView) return
    const timer = setTimeout(() => {
      if (step + 1 >= LAST) setPlaying(false)
      setStep(Math.min(step + 1, LAST))
    }, STEP_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [playing, inView, step])

  function go(to: number) {
    setPlaying(false)
    setStep(Math.max(0, Math.min(LAST, to)))
  }

  const times = order.items.length
  const money = (n: number) => formatNumber(n, 'INR')
  const added = money(order.total * times)
  const captions = [
    ['One order', `Order ${order.id} is worth ${money(order.total)}. Adding it up is easy.`],
    [
      `It has ${inWords(times)} items`,
      `Join each order to its items and the order is written ${inWords(times)} times.`,
    ],
    [
      'Now add up the totals',
      `The same order is added ${inWords(times)} times, which is ${money(order.total * (times - 1))} too much.`,
    ],
    ['Across the whole shop', `${shop.finding} The query still runs without an error.`],
    ['QueryProof catches it', shop.reason],
  ] as const
  const caption = captions[step] ?? captions[0]
  const isShop = step >= 3

  return (
    <section className="sheet demo" aria-labelledby="one-order" ref={box} data-step={step}>
      <div className="demo-head">
        <h2 id="one-order">Watch one order become {inWords(times)}</h2>
        <p className="demo-from">Rows from the sample shop</p>
      </div>
      <div className="demo-caption" aria-live={playing ? 'off' : 'polite'}>
        <p>
          <strong>{caption[0]}.</strong> {caption[1]}
        </p>
      </div>
      <table className="demo-rows">
        <thead>
          <tr>
            <th scope="col">Order</th>
            <th scope="col">Item</th>
            <th scope="col">Order total</th>
          </tr>
        </thead>
        <tbody>
          {order.items.map((item, i) => {
            const isThere = i === 0 || step >= 1
            return (
              <tr
                key={i}
                className={i === 0 ? 'original' : isThere ? 'copy' : 'copy waiting'}
                aria-hidden={!isThere}
              >
                <td>{order.id}</td>
                <td>{step >= 1 ? item : ''}</td>
                <td>{money(order.total)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <div className={step >= 1 ? 'demo-bracket shown' : 'demo-bracket'} aria-hidden="true">
        <span>×{times}</span>
      </div>
      <div className="demo-sum">
        <p className="demo-label">{isShop ? 'Every order added up' : 'Added up'}</p>
        <div className="demo-numbers">
          {isShop ? (
            <p className={step === LAST ? 'demo-wrong struck' : 'demo-wrong'} key="shop">
              {step === LAST ? (
                <>
                  <span className="hidden">Wrong:</span> <s>{shop.wrong}</s>
                </>
              ) : (
                shop.wrong
              )}
              {step === LAST && (
                <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
                  <path d="M0 25C22 18 45 25 62 18S88 20 100 13" />
                </svg>
              )}
            </p>
          ) : (
            <p className="demo-wrong" key={step === 2 ? 'three' : 'one'}>
              {step === 2 ? added : money(order.total)}
              {step === 2 && (
                <small>
                  {order.items.map(() => formatNumber(order.total)).join(' + ')}
                </small>
              )}
            </p>
          )}
          {step === LAST && (
            <p className="demo-right">
              <span className="hidden">Right:</span> {shop.right}
            </p>
          )}
        </div>
        {step === LAST && shop.label !== null && (
          <StampMark label={shop.label} words={LABEL_WORDS[shop.label]} />
        )}
      </div>
      <div className="demo-controls">
        <button
          type="button"
          className="button quiet"
          onClick={() => {
            if (playing) setPlaying(false)
            else {
              if (step === LAST) setStep(0)
              setPlaying(true)
              setInView(true)
            }
          }}
        >
          {playing ? 'Pause' : step === LAST ? 'Play again' : 'Play'}
        </button>
        <ol aria-label="Steps">
          {captions.map(([title], i) => (
            <li key={title}>
              <button
                type="button"
                aria-label={`Step ${String(i + 1)}: ${title}`}
                aria-current={i === step ? 'step' : undefined}
                className={i <= step ? 'done' : undefined}
                onClick={() => {
                  go(i)
                }}
              >
                {i + 1}
              </button>
            </li>
          ))}
        </ol>
        <button
          type="button"
          className="button quiet"
          disabled={step === LAST}
          onClick={() => {
            go(step + 1)
          }}
        >
          Next
        </button>
      </div>
    </section>
  )
}
