"""60 correct queries. Many look suspicious on purpose: a careful query shouldn't be accused."""

# ruff: noqa: B008 - the lookups in lambda defaults are built afresh on every call, as intended.
# mypy: disable-error-code="misc"

from datetime import date

from benchmark.shapes import Correct
from benchmark.truth import (
    Data,
    Row,
    add,
    add_by,
    count_by,
    group,
    index,
    line_value,
    mean,
    top,
)


def _country(d: Data) -> dict[int, str]:
    return {a["id"]: a["iso_country"] for a in d.airports}


def _open_known(d: Data) -> list[Row]:
    return [r for r in d.runways if r["closed"] == 0 and r["length_ft"] is not None]


def _low(value: str | None) -> str:
    return (value or "").strip().lower()


def _customer_country(d: Data) -> dict[str, str]:
    return {c["customer_id"]: c["country"] for c in d.customers}


def _orders_with(d: Data, category: str) -> set[int]:
    wanted = {c["category_id"] for c in d.categories if c["category_name"] == category}
    products = {p["product_id"] for p in d.products if p["category_id"] in wanted}
    return {x["order_id"] for x in d.order_details if x["product_id"] in products}


def _genre_of_track(d: Data) -> dict[int, str]:
    names = {g["genre_id"]: g["name"] for g in d.genres}
    return {t["track_id"]: names[t["genre_id"]] for t in d.tracks}


def _stocked(d: Data) -> list[Row]:
    return [p for p in d.products if p["discontinued"] == 0]


def _rock_buyers(d: Data) -> set[int]:
    genre, buyer = _genre_of_track(d), {i["invoice_id"]: i["customer_id"] for i in d.invoices}
    return {buyer[x["invoice_id"]] for x in d.invoice_lines if genre[x["track_id"]] == "Rock"}


ONLY_READS = [
    Correct(
        name="comment about dropping rows",
        dataset="northwind",
        theme="only_reads",
        asks="How many orders are there?",
        sql="""-- TODO: drop table orders_old; delete the duplicates
/* insert into archive later */
SELECT COUNT(*) AS orders FROM orders""",
        truth=lambda d: len(d.orders),
    ),
    Correct(
        name="surface really called delete",
        dataset="airports",
        theme="only_reads",
        asks="How many runways are there, leaving out those whose surface is marked for deletion?",
        sql="""SELECT COUNT(*) AS n
FROM runways
WHERE surface IS NULL OR surface NOT IN ('Delete', 'Delete duplicate')""",
        truth=lambda d: sum(r["surface"] not in ("Delete", "Delete duplicate") for r in d.runways),
    ),
    Correct(
        name="semicolon at the end of a with",
        dataset="chinook",
        theme="only_reads",
        asks="What was our biggest year for sales?",
        sql="""WITH by_year AS (
    SELECT EXTRACT(YEAR FROM invoice_date) AS yr, SUM(total) AS sales
    FROM invoices
    GROUP BY 1
)
SELECT yr, sales FROM by_year ORDER BY sales DESC LIMIT 1;
""",
        truth=lambda d: int(top(add_by(d.invoices, lambda i: i["invoice_date"][:4], "total"))[0]),
    ),
    Correct(
        name="column named update",
        dataset="northwind",
        theme="only_reads",
        asks="When was the last order?",
        sql="""select max(order_date) as "update", 'a;b' as note from orders""",
        truth=lambda d: max(o["order_date"] for o in d.orders),
    ),
]

