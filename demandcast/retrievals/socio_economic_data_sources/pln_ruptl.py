# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module reads the projected electricity sales, production, load
    factor and peak load of PLN by grid node from the RUPTL 2025-2034
    (Rencana Usaha Penyediaan Tenaga Listrik). The values come from the
    tables (e.g., "Sales (GWh)", "Production (GWh)") of the sheet
    "By_grid_node" of a manually compiled Excel file (manual_downloads/
    pln/RUPTL_2025-2034_Provincial_Demand_1_2.xlsx), where the provincial
    values of the "Proyeksi Kebutuhan Tenaga Listrik" tables of Lampiran
    A, B and C are summed into the eight grid nodes of Indonesia defined
    in shapes/esdm.py (sheet "Grid_node_mapping" of the same file).

    In retrievals.annual_electricity_demand_per_capita, the production of
    the nodes (read_node_production) is used as the demand of Indonesia
    (sum of the nodes) and of the nodes from 2026 to 2034. The historical
    demand (2017 - 2025) is also a production, the annual energy of the
    hourly profiles of electricity_demand_data_sources/esdm.py: the HEESI
    on-grid generation split by the PLN net production of the nodes in
    2017 - 2024, and the RUPTL production of the nodes in 2025
    (esdm.get_ruptl_node_targets). Both cover PLN assets only. The
    national demand rises by 5.0% from 2025 (353.6 TWh) to 2026
    (371.3 TWh).

    The RUPTL row of Kepulauan Riau (IDN_BTM) does not include the Batam
    system (PT PLN Batam) before 2031: its production is 1.2 TWh in 2025,
    compared with 6.2 TWh for Kepulauan Riau and PT PLN Batam together
    in the 2025 targets of esdm, and it jumps to 6.0 TWh in 2031. Until
    BTM_EXCLUDES_BATAM_UNTIL (2030), the production of IDN_BTM is
    therefore interpolated linearly between 2025 and 2031, and the other
    nodes are the RUPTL values as they are (read_node_production). Set
    BTM_EXCLUDES_BATAM_UNTIL to None to use the RUPTL production of
    IDN_BTM as it is (2026 - 2034).

    The sales-based functions (read_node_sales, read_national_sales,
    get_node_shares, with HOLD_HISTORICAL_BTM_SHARE_UNTIL) are kept but
    no longer used for the demand per capita.

    Source: PT PLN (Persero), RUPTL 2025-2034.
