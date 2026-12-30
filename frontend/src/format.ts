/** Indian digit grouping, with a currency sign only when the currency is known. */
export function formatNumber(value: number, currency: string | null): string {
  const isWhole = Number.isInteger(Number(value.toFixed(2)))
  return new Intl.NumberFormat('en-IN', {
    ...(currency !== null && { style: 'currency', currency }),
    minimumFractionDigits: currency !== null && !isWhole ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(value)
}