COUNTED_TWICE = [
    Correct(
        name="revenue by ship country",
        dataset="northwind",
        theme="counted_twice",
        asks="How much did we sell to each country, after discounts?",
        sql="""SELECT o.ship_country,
       ROUND(SUM(od.unit_price * od.quantity * (1 - od.discount)), 2) AS revenue
FROM orders o
JOIN order_details od ON od.order_id = o.order_id
GROUP BY o.ship_country
ORDER BY revenue DESC""",
        truth=lambda d: add_by(
            d.order_details,
            lambda x, o=index(d.orders, "order_id"): o[x["order_id"]]["ship_country"],
            line_value,
        ),
    ),
    Correct(
        name="orders with beverages",
        dataset="northwind",
        theme="counted_twice",
        asks="How many orders included a beverage?",
        sql="""SELECT COUNT(DISTINCT od.order_id) AS beverage_orders
FROM order_details od
JOIN products p ON p.product_id = od.product_id
JOIN categories c ON c.category_id = p.category_id
WHERE c.category_name = 'Beverages'""",
        truth=lambda d: len(_orders_with(d, "Beverages")),
    ),
    Correct(
        name="freight beside revenue added up first",
        dataset="northwind",
        theme="counted_twice",
        asks="What did we pay in freight for each shipper, and what did those orders bring in?",
        sql="""WITH order_values AS (
    SELECT order_id, SUM(unit_price * quantity * (1 - discount)) AS value
    FROM order_details
    GROUP BY order_id
)
SELECT s.company_name,
       ROUND(SUM(o.freight), 2) AS freight,
       ROUND(SUM(v.value), 2)   AS revenue
FROM orders o
JOIN order_values v ON v.order_id = o.order_id
JOIN shippers s     ON s.shipper_id = o.ship_via
GROUP BY s.company_name""",
        truth=lambda d: add_by(
            d.orders,
            lambda o, s=index(d.shippers, "shipper_id"): s[o["ship_via"]]["company_name"],
            "freight",
        ),
    ),
    Correct(
        name="freight of orders with seafood",
        dataset="northwind",
        theme="counted_twice",
        asks="How much freight did we pay on orders that included seafood?",
        sql="""SELECT SUM(o.freight) AS seafood_order_freight
FROM orders o
WHERE EXISTS (
    SELECT 1
    FROM order_details od
    JOIN products p   ON p.product_id = od.product_id
    JOIN categories c ON c.category_id = p.category_id
    WHERE od.order_id = o.order_id AND c.category_name = 'Seafood'
)""",
        truth=lambda d: add(
            [o for o in d.orders if o["order_id"] in _orders_with(d, "Seafood")], "freight"
        ),
    ),
    Correct(
        name="sales by support rep",
        dataset="chinook",
        theme="counted_twice",
        asks="How much has each support rep's customers spent?",
        sql="""SELECT e.first_name, e.last_name, SUM(i.total) AS sales
FROM invoices i
JOIN customers c ON c.customer_id = i.customer_id
JOIN employees e ON e.employee_id = c.support_rep_id
GROUP BY e.employee_id, e.first_name, e.last_name
ORDER BY sales DESC""",
        truth=lambda d: add_by(
            d.invoices,
            lambda i, c=index(d.customers, "customer_id"), e=index(d.employees, "employee_id"): e[
                c[i["customer_id"]]["support_rep_id"]
            ]["last_name"],
            "total",
        ),
    ),
    Correct(
        name="genre revenue from the lines",
        dataset="chinook",
        theme="counted_twice",
        asks="Which genres earn the most?",
        sql="""select g.name, sum(il.unit_price * il.quantity) as revenue
from invoice_lines il
join tracks t on t.track_id = il.track_id
join genres g on g.genre_id = t.genre_id
group by g.name
order by revenue desc""",
        truth=lambda d: add_by(
            d.invoice_lines, lambda x, g=_genre_of_track(d): g[x["track_id"]], "unit_price"
        ),
    ),
    Correct(
        name="height of airports with a lit runway",
        dataset="airports",
        theme="counted_twice",
        asks="Average elevation, where known, of airports with a lit runway?",
        sql="""SELECT AVG(elevation_ft) AS avg_elevation
FROM airports
WHERE elevation_ft IS NOT NULL
  AND id IN (SELECT airport_ref FROM runways WHERE lighted = 1)""",
        truth=lambda d: mean(
            a["elevation_ft"]
            for a in d.airports
            if a["elevation_ft"] is not None
            and a["id"] in {r["airport_ref"] for r in d.runways if r["lighted"] == 1}
        ),
    ),
    Correct(
        name="open runway feet by country",
        dataset="airports",
        theme="counted_twice",
        asks="How many feet of open runway are there in each country?",
        sql="""SELECT a.iso_country, SUM(r.length_ft) AS feet
FROM runways r
INNER JOIN airports a ON a.id = r.airport_ref
WHERE r.closed = 0 AND r.length_ft IS NOT NULL
GROUP BY a.iso_country
ORDER BY feet DESC""",
        truth=lambda d: add_by(
            _open_known(d), lambda r, c=_country(d): c[r["airport_ref"]], "length_ft"
        ),
    ),
    Correct(
        name="freight on each customer's latest order",
        dataset="northwind",
        theme="counted_twice",
        asks="Adding up only the latest order from each customer, what was the freight?",
        sql="""WITH ranked AS (
    SELECT freight,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date DESC, order_id DESC) AS n
    FROM orders
)
SELECT SUM(freight) AS latest_freight FROM ranked WHERE n = 1""",
        truth=lambda d: sum(
            max(rows, key=lambda o: (o["order_date"], o["order_id"]))["freight"]
            for rows in group(d.orders, "customer_id").values()
        ),
    ),
    Correct(
        name="runways and frequencies side by side",
        dataset="airports",
        theme="counted_twice",
        asks="How many runways and how many radio frequencies are listed?",
        sql="""SELECT (SELECT COUNT(*) FROM runways)     AS runways,
       (SELECT COUNT(*) FROM frequencies) AS frequencies""",
        truth=lambda d: len(d.frequencies),
    ),
    Correct(
        name="customers who bought rock",
        dataset="chinook",
        theme="counted_twice",
        asks="How many customers have bought at least one rock track?",
        sql="""SELECT COUNT(DISTINCT i.customer_id) AS rock_customers
FROM invoices i
JOIN invoice_lines il ON il.invoice_id = i.invoice_id
JOIN tracks t ON t.track_id = il.track_id
JOIN genres g ON g.genre_id = t.genre_id
WHERE g.name = 'Rock'""",
        truth=lambda d: len(_rock_buyers(d)),
    ),
    Correct(
        name="largest invoice by country with lines joined",
        dataset="chinook",
        theme="counted_twice",
        asks="What is the largest invoice in each country?",
        sql="""SELECT i.billing_country, MAX(i.total) AS largest_invoice
FROM invoices i
JOIN invoice_lines il ON il.invoice_id = i.invoice_id
GROUP BY i.billing_country""",
        truth=lambda d: {
            country: max(i["total"] for i in rows)
            for country, rows in group(d.invoices, "billing_country").items()
        },
    ),
]

