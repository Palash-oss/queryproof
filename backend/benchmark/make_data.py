"""How the CSV files in data/ were made from the public originals. Not needed to run anything.

uv run python -m benchmark.make_data FOLDER_WITH_DOWNLOADS

The folder holds Chinook_Sqlite.sqlite, create.sql, airports.csv, runways.csv, countries.csv
and airport-frequencies.csv, from the addresses in README.md. Rows and columns are dropped to
keep the files small. No value is changed or added, except that times of midnight are cut off
dates.
"""

import csv
import re
import sqlite3
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data"
COUNTRIES = ("FI", "IE", "NO", "NZ", "PT", "SE")

CHINOOK = {
    "artists": ("Artist", "ArtistId, Name"),
    "albums": ("Album", "AlbumId, Title, ArtistId"),
    "genres": ("Genre", "GenreId, Name"),
    "tracks": (
        "Track",
        "TrackId, Name, AlbumId, GenreId, Composer, Milliseconds, UnitPrice",
    ),
    "playlists": ("Playlist", "PlaylistId, Name"),
    "playlist_tracks": ("PlaylistTrack", "PlaylistId, TrackId"),
    "employees": ("Employee", "EmployeeId, LastName, FirstName, Title, ReportsTo, HireDate, City"),
    "customers": (
        "Customer",
        "CustomerId, FirstName, LastName, Company, City, State, Country, Email, SupportRepId",
    ),
    "invoices": ("Invoice", "InvoiceId, CustomerId, InvoiceDate, BillingCountry, Total"),
    "invoice_lines": ("InvoiceLine", "InvoiceLineId, InvoiceId, TrackId, UnitPrice, Quantity"),
}
NORTHWIND = {
    "categories": ("Categories", "CategoryID, CategoryName, Description"),
    "suppliers": ("Suppliers", "SupplierID, CompanyName, City, Region, Country"),
    "products": (
        "Products",
        "ProductID, ProductName, SupplierID, CategoryID, UnitPrice, UnitsInStock, UnitsOnOrder, "
        "ReorderLevel, Discontinued",
    ),
    "customers": ("Customers", "CustomerID, CompanyName, ContactName, City, Region, Country"),
    "employees": ("Employees", "EmployeeID, LastName, FirstName, Title, HireDate, City, Country"),
    "shippers": ("Shippers", "ShipperID, CompanyName"),
    "orders": (
        "Orders",
        "OrderID, CustomerID, EmployeeID, OrderDate, RequiredDate, ShippedDate, ShipVia, Freight, "
        "ShipCity, ShipRegion, ShipCountry",
    ),
    "order_details": ("[Order Details]", "OrderID, ProductID, UnitPrice, Quantity, Discount"),
}


def _write(folder: str, name: str, header: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    (DATA / folder).mkdir(parents=True, exist_ok=True)
    with (DATA / folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([[_plain(cell) for cell in row] for row in rows])


def _plain(cell: Any) -> Any:
    return re.sub(r" 00:00:00(\.0+)?$", "", cell) if isinstance(cell, str) else cell


def _tables(db: sqlite3.Connection, folder: str, wanted: dict[str, tuple[str, str]]) -> None:
    for name, (table, columns) in wanted.items():
        rows = db.execute(f"SELECT {columns} FROM {table} ORDER BY rowid").fetchall()
        _write(folder, name, columns.split(", "), rows)


def _pick(rows: list[dict[str, str]], name: str, columns: Sequence[str]) -> None:
    _write("airports", name, columns, [[row[column] for column in columns] for row in rows])


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def main(downloads: Path) -> None:
    chinook = sqlite3.connect(downloads / "Chinook_Sqlite.sqlite")
    _tables(chinook, "chinook", CHINOOK)
    northwind = sqlite3.connect(":memory:")
    northwind.executescript((downloads / "create.sql").read_text(encoding="utf-8-sig"))
    _tables(northwind, "northwind", NORTHWIND)

    airports = [a for a in _read(downloads / "airports.csv") if a["iso_country"] in COUNTRIES]
    ids = {airport["id"] for airport in airports}
    _pick(
        airports,
        "airports",
        ["id", "ident", "type", "name", "elevation_ft", "iso_country", "municipality"]
        + ["scheduled_service", "iata_code"],
    )
    for source, name, columns in (
        ("runways", "runways", ["length_ft", "width_ft", "surface", "lighted", "closed"]),
        ("airport-frequencies", "frequencies", ["type", "description", "frequency_mhz"]),
    ):
        rows = [r for r in _read(downloads / f"{source}.csv") if r["airport_ref"] in ids]
        _pick(rows, name, ["id", "airport_ref", "airport_ident", *columns])
    countries = [c for c in _read(downloads / "countries.csv") if c["code"] in COUNTRIES]
    _pick(countries, "countries", ["code", "name", "continent"])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
