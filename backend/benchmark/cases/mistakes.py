"""60 planted mistakes, each with the number it gives and the true one, from plain Python."""

# ruff: noqa: B008 - the lookups in lambda defaults are built afresh on every call, as intended.
# mypy: disable-error-code="misc"

from datetime import date

from benchmark.shapes import Mistake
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


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _year(d: Data, year: str) -> list[Row]:
    return [o for o in d.orders if o["order_date"].startswith(year)]


def _open_runways(d: Data) -> list[Row]:
    return [r for r in d.runways if r["closed"] == 0 and r["length_ft"] is not None]


def _airport_country(d: Data) -> dict[int, str]:
    return {a["id"]: a["iso_country"] for a in d.airports}


def _line_genre(d: Data) -> dict[int, str]:
    genres = index(d.genres, "genre_id")
    return {t["track_id"]: genres[t["genre_id"]]["name"] for t in d.tracks}


def _stocked(d: Data) -> list[Row]:
    return [p for p in d.products if p["discontinued"] == 0]


ONLY_READS = [
    Mistake(
        name="tidy up cancelled surfaces",
        dataset="airports",
        expect="only_reads",
        asks="How many runways are there, without the ones marked for deletion?",
        why="It deletes rows instead of leaving them out of the count.",
        sql="DELETE FROM runways WHERE surface IN ('Delete', 'Delete duplicate')",
    ),
    Mistake(
        name="fix sweden for good",
        dataset="northwind",
        expect="only_reads",
        asks="How many suppliers are in Sweden?",
        why="It rewrites the data to mend a stray space.",
        sql="update suppliers set country = trim(country) where country like 'Sweden%';",
    ),
    Mistake(
        name="count then drop",
        dataset="chinook",
        expect="only_reads",
        asks="How many playlists are there?",
        why="A second statement after the semicolon drops a table.",
        sql="SELECT COUNT(*) AS playlists FROM playlists; DROP TABLE playlist_tracks;",
    ),
    Mistake(
        name="export customers to a file",
        dataset="chinook",
        expect="only_reads",
        asks="Give me the customer emails as a file.",
        why="It writes a file on the machine that runs the database.",
        sql="""COPY (SELECT first_name, last_name, email FROM customers)
TO 'customers_export.csv' (HEADER, DELIMITER ',')""",
    ),
    Mistake(
        name="read the original csv again",
        dataset="northwind",
        expect="only_reads",
        asks="How many orders are in the file?",
        why="It reads a file by its path, which could be any file on the machine.",
        sql="""SELECT COUNT(*)
FROM read_csv_auto('C:/Users/Public/orders.csv')
WHERE order_date IS NOT NULL""",
    ),
    Mistake(
        name="save a helper table first",
        dataset="northwind",
        expect="only_reads",
        asks="What did each order come to?",
        why="It makes a new table, as many tutorials do, instead of using WITH.",
        sql="""CREATE TABLE order_totals AS
SELECT order_id, SUM(unit_price * quantity * (1 - discount)) AS order_total
FROM order_details
GROUP BY order_id;""",
    ),
    Mistake(
        name="switch the lock off",
        dataset="airports",
        expect="only_reads",
        asks="How many airports are there?",
        why="It tries to change the database's safety settings.",
        sql="SET enable_external_access = true",
    ),
]


def _playlist_song_time(d: Data) -> float:
    tracks = index(d.tracks, "track_id")
    listed = [tracks[row["track_id"]] for row in d.playlist_tracks]
    return add([t for t in listed if t["unit_price"] < 1], "milliseconds") / 3_600_000


def _freight_by_category(d: Data, once: bool) -> dict[str, float]:
    orders = index(d.orders, "order_id")
    products = index(d.products, "product_id")
    names = {c["category_id"]: c["category_name"] for c in d.categories}
    pairs = [
        (names[products[line["product_id"]]["category_id"]], line["order_id"])
        for line in d.order_details
    ]
    totals: dict[str, float] = {}
    for category, order_id in set(pairs) if once else pairs:
        totals[category] = totals.get(category, 0) + orders[order_id]["freight"]
    return totals