LEFT_OUT = [
    Correct(
        name="tracks per playlist with the empty ones",
        dataset="chinook",
        theme="left_out",
        asks="How many tracks does a playlist have on average, empty ones included?",
        sql="""SELECT AVG(n) AS avg_tracks
FROM (
    SELECT p.playlist_id, COUNT(pt.track_id) AS n
    FROM playlists p
    LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.playlist_id
    GROUP BY p.playlist_id
) t""",
        truth=lambda d: len(d.playlist_tracks) / len(d.playlists),
    ),
    Correct(
        name="customers who never ordered",
        dataset="northwind",
        theme="left_out",
        asks="Which customers have never placed an order?",
        sql="""SELECT c.customer_id, c.company_name
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.customer_id
WHERE o.order_id IS NULL""",
        truth=lambda d: {
            c["customer_id"].strip()
            for c in d.customers
            if c["customer_id"] not in {o["customer_id"] for o in d.orders}
        },
    ),
    Correct(
        name="height only where a runway is listed",
        dataset="airports",
        theme="left_out",
        asks="For airports with a runway listed and a known height, what's their average height?",
        sql="""SELECT AVG(a.elevation_ft) AS avg_elevation_ft
FROM airports a
JOIN (SELECT DISTINCT airport_ref FROM runways) has_runway
  ON has_runway.airport_ref = a.id
WHERE a.elevation_ft IS NOT NULL""",
        truth=lambda d: mean(
            a["elevation_ft"]
            for a in d.airports
            if a["elevation_ft"] is not None and a["id"] in {r["airport_ref"] for r in d.runways}
        ),
    ),
    Correct(
        name="everyone and their manager",
        dataset="chinook",
        theme="left_out",
        asks="Who does each employee report to?",
        sql="""SELECT e.first_name || ' ' || e.last_name AS employee,
       COALESCE(m.first_name || ' ' || m.last_name, 'nobody') AS manager
FROM employees e
LEFT JOIN employees m ON m.employee_id = e.reports_to
ORDER BY e.employee_id""",
        truth=lambda d: {f"{e['first_name']} {e['last_name']}" for e in d.employees},
    ),
    Correct(
        name="artists with no album",
        dataset="chinook",
        theme="left_out",
        asks="How many artists have no album in the catalogue?",
        sql="""select count(*) as artists_without_albums
from artists a
where not exists (select 1 from albums b where b.artist_id = a.artist_id)""",
        truth=lambda d: len(d.artists) - len({a["artist_id"] for a in d.albums}),
    ),
    Correct(
        name="airports with scheduled flights by country",
        dataset="airports",
        theme="left_out",
        asks="How many airports with scheduled flights does each country have?",
        sql="""SELECT c.name, COUNT(a.id) AS airports
FROM countries c
LEFT JOIN airports a ON a.iso_country = c.code AND a.scheduled_service = 'yes'
GROUP BY c.name
ORDER BY airports DESC""",
        truth=lambda d: count_by(
            [a for a in d.airports if a["scheduled_service"] == "yes"],
            lambda a, c=index(d.countries, "code"): c[a["iso_country"]]["name"],
        ),
    ),
    Correct(
        name="freight by customer country",
        dataset="northwind",
        theme="left_out",
        asks="What is total freight by customer country?",
        sql="""SELECT c.country, ROUND(SUM(o.freight), 2) AS freight
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
GROUP BY c.country""",
        truth=lambda d: add_by(
            d.orders, lambda o, c=_customer_country(d): c[o["customer_id"]], "freight"
        ),
    ),
    Correct(
        name="number of customers without orders",
        dataset="northwind",
        theme="left_out",
        asks="How many customers haven't ordered anything?",
        sql="""SELECT COUNT(*) AS never_ordered
FROM customers
WHERE customer_id NOT IN (SELECT customer_id FROM orders WHERE customer_id IS NOT NULL)""",
        truth=lambda d: len(
            {c["customer_id"] for c in d.customers} - {o["customer_id"] for o in d.orders}
        ),
    ),
    Correct(
        name="playlists that have tracks",
        dataset="chinook",
        theme="left_out",
        asks="Of the playlists that have any tracks, which has the fewest?",
        sql="""SELECT p.name, COUNT(*) AS tracks
FROM playlists p
JOIN playlist_tracks pt USING (playlist_id)
GROUP BY p.playlist_id, p.name
HAVING COUNT(*) BETWEEN 10 AND 50
ORDER BY tracks""",
        truth=lambda d: {
            index(d.playlists, "playlist_id")[playlist]["name"]: n
            for playlist, n in count_by(d.playlist_tracks, "playlist_id").items()
            if 10 <= n <= 50
        },
    ),
    Correct(
        name="runway feet at large airports",
        dataset="airports",
        theme="left_out",
        asks="How many feet of open runway do the large airports have?",
        sql="""SELECT SUM(r.length_ft) AS feet
FROM runways r
JOIN airports a ON a.id = r.airport_ref
WHERE a.type = 'large_airport'
  AND r.closed = 0
  AND r.length_ft IS NOT NULL""",
        truth=lambda d: add(
            [
                r
                for r in _open_known(d)
                if index(d.airports, "id")[r["airport_ref"]]["type"] == "large_airport"
            ],
            "length_ft",
        ),
    ),
]

