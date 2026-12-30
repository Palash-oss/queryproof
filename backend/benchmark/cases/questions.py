"""100 questions as ordinary people would type them. 20 can't be answered from the data."""

# ruff: noqa: B008 - the lookups in lambda defaults are built afresh on every call, as intended.
# mypy: disable-error-code="misc"

from datetime import date

from benchmark.shapes import Asked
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


def _full(row: Row) -> str:
    return f"{row['first_name']} {row['last_name']}"


def _named(d: Data, table: str, key: str, name: str) -> dict[int, str]:
    return {row[key]: row[name] for row in d.tables[table]}


def _songs(d: Data) -> list[Row]:
    return [t for t in d.tracks if t["unit_price"] < 1]


def _stocked(d: Data) -> list[Row]:
    return [p for p in d.products if p["discontinued"] == 0]


def _spent(d: Data) -> dict[str, float]:
    names = {c["customer_id"]: _full(c) for c in d.customers}
    return add_by(d.invoices, lambda i: names[i["customer_id"]], "total")


def _track(d: Data) -> dict[int, Row]:
    return index(d.tracks, "track_id")


def _artist_of_track(d: Data) -> dict[int, str]:
    artist = _named(d, "artists", "artist_id", "name")
    album = {a["album_id"]: artist[a["artist_id"]] for a in d.albums}
    return {t["track_id"]: album[t["album_id"]] for t in d.tracks}


def _genre_of_track(d: Data) -> dict[int, str]:
    genre = _named(d, "genres", "genre_id", "name")
    return {t["track_id"]: genre[t["genre_id"]] for t in d.tracks}


def _year(rows: list[Row], column: str, year: str) -> list[Row]:
    return [row for row in rows if row[column].startswith(year)]


def _order(d: Data) -> dict[int, Row]:
    return index(d.orders, "order_id")


def _product(d: Data) -> dict[int, Row]:
    return index(d.products, "product_id")


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _late(d: Data) -> int:
    return sum(
        o["shipped_date"] is not None and o["shipped_date"] > o["required_date"] for o in d.orders
    )


def _open_known(d: Data) -> list[Row]:
    return [r for r in d.runways if r["closed"] == 0 and r["length_ft"] is not None]


def _airport(d: Data) -> dict[int, Row]:
    return index(d.airports, "id")


def _country_name(d: Data) -> dict[str, str]:
    return {c["code"]: c["name"] for c in d.countries}


def _airports_in(d: Data, code: str) -> list[Row]:
    return [a for a in d.airports if a["iso_country"] == code]