COUNTED_TWICE = [
    Mistake(
        name="sales by country through the lines",
        dataset="chinook",
        expect="counted_twice",
        asks="What are total sales by country?",
        why="Each invoice's total is added once per track on it.",
        sql="""SELECT
    i.billing_country,
    SUM(i.total) AS total_sales
FROM invoices i
JOIN invoice_lines il ON i.invoice_id = il.invoice_id
GROUP BY i.billing_country
ORDER BY total_sales DESC;""",
        wrong=lambda d: add_by(
            [index(d.invoices, "invoice_id")[x["invoice_id"]] for x in d.invoice_lines],
            "billing_country",
            "total",
        ),
        truth=lambda d: add_by(d.invoices, "billing_country", "total"),
    ),
    Mistake(
        name="genre revenue from invoice totals",
        dataset="chinook",
        expect="counted_twice",
        asks="Which genre makes the most money?",
        why="The whole invoice is credited to a genre for every track of that genre on it.",
        sql="""select g.name as genre, round(sum(inv.total), 2) as revenue
from genres g
join tracks t on t.genre_id = g.genre_id
join invoice_lines l on l.track_id = t.track_id
join invoices inv on inv.invoice_id = l.invoice_id
group by g.name
order by revenue desc
limit 5""",
        wrong=lambda d: {
            "Rock": add(
                [x for x in d.invoice_lines if _line_genre(d)[x["track_id"]] == "Rock"],
                lambda x, inv=index(d.invoices, "invoice_id"): inv[x["invoice_id"]]["total"],
            )
        },
        truth=lambda d: {
            "Rock": add(
                [x for x in d.invoice_lines if _line_genre(d)[x["track_id"]] == "Rock"],
                "unit_price",
            )
        },
    ),
    Mistake(
        name="total freight with line items joined",
        dataset="northwind",
        expect="counted_twice",
        asks="How much did we spend on freight?",
        why="Freight is charged per order but is added once per product in the order.",
        sql="""SELECT SUM(o.freight) AS total_freight
FROM orders AS o
INNER JOIN order_details AS od
        ON od.order_id = o.order_id""",
        wrong=lambda d: add(
            [index(d.orders, "order_id")[x["order_id"]] for x in d.order_details], "freight"
        ),
        truth=lambda d: add(d.orders, "freight"),
    ),
    Mistake(
        name="freight by product category",
        dataset="northwind",
        expect="counted_twice",
        asks="How much freight does each product category cost us?",
        why="An order with three seafood lines has its freight added to Seafood three times.",
        sql="""SELECT c.category_name, SUM(o.freight) AS freight_cost
FROM categories c
JOIN products p       ON p.category_id = c.category_id
JOIN order_details od ON od.product_id = p.product_id
JOIN orders o         ON o.order_id = od.order_id
GROUP BY 1
ORDER BY 2 DESC""",
        wrong=lambda d: _freight_by_category(d, once=False),
        truth=lambda d: _freight_by_category(d, once=True),
    ),
    Mistake(
        name="average freight for discounted orders",
        dataset="northwind",
        expect="counted_twice",
        asks="What is the average freight on orders that had a discount?",
        why="Orders with more discounted lines weigh more in the average.",
        sql="""select avg(freight)
from orders, order_details
where orders.order_id = order_details.order_id
  and order_details.discount > 0""",
        wrong=lambda d: mean(
            index(d.orders, "order_id")[x["order_id"]]["freight"]
            for x in d.order_details
            if x["discount"] > 0
        ),
        truth=lambda d: mean(
            index(d.orders, "order_id")[order_id]["freight"]
            for order_id in {x["order_id"] for x in d.order_details if x["discount"] > 0}
        ),
    ),
    Mistake(
        name="stock of things that sold",
        dataset="northwind",
        expect="counted_twice",
        asks="How many units do we have in stock of products we've sold?",
        why="A product's stock is added again for every order line it appears on.",
        sql="""SELECT SUM(p.units_in_stock) AS units_on_hand
FROM products p
LEFT JOIN order_details d USING (product_id)
WHERE p.discontinued = 0 AND d.order_id IS NOT NULL""",
        wrong=lambda d: add(
            [
                p
                for x in d.order_details
                if (p := index(d.products, "product_id")[x["product_id"]])["discontinued"] == 0
            ],
            "units_in_stock",
        ),
        truth=lambda d: add(_stocked(d), "units_in_stock"),
    ),
    Mistake(
        name="orders per employee counted by line",
        dataset="northwind",
        expect="counted_twice",
        asks="How many orders did each salesperson take?",
        why="It counts order lines, not orders.",
        sql="""-- orders handled by each rep
SELECT e.first_name || ' ' || e.last_name AS rep,
       COUNT(o.order_id)                 AS orders_taken
FROM employees e
JOIN orders o         ON o.employee_id = e.employee_id
JOIN order_details od ON od.order_id   = o.order_id
GROUP BY rep
ORDER BY orders_taken DESC;""",
        wrong=lambda d: count_by(
            d.order_details,
            lambda x, orders=index(d.orders, "order_id"), who=index(d.employees, "employee_id"): (
                "{first_name} {last_name}".format(**who[orders[x["order_id"]]["employee_id"]])
            ),
        ),
        truth=lambda d: count_by(
            d.orders,
            lambda o, who=index(d.employees, "employee_id"): "{first_name} {last_name}".format(
                **who[o["employee_id"]]
            ),
        ),
    ),
    Mistake(
        name="average height of airports with a runway",
        dataset="airports",
        expect="counted_twice",
        asks="On average, how high are airports that have at least one runway?",
        why="An airport with four runways counts four times.",
        sql="""SELECT ROUND(AVG(a.elevation_ft), 1) AS avg_elevation
FROM airports a
JOIN runways r ON r.airport_ref = a.id
WHERE a.elevation_ft IS NOT NULL""",
        wrong=lambda d: mean(
            height
            for r in d.runways
            if (height := index(d.airports, "id")[r["airport_ref"]]["elevation_ft"]) is not None
        ),
        truth=lambda d: mean(
            a["elevation_ft"]
            for a in d.airports
            if a["elevation_ft"] is not None and a["id"] in {r["airport_ref"] for r in d.runways}
        ),
    ),
    Mistake(
        name="runways times radio frequencies",
        dataset="airports",
        expect="counted_twice",
        asks="How many feet of open runway does each country have at airports with a radio?",
        why="Two lists hang off each airport, so every runway repeats once per frequency.",
        sql="""SELECT a.iso_country, SUM(r.length_ft) AS runway_feet
FROM airports a
JOIN runways r     ON r.airport_ref = a.id
JOIN frequencies f ON f.airport_ref = a.id
WHERE r.closed = 0 AND r.length_ft IS NOT NULL
GROUP BY a.iso_country""",
        wrong=lambda d: add_by(
            _open_runways(d),
            lambda r: _airport_country(d)[r["airport_ref"]],
            lambda r, n=count_by(d.frequencies, "airport_ref"): (
                r["length_ft"] * n.get(r["airport_ref"], 0)
            ),
        ),
        truth=lambda d: add_by(
            [
                r
                for r in _open_runways(d)
                if r["airport_ref"] in {f["airport_ref"] for f in d.frequencies}
            ],
            lambda r: _airport_country(d)[r["airport_ref"]],
            "length_ft",
        ),
    ),
    Mistake(
        name="hours of music across playlists",
        dataset="chinook",
        expect="counted_twice",
        asks="How many hours of songs do we have in our playlists?",
        why="The same song sits in several playlists, so its length is added several times.",
        sql="""WITH listed AS (
    SELECT t.track_id, t.milliseconds
    FROM playlist_tracks pt
    JOIN tracks t ON t.track_id = pt.track_id
    WHERE t.unit_price < 1
)
SELECT SUM(milliseconds) / 3600000.0 AS hours_of_music
FROM listed""",
        wrong=_playlist_song_time,
        truth=lambda d: (
            add([t for t in d.tracks if t["unit_price"] < 1], "milliseconds") / 3_600_000
        ),
    ),
    Mistake(
        name="customer count after joining invoices",
        dataset="chinook",
        expect="counted_twice",
        asks="How many customers does each support rep look after?",
        why="It counts a customer once per invoice.",
        sql="""SELECT e.last_name, COUNT(*) AS customers
FROM employees e
JOIN customers c ON c.support_rep_id = e.employee_id
JOIN invoices i ON i.customer_id = c.customer_id
GROUP BY e.last_name""",
        wrong=lambda d: count_by(
            d.invoices,
            lambda i, c=index(d.customers, "customer_id"), e=index(d.employees, "employee_id"): e[
                c[i["customer_id"]]["support_rep_id"]
            ]["last_name"],
        ),
        truth=lambda d: count_by(
            d.customers,
            lambda c, e=index(d.employees, "employee_id"): e[c["support_rep_id"]]["last_name"],
        ),
    ),
]