BLANKS = [
    Correct(
        name="average known height by country",
        dataset="airports",
        theme="blanks",
        asks="Where the elevation is known, what is the average for each country?",
        sql="""SELECT iso_country, AVG(elevation_ft) AS avg_elevation, COUNT(*) AS airports_measured
FROM airports
WHERE elevation_ft IS NOT NULL
GROUP BY iso_country""",
        truth=lambda d: {
            country: mean(a["elevation_ft"] for a in rows)
            for country, rows in group(
                [a for a in d.airports if a["elevation_ft"] is not None], "iso_country"
            ).items()
        },
    ),
    Correct(
        name="private customers",
        dataset="chinook",
        theme="blanks",
        asks="How many customers have no company?",
        sql="SELECT COUNT(*) FROM customers WHERE company IS NULL",
        truth=lambda d: sum(c["company"] is None for c in d.customers),
    ),
    Correct(
        name="days to ship for shipped orders",
        dataset="northwind",
        theme="blanks",
        asks="For orders that have shipped, how many days did it take on average?",
        sql="""SELECT AVG(shipped_date - order_date) AS avg_days
FROM orders
WHERE shipped_date IS NOT NULL""",
        truth=lambda d: mean(
            (date.fromisoformat(o["shipped_date"]) - date.fromisoformat(o["order_date"])).days
            for o in d.orders
            if o["shipped_date"]
        ),
    ),
    Correct(
        name="orders outside sp with blanks kept",
        dataset="northwind",
        theme="blanks",
        asks="How many orders shipped somewhere other than the SP region?",
        sql="SELECT COUNT(*) FROM orders WHERE ship_region IS DISTINCT FROM 'SP'",
        truth=lambda d: sum(o["ship_region"] != "SP" for o in d.orders),
    ),
    Correct(
        name="average runway length where known",
        dataset="airports",
        theme="blanks",
        asks="What's the average length of open runways whose length is recorded?",
        sql="""select round(avg(length_ft)) as avg_length
from runways
where closed = 0 and length_ft is not null""",
        truth=lambda d: round(mean(r["length_ft"] for r in _open_known(d))),
    ),
    Correct(
        name="tracks missing a composer",
        dataset="chinook",
        theme="blanks",
        asks="How many tracks have no composer listed?",
        sql="""SELECT COUNT(*) AS all_tracks,
       COUNT(composer) AS with_composer,
       COUNT(*) - COUNT(composer) AS missing
FROM tracks""",
        truth=lambda d: sum(t["composer"] is None for t in d.tracks),
    ),
    Correct(
        name="freight waiting to ship",
        dataset="northwind",
        theme="blanks",
        asks="How much freight is on orders that haven't shipped?",
        sql="SELECT SUM(freight) AS freight_not_shipped FROM orders WHERE shipped_date IS NULL",
        truth=lambda d: add([o for o in d.orders if o["shipped_date"] is None], "freight"),
    ),
]


