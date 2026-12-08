# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module reads the annual maximum demand by utility of Malaysia,
    compiled from the Suruhanjaya Tenaga (Energy Commission)
    MyEnergyStats dashboard in Malaysia_generation_by_region_2006_2025.xlsx
    (manual download), sheet "Maximum demand" (MW): TNB (Peninsular),
    SESB (Sabah) and SEB (Sarawak), 1990 - 2025. The maximum demand of
    SEB is 0 for 2023 - 2025 (missing in the source); zeros are read as
    missing.

    The values are used to reshape the historical load profiles of the
    Malaysian subdivisions (reshape_load_to_maximum_demand), keeping
    their annual energy:

    - MYS_PEN (electricity_demand_data_sources/gso.py): the measured GSO
      load of each year is reshaped to the maximum demand of TNB. Its
      energy is not changed.
    - MYS_SAB and MYS_SAR (electricity_demand_data_sources/
      estatistik.py): the load, already scaled to the monthly
      generation of eStatistik, is reshaped to the maximum demand of
      SESB and SEB.

    Where the maximum demand of a year in the table is missing (SEB,
    2023 - 2025), it is estimated from the load factor (mean load /
    maximum demand) of the load in the last reported years
    (NUMBER_OF_REFERENCE_YEARS), assumed constant:
        maximum demand = mean load of the year / reference load factor
    Years after the table (e.g., the current year) are not reshaped.

    The module also reads the annual final electricity consumption of
    TNB (Peninsular Malaysia) from MyEnergyStats_electricity_extract.xlsx
    (manual download, MyEnergyStats Database tab, Electricity > Final
    Energy Consumption by Sectors > Utility > TNB), sheet
    "Consumption TNB" (GWh), 1990 - 2025 (read_annual_consumption). The
    total is the sum of the published sectors (domestic, commercial,
    industrial, public lighting, mining, export, agriculture), as the
    "Total" column of the sheet is a formula. It is the historical
    annual demand of MYS_PEN in annual_electricity_demand_per_capita.py,
    on the same basis (sales) as the Single Buyer projection of
    tnb_malaysia.py (2025: 133,352 GWh, against 133,350 GWh of TNB units
    sold).

    Source: https://myenergystats.st.gov.my/dashboard