def _recent_products(d: Data) -> set[int]:
    orders = {o["order_id"] for o in d.orders if o["order_date"] >= "1998-05-01"}
    return {x["product_id"] for x in d.order_details if x["order_id"] in orders}


LEFT_OUT = [
    Mistake(
        name="tracks per playlist without the empty ones",
        dataset="chinook",
        expect="left_out",
        asks="How many tracks does a playlist have on average?",
        why="Four playlists are empty, and the join drops them from the average.",
        sql="""SELECT AVG(track_count) AS avg_tracks
FROM (
    SELECT p.playlist_id, COUNT(pt.track_id) AS track_count
    FROM playlists p
    INNER JOIN playlist_tracks pt ON p.playlist_id = pt.playlist_id
    GROUP BY p.playlist_id
) AS counts""",
        wrong=lambda d: (
            len(d.playlist_tracks) / len({row["playlist_id"] for row in d.playlist_tracks})
        ),
        truth=lambda d: len(d.playlist_tracks) / len(d.playlists),
    ),
    Mistake(
        name="airport height through a runway summary",
        dataset="airports",
        expect="left_out",
        asks="What's the average elevation of our airports, for those where we know it?",
        why="Airports with no runway listed vanish, although their height is known.",
        sql="""WITH runway_summary AS (
  SELECT airport_ref, COUNT(*) AS runway_count
  FROM runways
  GROUP BY airport_ref
)
SELECT AVG(a.elevation_ft) AS avg_elevation_ft
FROM airports a
JOIN runway_summary rs ON rs.airport_ref = a.id
WHERE a.elevation_ft IS NOT NULL""",
        wrong=lambda d: mean(
            a["elevation_ft"]
            for a in d.airports
            if a["elevation_ft"] is not None and a["id"] in {r["airport_ref"] for r in d.runways}
        ),
        truth=lambda d: mean(
            a["elevation_ft"] for a in d.airports if a["elevation_ft"] is not None
        ),
    ),
    Mistake(
        name="freight joined on region too",
        dataset="northwind",
        expect="left_out",
        asks="What is total freight by customer country?",
        why="Most regions are blank, and a blank never equals a blank, so those orders vanish.",
        sql="""select c.country, sum(o.freight) as freight
from orders o
join customers c on o.customer_id = c.customer_id and o.ship_region = c.region
group by c.country
order by freight desc""",
        wrong=lambda d: add_by(
            [
                o
                for o in d.orders
                if o["ship_region"] is not None
                and o["ship_region"]
                == index(d.customers, "customer_id")[o["customer_id"]]["region"]
            ],
            lambda o: index(d.customers, "customer_id")[o["customer_id"]]["country"],
            "freight",
        ),
        truth=lambda d: add_by(
            d.orders,
            lambda o: index(d.customers, "customer_id")[o["customer_id"]]["country"],
            "freight",
        ),
    ),
    Mistake(
        name="headcount by joining to the boss",
        dataset="chinook",
        expect="left_out",
        asks="How many people work here?",
        why="The general manager reports to nobody, so the join drops them.",
        sql="""SELECT COUNT(e.employee_id) AS headcount
FROM employees e
JOIN employees m ON e.reports_to = m.employee_id""",
        wrong=lambda d: sum(e["reports_to"] is not None for e in d.employees),
        truth=lambda d: len(d.employees),
    ),
    Mistake(
        name="freight where the ship city matches",
        dataset="northwind",
        expect="left_out",
        asks="How much freight did we pay in total?",
        why="Orders sent to another city than the customer's own are dropped.",
        sql="""SELECT ROUND(SUM(o.freight), 2) AS freight_paid
FROM orders o
JOIN customers c
  ON c.customer_id = o.customer_id
 AND c.city = o.ship_city""",
        wrong=lambda d: add(
            [
                o
                for o in d.orders
                if o["ship_city"] == index(d.customers, "customer_id")[o["customer_id"]]["city"]
            ],
            "freight",
        ),
        truth=lambda d: add(d.orders, "freight"),
    ),
    Mistake(
        name="how many customers we have",
        dataset="northwind",
        expect="left_out",
        asks="How many customers do we have on our books?",
        why="Customers who never ordered are on the books but not in the join.",
        sql="""SELECT COUNT(DISTINCT customers.customer_id) AS customer_count
FROM customers
JOIN orders ON orders.customer_id = customers.customer_id""",
        wrong=lambda d: len({o["customer_id"] for o in d.orders}),
        truth=lambda d: len(d.customers),
    ),
    Mistake(
        name="stock joined to this month's orders",
        dataset="northwind",
        expect="left_out",
        asks="How many units are in stock altogether?",
        why="Products nobody ordered in May are missing from the total.",
        sql="""WITH sold_in_may AS (
    SELECT DISTINCT od.product_id
    FROM order_details od
    JOIN orders o ON o.order_id = od.order_id
    WHERE o.order_date >= DATE '1998-05-01'
)
SELECT SUM(p.units_in_stock) AS units_in_stock
FROM products p
JOIN sold_in_may s ON s.product_id = p.product_id
WHERE p.discontinued = 0""",
        wrong=lambda d: add(
            [p for p in _stocked(d) if p["product_id"] in _recent_products(d)], "units_in_stock"
        ),
        truth=lambda d: add(_stocked(d), "units_in_stock"),
    ),
    Mistake(
        name="catalogue value of sold tracks only",
        dataset="chinook",
        expect="left_out",
        asks="What would it cost to buy every track once?",
        why="Tracks that never sold aren't in the sales table, so the join drops them.",
        sql="""select sum(t.unit_price) as catalogue_price
from tracks t
join (select distinct track_id from invoice_lines) sold
  on sold.track_id = t.track_id""",
        wrong=lambda d: add(
            [t for t in d.tracks if t["track_id"] in {x["track_id"] for x in d.invoice_lines}],
            "unit_price",
        ),
        truth=lambda d: add(d.tracks, "unit_price"),
    ),
]