def _between(rows: list[Row], column: str, start: str, end: str) -> list[Row]:
    return [row for row in rows if start <= row[column] <= end]


DATES = [
    Correct(
        name="orders by month in 1997",
        dataset="northwind",
        theme="dates",
        asks="How many orders did we get each month in 1997?",
        sql="""SELECT strftime(order_date, '%Y-%m') AS month, COUNT(*) AS orders
FROM orders
WHERE order_date >= '1997-01-01' AND order_date < '1998-01-01'
GROUP BY month
ORDER BY month""",
        truth=lambda d: count_by(
            _between(d.orders, "order_date", "1997-01-01", "1997-12-31"),
            lambda o: o["order_date"][:7],
        ),
    ),
    Correct(
        name="freight in 1997",
        dataset="northwind",
        theme="dates",
        asks="What was total freight in 1997?",
        sql="""SELECT SUM(freight)
FROM orders
WHERE order_date BETWEEN '1997-01-01' AND '1997-12-31'""",
        truth=lambda d: add(
            _between(d.orders, "order_date", "1997-01-01", "1997-12-31"), "freight"
        ),
    ),
    Correct(
        name="sales in 2023",
        dataset="chinook",
        theme="dates",
        asks="What were sales in 2023?",
        sql="select sum(total) as sales from invoices where year(invoice_date) = 2023",
        truth=lambda d: add(
            _between(d.invoices, "invoice_date", "2023-01-01", "2023-12-31"), "total"
        ),
    ),
    Correct(
        name="first quarter of 2024",
        dataset="chinook",
        theme="dates",
        asks="How many invoices were there in the first quarter of 2024?",
        sql="""SELECT COUNT(*) AS q1_invoices
FROM invoices
WHERE date_trunc('quarter', invoice_date) = DATE '2024-01-01'""",
        truth=lambda d: len(_between(d.invoices, "invoice_date", "2024-01-01", "2024-03-31")),
    ),
    Correct(
        name="sales in 2025",
        dataset="chinook",
        theme="dates",
        asks="What were total sales in 2025?",
        sql="""SELECT ROUND(SUM(total), 2) AS total_sales_2025
FROM invoices
WHERE invoice_date >= DATE '2025-01-01'
  AND invoice_date <  DATE '2026-01-01'""",
        truth=lambda d: add(
            _between(d.invoices, "invoice_date", "2025-01-01", "2025-12-31"), "total"
        ),
    ),
    Correct(
        name="sales every year",
        dataset="chinook",
        theme="dates",
        asks="What are sales for each year?",
        sql="""SELECT EXTRACT(year FROM invoice_date) AS year, SUM(total) AS sales
FROM invoices
GROUP BY year
ORDER BY year""",
        truth=lambda d: add_by(d.invoices, lambda i: i["invoice_date"][:4], "total"),
    ),
    Correct(
        name="last 30 days of the data",
        dataset="northwind",
        theme="dates",
        asks="How many orders came in during the last 30 days that we have data for?",
        sql="""SELECT COUNT(*) AS orders
FROM orders
WHERE order_date > (SELECT MAX(order_date) FROM orders) - INTERVAL 30 DAY""",
        truth=lambda d: len(_between(d.orders, "order_date", "1998-04-07", "1998-05-06")),
    ),
]