"""

import functools
import logging
import os

import pandas

import retrievals.electricity_demand_data_sources.esdm as esdm

# Define the Excel file, the sheet and the title of the table of the
# projected sales of the grid nodes.
FILE_PATH = os.path.join(
    os.path.dirname(__file__),
    "manual_downloads",
    "pln",
    "RUPTL_2025-2034_Provincial_Demand_1_2.xlsx",
)
SHEET_NAME = "By_grid_node"

# Define the titles of the tables of the sheet (the start of the text in
# the first column of the title row), and the start of the name of the
# total row of the tables (second column).
SALES_TABLE_TITLE = "Sales (GWh)"
PRODUCTION_TABLE_TITLE = "Production (GWh)"
LOAD_FACTOR_TABLE_TITLE = "Load factor, production-weighted"
PEAK_TABLE_TITLE = "Average node peak load (MW)"
TOTAL_ROW_PREFIX = "Indonesia ("

# Define the first and last years of the RUPTL projection used for the
# future demand.
FIRST_YEAR_OF_PROJECTION = 2026
LAST_YEAR_OF_PROJECTION = 2034

# Define the last year in which the share of IDN_BTM in the RUPTL sales
# is held at its average share in the historical PLN sales (None to use
# the RUPTL sales of the nodes as they are). Used by get_node_shares
# only, which is no longer used for the demand per capita (see
# BTM_EXCLUDES_BATAM_UNTIL for the production).
HOLD_HISTORICAL_BTM_SHARE_UNTIL = 2030
BTM_CODE = "IDN_BTM"

# Define the last year in which the RUPTL production of IDN_BTM
# excludes PT PLN Batam. Its production is interpolated linearly between
# the first year of the RUPTL (2025, with Batam, from esdm) and the
# year after BTM_EXCLUDES_BATAM_UNTIL (2031). None to use the RUPTL
# production of IDN_BTM as it is.
BTM_EXCLUDES_BATAM_UNTIL = 2030

# Define the code of Indonesia.
CODE = "IDN"


def get_codes() -> list[str]:
    """
    Get the codes of the grid nodes with RUPTL data.

    Returns
    -------
    list[str]
        The codes of the grid nodes.
    """
    return list(esdm.CODES_OF_NODES.values())


@functools.lru_cache(maxsize=None)
def read_node_table(title: str, additive: bool = True) -> pandas.DataFrame:
    """
    Read a table of the grid nodes from the sheet SHEET_NAME of
    FILE_PATH (RUPTL provincial demand).

    Parameters
    ----------
    title : str
        The start of the title of the table (e.g., SALES_TABLE_TITLE).
    additive : bool, optional
        Whether the nodes add up to the total row of the table (sales,
        production). If True, this is checked.

    Returns
    -------
    pandas.DataFrame
        The values of the table, with the codes of the grid nodes as
        index and the years (2025-2034) as columns. The node codes of the
        file may be the codes of the subdivisions (IDN_JAW) or the codes
        of the grid nodes (ID-JAW).

    Raises
    ------
    ValueError
        If the table, a grid node or a value is missing, or if the nodes
        of an additive table do not add up to its total row.
    """
    logging.info(f"Reading the table {title!r} of {os.path.basename(FILE_PATH)}.")

    sheet = pandas.read_excel(FILE_PATH, sheet_name=SHEET_NAME, header=None)
    first_column = sheet[0].astype(str).str.strip()

    # Find the table: its title, then the header row with the years.
    title_rows = sheet.index[first_column.str.startswith(title)].tolist()
    if len(title_rows) != 1:
        raise ValueError(
            f"The table {title!r} was not found in the sheet "
            f"{SHEET_NAME} of {FILE_PATH}."
        )
    header_row = title_rows[0] + 1
    header = sheet.loc[header_row]
    year_columns = {
        column: int(float(value))
        for column, value in header.items()
        if str(value)[:4].isdigit()
    }

    # Read the rows of the table until the total row.
    node_codes = get_codes()
    codes_of_names = {code: code for code in node_codes} | dict(
        esdm.CODES_OF_NODES
    )
    rows = {}
    total = None
    for row in range(header_row + 1, len(sheet)):
        name = first_column[row]
        if name in codes_of_names:
            rows[codes_of_names[name]] = sheet.loc[row, list(year_columns)]
        elif str(sheet.loc[row, 1]).strip().startswith(TOTAL_ROW_PREFIX):
            total = (
                sheet.loc[row, list(year_columns)]
                .rename(year_columns)
                .astype(float)
            )
            break

    missing = set(node_codes) - set(rows)
    if missing or total is None:
        raise ValueError(
            f"The grid nodes {sorted(missing)} or the total row were not "
            f"found in the table {title!r} of {FILE_PATH}."
        )

    table = (
        pandas.DataFrame(rows)
        .T.rename(columns=year_columns)
        .astype(float)
        .loc[node_codes]
    )
    if table.isna().any().any():
        raise ValueError(f"Missing values in the table {title!r} of {FILE_PATH}.")

    # Check that the nodes add up to the total row of the table.
    if additive:
        difference = (table.sum() - total).abs().max()
        if difference > 1:
            raise ValueError(
                f"The grid nodes do not add up to the total of the table "
                f"{title!r} in {FILE_PATH} (difference: {difference:.0f})."
            )

    table.index.name = "Code"
    table.columns.name = "Year"
    return table


def read_node_sales() -> pandas.DataFrame:
    """
    Read the projected electricity sales of the grid nodes.

    Returns
    -------
    pandas.DataFrame
        The projected sales in GWh, with the codes of the grid nodes as
        index and the years (2025-2034) as columns.
    """
    return read_node_table(SALES_TABLE_TITLE)


def read_national_sales() -> pandas.Series:
    """
    Read the projected electricity sales of Indonesia.

    Returns
    -------
    pandas.Series
        The projected sales in GWh (sum of the grid nodes), with the
        years (2025-2034) as index.
    """
    return read_node_sales().sum().rename(CODE)


@functools.lru_cache(maxsize=1)
def read_node_production() -> pandas.DataFrame:
    """
    Read the projected electricity production of the grid nodes.

    The first year (2025) is the production of the RUPTL node targets of
    the 2025 profiles (esdm.get_ruptl_node_targets), including PT PLN
    Batam in IDN_BTM. From 2026, the "Production (GWh)" table of the
    sheet "By_grid_node" is used, except IDN_BTM until
    BTM_EXCLUDES_BATAM_UNTIL (2030), whose RUPTL row excludes Batam: its
    production is interpolated linearly between 2025 and 2031.

    The result is cached: copy it before changing it.

    Returns
    -------
    pandas.DataFrame
        The projected production in GWh, with the codes of the grid
        nodes as index and the years (2025 - 2034) as columns.
    """
    #Copy, as read_node_table is cached
    production = read_node_table(PRODUCTION_TABLE_TITLE).copy()
    first_year = production.columns.min()

    production[first_year] = esdm.get_ruptl_node_targets(first_year)[
        "production"
    ].reindex(production.index)

    if BTM_EXCLUDES_BATAM_UNTIL is not None:
        years = [
            year 
            for year in production.columns
            if first_year < year <= BTM_EXCLUDES_BATAM_UNTIL
        ]
        production.loc[BTM_CODE,years] = float('nan')
        production.loc[BTM_CODE] = (
            production.loc[BTM_CODE].astype(float).interpolate()
        )
    return production

def read_national_production() -> pandas.Series:
    """
    Read the projected electricity production of Indonesia.

    Returns
    -------
    pandas.Series
        The projected production in GWh (sum of the grid nodes of
        read_node_production), with the years (2025-2034) as index.
    """
    return read_node_production().sum().rename(CODE)

def get_node_production_shares(years: list[int]) -> pandas.DataFrame:
    """
    Get the share of each grid node in the projected production of
    Indonesia.

    The share of a year in the RUPTL (2025-2034) is the production of
    the node divided by the production of all nodes
    (read_node_production). The years before the first year of the
    RUPTL use the share of the first year, and the years after the last
    year use the share of the last year (2034).

    Parameters
    ----------
    years : list[int]
        The years of interest.

    Returns
    -------
    pandas.DataFrame
        The shares, with the codes of the grid nodes as index and the
        years as columns. The shares of each year sum to 1.
    """

    nodes = read_node_production()
    shares = nodes / nodes.sum()
    first_year, last_year = shares.columns.min(), shares.columns.max()
    used_years = [min(max(year, first_year), last_year) for year in years]
    return shares[used_years].set_axis(years, axis=1)


def read_projected_node_targets() ->  dict[str, pandas.DataFrame]:
    """
    Read the projected production and average peak load of the grid nodes.

    The production is that of read_node_production ("Production (GWh)"
    table of the sheet "By_grid_node", with IDN_BTM interpolated until
    BTM_EXCLUDES_BATAM_UNTIL). The peak load is the "Average node peak
    load (MW)" table, except IDN_BTM until BTM_EXCLUDES_BATAM_UNTIL,
    whose RUPTL row excludes PT PLN Batam: its peak is its production at
    the RUPTL load factor of Kepulauan Riau, as in
    esdm.get_ruptl_node_targets.

    Returns
    -------
    dict[str, pandas.DataFrame]
        "production" (GWh) and "peak_load" (MW), each with the codes of
        the grid nodes as index and the years FIRST_YEAR_OF_PROJECTION -
        LAST_YEAR_OF_PROJECTION (2026-2034) as columns.
    """
    # Copy the cached tables before changing them
    production = read_node_production().copy()
    peak_load = read_node_table(PEAK_TABLE_TITLE, additive = False).copy()
    load_factor = read_node_table(LOAD_FACTOR_TABLE_TITLE, additive = False).copy()

    # Peak of IDN_BTM with Batam, while the RUPTL row excludes Batam
    if BTM_EXCLUDES_BATAM_UNTIL is not None:
        btm_years = [
            year 
            for year in peak_load.columns
            if FIRST_YEAR_OF_PROJECTION <= year <= BTM_EXCLUDES_BATAM_UNTIL
        ]
        peak_load.loc[BTM_CODE,btm_years] = (
            production.loc[BTM_CODE, btm_years] * 1000 / (load_factor.loc[BTM_CODE, btm_years] * esdm.RUPTL_HOURS_PER_YEAR)
        )

    years = [
        year
        for year in production.columns
        if FIRST_YEAR_OF_PROJECTION <= year <= LAST_YEAR_OF_PROJECTION 
    ]

    return {"production":production[years], "peak_load":peak_load[years]}

def get_node_shares(years: list[int]) -> pandas.DataFrame:
    """
    Get the share of each grid node in the projected sales of Indonesia.

    The share of a year in the RUPTL (2025-2034) is the sales of the node
    divided by the sales of all nodes. The years before the first year
    of the RUPTL use the share of the first year, and the years after the
    last year use the share of the last year (2034). Until
    HOLD_HISTORICAL_BTM_SHARE_UNTIL, the share of IDN_BTM is its average
    share in the historical PLN sales, and the shares of the other nodes
    are rescaled so that the shares sum to 1.

    Parameters
    ----------
    years : list[int]
        The years of interest.

    Returns
    -------
    pandas.DataFrame
        The shares, with the codes of the grid nodes as index and the
        years as columns. The shares of each year sum to 1.
    """
    nodes = read_node_sales()
    shares = nodes / nodes.sum()

    if HOLD_HISTORICAL_BTM_SHARE_UNTIL is not None:
        btm_share = esdm.get_average_energy_shares()[BTM_CODE]
        held_years = [
            year
            for year in shares.columns
            if year <= HOLD_HISTORICAL_BTM_SHARE_UNTIL
        ]
        others = [code for code in shares.index if code != BTM_CODE]
        shares.loc[others, held_years] = (
            shares.loc[others, held_years]
            / shares.loc[others, held_years].sum()
            * (1 - btm_share)
        )
        shares.loc[BTM_CODE, held_years] = btm_share

    first_year, last_year = shares.columns.min(), shares.columns.max()
    used_years = [min(max(year, first_year), last_year) for year in years]
    return shares[used_years].set_axis(years, axis=1)