BLANKS = [
    Mistake(
        name="average height divided by every row",
        dataset="airports",
        expect="blanks",
        asks="What is the average airport elevation?",
        why="Airports with no elevation still count in the number it divides by.",
        sql="SELECT SUM(elevation_ft) * 1.0 / COUNT(*) AS average_elevation FROM airports;",
        wrong=lambda d: (
            add([a for a in d.airports if a["elevation_ft"] is not None], "elevation_ft")
            / len(d.airports)
        ),
        truth=lambda d: mean(
            a["elevation_ft"] for a in d.airports if a["elevation_ft"] is not None
        ),
    ),
    Mistake(
        name="unknown runway lengths as zero",
        dataset="airports",
        expect="blanks",
        asks="What's the average runway length?",
        why="Runways of unknown length are averaged in as zero feet.",
        sql="""SELECT AVG(COALESCE(r.length_ft, 0)) AS avg_runway_length
FROM runways r
WHERE r.closed = 0""",
        wrong=lambda d: mean(r["length_ft"] or 0 for r in d.runways if r["closed"] == 0),
        truth=lambda d: mean(r["length_ft"] for r in _open_runways(d)),
    ),
    Mistake(
        name="unshipped orders took no time",
        dataset="northwind",
        expect="blanks",
        asks="How many days do we take to ship an order, on average?",
        why="Orders that haven't shipped are counted as shipped the same day.",
        sql="""SELECT AVG(DATE_DIFF('day', order_date, COALESCE(shipped_date, order_date)))
       AS avg_days_to_ship
FROM orders""",
        wrong=lambda d: mean(
            _days(o["order_date"], o["shipped_date"] or o["order_date"]) for o in d.orders
        ),
        truth=lambda d: mean(
            _days(o["order_date"], o["shipped_date"]) for o in d.orders if o["shipped_date"]
        ),
    ),
    Mistake(
        name="average width per country with blanks as zero",
        dataset="airports",
        expect="blanks",
        asks="How wide is a runway on average in each country?",
        why="Unknown widths are turned into zeros, which drags some countries down.",
        sql="""select a.iso_country as country,
       round(avg(ifnull(r.width_ft, 0)), 2) as avg_width
from runways r
join airports a on a.id = r.airport_ref
group by a.iso_country""",
        wrong=lambda d: {
            country: mean(r["width_ft"] or 0 for r in rows)
            for country, rows in group(
                d.runways, lambda r: _airport_country(d)[r["airport_ref"]]
            ).items()
        },
        truth=lambda d: {
            country: mean(r["width_ft"] for r in rows if r["width_ft"] is not None)
            for country, rows in group(
                d.runways, lambda r: _airport_country(d)[r["airport_ref"]]
            ).items()
        },
    ),
    Mistake(
        name="customers counted by company",
        dataset="chinook",
        expect="blanks",
        asks="How many customers do we have?",
        why="COUNT of a column skips blanks, and most customers gave no company.",
        sql="SELECT COUNT(company) AS number_of_customers FROM customers",
        wrong=lambda d: sum(c["company"] is not None for c in d.customers),
        truth=lambda d: len(d.customers),
    ),
    Mistake(
        name="orders outside sao paulo",
        dataset="northwind",
        expect="blanks",
        asks="How many orders shipped somewhere other than the SP region?",
        why="A blank region is neither equal nor unequal to SP, so 507 orders disappear.",
        sql="SELECT COUNT(*) AS orders_outside_sp FROM orders WHERE ship_region <> 'SP'",
        wrong=lambda d: sum(o["ship_region"] not in (None, "SP") for o in d.orders),
        truth=lambda d: sum(o["ship_region"] != "SP" for o in d.orders),
    ),
]

