# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.
Script owner: Giang Vu

Description:

    This module reads the projected annual electricity generation, peak
    load (Pmax) and minimum load (Pmin) of Vietnam and of its three
    regions (VNM_NOR, VNM_CEN, VNM_SOU) for 2020 to 2045, from the
    annual series of the sheet "Shares & produced" (title "Annual series
    (all years, same method)", from row 25) of a manually prepared Excel
    file based on the Power Development Plan VIII (PDP VIII) of the
    Ministry of Industry and Trade (MOIT), base load scenario, with the
    produced electricity of 2030 adjusted to the lower bound of the
    revised PDP VIII (2025). See the sheet "README" of the file for the
    method and caveats:
    - the national produced electricity (Điện sản xuất) and the national
      Pmax and Pmin are published for 2025, 2030, 2035, 2040 and 2045
      (Table 6.5) and interpolated for the other years;
    - the regional produced electricity is the national value multiplied
      by the regional share of commercial electricity (Điện thương phẩm,
      Table 6.6);
    - the regional Pmax and Pmin are calculated (not published) from the
      regional produced electricity with the national load factor and
      Pmin/Pmax ratio. So the national Pmax and Pmin are the sums of the
      regional values (the national values of Table 6.5).

    The regions of the file are mapped to the codes of the model with
    the sheet "Grid_code_mapping".

    The projected generation is used as the projected annual electricity
    demand of Vietnam and its regions in
    retrievals.annual_electricity_demand_per_capita, from
    FIRST_YEAR_OF_PROJECTION (2026) to LAST_YEAR_OF_PROJECTION (2045).
    In forecast.py, the forecasted hourly load of each complete year of
    the same period is reshaped to the projected Pmax and Pmin, and
    scaled to the projected generation.

    Source: Thuyết minh Quy hoạch phát triển điện lực quốc gia thời kỳ
    2021-2030, tầm nhìn 2045 (Viện Năng lượng)
"""

import functools
import logging
import os

import pandas

# Define the path of the Excel file with the projected demand.
FILE_PATH = os.path.join(
    os.path.dirname(__file__),
    "manual_downloads",
    "moit",
    "PDP8_2023_base_case_demand_interpolated.xlsx",
)

# Define the sheet with the annual series, the title of the annual
# series (the header of the table is on the next row), and the sheet
# mapping the regions of the file to the codes of the model.
SHEET_NAME = "Shares & produced"
TABLE_TITLE = "Annual series"
MAPPING_SHEET_NAME = "Grid_code_mapping"

# Define the first and last years in which the projection is used.
FIRST_YEAR_OF_PROJECTION = 2026
LAST_YEAR_OF_PROJECTION = 2045

# Define the code of Vietnam.
CODE = "VNM"

# Define the columns of the annual series. The regional columns end
# with the name of the region in the file (e.g., "Miền Bắc").
NATIONAL_GENERATION_COLUMN = "Điện sản xuất national (GWh)"
REGIONAL_COLUMN_TEMPLATES = {
    "generation": "Điện sản xuất {region} (GWh)",
    "peak": "Pmax {region} (GW)",
    "minimum": "Pmin {region} (GW)",
}


@functools.lru_cache(maxsize=1)
def read_region_codes() -> dict[str, str]:
    """
    Read the codes of the regions of Vietnam in the MOIT file.

    Returns
    -------
    dict[str, str]
        The names of the regions in the file (e.g., "Miền Bắc"), with
        their codes (e.g., VNM_NOR).
    """
    mapping = pandas.read_excel(FILE_PATH, sheet_name=MAPPING_SHEET_NAME)
    return dict(
        zip(
            mapping["Grid code name"].str.strip(),
            mapping["Grid code"].str.strip(),
        )
    )


def get_codes() -> list[str]:
    """
    Get the codes of Vietnam and its regions with projected demand.

    Returns
    -------
    list[str]
        The code of Vietnam and the codes of its regions.
    """
    return [CODE] + list(read_region_codes().values())


@functools.lru_cache(maxsize=1)
def _read_annual_series() -> pandas.DataFrame:
    """
    Read the annual series of the sheet "Shares & produced".

    Returns
    -------
    pandas.DataFrame
        The annual series, with the years as index and the columns of
        the sheet.

    Raises
    ------
    ValueError
        If the annual series or one of its columns is not found.
    """
    logging.info(
        "Reading the projected generation, Pmax and Pmin of Vietnam from "
        "the PDP VIII of the MOIT."
    )
    sheet = pandas.read_excel(FILE_PATH, sheet_name=SHEET_NAME, header=None)

    # Find the title of the annual series. The header is on the next row.
    first_column = sheet[0].astype(str).str.strip()
    title_rows = sheet.index[first_column.str.startswith(TABLE_TITLE)]
    if title_rows.empty:
        raise ValueError(
            f"The table {TABLE_TITLE!r} was not found in the sheet "
            f"{SHEET_NAME} of {FILE_PATH}."
        )
    header_row = title_rows[0] + 1
    table = sheet.iloc[header_row + 1 :].copy()
    table.columns = sheet.iloc[header_row].astype(str).str.strip()

    # Keep the rows with a year.
    years = pandas.to_numeric(table["Year"], errors="coerce")
    table = table[years.notna()].copy()
    table.index = years[years.notna()].astype(int)
    table.index.name = "Year"

    # Check that all the columns are available.
    expected_columns = [NATIONAL_GENERATION_COLUMN] + [
        template.format(region=region)
        for region in read_region_codes()
        for template in REGIONAL_COLUMN_TEMPLATES.values()
    ]
    missing = set(expected_columns) - set(table.columns)
    if missing:
        raise ValueError(
            f"The columns {sorted(missing)} were not found in the table "
            f"{TABLE_TITLE!r} of the sheet {SHEET_NAME} of {FILE_PATH}."
        )

    return table[expected_columns].astype(float)


def _read_regional_variable(variable: str) -> pandas.DataFrame:
    """
    Read a variable of the regions of Vietnam, with Vietnam as the sum.

    Parameters
    ----------
    variable : str
        The variable: generation, peak or minimum.

    Returns
    -------
    pandas.DataFrame
        The values in the unit of the file, with the codes as index and
        the years as columns.
    """
    table = _read_annual_series()
    template = REGIONAL_COLUMN_TEMPLATES[variable]
    regional = pandas.DataFrame(
        {
            code: table[template.format(region=region)]
            for region, code in read_region_codes().items()
        }
    ).T
    national = regional.sum().rename(CODE).to_frame().T
    values = pandas.concat([national, regional])
    values.index.name = "Code"
    values.columns.name = "Year"
    return values


@functools.lru_cache(maxsize=1)
def read_projected_generation() -> pandas.DataFrame:
    """
    Read the projected annual electricity generation of Vietnam and its
    regions.

    Returns
    -------
    pandas.DataFrame
        The projected annual electricity generation in GWh, with the
        codes as index and the years as columns.

    Raises
    ------
    ValueError
        If the regions do not add up to the national generation.
    """
    generation = _read_regional_variable("generation")

    # Check that the regions add up to the national generation.
    national = _read_annual_series()[NATIONAL_GENERATION_COLUMN]
    difference = (generation.loc[CODE] - national).abs().max()
    if difference > 1:
        raise ValueError(
            "The regions do not add up to the generation of Vietnam in "
            f"{FILE_PATH} (difference: {difference:.0f} GWh)."
        )

    return generation


def read_projected_peak_load() -> pandas.DataFrame:
    """
    Read the projected annual peak load (Pmax) of Vietnam and its
    regions. The national value is the sum of the regional values.

    Returns
    -------
    pandas.DataFrame
        The projected peak load in MW, with the codes as index and the
        years as columns.
    """
    return _read_regional_variable("peak") * 1000


def read_projected_minimum_load() -> pandas.DataFrame:
    """
    Read the projected annual minimum load (Pmin) of Vietnam and its
    regions. The national value is the sum of the regional values.

    Returns
    -------
    pandas.DataFrame
        The projected minimum load in MW, with the codes as index and the
        years as columns.
    """
    return _read_regional_variable("minimum") * 1000