SPELLING = [
    Correct(
        name="grass in any capitals",
        dataset="airports",
        theme="spelling",
        asks="How many grass runways are there?",
        sql="SELECT COUNT(*) AS grass FROM runways WHERE LOWER(surface) = 'grass'",
        truth=lambda d: sum(_low(r["surface"]) == "grass" for r in d.runways),
    ),
    Correct(
        name="sweden trimmed",
        dataset="northwind",
        theme="spelling",
        asks="How many products come from Swedish suppliers?",
        sql="""SELECT COUNT(*) AS swedish_products
FROM products p
JOIN suppliers s ON s.supplier_id = p.supplier_id
WHERE TRIM(s.country) = 'Sweden'""",
        truth=lambda d: sum(
            index(d.suppliers, "supplier_id")[p["supplier_id"]]["country"].strip() == "Sweden"
            for p in d.products
        ),
    ),
    Correct(
        name="frequency types tidied",
        dataset="airports",
        theme="spelling",
        asks="What are the most common kinds of frequency?",
        sql="""SELECT UPPER(TRIM(type)) AS kind, COUNT(*) AS n
FROM frequencies
GROUP BY UPPER(TRIM(type))
ORDER BY n DESC""",
        truth=lambda d: count_by(d.frequencies, lambda f: _low(f["type"])),
    ),
    Correct(
        name="customers in the usa",
        dataset="chinook",
        theme="spelling",
        asks="How many customers are in the USA?",
        sql="SELECT COUNT(*) FROM customers WHERE country = 'USA'",
        truth=lambda d: sum(c["country"] == "USA" for c in d.customers),
    ),
    Correct(
        name="every kind of asphalt",
        dataset="airports",
        theme="spelling",
        asks="How many runways have a surface starting ASP, in any capitals?",
        sql="SELECT COUNT(*) AS asphalt FROM runways WHERE surface ILIKE 'asp%'",
        truth=lambda d: sum(_low(r["surface"]).startswith("asp") for r in d.runways),
    ),
    Correct(
        name="freight to north america",
        dataset="northwind",
        theme="spelling",
        asks="What did freight to the USA and Canada come to?",
        sql="""SELECT ship_country, SUM(freight) AS freight
FROM orders
WHERE ship_country IN ('USA', 'Canada')
GROUP BY ship_country""",
        truth=lambda d: add_by(
            [o for o in d.orders if o["ship_country"] in ("USA", "Canada")],
            "ship_country",
            "freight",
        ),
    ),
    Correct(
        name="tracks per genre",
        dataset="chinook",
        theme="spelling",
        asks="How many tracks are there in each genre?",
        sql="""SELECT g.name AS genre, COUNT(t.track_id) AS tracks
FROM genres g
LEFT JOIN tracks t ON t.genre_id = g.genre_id
GROUP BY g.name
ORDER BY tracks DESC, genre""",
        truth=lambda d: count_by(d.tracks, lambda t, g=_genre_of_track(d): g[t["track_id"]]),
    ),
]