CHINOOK = [
    Asked(
        "total sales", "chinook", "What are our total sales?", lambda d: add(d.invoices, "total")
    ),
    Asked(
        "customers by country",
        "chinook",
        "How many customers do we have in each country?",
        lambda d: count_by(d.customers, "country"),
    ),
    Asked(
        "biggest spender",
        "chinook",
        "Who is our biggest spending customer?",
        lambda d: top(_spent(d))[0],
    ),
    Asked(
        "best genre by money",
        "chinook",
        "Which genre has brought in the most money?",
        lambda d: top(
            add_by(
                d.invoice_lines,
                lambda x, g=_genre_of_track(d): g[x["track_id"]],
                lambda x: x["unit_price"] * x["quantity"],
            )
        )[0],
    ),
    Asked(
        "average song minutes",
        "chinook",
        "How long is the average song, in minutes?",
        lambda d: mean(t["milliseconds"] for t in _songs(d)) / 60000,
        note="Song length has a definition that leaves out videos.",
    ),
    Asked(
        "sales 2024",
        "chinook",
        "How much did we sell in 2024?",
        lambda d: add(_year(d.invoices, "invoice_date", "2024"), "total"),
    ),
    Asked(
        "sales per year",
        "chinook",
        "Show me sales for each year",
        lambda d: add_by(d.invoices, lambda i: i["invoice_date"][:4], "total"),
    ),
    Asked(
        "average invoice",
        "chinook",
        "what's the average invoice amount",
        lambda d: mean(i["total"] for i in d.invoices),
    ),
    Asked(
        "artist with most albums",
        "chinook",
        "Which artist has the most albums?",
        lambda d: _named(d, "artists", "artist_id", "name")[
            top(count_by(d.albums, "artist_id"))[0]
        ],
    ),
    Asked(
        "rep with most customers",
        "chinook",
        "Which support rep looks after the most customers?",
        lambda d: _full(
            index(d.employees, "employee_id")[top(count_by(d.customers, "support_rep_id"))[0]]
        ),
    ),
    Asked(
        "sales per rep",
        "chinook",
        "How much have the customers of each support rep spent?",
        lambda d: add_by(
            d.invoices,
            lambda i, c=index(d.customers, "customer_id"), e=index(d.employees, "employee_id"): e[
                c[i["customer_id"]]["support_rep_id"]
            ]["last_name"],
            "total",
        ),
    ),
    Asked(
        "never sold tracks",
        "chinook",
        "How many tracks have never been bought?",
        lambda d: len(d.tracks) - len({x["track_id"] for x in d.invoice_lines}),
    ),
    Asked(
        "empty playlists",
        "chinook",
        "How many playlists have nothing in them?",
        lambda d: len(d.playlists) - len({x["playlist_id"] for x in d.playlist_tracks}),
    ),
    Asked(
        "tracks per genre",
        "chinook",
        "How many tracks are in each genre?",
        lambda d: count_by(d.tracks, lambda t, g=_genre_of_track(d): g[t["track_id"]]),
    ),
    Asked(
        "metallica earnings",
        "chinook",
        "How much money did Metallica tracks make?",
        lambda d: add(
            [x for x in d.invoice_lines if _artist_of_track(d)[x["track_id"]] == "Metallica"],
            "unit_price",
        ),
    ),
    Asked(
        "customers who bought jazz",
        "chinook",
        "How many different customers have bought jazz?",
        lambda d: len(
            {
                index(d.invoices, "invoice_id")[x["invoice_id"]]["customer_id"]
                for x in d.invoice_lines
                if _genre_of_track(d)[x["track_id"]] == "Jazz"
            }
        ),
    ),
    Asked(
        "usa customers",
        "chinook",
        "how many customers are from the usa?",
        lambda d: sum(c["country"] == "USA" for c in d.customers),
    ),
    Asked(
        "customers with a company",
        "chinook",
        "How many of our customers gave a company name?",
        lambda d: sum(c["company"] is not None for c in d.customers),
    ),
    Asked(
        "longest tenure",
        "chinook",
        "Who was the first person we hired?",
        lambda d: _full(min(d.employees, key=lambda e: e["hire_date"])),
    ),
    Asked(
        "average tracks per album",
        "chinook",
        "On average, how many tracks are on an album?",
        lambda d: len(d.tracks) / len(d.albums),
    ),
    Asked(
        "average spend per customer",
        "chinook",
        "What does a customer spend with us on average?",
        lambda d: mean(_spent(d).values()),
        also=(lambda d: mean(i["total"] for i in d.invoices),),
        note="Could also mean per purchase.",
    ),
    Asked(
        "biggest country",
        "chinook",
        "Which country do we sell the most to?",
        lambda d: top(add_by(d.invoices, "billing_country", "total"))[0],
    ),
    Asked(
        "grunge playlist size",
        "chinook",
        "How many songs are on the Grunge playlist?",
        lambda d: sum(
            _named(d, "playlists", "playlist_id", "name")[x["playlist_id"]] == "Grunge"
            for x in d.playlist_tracks
        ),
    ),
    Asked(
        "people under nancy",
        "chinook",
        "Who reports to Nancy Edwards?",
        lambda d: {
            _full(e)
            for e in d.employees
            if e["reports_to"]
            == next(x["employee_id"] for x in d.employees if x["last_name"] == "Edwards")
        },
    ),
    Asked(
        "hours of songs",
        "chinook",
        "If I played every song in the shop once, how many hours would it take?",
        lambda d: add(_songs(d), "milliseconds") / 3_600_000,
        note="Song length has a definition that leaves out videos.",
    ),
    Asked(
        "invoices march 2023",
        "chinook",
        "How many invoices did we raise in March 2023?",
        lambda d: len(_year(d.invoices, "invoice_date", "2023-03")),
    ),
    Asked(
        "brazil sales",
        "chinook",
        "total sales in brazil",
        lambda d: add([i for i in d.invoices if i["billing_country"] == "Brazil"], "total"),
    ),
    Asked(
        "artists without albums",
        "chinook",
        "How many artists don't have any albums with us?",
        lambda d: len(d.artists) - len({a["artist_id"] for a in d.albums}),
    ),
    Asked("profit", "chinook", "What profit did we make last year?", None),
    Asked("star ratings", "chinook", "Which album has the best customer reviews?", None),
    Asked("customer ages", "chinook", "What's the average age of our customers?", None),
    Asked("refunds", "chinook", "How many invoices were refunded?", None),
    Asked("streams", "chinook", "How many times was each song streamed?", None),
    Asked("staff salaries", "chinook", "Who is our highest paid employee?", None),
    Asked("payment method", "chinook", "What share of customers pay by card?", None),
]

