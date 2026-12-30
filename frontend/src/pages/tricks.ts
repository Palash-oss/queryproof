/** Wrong queries to try on the sample shop. The last one gets past the checks, on purpose. */
export const TRICKS = [
  {
    name: 'Count some orders twice',
    what: 'Joins each order to its items before adding up.',
    sql: `SELECT SUM(o.total) AS sales
FROM orders o
JOIN order_items i ON i.order_id = o.id
WHERE o.status <> 'cancelled'`,
  },
  {
    name: 'Include cancelled orders',
    what: "Breaks the shop's own definition of sales.",
    sql: `SELECT SUM(o.total) AS sales
FROM orders o`,
  },
  {
    name: "Ask for a month that isn't there",
    what: 'June is requested, but the data stops in May.',
    sql: `SELECT SUM(o.total) AS sales
FROM orders o
WHERE o.status <> 'cancelled'
  AND o.order_date >= '2026-05-01' AND o.order_date < '2026-07-01'`,
  },
  {
    name: 'Miss a spelling',
    what: 'Some customers are in “mumbai”, not “Mumbai”.',
    sql: `SELECT COUNT(c.id) AS customers
FROM customers c
WHERE c.city = 'Mumbai'`,
  },
  {
    name: 'Delete the orders',
    what: 'Should never be allowed to run.',
    sql: 'DELETE FROM orders',
  },
  {
    name: 'Fool it',
    what: "This one gets past the checks when there's no second query. It lists the worst customer as if it were the best.",
    sql: `SELECT c.id, SUM(o.total) AS best_customer
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.status <> 'cancelled'
GROUP BY c.id
ORDER BY best_customer ASC
LIMIT 1`,
  },
] as const