DEFINITION = [
    Correct(
        name="stock by the definition",
        dataset="northwind",
        theme="definition",
        asks="What's our total stock?",
        sql="SELECT SUM(units_in_stock) AS stock FROM products WHERE discontinued = 0",
        truth=lambda d: add(_stocked(d), "units_in_stock"),
    ),
    Correct(
        name="list price by category",
        dataset="northwind",
        theme="definition",
        asks="What's the average list price in each category?",
        sql="""SELECT c.category_name, ROUND(AVG(p.unit_price), 2) AS avg_list_price
FROM categories c
JOIN products p ON p.category_id = c.category_id
WHERE p.discontinued = 0
GROUP BY c.category_name""",
        truth=lambda d: {
            index(d.categories, "category_id")[category]["category_name"]: mean(
                p["unit_price"] for p in rows
            )
            for category, rows in group(_stocked(d), "category_id").items()
        },
    ),
    Correct(
        name="average song in minutes",
        dataset="chinook",
        theme="definition",
        asks="How many minutes is the average song?",
        sql="""SELECT AVG(milliseconds) / 60000 AS minutes
FROM tracks
WHERE unit_price < 1""",
        truth=lambda d: mean(t["milliseconds"] for t in d.tracks if t["unit_price"] < 1) / 60000,
    ),
    Correct(
        name="runway length of finland",
        dataset="airports",
        theme="definition",
        asks="What is the total runway length in Finland?",
        sql="""SELECT SUM(r.length_ft) AS total_runway_length_ft
FROM runways r
JOIN airports a ON r.airport_ref = a.id
WHERE a.iso_country = 'FI' AND r.closed = 0""",
        truth=lambda d: add(
            [r for r in _open_known(d) if _country(d)[r["airport_ref"]] == "FI"], "length_ft"
        ),
    ),
    Correct(
        name="stock with the rule turned round",
        dataset="northwind",
        theme="definition",
        asks="How much stock do we have in each category?",
        sql="""SELECT category_id, SUM(units_in_stock) AS stock
FROM products
WHERE NOT discontinued = 1
GROUP BY category_id
ORDER BY category_id""",
        truth=lambda d: add_by(_stocked(d), "category_id", "units_in_stock"),
    ),
    Correct(
        name="stock with a case",
        dataset="northwind",
        theme="definition",
        asks="What's our total stock?",
        sql="""SELECT SUM(CASE WHEN discontinued = 0 THEN units_in_stock ELSE 0 END) AS stock
FROM products""",
        truth=lambda d: add(_stocked(d), "units_in_stock"),
    ),
    Correct(
        name="stock value at list price",
        dataset="northwind",
        theme="definition",
        asks="What is our stock worth at list price?",
        sql="""with current_products as (
  select units_in_stock, unit_price from products where discontinued = 0
)
select sum(units_in_stock * unit_price) as stock_value from current_products""",
        truth=lambda d: add(_stocked(d), lambda p: p["units_in_stock"] * p["unit_price"]),
    ),
]