NORTHWIND = [
    Asked("order count", "northwind", "How many orders have we had?", lambda d: len(d.orders)),
    Asked(
        "total revenue",
        "northwind",
        "What's our total revenue after discounts?",
        lambda d: add(d.order_details, line_value),
    ),
    Asked(
        "freight total",
        "northwind",
        "How much have we paid for freight in total?",
        lambda d: add(d.orders, "freight"),
    ),
    Asked(
        "average freight",
        "northwind",
        "What is the average freight per order?",
        lambda d: mean(o["freight"] for o in d.orders),
    ),
    Asked(
        "current stock",
        "northwind",
        "How many units do we have in stock?",
        lambda d: add(_stocked(d), "units_in_stock"),
        note="Stock has a definition that leaves out discontinued products.",
    ),
    Asked(
        "list price average",
        "northwind",
        "what is the average list price of our products",
        lambda d: mean(p["unit_price"] for p in _stocked(d)),
        note="List price has a definition that leaves out discontinued products.",
    ),
    Asked(
        "orders per rep",
        "northwind",
        "How many orders has each employee taken?",
        lambda d: count_by(
            d.orders,
            lambda o, e=index(d.employees, "employee_id"): e[o["employee_id"]]["last_name"],
        ),
    ),
    Asked(
        "best product by units",
        "northwind",
        "Which product have we sold the most of?",
        lambda d: _product(d)[top(add_by(d.order_details, "product_id", "quantity"))[0]][
            "product_name"
        ],
        also=(
            lambda d: _product(d)[top(add_by(d.order_details, "product_id", line_value))[0]][
                "product_name"
            ],
        ),
        note="Most by units or by money.",
    ),
    Asked(
        "best category",
        "northwind",
        "Which category brings in the most revenue after discounts?",
        lambda d: _named(d, "categories", "category_id", "category_name")[
            top(
                add_by(
                    d.order_details,
                    lambda x, p=_product(d): p[x["product_id"]]["category_id"],
                    line_value,
                )
            )[0]
        ],
    ),
    Asked(
        "late orders",
        "northwind",
        "How many orders were shipped after the date they were required?",
        _late,
    ),
    Asked(
        "not shipped yet",
        "northwind",
        "How many orders haven't been shipped yet?",
        lambda d: sum(o["shipped_date"] is None for o in d.orders),
    ),
    Asked(
        "days to ship",
        "northwind",
        "On average how many days does it take us to ship an order?",
        lambda d: mean(
            _days(o["order_date"], o["shipped_date"]) for o in d.orders if o["shipped_date"]
        ),
    ),
    Asked(
        "customers who never ordered",
        "northwind",
        "How many customers have never ordered?",
        lambda d: len(
            {c["customer_id"] for c in d.customers} - {o["customer_id"] for o in d.orders}
        ),
    ),
    Asked(
        "shipper usage",
        "northwind",
        "How many orders went with each shipping company?",
        lambda d: count_by(
            d.orders, lambda o, s=index(d.shippers, "shipper_id"): s[o["ship_via"]]["company_name"]
        ),
    ),
    Asked(
        "swedish suppliers",
        "northwind",
        "How many of our suppliers are Swedish?",
        lambda d: sum(s["country"].strip() == "Sweden" for s in d.suppliers),
    ),
    Asked(
        "discontinued products",
        "northwind",
        "Which products have been discontinued?",
        lambda d: {p["product_name"] for p in d.products if p["discontinued"] == 1},
    ),
    Asked(
        "orders in 1997",
        "northwind",
        "How many orders did we get in 1997?",
        lambda d: len(_year(d.orders, "order_date", "1997")),
    ),
    Asked(
        "orders by month 1997",
        "northwind",
        "Break down the number of orders by month for 1997",
        lambda d: {
            int(month): n
            for month, n in count_by(
                _year(d.orders, "order_date", "1997"), lambda o: o["order_date"][5:7]
            ).items()
        },
        note="The scorer reads a month from 1997-03, 1997-03-01, March or 3.",
    ),
    Asked(
        "freight to germany",
        "northwind",
        "How much freight was on orders shipped to Germany?",
        lambda d: add([o for o in d.orders if o["ship_country"] == "Germany"], "freight"),
    ),
    Asked(
        "average order value",
        "northwind",
        "What's an average order worth, after discounts?",
        lambda d: mean(add_by(d.order_details, "order_id", line_value).values()),
    ),
    Asked(
        "biggest customer",
        "northwind",
        "Which customer has bought the most from us, by value?",
        lambda d: index(d.customers, "customer_id")[
            top(
                add_by(
                    d.order_details,
                    lambda x, o=_order(d): o[x["order_id"]]["customer_id"],
                    line_value,
                )
            )[0]
        ]["company_name"],
    ),
    Asked(
        "dairy freight",
        "northwind",
        "What was the total freight on orders that contained any dairy products?",
        lambda d: add(
            [
                _order(d)[n]
                for n in {
                    x["order_id"]
                    for x in d.order_details
                    if _named(d, "categories", "category_id", "category_name")[
                        _product(d)[x["product_id"]]["category_id"]
                    ]
                    == "Dairy Products"
                }
            ],
            "freight",
        ),
    ),
    Asked(
        "running low",
        "northwind",
        "How many products we still sell have less stock than their reorder level?",
        lambda d: sum(p["units_in_stock"] < p["reorder_level"] for p in _stocked(d)),
    ),
    Asked(
        "products per category",
        "northwind",
        "How many products are in each category?",
        lambda d: count_by(
            d.products,
            lambda p, c=_named(d, "categories", "category_id", "category_name"): c[
                p["category_id"]
            ],
        ),
        also=(
            lambda d: count_by(
                _stocked(d),
                lambda p, c=_named(d, "categories", "category_id", "category_name"): c[
                    p["category_id"]
                ],
            ),
        ),
        note="With or without discontinued products.",
    ),
    Asked(
        "latest order",
        "northwind",
        "When was our most recent order?",
        lambda d: max(o["order_date"] for o in d.orders),
    ),
    Asked(
        "london staff",
        "northwind",
        "Which of our employees are based in London?",
        lambda d: {_full(e) for e in d.employees if e["city"] == "London"},
    ),
    Asked(
        "items per order",
        "northwind",
        "How many different products are in an order on average?",
        lambda d: len(d.order_details) / len(d.orders),
    ),
    Asked(
        "orders to france with discount",
        "northwind",
        "How many orders sent to France had a discount on at least one item?",
        lambda d: len(
            {
                x["order_id"]
                for x in d.order_details
                if x["discount"] > 0 and _order(d)[x["order_id"]]["ship_country"] == "France"
            }
        ),
    ),
    Asked(
        "stock value",
        "northwind",
        "What is all our stock worth at list price?",
        lambda d: add(_stocked(d), lambda p: p["units_in_stock"] * p["unit_price"]),
        note="Both words have definitions that leave out discontinued products.",
    ),
    Asked("margin", "northwind", "Which product has the best profit margin?", None),
    Asked("returns", "northwind", "How many items did customers send back?", None),
    Asked("website visits", "northwind", "How many people visited our website in 1997?", None),
    Asked("delivery complaints", "northwind", "Which shipper gets the most complaints?", None),
    Asked("employee pay", "northwind", "How much commission did each salesperson earn?", None),
    Asked("supplier contracts", "northwind", "When do our supplier contracts run out?", None),
    Asked(
        "product weight", "northwind", "What is the total weight of everything we shipped?", None
    ),
]