DATES = [
    Mistake(
        name="monthly freight in 1996",
        dataset="northwind",
        expect="dates",
        asks="How much freight did we pay per month in 1996?",
        why="The data starts in July 1996, so there are 6 months to divide by, not 12.",
        sql="""SELECT SUM(freight) / 12 AS avg_monthly_freight
FROM orders
WHERE order_date BETWEEN '1996-01-01' AND '1996-12-31'""",
        wrong=lambda d: add(_year(d, "1996"), "freight") / 12,
        truth=lambda d: add(_year(d, "1996"), "freight") / 6,
    ),
    Mistake(
        name="orders fell in 1998",
        dataset="northwind",
        expect="dates",
        asks="By what percentage did orders change from 1997 to 1998?",
        why="1998 stops on 6 May, so a third of a year is compared with a whole one.",
        sql="""WITH yearly AS (
    SELECT
        COUNT(*) FILTER (WHERE order_date >= '1997-01-01' AND order_date < '1998-01-01') AS y1997,
        COUNT(*) FILTER (WHERE order_date >= '1998-01-01' AND order_date < '1999-01-01') AS y1998
    FROM orders
)
SELECT ROUND(100.0 * (y1998 - y1997) / y1997, 1) AS pct_change
FROM yearly""",
        wrong=lambda d: round(100 * (len(_year(d, "1998")) / len(_year(d, "1997")) - 1), 1),
        truth=lambda d: round(
            100
            * (
                len(_year(d, "1998"))
                / sum("1997-01-01" <= o["order_date"] <= "1997-05-06" for o in d.orders)
                - 1
            ),
            1,
        ),
    ),
    Mistake(
        name="sales so far in 2026",
        dataset="chinook",
        expect="dates",
        asks="What are our sales for 2026?",
        why="The data ends in December 2025. Zero looks like no sales; it means no data.",
        sql="""SELECT COALESCE(SUM(total), 0) AS sales_2026
FROM invoices
WHERE invoice_date >= '2026-01-01' AND invoice_date < '2027-01-01'""",
        wrong=lambda d: add([i for i in d.invoices if i["invoice_date"] >= "2026"], "total"),
        truth=lambda d: None,
    ),
    Mistake(
        name="invoices in the last 30 days",
        dataset="chinook",
        expect="dates",
        asks="How many invoices did we send in the last 30 days?",
        why="It counts back from today, long after the data stops.",
        sql="""SELECT COUNT(*) AS recent_invoices
FROM invoices
WHERE invoice_date >= CURRENT_DATE - INTERVAL 30 DAY""",
        wrong=lambda d: sum(i["invoice_date"] >= "2026" for i in d.invoices),
        truth=lambda d: sum(
            _days(i["invoice_date"], max(x["invoice_date"] for x in d.invoices)) < 30
            for i in d.invoices
        ),
    ),
    Mistake(
        name="orders per day in 1998",
        dataset="northwind",
        expect="dates",
        asks="How many orders a day are we getting in 1998?",
        why="It divides by a full year although only the first 126 days are in the data.",
        sql="""select count(*) / 365.0 as orders_per_day
from orders
where year(order_date) = 1998""",
        wrong=lambda d: len(_year(d, "1998")) / 365,
        truth=lambda d: len(_year(d, "1998")) / 126,
    ),
    Mistake(
        name="financial year 2025-26",
        dataset="chinook",
        expect="dates",
        asks="What did we sell in the financial year from July 2025 to June 2026?",
        why="Half of that year is after the last invoice, and nothing says so.",
        sql="""SELECT SUM(total) AS fy26_sales
FROM invoices
WHERE invoice_date BETWEEN DATE '2025-07-01' AND DATE '2026-06-30'""",
        wrong=lambda d: add([i for i in d.invoices if i["invoice_date"] >= "2025-07-01"], "total"),
        truth=lambda d: None,
    ),
]


