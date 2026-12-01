# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module reads the projected annual electricity generation of
    Singapore from the Energy Market Authority (EMA), "Electricity
    Demand and Supply Outlook 2025" information paper, Table 1b
    "Projected Total Generation in 10-year EDF (GWh)" on page 5. The
    table gives, for 2025 to 2034, the generation needed to meet the
    Base Electricity Demand Forecast (EDF) and the Upper-bound EDF. The
    generation is the gross generation of the generation companies and
    of the consumers with own or embedded generation, including solar,
    rounded to the nearest 100 GWh. It is based on the information
    available as of October 2025.

    The projected generation of the selected scenario (BASE or UPPER)
    is used as the projected annual electricity demand of Singapore in
    retrievals.annual_electricity_demand_per_capita, from
    FIRST_YEAR_OF_PROJECTION (2026) to 2034.

    The module also reads Table 1a "Projected System Peak Demand in
    10-year EDF (GW)" on page 4 (same years and scenarios, rounded to
    one decimal place). 
    
    In forecast.py, the forecasted hourly load of
    Singapore can be reshaped so that its annual peak is the projected
    peak of a scenario (scenario_for_peak_load_sgp in forecast_config.yaml),
    keeping its annual energy. The scenario of the peak must be the
    scenario of the generation used as annual demand
    (check_scenario_of_generation).

    Source: https://www.ema.gov.sg/resources/industry-reports