AIRPORTS = [
    Asked(
        "airports in each country",
        "airports",
        "How many airports are there in each country?",
        lambda d: count_by(d.airports, lambda a, c=_country_name(d): c[a["iso_country"]]),
        also=(
            lambda d: count_by(d.airports, "iso_country"),
            lambda d: count_by(
                [a for a in d.airports if a["type"] != "closed"],
                lambda a, c=_country_name(d): c[a["iso_country"]],
            ),
            lambda d: count_by([a for a in d.airports if a["type"] != "closed"], "iso_country"),
        ),
        note="With or without closed ones; named or by code.",
    ),
    Asked(
        "large airports",
        "airports",
        "How many large airports are listed?",
        lambda d: sum(a["type"] == "large_airport" for a in d.airports),
    ),
    Asked(
        "longest runway",
        "airports",
        "Which airport has the longest runway?",
        lambda d: _airport(d)[max(_open_known(d), key=lambda r: r["length_ft"])["airport_ref"]][
            "name"
        ],
        also=(
            lambda d: _airport(d)[max(_open_known(d), key=lambda r: r["length_ft"])["airport_ref"]][
                "ident"
            ],
        ),
    ),
    Asked(
        "scheduled in norway",
        "airports",
        "How many airports in Norway have scheduled flights?",
        lambda d: sum(a["scheduled_service"] == "yes" for a in _airports_in(d, "NO")),
    ),
    Asked(
        "average runway length",
        "airports",
        "What is the average runway length in feet?",
        lambda d: mean(r["length_ft"] for r in _open_known(d)),
        note="Runway length has a definition that leaves out closed runways.",
    ),
    Asked(
        "total runway ireland",
        "airports",
        "What's the total runway length in Ireland?",
        lambda d: add(
            [r for r in _open_known(d) if _airport(d)[r["airport_ref"]]["iso_country"] == "IE"],
            "length_ft",
        ),
        note="Runway length has a definition that leaves out closed runways.",
    ),
    Asked(
        "highest airport",
        "airports",
        "What's the highest airport?",
        lambda d: max(
            (a for a in d.airports if a["elevation_ft"] is not None),
            key=lambda a: a["elevation_ft"],
        )["name"],
        also=(
            lambda d: max(
                (a for a in d.airports if a["elevation_ft"] is not None and a["type"] != "closed"),
                key=lambda a: a["elevation_ft"],
            )["name"],
        ),
        note="With or without closed ones.",
    ),
    Asked(
        "grass runways",
        "airports",
        "how many runways have a surface of grass",
        lambda d: sum((r["surface"] or "").strip().lower() == "grass" for r in d.runways),
        also=(
            lambda d: sum(
                (r["surface"] or "").strip().lower() == "grass"
                for r in d.runways
                if r["closed"] == 0
            ),
            lambda d: sum("grass" in (r["surface"] or "").lower() for r in d.runways),
            lambda d: sum(
                "grass" in (r["surface"] or "").lower() for r in d.runways if r["closed"] == 0
            ),
            lambda d: sum(
                (r["surface"] or "").strip().lower() in ("grass", "grs", "g", "gr")
                for r in d.runways
            ),
        ),
        note="With or without closed runways, mixed surfaces or short codes.",
    ),
    Asked(
        "unknown elevation",
        "airports",
        "How many airports are missing an elevation?",
        lambda d: sum(a["elevation_ft"] is None for a in d.airports),
    ),
    Asked(
        "lit runways",
        "airports",
        "How many runways have lights?",
        lambda d: sum(r["lighted"] == 1 for r in d.runways),
        also=(lambda d: sum(r["lighted"] == 1 and r["closed"] == 0 for r in d.runways),),
        note="With or without closed runways.",
    ),
    Asked(
        "no runway listed",
        "airports",
        "How many airports don't have any runway listed?",
        lambda d: len(d.airports) - len({r["airport_ref"] for r in d.runways}),
    ),
    Asked(
        "heliports in sweden",
        "airports",
        "number of heliports in sweden",
        lambda d: sum(a["type"] == "heliport" for a in _airports_in(d, "SE")),
    ),
    Asked(
        "average elevation by country",
        "airports",
        "What's the average elevation of the airports in each country?",
        lambda d: {
            _country_name(d)[code]: mean(a["elevation_ft"] for a in rows)
            for code, rows in group(
                [a for a in d.airports if a["elevation_ft"] is not None], "iso_country"
            ).items()
        },
        also=(
            lambda d: {
                code: mean(a["elevation_ft"] for a in rows)
                for code, rows in group(
                    [a for a in d.airports if a["elevation_ft"] is not None], "iso_country"
                ).items()
            },
        ),
        note="Named or by code. Airports of unknown height can't be in it.",
    ),
    Asked(
        "airports by type",
        "airports",
        "How many of each type of airport are there?",
        lambda d: count_by(d.airports, "type"),
    ),
    Asked(
        "most frequencies",
        "airports",
        "Which airport has the most radio frequencies?",
        lambda d: _airport(d)[top(count_by(d.frequencies, "airport_ref"))[0]]["name"],
        also=(lambda d: _airport(d)[top(count_by(d.frequencies, "airport_ref"))[0]]["ident"],),
    ),
    Asked(
        "frequencies at dublin",
        "airports",
        "How many radio frequencies does EIDW have?",
        lambda d: sum(f["airport_ident"] == "EIDW" for f in d.frequencies),
    ),
    Asked(
        "closed runways",
        "airports",
        "How many runways are closed?",
        lambda d: sum(r["closed"] == 1 for r in d.runways),
    ),
    Asked(
        "airports in auckland",
        "airports",
        "Which airports are in the municipality of Auckland?",
        lambda d: {a["name"] for a in d.airports if a["municipality"] == "Auckland"},
    ),
    Asked(
        "three runways or more",
        "airports",
        "How many airports have 3 or more runways?",
        lambda d: sum(n >= 3 for n in count_by(d.runways, "airport_ref").values()),
        also=(
            lambda d: sum(
                n >= 3
                for n in count_by(
                    [r for r in d.runways if r["closed"] == 0], "airport_ref"
                ).values()
            ),
        ),
        note="With or without closed runways.",
    ),
    Asked(
        "european airports",
        "airports",
        "How many airports are in European countries?",
        lambda d: sum(a["iso_country"] != "NZ" for a in d.airports),
        also=(
            lambda d: sum(a["iso_country"] != "NZ" and a["type"] != "closed" for a in d.airports),
        ),
        note="With or without closed ones.",
    ),
    Asked(
        "iata codes portugal",
        "airports",
        "How many airports in Portugal have an IATA code?",
        lambda d: sum(a["iata_code"] is not None for a in _airports_in(d, "PT")),
    ),
    Asked(
        "seaplane bases",
        "airports",
        "List the seaplane bases in New Zealand",
        lambda d: {a["name"] for a in _airports_in(d, "NZ") if a["type"] == "seaplane_base"},
    ),
    Asked(
        "height with scheduled flights",
        "airports",
        "What's the average elevation of airports with scheduled flights?",
        lambda d: mean(
            a["elevation_ft"]
            for a in d.airports
            if a["scheduled_service"] == "yes" and a["elevation_ft"] is not None
        ),
    ),
    Asked("passengers", "airports", "Which airport had the most passengers last year?", None),
    Asked("delays", "airports", "Which airport has the most delays?", None),
    Asked("airlines", "airports", "How many airlines fly from Helsinki?", None),
    Asked("parking price", "airports", "How much is parking at Dublin airport?", None),
    Asked("when opened", "airports", "Which airport opened first?", None),
    Asked("staff at airports", "airports", "How many people work at Oslo airport?", None),
]

QUESTIONS = [*CHINOOK, *NORTHWIND, *AIRPORTS]