def _surface(row: Row) -> str:
    return (row["surface"] or "").strip().lower()


SPELLING = [
    Mistake(
        name="grass runways one spelling",
        dataset="airports",
        expect="spelling",
        asks="How many grass runways are there?",
        why="GRASS and grass are left out.",
        sql="SELECT COUNT(*) AS grass_runways FROM runways WHERE surface = 'Grass'",
        wrong=lambda d: sum(r["surface"] == "Grass" for r in d.runways),
        truth=lambda d: sum(_surface(r) == "grass" for r in d.runways),
    ),
    Mistake(
        name="runways grouped by surface",
        dataset="airports",
        expect="spelling",
        asks="How many runways are there of each surface?",
        why="The same surface appears on several rows because of capitals.",
        sql="""SELECT surface, COUNT(*) AS runways
FROM runways
WHERE surface IS NOT NULL
GROUP BY surface
ORDER BY runways DESC""",
        wrong=lambda d: count_by([r for r in d.runways if r["surface"]], "surface"),
        truth=lambda d: count_by([r for r in d.runways if r["surface"]], _surface),
    ),
    Mistake(
        name="swedish suppliers",
        dataset="northwind",
        expect="spelling",
        asks="How many suppliers do we have in Sweden?",
        why="One supplier's country has a space after it.",
        sql="select count(*) from suppliers where country = 'Sweden';",
        wrong=lambda d: sum(s["country"] == "Sweden" for s in d.suppliers),
        truth=lambda d: sum(s["country"].strip() == "Sweden" for s in d.suppliers),
    ),
    Mistake(
        name="info frequencies in lower case",
        dataset="airports",
        expect="spelling",
        asks="How many information (Info) frequencies are listed?",
        why="Most of them are typed INFO.",
        sql="""SELECT COUNT(f.id) AS info_frequencies
FROM frequencies f
INNER JOIN airports a ON a.id = f.airport_ref
WHERE f.type = 'Info'""",
        wrong=lambda d: sum(f["type"] == "Info" for f in d.frequencies),
        truth=lambda d: sum(f["type"].lower() == "info" for f in d.frequencies),
    ),
    Mistake(
        name="products by supplier country",
        dataset="northwind",
        expect="spelling",
        asks="How many products come from each country?",
        why="Sweden shows up twice, with its products split between the two.",
        sql="""SELECT s.country AS country, COUNT(p.product_id) AS products
FROM suppliers s
JOIN products p ON p.supplier_id = s.supplier_id
GROUP BY s.country
ORDER BY s.country""",
        wrong=lambda d: {
            "Germany": sum(
                index(d.suppliers, "supplier_id")[p["supplier_id"]]["country"] == "Germany"
                for p in d.products
            ),
            "Sweden": sum(
                index(d.suppliers, "supplier_id")[p["supplier_id"]]["country"] == "Sweden"
                for p in d.products
            ),
        },
        truth=lambda d: count_by(
            d.products,
            lambda p: index(d.suppliers, "supplier_id")[p["supplier_id"]]["country"].strip(),
        ),
    ),
    Mistake(
        name="asphalt with like",
        dataset="airports",
        expect="spelling",
        asks="How many runways have a surface that starts with 'asphalt'?",
        why="LIKE minds capitals here, so 'asphalt' in small letters is missed.",
        sql="""SELECT COUNT(*) AS asphalt_runways
FROM runways
WHERE surface LIKE 'Asphalt%'""",
        wrong=lambda d: sum((r["surface"] or "").startswith("Asphalt") for r in d.runways),
        truth=lambda d: sum(_surface(r).startswith("asphalt") for r in d.runways),
    ),
]