"""

import functools
import logging
import os

import pandas
import utils.time_series

# Define the path of the workbook.
FILE_PATH = os.path.join(
    os.path.dirname(__file__),
    "manual_downloads",
    "tnb",
    "Malaysia_generation_by_region_2006_2025.xlsx",
)

# Define the sheet and map its columns to the demandcast codes.
MAXIMUM_DEMAND_SHEET = "Maximum demand"
MAXIMUM_DEMAND_COLUMNS = {
    "TNB (TNB)": "MYS_PEN",
    "SESB (SESB)": "MYS_SAB",
    "SEB (SEB)": "MYS_SAR",
}

# Define the workbook and the sheets of the final electricity
# consumption by sector, by utility.
CONSUMPTION_FILE_PATH = os.path.join(
    os.path.dirname(__file__),
    "manual_downloads",
    "tnb",
    "MyEnergyStats_electricity_extract.xlsx",
)
CONSUMPTION_SHEETS = {"MYS_PEN": "Consumption TNB"}

TIME_ZONE = "Asia/Kuala_Lumpur"

# Minimum share of the time steps of a year that must be present for
# the load of that year to be reshaped. Below it, the year is kept as
# it is.
MIN_ANNUAL_COVERAGE = 0.9

# Number of last years with a reported maximum demand whose average
# load factor is used to estimate a missing maximum demand. The last
# two years avoid 2020 (COVID-19, and Sep 2020 missing in the GSO
# shape) for Sarawak.
NUMBER_OF_REFERENCE_YEARS = 2


def _read_sheet(
    sheet_name: str,
    columns: dict[str, str] | None,
    file_path: str = FILE_PATH,
) -> pandas.DataFrame:
    """
    Read the yearly table of a sheet.

    The header row is the row whose first cell is "Year"; the table ends
    at the first row without a year. Zeros are read as missing values.

    Parameters
    ----------
    sheet_name : str
        The name of the sheet.
    columns : dict[str, str] | None
        The names of the columns to read, mapped to demandcast codes. If
        None, all the named columns except "Year" and "Total" are read,
        with their own names.
    file_path : str, optional
        The path of the workbook.

    Returns
    -------
    pandas.DataFrame
        The values, indexed by year, with one column per code.
    """
    sheet = pandas.read_excel(file_path, sheet_name=sheet_name, header=None)

    header_rows = sheet.index[
        sheet.iloc[:, 0].astype(str).str.strip() == "Year"
    ]
    if header_rows.empty:
        raise ValueError(f"No 'Year' header found in sheet '{sheet_name}'.")
    header_row = header_rows[0]

    table = sheet.iloc[header_row + 1 :].copy()
    table.columns = sheet.iloc[header_row].astype(str).str.strip()

    # Keep the rows until the first one without a year.
    years = pandas.to_numeric(table["Year"], errors="coerce")
    end = years.isna().to_numpy().argmax() if years.isna().any() else len(years)
    table = table.iloc[:end]

    if columns is None:
        columns = {
            column: column
            for column in table.columns
            if column not in ("Year", "Total", "nan")
        }

    missing = sorted(set(columns) - set(table.columns))
    if missing:
        raise ValueError(f"Columns {missing} not found in sheet '{sheet_name}'.")

    values = (
        table[list(columns)]
        .apply(pandas.to_numeric, errors="coerce")
        .rename(columns=columns)
    )
    values.index = years.iloc[:end].astype(int).to_numpy()
    values.index.name = "year"

    return values.where(values > 0)


@functools.lru_cache(maxsize=None)
def read_maximum_demand() -> pandas.DataFrame:
    """
    Read the annual maximum demand by utility.

    Returns
    -------
    pandas.DataFrame
        The maximum demand in MW, indexed by year, with the columns
        MYS_PEN (TNB), MYS_SAB (SESB) and MYS_SAR (SEB). Missing values
        (zeros in the source) are NaN.
    """
    return _read_sheet(MAXIMUM_DEMAND_SHEET, MAXIMUM_DEMAND_COLUMNS)


@functools.lru_cache(maxsize=None)
def read_annual_consumption(code: str) -> pandas.Series:
    """
    Read the annual final electricity consumption of a utility.

    The consumption is the sum of the published sectors of the sheet of
    the utility (CONSUMPTION_SHEETS).

    Parameters
    ----------
    code : str
        The code of the subdivision (MYS_PEN, i.e., TNB).

    Returns
    -------
    pandas.Series
        The consumption in GWh, indexed by year.
    """
    sectors = _read_sheet(
        CONSUMPTION_SHEETS[code], None, CONSUMPTION_FILE_PATH
    )
    consumption = sectors.sum(axis=1, min_count=1).dropna()
    consumption.name = code
    return consumption


def reshape_load_to_maximum_demand(
    load: pandas.Series, code: str
) -> pandas.Series:
    """
    Reshape the load of each local year to the maximum demand.

    For each local year (Asia/Kuala_Lumpur) with a maximum demand, the
    load is reshaped so that its peak is the maximum demand, keeping its
    energy (utils.time_series.reshape_to_peak):
        reshaped(t) = peak x (load(t) / max load) ** k

    For a year of the table without a maximum demand (0 in the source),
    the peak is estimated as the mean load of the year divided by the
    average load factor (mean load / maximum demand) of the last
    NUMBER_OF_REFERENCE_YEARS years with a reported maximum demand
    before it. Years after the table, years with less than
    MIN_ANNUAL_COVERAGE of their time steps, and years without reference
    years are kept as they are.

    Parameters
    ----------
    load : pandas.Series
        The load in MW, indexed by timezone-aware time, at a regular
        resolution (e.g., 10 minutes).
    code : str
        The code of the subdivision (MYS_PEN, MYS_SAB or MYS_SAR).

    Returns
    -------
    pandas.Series
        The reshaped load in MW, with the same index.
    """
    maximum_demand = read_maximum_demand()[code]

    if (load <= 0).any() or load.isna().any():
        raise ValueError(
            f"{code}: the load must be positive and without missing values "
            "to be reshaped."
        )

    local_index = load.index.tz_convert(TIME_ZONE)
    steps_per_hour = pandas.Timedelta("1h") / local_index.to_series().diff().median()

    # Keep the years of the table with enough time steps.
    years = []
    for year in sorted(set(local_index.year)):
        if year not in maximum_demand.index:
            logging.info(
                f"{code} {year}: not in the maximum demand table. Not "
                "reshaped."
            )
            continue
        hours_in_year = (
            pandas.Timestamp(year + 1, 1, 1) - pandas.Timestamp(year, 1, 1)
        ) / pandas.Timedelta("1h")
        coverage = (local_index.year == year).sum() / (
            hours_in_year * steps_per_hour
        )
        if coverage < MIN_ANNUAL_COVERAGE:
            logging.warning(
                f"{code} {year}: the load covers {coverage:.0%} of the year. "
                "Not reshaped."
            )
            continue
        years.append(year)

    # Load factor of the years with a reported maximum demand. The
    # reshaping keeps the mean load, so it is also the load factor of
    # the reshaped load.
    mean_load = {year: load[local_index.year == year].mean() for year in years}
    load_factors = pandas.Series(
        {
            year: mean_load[year] / maximum_demand[year]
            for year in years
            if pandas.notna(maximum_demand[year])
        },
        dtype=float,
    )

    reshaped_load = load.copy()
    for year in years:
        in_year = local_index.year == year
        load_of_year = load[in_year]

        peak = maximum_demand[year]
        if pandas.isna(peak):
            # Estimate the maximum demand from the load factor of the
            # last reported years before this one.
            reference = load_factors[load_factors.index < year].tail(
                NUMBER_OF_REFERENCE_YEARS
            )
            if reference.empty:
                logging.warning(
                    f"{code} {year}: no maximum demand and no reference "
                    "year to estimate it. Not reshaped."
                )
                continue
            peak = mean_load[year] / reference.mean()
            logging.info(
                f"{code} {year}: no maximum demand. Estimated at "
                f"{peak:,.0f} MW from the mean load of {mean_load[year]:,.0f} "
                f"MW and the load factor {reference.mean():.3f} of "
                f"{', '.join(str(y) for y in reference.index)}."
            )

        # Reshape the load to the maximum demand, keeping its energy.
        original_peak = load_of_year.max()
        load_of_year, exponent = utils.time_series.reshape_to_peak(
            load_of_year, peak
        )
        logging.info(
            f"{code} {year}: reshaped from a peak of {original_peak:,.0f} MW "
            f"to the maximum demand of {peak:,.0f} MW (exponent "
            f"{exponent:.3f}, load factor {load_of_year.mean() / peak:.3f})."
        )

        reshaped_load[in_year] = load_of_year.to_numpy()

    return reshaped_load
