# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module reads the projected annual electricity demand (energy)
    and peak load of Peninsular Malaysia (MYS_PEN) and Sabah (MYS_SAB)
    from the manually prepared workbook
    Malaysia_generation_peak_by_region_projection_2026_2030.xlsx, one
    sheet per subdivision ("MYS_PEN" and "MYS_SAB"):

    - MYS_PEN, table "MYS_PEN : Electricity sales" (GWh): the projected
      electricity sales of the Single Buyer outlook (2026 and 2035,
      interpolated with a constant growth rate). The sales are used
      instead of the projected generation of the sheet (sales x the
      average TNB generation / sales factor, 1.244), because the
      generation includes losses and own use while the projected peak
      is a system demand: with the generation, the load factor would be
      96.6 - 98.0%, against about 78% with the sales, close to the
      measured GSO load. Table "MYS_PEN : Peak load" (MW): the Single
      Buyer peak demand of 2026 and 2035, interpolated with a constant
      growth rate.
    - MYS_SAB, table "MYS_SAB : Forecast electricity generation ..."
      (GWh), column "Annual electricity generation": the consumption
      grown at the CAGR of the Sabah Energy RAMP 2040 (4.8%), divided by
      1 - the average generation / consumption losses of eStatistik.
      Table "MYS_SAB: Peak load forecast" (MW): the peak demand of 2025
      grown at the CAGR of the RAMP 2040 (3.36%).

    Sarawak (MYS_SAR) has no projection: it follows the default mode.

    Only FIRST_YEAR_OF_PROJECTION (2026) to LAST_YEAR_OF_PROJECTION
    (2030) are used, although the MYS_PEN tables go to 2035:
    - in retrievals.annual_electricity_demand_per_capita, the projected
      energy is the annual electricity demand of these years (divided by
      the projected population); after 2030, the value of 2030 is
      extrapolated with the growth rates of the IAMC scenario of
      Malaysia;
    - in forecast.py, the forecasted hourly load of each complete local
      year of 2026 - 2030 is scaled to the projected energy and reshaped
      to the projected peak load, keeping that energy.

    Sources: Single Buyer, https://www.singlebuyer.com.my/market/market-data/demand;
    TNB Integrated Annual Reports; Sabah Energy Roadmap and Master Plan
    (RAMP) 2040; DOSM eStatistik.
"""

import functools
import os

import pandas

# Define the path of the workbook.
FILE_PATH = os.path.join(
    os.path.dirname(__file__),
    "manual_downloads",
    "tnb",
    "Malaysia_generation_peak_by_region_projection_2026_2030.xlsx",
)

# Define the years of the projection that are used.
FIRST_YEAR_OF_PROJECTION = 2026
LAST_YEAR_OF_PROJECTION = 2030

# Define, for each subdivision, the tables of its sheet: the start of
# the title (the header of the table is on the next row, the table ends
# at the first row of another subdivision or empty) and the column of
# the values. Titles are compared without spaces and case.
TABLES = {
    "MYS_PEN": {
        "energy": ("MYS_PEN : Electricity sales", "Value"),
        "peak_load": ("MYS_PEN : Peak load", "Value"),
    },
    "MYS_SAB": {
        "energy": (
            "MYS_SAB : Forecast electricity generation",
            "Annual electricity generation",
        ),
        "peak_load": ("MYS_SAB: Peak load forecast", "Value"),
    },
}


def get_codes() -> list[str]:
    """
    Get the codes of the subdivisions with a projection.

    Returns
    -------
    list[str]
        MYS_PEN and MYS_SAB.
    """
    return list(TABLES)


def _normalize(text: object) -> str:
    """
    Remove the spaces of a text and convert it to lower case.

    Parameters
    ----------
    text : object
        The text (e.g., the value of a cell).

    Returns
    -------
    str
        The normalized text.
    """
    return "".join(str(text).split()).lower()


def _read_table(code: str, variable: str) -> pandas.Series:
    """
    Read a projected variable of a subdivision.

    Parameters
    ----------
    code : str
        The code of the subdivision (MYS_PEN or MYS_SAB).
    variable : str
        The variable: "energy" (GWh) or "peak_load" (MW).

    Returns
    -------
    pandas.Series
        The values of FIRST_YEAR_OF_PROJECTION to LAST_YEAR_OF_PROJECTION,
        with the years as index.

    Raises
    ------
    ValueError
        If the table, its columns, or a year of the projection is
        missing.
    """
    title, value_column = TABLES[code][variable]
    sheet = pandas.read_excel(FILE_PATH, sheet_name=code, header=None)

    # Find the title of the table.
    first_cells = sheet.iloc[:, 0].map(_normalize)
    title_rows = sheet.index[first_cells.str.startswith(_normalize(title))]
    if title_rows.empty:
        raise ValueError(f"Table '{title}' not found in sheet '{code}'.")
    header_row = title_rows[0] + 1

    # Read the rows of the subdivision after the header.
    table = sheet.iloc[header_row + 1 :].copy()
    table.columns = sheet.iloc[header_row].astype(str).str.strip()
    is_row_of_code = first_cells.loc[table.index] == _normalize(code)
    end = (
        is_row_of_code.to_numpy().argmin()
        if not is_row_of_code.all()
        else len(table)
    )
    table = table.iloc[:end]

    missing = sorted({"Year", value_column} - set(table.columns))
    if missing:
        raise ValueError(
            f"Columns {missing} not found in table '{title}' of sheet '{code}'."
        )

    values = pandas.Series(
        pandas.to_numeric(table[value_column], errors="coerce").to_numpy(),
        index=pandas.to_numeric(table["Year"], errors="coerce").astype(int),
        name=code,
    )
    years = range(FIRST_YEAR_OF_PROJECTION, LAST_YEAR_OF_PROJECTION + 1)
    values = values.reindex(years)
    if values.isna().any() or (values <= 0).any():
        raise ValueError(
            f"Table '{title}' of sheet '{code}': missing or non-positive "
            f"values in {FIRST_YEAR_OF_PROJECTION}-{LAST_YEAR_OF_PROJECTION}."
        )
    values.index.name = "year"
    return values


@functools.lru_cache(maxsize=None)
def read_projected_energy() -> pandas.DataFrame:
    """
    Read the projected annual electricity demand (energy).

    Returns
    -------
    pandas.DataFrame
        The energy in GWh, with the codes (MYS_PEN, MYS_SAB) as index and
        the years (2026 - 2030) as columns: the projected sales for
        MYS_PEN, the projected generation for MYS_SAB.
    """
    return pandas.DataFrame(
        {code: _read_table(code, "energy") for code in get_codes()}
    ).T


@functools.lru_cache(maxsize=None)
def read_projected_peak_load() -> pandas.DataFrame:
    """
    Read the projected annual peak load.

    Returns
    -------
    pandas.DataFrame
        The peak load in MW, with the codes (MYS_PEN, MYS_SAB) as index
        and the years (2026 - 2030) as columns.
    """
    return pandas.DataFrame(
        {code: _read_table(code, "peak_load") for code in get_codes()}
    ).T