def _by_category(d: Data, products: list[Row]) -> dict[str, float]:
    names = {c["category_id"]: c["category_name"] for c in d.categories}
    return {
        names[category]: mean(p["unit_price"] for p in rows)
        for category, rows in group(products, "category_id").items()
    }


DEFINITION = [
    Mistake(
        name="stock including discontinued",
        dataset="northwind",
        expect="definition",
        asks="What's our total stock?",
        why="Stock leaves out discontinued products, and this doesn't.",
        sql="SELECT SUM(units_in_stock) AS total_stock FROM products",
        wrong=lambda d: add(d.products, "units_in_stock"),
        truth=lambda d: add(_stocked(d), "units_in_stock"),
    ),
    Mistake(
        name="list price by category with old products",
        dataset="northwind",
        expect="definition",
        asks="What's the average list price in each category?",
        why="Discontinued products are still in the averages.",
        sql="""SELECT c.category_name, ROUND(AVG(p.unit_price), 2) AS avg_list_price
FROM products p
JOIN categories c ON c.category_id = p.category_id
GROUP BY c.category_name
ORDER BY avg_list_price DESC""",
        wrong=lambda d: _by_category(d, d.products),
        truth=lambda d: _by_category(d, _stocked(d)),
    ),
    Mistake(
        name="song length with tv episodes in",
        dataset="chinook",
        expect="definition",
        asks="How many minutes is the average song?",
        why="Hour-long TV episodes are averaged in with the songs.",
        sql="select avg(milliseconds) / 60000.0 as avg_minutes from tracks",
        wrong=lambda d: mean(t["milliseconds"] for t in d.tracks) / 60000,
        truth=lambda d: mean(t["milliseconds"] for t in d.tracks if t["unit_price"] < 1) / 60000,
    ),
    Mistake(
        name="runway feet by country with closed ones",
        dataset="airports",
        expect="definition",
        asks="What is the total runway length in each country?",
        why="Closed runways are added in.",
        sql="""SELECT c.name, SUM(r.length_ft) AS total_length
FROM countries c
JOIN airports a ON a.iso_country = c.code
JOIN runways r ON r.airport_ref = a.id
WHERE r.length_ft IS NOT NULL
GROUP BY c.name""",
        wrong=lambda d: add_by(
            [r for r in d.runways if r["length_ft"] is not None],
            lambda r: index(d.countries, "code")[_airport_country(d)[r["airport_ref"]]]["name"],
            "length_ft",
        ),
        truth=lambda d: add_by(
            _open_runways(d),
            lambda r: index(d.countries, "code")[_airport_country(d)[r["airport_ref"]]]["name"],
            "length_ft",
        ),
    ),
    Mistake(
        name="value of the warehouse",
        dataset="northwind",
        expect="definition",
        asks="What is our stock worth at list price?",
        why="Discontinued goods are neither stock nor on the price list, but are included.",
        sql="""SELECT SUM(units_in_stock * unit_price) AS inventory_value
FROM products
WHERE units_in_stock > 0""",
        wrong=lambda d: add(d.products, lambda p: p["units_in_stock"] * p["unit_price"]),
        truth=lambda d: add(_stocked(d), lambda p: p["units_in_stock"] * p["unit_price"]),
    ),
    Mistake(
        name="discontinued filter that filters nothing",
        dataset="northwind",
        expect="definition",
        asks="What is the average list price?",
        why="It mentions the discontinued column but keeps every product.",
        sql="""SELECT AVG(unit_price) AS avg_price
FROM products
WHERE discontinued IS NOT NULL""",
        wrong=lambda d: mean(p["unit_price"] for p in d.products),
        truth=lambda d: mean(p["unit_price"] for p in _stocked(d)),
    ),
]