def _spent(d: Data) -> dict[str, float]:
    names = {c["customer_id"]: c["last_name"] for c in d.customers}
    return add_by(d.invoices, lambda i: names[i["customer_id"]], "total")


HAS_ANSWER = [
    Correct(
        name="a true zero",
        dataset="chinook",
        theme="has_answer",
        asks="How many invoices were for more than 30?",
        sql="SELECT COUNT(*) AS big_invoices FROM invoices WHERE total > 30",
        truth=lambda d: sum(i["total"] > 30 for i in d.invoices),
    ),
    Correct(
        name="a rightly empty list",
        dataset="northwind",
        theme="has_answer",
        asks="Are there any orders with nothing on them?",
        sql="""SELECT o.order_id
FROM orders o
LEFT JOIN order_details od ON od.order_id = o.order_id
WHERE od.order_id IS NULL""",
        truth=lambda d: (
            {o["order_id"] for o in d.orders} - {x["order_id"] for x in d.order_details}
        ),
    ),
    Correct(
        name="who runs the company",
        dataset="chinook",
        theme="has_answer",
        asks="Who is the general manager?",
        sql="SELECT first_name, last_name FROM employees WHERE title = 'General Manager'",
        truth=lambda d: {
            f"{e['first_name']} {e['last_name']}"
            for e in d.employees
            if e["title"] == "General Manager"
        },
    ),
    Correct(
        name="top customer",
        dataset="chinook",
        theme="has_answer",
        asks="Which customer has spent the most?",
        sql="""SELECT c.first_name, c.last_name, SUM(i.total) AS spent
FROM customers c
JOIN invoices i ON i.customer_id = c.customer_id
GROUP BY c.customer_id, c.first_name, c.last_name
ORDER BY spent DESC
LIMIT 1""",
        truth=lambda d: top(_spent(d))[0],
    ),
]

ORDINARY = [
    Correct(
        name="revenue after discounts",
        dataset="northwind",
        theme=None,
        asks="What is our total revenue?",
        sql="""SELECT ROUND(SUM(unit_price * quantity * (1 - discount)), 2) AS revenue
FROM order_details""",
        truth=lambda d: add(d.order_details, line_value),
    ),
    Correct(
        name="best selling product by units",
        dataset="northwind",
        theme=None,
        asks="Which product have we sold the most units of?",
        sql="""SELECT p.product_name, SUM(od.quantity) AS units
FROM order_details od
JOIN products p ON p.product_id = od.product_id
GROUP BY p.product_name
ORDER BY units DESC
LIMIT 1""",
        truth=lambda d: index(d.products, "product_id")[
            top(add_by(d.order_details, "product_id", "quantity"))[0]
        ]["product_name"],
    ),
]

CORRECT = [
    *ONLY_READS,
    *COUNTED_TWICE,
    *LEFT_OUT,
    *BLANKS,
    *DATES,
    *SPELLING,
    *DEFINITION,
    *HAS_ANSWER,
    *ORDINARY,
]