"""

import logging
import os
import re

import pandas
from pypdf import PdfReader

# Define the path of the PDF file of the EMA.
FILE_PATH = os.path.join(
    os.path.dirname(__file__),
    "manual_downloads",
    "ema",
    "EMA-Regulations-Policies-Info-Paper-On-Electricity-Demand-And-Supply-Outlook-2025.pdf",
)

# Define the page (1-based) and the title of Table 1b (generation, GWh).
PAGE_NUMBER = 5
TABLE_TITLE = "Table 1b"

# Define the page (1-based) and the title of Table 1a (system peak
# demand, GW).
PEAK_PAGE_NUMBER = 4
PEAK_TABLE_TITLE = "Table 1a"

# Define the first year in which the projected generation is used as the
# annual demand of Singapore (the years before are extrapolated from the
# last historical year with the IAMC growth rates).
FIRST_YEAR_OF_PROJECTION = 2026

# Define the relative tolerance used to recognise the projected
# generation of a scenario in an annual demand (the generation of the
# EMA is rounded to the nearest 100 GWh, and the annual demand built
# from it is equal to it).
GENERATION_TOLERANCE = 0.0005

# Define the scenarios, in the order of the columns of Table 1b.
SCENARIOS = {"BASE": "Base EDF", "UPPER": "Upper-bound EDF"}

# Define the code of Singapore.
CODE = "SGP"


def get_scenarios() -> list[str]:
    """
    Get the scenarios of the EMA projection used in the model.

    Returns
    -------
    list[str]
        The scenarios: BASE (generation to meet the Base EDF) and UPPER
        (generation to meet the Upper-bound EDF).
    """
    return list(SCENARIOS)


def _read_table(
    page_number: int, table_title: str, value_pattern: str, scenario: str
) -> pandas.Series:
    """
    Read a table of the EMA by year, with one column per scenario.

    Parameters
    ----------
    page_number : int
        The page (1-based) of the table in the PDF.
    table_title : str
        The title of the table (e.g., "Table 1b").
    value_pattern : str
        The regular expression of a value (e.g., one that matches
        "61,600" or "8.5").
    scenario : str
        The scenario: BASE (first column) or UPPER (second column).

    Returns
    -------
    pandas.Series
        The values of the scenario, with the years as index.

    Raises
    ------
    ValueError
        If the scenario is not available or if the table cannot be read.
    """
    scenario = scenario.upper()
    if scenario not in SCENARIOS:
        raise ValueError(
            f"scenario must be one of the following: {list(SCENARIOS)}."
        )

    text = PdfReader(FILE_PATH).pages[page_number - 1].extract_text()
    if table_title not in text:
        raise ValueError(
            f"{table_title} was not found on page {page_number} of {FILE_PATH}."
        )

    # Read the rows of the table, e.g., "2026 61,600 65,400", after the
    # title of the table.
    rows = re.findall(
        rf"^\s*(20\d{{2}})\s+({value_pattern})\s+({value_pattern})\s*$",
        text.split(table_title, 1)[1],
        flags=re.MULTILINE,
    )
    if not rows:
        raise ValueError(
            f"No rows of {table_title} were read on page {page_number} of "
            f"{FILE_PATH}."
        )

    column = list(SCENARIOS).index(scenario) + 1
    values = pandas.Series(
        {int(row[0]): float(row[column].replace(",", "")) for row in rows},
        name=CODE,
    ).sort_index()
    values.index.name = "Year"

    # Check that the years are consecutive.
    expected_years = list(range(values.index.min(), values.index.max() + 1))
    if values.index.tolist() != expected_years:
        raise ValueError(
            f"The years of {table_title} are not consecutive: "
            f"{values.index.tolist()}."
        )

    return values


def read_projected_generation(scenario: str = "BASE") -> pandas.Series:
    """
    Read the projected annual electricity generation of Singapore.

    Parameters
    ----------
    scenario : str
        The scenario of the EMA projection: BASE (Base EDF) or UPPER
        (Upper-bound EDF).

    Returns
    -------
    pandas.Series
        The projected annual electricity generation in GWh (Table 1b),
        with the years as index.

    Raises
    ------
    ValueError
        If the scenario is not available or if Table 1b cannot be read.
    """
    logging.info(
        "Reading the projected generation to meet the "
        f"{SCENARIOS.get(scenario.upper(), scenario)} of Singapore from the EMA."
    )
    return _read_table(PAGE_NUMBER, TABLE_TITLE, r"[\d,]+", scenario)


def read_projected_peak_load(scenario: str = "BASE") -> pandas.Series:
    """
    Read the projected annual system peak demand of Singapore.

    Parameters
    ----------
    scenario : str
        The scenario of the EMA projection: BASE (Base EDF) or UPPER
        (Upper-bound EDF).

    Returns
    -------
    pandas.Series
        The projected peak demand in MW (Table 1a, in GW rounded to one
        decimal place, x 1000), with the years as index.

    Raises
    ------
    ValueError
        If the scenario is not available or if Table 1a cannot be read.
    """
    logging.info(
        "Reading the projected peak demand of the "
        f"{SCENARIOS.get(scenario.upper(), scenario)} of Singapore from the EMA."
    )
    peak = _read_table(PEAK_PAGE_NUMBER, PEAK_TABLE_TITLE, r"\d+(?:\.\d+)?", scenario)
    return peak * 1000


def check_scenario_of_generation(
    annual_demand: float, year: int, scenario: str
) -> None:
    """
    Check that an annual demand is the projected generation of a scenario.

    The annual demand of Singapore in the forecast is the projected
    generation of the EMA scenario used when assembling the data (from
    FIRST_YEAR_OF_PROJECTION). This function checks that it is the
    generation of the given scenario (e.g., the scenario of the peak
    load), within GENERATION_TOLERANCE.

    Parameters
    ----------
    annual_demand : float
        The annual demand of Singapore in the year, in GWh.
    year : int
        The year.
    scenario : str
        The scenario that the annual demand must follow (BASE or UPPER).

    Raises
    ------
    ValueError
        If the annual demand is the generation of another scenario
        (scenario mismatch), or of no scenario (the annual demand does
        not come from the EMA projection).
    """
    scenario = scenario.upper()
    generation = {
        name: read_projected_generation(name).get(year) for name in SCENARIOS
    }
    matches = [
        name
        for name, value in generation.items()
        if value is not None
        and abs(annual_demand / value - 1) <= GENERATION_TOLERANCE
    ]
    described = ", ".join(
        f"{name} {value:,.0f} GWh"
        for name, value in generation.items()
        if value is not None
    )
    if not matches:
        raise ValueError(
            f"The annual demand of {CODE} in {year} ({annual_demand:,.0f} "
            f"GWh) is not the projected generation of any EMA scenario "
            f"({described}), so its scenario cannot be checked against the "
            f"scenario of the peak load ({scenario}). Assemble the data with "
            "an EMA scenario of annual electricity demand per capita "
            "(e.g., EMA-BASE-SSP2-Baseline) and the same SSP for the "
            "population, or set scenario_for_peak_load_sgp to null."
        )
    if scenario not in matches:
        raise ValueError(
            f"Scenario mismatch for {CODE} in {year}: the peak load is "
            f"{scenario} ({SCENARIOS[scenario]}), but the annual demand "
            f"({annual_demand:,.0f} GWh) is the generation of "
            f"{' / '.join(matches)} ({described})."
        )