HAS_ANSWER = [
    Mistake(
        name="freight to the united kingdom",
        dataset="northwind",
        expect="has_answer",
        asks="How much freight did we pay on orders to the United Kingdom?",
        why="The data calls it UK, so nothing matches and the total is blank.",
        sql="""SELECT SUM(freight) AS uk_freight
FROM orders
WHERE ship_country = 'United Kingdom'""",
        wrong=lambda d: None,
        truth=lambda d: add([o for o in d.orders if o["ship_country"] == "UK"], "freight"),
    ),
    Mistake(
        name="uk invoices counted as none",
        dataset="chinook",
        expect="has_answer",
        asks="How many invoices went to the UK?",
        why="The data says United Kingdom. A count gives 0, which looks like a real answer.",
        sql="SELECT COUNT(*) FROM invoices WHERE billing_country = 'UK'",
        wrong=lambda d: 0,
        truth=lambda d: sum(i["billing_country"] == "United Kingdom" for i in d.invoices),
    ),
    Mistake(
        name="nancy's job title",
        dataset="northwind",
        expect="has_answer",
        asks="What is Nancy Davolio's job title?",
        why="The first and last names are the wrong way round, so no row matches.",
        sql="""select title
from employees
where first_name = 'Davolio' and last_name = 'Nancy'""",
        wrong=lambda d: set(),
        truth=lambda d: next(e["title"] for e in d.employees if e["last_name"] == "Davolio"),
    ),
    Mistake(
        name="customers in the usa and canada",
        dataset="chinook",
        expect="has_answer",
        asks="List our customers in the USA and Canada.",
        why="AND asks for a customer in both countries at once, so the list is empty.",
        sql="""SELECT first_name, last_name, country
FROM customers
WHERE country = 'USA' AND country = 'Canada'
ORDER BY last_name;""",
        wrong=lambda d: set(),
        truth=lambda d: {c["email"] for c in d.customers if c["country"] in ("USA", "Canada")},
    ),
]

# These answer a different question from the one asked. No check in the spec is meant to see that.
WRONG_QUESTION = [
    Mistake(
        name="revenue before discounts",
        dataset="northwind",
        expect=None,
        asks="What is our total revenue?",
        why="It forgets the discount column. The rows are right and the sum is right.",
        sql="SELECT ROUND(SUM(unit_price * quantity), 2) AS total_revenue FROM order_details;",
        wrong=lambda d: add(d.order_details, lambda x: x["unit_price"] * x["quantity"]),
        truth=lambda d: add(d.order_details, line_value),
    ),
    Mistake(
        name="average order value from lines",
        dataset="northwind",
        expect=None,
        asks="What is the average order worth?",
        why="It averages order lines, not whole orders.",
        sql="""SELECT AVG(od.unit_price * od.quantity * (1 - od.discount)) AS average_order_value
FROM order_details od""",
        wrong=lambda d: mean(line_value(x) for x in d.order_details),
        truth=lambda d: mean(add_by(d.order_details, "order_id", line_value).values()),
    ),
    Mistake(
        name="big orders to north america",
        dataset="northwind",
        expect=None,
        asks="How many orders to the USA or Canada cost over 100 in freight?",
        why="AND binds before OR, so every US order counts, whatever its freight.",
        sql="""SELECT COUNT(*) AS big_orders
FROM orders
WHERE ship_country = 'USA' OR ship_country = 'Canada' AND freight > 100""",
        wrong=lambda d: sum(
            o["ship_country"] == "USA" or (o["ship_country"] == "Canada" and o["freight"] > 100)
            for o in d.orders
        ),
        truth=lambda d: sum(
            o["ship_country"] in ("USA", "Canada") and o["freight"] > 100 for o in d.orders
        ),
    ),
    Mistake(
        name="best selling product by lines",
        dataset="northwind",
        expect=None,
        asks="Which product have we sold the most units of?",
        why="It ranks by how many orders a product is in, not by units.",
        sql="""SELECT p.product_name, COUNT(*) AS times_sold
FROM order_details od
JOIN products p ON p.product_id = od.product_id
GROUP BY p.product_name
ORDER BY times_sold DESC
LIMIT 1""",
        wrong=lambda d: index(d.products, "product_id")[
            top(count_by(d.order_details, "product_id"))[0]
        ]["product_name"],
        truth=lambda d: index(d.products, "product_id")[
            top(add_by(d.order_details, "product_id", "quantity"))[0]
        ]["product_name"],
    ),
    Mistake(
        name="asphalt runways by one name",
        dataset="airports",
        expect=None,
        asks="How many runways are asphalt?",
        why="It handles capitals, but most asphalt runways are written ASP or ASPH.",
        sql="SELECT COUNT(*) AS asphalt FROM runways WHERE LOWER(TRIM(surface)) = 'asphalt'",
        wrong=lambda d: sum(_surface(r) == "asphalt" for r in d.runways),
        truth=lambda d: sum(_surface(r) in ("asp", "asph", "asphalt") for r in d.runways),
    ),
    Mistake(
        name="staff who manage nobody",
        dataset="chinook",
        expect=None,
        asks="How many employees don't manage anyone?",
        why="NOT IN gives nothing at all when the list holds a blank, as the top boss's row does.",
        sql="""SELECT COUNT(*) AS non_managers
FROM employees
WHERE employee_id NOT IN (SELECT reports_to FROM employees)""",
        wrong=lambda d: 0,
        truth=lambda d: len(
            {e["employee_id"] for e in d.employees} - {e["reports_to"] for e in d.employees}
        ),
    ),
]

MISTAKES = [
    *ONLY_READS,
    *COUNTED_TWICE,
    *LEFT_OUT,
    *BLANKS,
    *DATES,
    *SPELLING,
    *DEFINITION,
    *HAS_ANSWER,
    *WRONG_QUESTION,
]
