
# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module includes functions to download and extract historical
    population data the World Bank and future population data from the
    IAMC scenarios for the countries of interest. For subdivisions, the
    population data is calculated by aggregating gridded population
    data. If national data is available for the parent country, the
    gridded population of the subdivision is scaled so that the
    subdivisions add up to the national total. 
    
    1. Philippines

    For the grids of the
    Philippines, the shares of the subdivisions/regions are instead taken from
    the census population reported by the PSA. The population data is
    saved into CSV and Parquet files.

    2. Thailand

    For Thailand and its four regions (THA_CEN, THA_NOR, THA_NEA, and
    THA_SOU), the registered population of the National Statistical
    Office (NSO) is used instead of the gridded population:

    - 2012-2025: the population follows the WB (USE_NSO_NATIONAL_TOTAL = False), both national and by
      region;
    - other historical years (before 2012): the national population
      follows the World Bank, and the population of each region is the
      national population multiplied by the average share of the region
      in 2012-2025 (NSO);
    - future years: the national population follows the IIASA SSP
      projection, and the population of each region is the national
      population multiplied by the share of the region in the most
      recent year of the NSO data (2025), so that the regions continue
      from their latest share.

    Caveat: the regional shares are frozen at 2025 for all future years. CEN's share has been rising slowly, and that trend isn't carried forward.

    The NSO registered population is about 8-10% lower than the World
    Bank population, so the national population steps down in 2012 and
    up in 2026. Set USE_NSO_NATIONAL_TOTAL to False to keep the World
    Bank national population in 2012-2025 and use the NSO only to split
    it into regions (with the NSO share of each year).

    3. Indonesia

    The national population of Indonesia (IDN) uses the default data
    (World Bank for historical years, IIASA SSP for future years), so
    that it is consistent with the electricity demand per capita of
    Ember (divided by the World Bank population).

    For its eight grid nodes (IDN_SUM, IDN_BTM, IDN_JAW, IDN_KAL,
    IDN_SUL, IDN_NUS, IDN_MAL, and IDN_PAP), the national population is
    multiplied by the share of the node in the population of
    BPS-Statistics Indonesia, aggregated from the provinces (see
    bps_indonesia), instead of the gridded population:

    - before 2015: World Bank x BPS share of 2015;
    - 2015-2050: World Bank (historical years) or IIASA (future years) x
      BPS share of the same year (BPS Web API for 2015-2019, BPS
      projection 2020-2050 for 2020-2050);
    - after 2050: IIASA x BPS share of 2050.

    The nodes therefore add up to the national population in all years.

    4. Malaysia

    The national population of Malaysia (MYS) uses the default data
    (World Bank for historical years, IIASA SSP for future years).

    Its subdivisions (MYS_PEN, MYS_SAB, and MYS_SAR) use the default
    gridded data, scaled to the national population:

    - historical years: World Bank x gridded share of the subdivision
      (the share of 2020, the last year of gridded data, after 2020);
    - future years: IIASA SSP x gridded SSP share of the subdivision,
      multiplied by a constant ratio (HARMONIZED_FUTURE_POPULATION_CODES,
      see _harmonize_with_historical_population).

    The ratio is the historical population of the subdivision divided by
    its SSP population in the last year of the World Bank data (2025),
    and the same ratio is applied to all future years. The future
    population therefore continues from the historical population and
    keeps the growth of the SSP projection. Without it, the population
    would step down between 2025 and 2026, because the IIASA national
    total is ~3.5% lower than the World Bank, and the gridded SSP share
    of the subdivisions differs from the historical gridded share (e.g.,
    Sarawak: 8.3% historical, 7.6% SSP; ratio ~1.13 with SSP2).

    Caveat: the ratio is kept for all future years, so the difference
    between the historical and SSP data is assumed to be a permanent
    level difference that does not converge over time. The subdivisions
    may not add up to the IIASA national population in future years.
"""

import logging
import os
import functools

import numpy
import pandas
import utils.config
import utils.entities
import utils.geospatial
import utils.scenarios
import utils.time_series
from tqdm import tqdm

import retrievals.socio_economic_data_sources.bps_indonesia as bps_indonesia
import retrievals.socio_economic_data_sources.iiasa as iiasa
import retrievals.socio_economic_data_sources.nso_thailand as nso_thailand
import retrievals.socio_economic_data_sources.psa_philippines as psa_philippines
import retrievals.socio_economic_data_sources.world_bank as world_bank

# Define whether the national population of Thailand follows the NSO in
# the years of the NSO data (True), or the World Bank (False). In both
# cases, the NSO is used to split the national population into regions.
USE_NSO_NATIONAL_TOTAL = False

# Define the available years for gridded population data.
AVAILABLE_HISTORICAL_YEARS_OF_GRIDDED_DATA = list(range(2000, 2021, 5))
AVAILABLE_FUTURE_YEARS_OF_GRIDDED_DATA = list(range(2025, 2101, 5))

# Define the codes whose future population is scaled by a constant
# ratio, so that it continues from the historical population of the
# last year of the World Bank data, keeping the growth of the IIASA SSP
# projection (see _harmonize_with_historical_population). Without it,
# the population of Sarawak steps down by ~12% from 2025 (historical:
# 8.3% gridded share x World Bank) to 2026 (SSP: 7.6% gridded SSP share
# x IIASA, whose national total is 3.5% lower).
HARMONIZED_FUTURE_POPULATION_CODES = ["MYS","MYS_PEN", "MYS_SAB", "MYS_SAR"]


def get_available_scenarios() -> list[str]:
    """
    Get the available future scenarios.

    Returns
    -------
    list[str]
        The available scenarios for the population data: the SSPs of
        IIASA, and the scenarios of the PSA projections for the
        Philippines.
    """
    return ["SSP1", "SSP2", "SSP3", "SSP4", "SSP5"] + (
        psa_philippines.get_projection_scenarios()
    )


def uses_psa_projection(code: str) -> bool:
    """
    Check if the future population of a code comes from the PSA.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for the Philippines and its grids with census data.
    """
    return code == "PHL" or code in psa_philippines.get_codes()


def get_available_scenarios_for_code(code: str) -> list[str]:
    """
    Get the available future scenarios of a country or subdivision.

    The Philippines and its subdivisions use the population projections
    of the PSA, and the other countries and subdivisions use the SSPs
    of IIASA.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    list[str]
        The available scenarios for the population data of the code.
    """
    if uses_psa_projection(code):
        return psa_philippines.get_projection_scenarios()

    return [
        scenario
        for scenario in get_available_scenarios()
        if scenario not in psa_philippines.get_projection_scenarios()
    ]


def _get_share_of_national_gridded_population(
    code: str,
    subdivision_population: pandas.Series,
    gridded_data_arguments: tuple,
) -> pandas.Series:
    """
    Get the share of a subdivision in the national gridded population.

    Aggregated gridded data can under- or overestimate the population
    of a country (e.g., because of coastal grid cells only partially
    within the shape). To correct for this, the share of the
    subdivision in the gridded population of its parent country is
    multiplied by the national population.

    NOTE: 
    - Years after 2020: The gridded data stops at 2020, so the 2020 regional shares are applied to later year's WB total.
    Before this, those years stayed flat at 2020 values. 
    - Future: the same share method, scaled to the IIASA projection for the same scenario.
    (The Philippines and its grids use the PSA projection instead.)


    Parameters
    ----------
    code : str
        The code of the subdivision of interest.
    subdivision_population : pandas.Series
        The gridded population of the subdivision.
    gridded_data_arguments : tuple
        The arguments passed to get_total_value_from_gridded_data after
        the variable and the code.

    Returns
    -------
    pandas.Series
        The share of the subdivision in the gridded population of its
        parent country.
    """
    country_code = code.split("_")[0]

    # Get the gridded population of the parent country.
    national_gridded_population = (
        utils.geospatial.get_total_value_from_gridded_data(
            "population", country_code, *gridded_data_arguments
        )
    )

    logging.info(
        f"Scaling the gridded population of {code} to the national "
        f"population of {country_code}."
    )

    # Calculate and return the share of the subdivision in the gridded
    # population of the parent country.
    return subdivision_population / national_gridded_population.reindex(
        subdivision_population.index
    )


def _get_share_of_national_census_population(
    code: str, years: list[int]
) -> pandas.Series:
    """
    Get the share of a subdivision in the national census population.

    The shares of the census years are linearly interpolated for the
    years between censuses. Years before the first census use the share
    of the first census, and years after the last census use the share
    of the last census.

    Parameters
    ----------
    code : str
        The code of the subdivision of interest.
    years : list[int]
        The years of interest.

    Returns
    -------
    pandas.Series
        The share of the subdivision in the census population of its
        parent country, with the years as index.
    """
    logging.info(
        f"Scaling the national population to {code} using census shares."
    )

    # Get the share of the subdivision in the census years.
    census_shares = psa_philippines.read_population_shares().loc[code]

    # Interpolate the shares for the years of interest. numpy.interp
    # holds the first and last values outside the census years.
    return pandas.Series(
        numpy.interp(years, census_shares.index, census_shares.to_numpy()),
        index=years,
    )


def uses_nso_population(code: str) -> bool:
    """
    Check if the population of a code comes from the NSO of Thailand.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for Thailand and its regions.
    """
    return code == nso_thailand.CODE or code in nso_thailand.get_codes()


def _get_historical_population_of_thailand(
    code: str,
    global_historical_population: pandas.DataFrame,
    years: list[int],
) -> pandas.Series:
    """
    Get the historical population of Thailand or one of its regions.

    In the years of the NSO data (2012-2025), the population follows the
    NSO (or, if USE_NSO_NATIONAL_TOTAL is False, the World Bank national
    population split with the NSO share of each region in that year). In
    the other years, the national population follows the World Bank, and
    the population of a region is the national population multiplied by
    the average share of the region in the NSO data.

    Parameters
    ----------
    code : str
        The code of Thailand or of one of its regions.
    global_historical_population : pandas.DataFrame
        The global historical population data from the World Bank.
    years : list[int]
        The years of interest.

    Returns
    -------
    pandas.Series
        The historical population, with the years as index.
    """
    nso_population = nso_thailand.read_population()
    nso_years = [year for year in years if year in nso_population.columns]

    # Get the national population: the World Bank, replaced by the NSO in
    # the years of the NSO data if USE_NSO_NATIONAL_TOTAL. The last
    # available value is held for later years.
    national_population = global_historical_population.loc[
        nso_thailand.CODE
    ].dropna()
    if USE_NSO_NATIONAL_TOTAL:
        national_population = nso_population.loc[nso_thailand.CODE].combine_first(
            national_population
        )
    national_population = national_population.reindex(
        sorted(set(national_population.index) | set(years))
    ).ffill()

    if code == nso_thailand.CODE:
        return national_population.reindex(years)

    logging.info(
        f"Scaling the national population to {code} using the NSO shares "
        f"(NSO population in {nso_years})."
    )

    # Use the average NSO share of the region in all years, and the NSO
    # population (or share) of the region in the years of the NSO data.
    population = (
        national_population.reindex(years)
        * nso_thailand.read_average_shares()[code]
    )
    if USE_NSO_NATIONAL_TOTAL:
        population.loc[nso_years] = nso_population.loc[code, nso_years]
    else:
        shares_of_year = (
            nso_population.loc[code, nso_years]
            / nso_population.loc[nso_thailand.CODE, nso_years]
        )
        population.loc[nso_years] = (
            national_population.reindex(nso_years) * shares_of_year
        )

    return population


def uses_bps_shares(code: str) -> bool:
    """
    Check if the population of a code is split from the national
    population with the shares of BPS-Statistics Indonesia.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for the grid nodes of Indonesia.
    """
    return code in bps_indonesia.get_codes()


def _split_with_bps_shares(
    code: str, national_population: pandas.Series
) -> pandas.Series:
    """
    Split the national population of Indonesia into one of its grid
    nodes with the BPS share of the node in each year.

    Parameters
    ----------
    code : str
        The code of the grid node.
    national_population : pandas.Series
        The national population of Indonesia, with the years as index.

    Returns
    -------
    pandas.Series
        The population of the node, with the years as index.
    """
    years = national_population.index.tolist()
    shares = bps_indonesia.get_node_shares(years).loc[code]
    logging.info(
        f"Scaling the national population of {bps_indonesia.CODE} to {code} "
        "using the BPS shares."
    )
    return national_population * shares


def _extract_historical_population(
    code: str,
    global_historical_population: pandas.DataFrame,
    requested_historical_years: list[int],
    used_historical_years: list[int],
    available_historical_years_of_gridded_data: list[int],
) -> pandas.Series:
    """
    Extract the historical population of a country or subdivision.

    The population comes from the default data sources (see
    _extract_default_historical_population), except for the grid nodes
    of Indonesia, where the World Bank population of Indonesia is split
    with the BPS shares of the nodes.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.
    global_historical_population : pandas.DataFrame
        The global historical population data from the World Bank.
    requested_historical_years : list[int]
        The requested historical years.
    used_historical_years : list[int]
        The historical years used for each requested year.
    available_historical_years_of_gridded_data : list[int]
        The available historical years for gridded data.

    Returns
    -------
    pandas.Series
        The historical population, with the requested years as index.
    """
    if uses_bps_shares(code):
        # Get the World Bank population of Indonesia, holding the last
        # available value for later years.
        national_population = global_historical_population.loc[
            bps_indonesia.CODE
        ].dropna()
        national_population = national_population.reindex(
            sorted(set(national_population.index) | set(requested_historical_years))
        ).ffill()
        return _split_with_bps_shares(
            code, national_population.reindex(requested_historical_years)
        )

    return _extract_default_historical_population(
        code,
        global_historical_population,
        requested_historical_years,
        used_historical_years,
        available_historical_years_of_gridded_data,
    )


def _extract_default_historical_population(
    code: str,
    global_historical_population: pandas.DataFrame,
    requested_historical_years: list[int],
    used_historical_years: list[int],
    available_historical_years_of_gridded_data: list[int],
) -> pandas.Series:
    country_code = code.split("_")[0]

    # For Thailand and its regions, use the NSO and the World Bank.
    if uses_nso_population(code):
        return _get_historical_population_of_thailand(
            code, global_historical_population, requested_historical_years
        )

    # Check if code is in the historical population data. If not, it
    # means that it is a subdivision or a country not included in the
    # World Bank data.
    if code in global_historical_population.index:
        # Get the historical population from the World Bank data.
        historical_population = (
            global_historical_population.loc[code]
        ).dropna()
    elif (
        code in psa_philippines.get_codes()
        and country_code in global_historical_population.index
    ):
        # For subdivisions with census data, scale the national
        # population by the census share of the subdivision in the
        # requested year.
        share = _get_share_of_national_census_population(
            code, requested_historical_years
        )
        national_population = (
            global_historical_population.loc[country_code].dropna()
        )
        return share * national_population.reindex(
            requested_historical_years, method="ffill"
        )
    else:
        # Extract the historical population for the country or
        # subdivision by aggregating gridded data.
        gridded_data_arguments = (
            used_historical_years,
            available_historical_years_of_gridded_data,
        )
        historical_population = (
            utils.geospatial.get_total_value_from_gridded_data(
                "population", code, *gridded_data_arguments
            )
        )

        # If the code is a subdivision and the World Bank data is
        # available for its parent country, scale the gridded
        # population to the national population. The share of the
        # used (gridded) year is applied to the national population of
        # the requested year, so that the subdivisions follow the
        # national trend after the last year of gridded data.
        if "_" in code and country_code in global_historical_population.index:
            share = _get_share_of_national_gridded_population(
                code, historical_population, gridded_data_arguments
            )
            national_population = (
                global_historical_population.loc[country_code].dropna()
            )
            return share.reindex(used_historical_years).set_axis(
                requested_historical_years
            ) * national_population.reindex(
                requested_historical_years, method="ffill"
            )

    # Map the requested historical years to the used (available)
    # historical years.
    return (historical_population.reindex(used_historical_years)).set_axis(
        requested_historical_years,
    )


def get_historical_population(
    code: str,
    years: list[int],
    global_historical_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the historical population of a country or subdivision.

    This function returns the historical population for the given
    years using the same method as the population retrieval: World
    Bank data for countries, and gridded data scaled to the national
    population for subdivisions.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.
    years : list[int]
        The years of interest.
    global_historical_population : pandas.DataFrame | None, optional
        The global historical population data from the World Bank. If
        None, it is downloaded.

    Returns
    -------
    pandas.Series
        The historical population for the given years.
    """
    if global_historical_population is None:
        global_historical_population = world_bank.download("population")

    # Define the available years for gridded population data.
    available_historical_years_of_gridded_data = list(range(2000, 2021, 5))

    # Map the years to the closest available year of gridded data.
    first_year = available_historical_years_of_gridded_data[0]
    last_year = available_historical_years_of_gridded_data[-1]
    used_historical_years = [
        min(max(year, first_year), last_year) for year in years
    ]

    # For countries in the World Bank data, the used years are the
    # requested years.
    if code in global_historical_population.index:
        used_historical_years = years

    return _extract_historical_population(
        code,
        global_historical_population,
        years,
        used_historical_years,
        available_historical_years_of_gridded_data,
    )


def get_future_population_from_psa(code: str, scenario: str) -> pandas.Series:
    """
    Get the future population of the Philippines or one of its grids.

    The national projection of the PSA is scaled by the census share of
    the grid, which is held at the value of the last census.

    Parameters
    ----------
    code : str
        The code of the Philippines or of one of its grids.
    scenario : str
        The scenario of the PSA projection (PSA1, PSA2, or PSA3).

    Returns
    -------
    pandas.Series
        The future population in number of people, with the years as
        index.
    """
    national_population = psa_philippines.read_national_population_projection(
        scenario
    )
    if code == "PHL":
        return national_population

    share = _get_share_of_national_census_population(
        code, national_population.index.tolist()
    )
    return share * national_population


def get_future_population(
    code: str,
    years: list[int],
    scenario: str,
    global_future_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the future population of a country or subdivision.

    This function returns the future population for the given years
    using the same method as the population retrieval (e.g., gridded
    data scaled to the IIASA national population for subdivisions).

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.
    years : list[int]
        The future years of interest.
    scenario : str
        The scenario of the future population data (e.g., SSP2).
    global_future_population : pandas.DataFrame | None, optional
        The global future population data of IIASA. If None, it is read.

    Returns
    -------
    pandas.Series
        The future population for the given years.
    """
    if global_future_population is None:
        global_future_population = iiasa.read("population")

    future_population = _extract_future_population(
        code,
        global_future_population,
        years,
        AVAILABLE_FUTURE_YEARS_OF_GRIDDED_DATA,
        AVAILABLE_HISTORICAL_YEARS_OF_GRIDDED_DATA,
        scenario,
    )
    return future_population.reindex(years)

@functools.lru_cache(maxsize=1)
def _read_historical_population() -> pandas.DataFrame:
    """
    Download the historical population of the World Bank once.

    Returns
    -------
    pandas.DataFrame
        The historical population data of the World Bank.
    """
    return world_bank.download("population")


def _harmonize_with_historical_population(
    code: str,
    future_population: pandas.Series,
    global_future_population: pandas.DataFrame,
    available_future_years_of_gridded_data: list[int],
    available_historical_years_of_gridded_data: list[int],
    scenario: str,
) -> pandas.Series:
    """
    Scale the future population to the last historical population.

    The base year is the last year of the World Bank data of the parent
    country (2025 for Malaysia). All future years are multiplied by the
    same ratio:
        ratio = historical population (base year)
                / future population of the scenario (base year)
    so that the future population continues from the historical
    population and keeps the year-on-year growth of the SSP projection.
    The ratio does not converge to 1 over time.

    Example: MYS_SAR with SSP2, 2.983 M (historical, 2025) / 2.633 M
    (SSP2, 2025) = ~1.13, so 2030 = 2.673 M x 1.13 = ~3.03 M.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.
    future_population : pandas.Series
        The future population, with the years as index.
    global_future_population : pandas.DataFrame
        The global future population data.
    available_future_years_of_gridded_data : list[int]
        The available future years for gridded data.
    available_historical_years_of_gridded_data : list[int]
        The available historical years for gridded data.
    scenario : str
        The scenario of the future population data.

    Returns
    -------
    pandas.Series
        The scaled future population.
    """
    global_historical_population = _read_historical_population()
    base_year = int(
        global_historical_population.loc[code.split("_")[0]].dropna().index.max()
    )

    historical_value = get_historical_population(
        code, [base_year], global_historical_population
    ).loc[base_year]
    future_value = _extract_default_future_population(
        code,
        global_future_population,
        [base_year],
        available_future_years_of_gridded_data,
        available_historical_years_of_gridded_data,
        scenario,
    ).loc[base_year]

    ratio = historical_value / future_value
    logging.info(
        f"Scaling the {scenario} population of {code} by {ratio:.4f} to "
        f"continue from the historical population of {base_year}."
    )
    
    return future_population * ratio        


def _extract_future_population(
    code: str,
    global_future_population: pandas.DataFrame,
    future_years: list[int],
    available_future_years_of_gridded_data: list[int],
    available_historical_years_of_gridded_data: list[int],
    scenario: str,
) -> pandas.Series:
    """
    Extract the future population for the country or subdivision.

    The population comes from the default data sources (see
    _extract_default_future_population), except for the grid nodes of
    Indonesia, where the IIASA population of Indonesia is split with the
    BPS shares of the nodes (the shares of 2050 after 2050). For the
    codes in HARMONIZED_FUTURE_POPULATION_CODES (the subdivisions of
    Malaysia), the default future population is then scaled to continue
    from the historical population (see
    _harmonize_with_historical_population).

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.
    global_future_population : pandas.DataFrame
        The global future population data.
    future_years : list[int]
        The future years of interest.
    available_future_years_of_gridded_data : list[int]
        The available future years for gridded data.
    available_historical_years_of_gridded_data : list[int]
        The available historical years for gridded data.
    scenario : str
        The scenario of the future population data.

    Returns
    -------
    pandas.Series
        The future population for the country or subdivision.
    """
    if uses_bps_shares(code):
        national_population = iiasa.extract_and_interpolate(
            global_future_population, bps_indonesia.CODE, scenario
        )
        return _split_with_bps_shares(code, national_population)

    future_population = _extract_default_future_population(
        code,
        global_future_population,
        future_years,
        available_future_years_of_gridded_data,
        available_historical_years_of_gridded_data,
        scenario,
    )

    if code in HARMONIZED_FUTURE_POPULATION_CODES:
        future_population = _harmonize_with_historical_population(
            code,
            future_population,
            global_future_population,
            available_future_years_of_gridded_data,
            available_historical_years_of_gridded_data,
            scenario,
        )        

    return future_population

def _extract_default_future_population(
    code: str,
    global_future_population: pandas.DataFrame,
    future_years: list[int],
    available_future_years_of_gridded_data: list[int],
    available_historical_years_of_gridded_data: list[int],
    scenario: str,
) -> pandas.Series:
    """
    Extract the future population for the country or subdivision from
    the default data sources.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.
    global_future_population : pandas.DataFrame
        The global future population data.
    years_and_scenarios : dict[str, list[int] | dict[str, list[int]]]
        The years and scenarios dictionary for the country.
    available_future_years_of_gridded_data : list[int]
        The available future years for gridded data.
    available_historical_years_of_gridded_data : list[int]
        The available historical years for gridded data.
    scenario : str
        The scenario of the future population data.

    Returns
    -------
    pandas.Series
        The future population for the country or subdivision.
    """
    country_code = code.split("_")[0]

    if uses_psa_projection(code):
        # For the Philippines and its grids, use the projection of the
        # PSA.
        return get_future_population_from_psa(code, scenario)
    elif code in nso_thailand.get_codes():
        # For the regions of Thailand, scale the IIASA projection of
        # Thailand by the NSO share of the region in the most recent year
        # of the NSO data, so that the regions continue from it.
        latest_shares = nso_thailand.read_latest_shares()
        logging.info(
            f"Scaling the IIASA population of {country_code} to {code} using "
            f"the NSO shares of {latest_shares.name}."
        )
        future_population = (
            iiasa.extract_and_interpolate(
                global_future_population, country_code, scenario
            )
            * latest_shares[code]
        )
    elif code in global_future_population.index:
        # Check if code is in the future population data. If so, it
        # means that it is an ISO Alpha-3 code of a country.
        # Get the future population from the IIASA data.
        future_population = iiasa.extract_and_interpolate(
            global_future_population,
            code,
            scenario,
        )
    else:
        # Extract the future population for the country or subdivision
        # by aggregating gridded data.
        gridded_data_arguments = (
            future_years,
            available_future_years_of_gridded_data,
            available_historical_years_of_gridded_data[-1],
            scenario,
        )
        future_population = utils.geospatial.get_total_value_from_gridded_data(
            "population", code, *gridded_data_arguments
        )

        # If the code is a subdivision and the IIASA data is available
        # for its parent country, scale the gridded population to the
        # national population.
        if "_" in code and country_code in global_future_population.index:
            share = _get_share_of_national_gridded_population(
                code, future_population, gridded_data_arguments
            )
            national_population = iiasa.extract_and_interpolate(
                global_future_population, country_code, scenario
            )
            future_population = share * national_population.reindex(
                share.index
            )

    return future_population


def run_data_retrieval(
    code: str | None,
    file: str | None,
    year: int | None,
    start_year: int | None,
    end_year: int | None,
    scenario: str | None,
) -> None:
    """
    Download and extract population data.

    This function downloads and extracts historical population data
    from the World Bank and future population data from the IAMC
    scenarios for the countries of interest. For subdivisions, the
    population data is calculated by aggregating gridded population
    data. The population data is saved into CSV and Parquet files.

    Parameters
    ----------
    code : str | None
        The code of the country or subdivision of interest.
    file : str | None
        The file path containing the codes of the countries or
        subdivisions of interest.
    year : int | None
        The year of the electricity demand per capita data to be
        retrieved.
    start_year : int | None
        The start year of the range of electricity demand per capita
        data to be retrieved.
    end_year : int | None
        The end year of the range of electricity demand per capita
        data to be retrieved.
    scenario : str | None
        The scenario of the electricity demand per capita data to be
        retrieved.
    """
    # Get the directory to store the population data.
    # Files are saved in a subfolder named after the current date.
    result_directory = utils.config.get_dated_folder(
        "population_folder"
    )

    # Download the historical population data.
    global_historical_population = world_bank.download("population")

    # Read the future population data.
    global_future_population = iiasa.read("population")

    # Get the list of codes of the countries and subdivisions of
    # interest.
    codes = utils.entities.check_and_get_codes_with(
        "all_data", code=code, file_path=file
    )

    # Define the available years for gridded population data.
    available_historical_years_of_gridded_data = (
        AVAILABLE_HISTORICAL_YEARS_OF_GRIDDED_DATA
    )
    available_future_years_of_gridded_data = AVAILABLE_FUTURE_YEARS_OF_GRIDDED_DATA

    # Loop over the countries and subdivisions.
    for code in tqdm(codes, desc="Countries and subdivisions"):
        # Get the time zone of the country or subdivision.
        time_zone = utils.entities.get_time_zone(code)

        # Get the available scenarios of the country or subdivision. If
        # a scenario that is not available for it is requested, no
        # future data is retrieved for it.
        available_scenarios = get_available_scenarios_for_code(code)
        scenario_of_code = (
            scenario
            if scenario is None
            or scenario.upper() in available_scenarios
            else None
        )
        if scenario_of_code is None:
            logging.warning(
                f"The scenario {scenario} is not available for {code}. "
                f"Available scenarios: {available_scenarios}."
            )

        # Get the years and scenarios dictionary for the country or
        # subdivision of interest.
        (
            requested_historical_years,
            used_historical_years,
            future_years,
            scenarios,
        ) = utils.scenarios.get_years_and_scenarios(
            code,
            year,
            start_year,
            end_year,
            scenario_of_code,
            available_scenarios,
            global_historical_population,
            available_historical_years_of_gridded_data,
        )
        if scenario_of_code is None and scenario is not None:
            scenarios = []

        # Define the file path of the population data of the
        # subdivision.
        file_path_without_ext = os.path.join(result_directory, code)

        if requested_historical_years:
            if not os.path.exists(
                file_path_without_ext + ".parquet"
            ) or not os.path.exists(file_path_without_ext + ".csv"):
                logging.info(
                    f"Extracting historical population data for {code}."
                )

                # Extract the historical population data for the
                # country or subdivision of interest.
                historical_population = _extract_historical_population(
                    code,
                    global_historical_population,
                    requested_historical_years,
                    used_historical_years,
                    available_historical_years_of_gridded_data,
                )

                # Extract the historical population for the selected
                # years.
                selected_historical_population = historical_population.loc[
                    historical_population.index.isin(
                        requested_historical_years
                    )
                ]

                # Convert the historical population data from yearly to
                # hourly values.
                selected_historical_population = (
                    utils.time_series.convert_from_yearly_to_hourly(
                        selected_historical_population,
                        time_zone,
                    )
                )

                # Clean the time series.
                selected_historical_population = utils.time_series.clean_data(
                    selected_historical_population,
                    "Population",
                )

                # Save the historical population data to CSV and Parquet
                # files.
                selected_historical_population.to_frame().to_parquet(
                    file_path_without_ext + ".parquet",
                )
                selected_historical_population.to_csv(
                    file_path_without_ext + ".csv",
                )

                logging.info(
                    f"Historical population data for {code} has been "
                    "extracted and saved successfully."
                )

            else:
                logging.info(
                    f"Historical population data for {code} already "
                    "exists. Skipping extraction."
                )

        if future_years:
            for future_scenario in scenarios:
                if not os.path.exists(
                    f"{file_path_without_ext}_{future_scenario}.parquet"
                ) or not os.path.exists(
                    f"{file_path_without_ext}_{future_scenario}.csv"
                ):
                    logging.info(
                        f"Extracting future population data for "
                        f"{code} and scenario {future_scenario}."
                    )

                    # Extract the future population data for the country
                    # or subdivision of interest.
                    future_population = _extract_future_population(
                        code,
                        global_future_population,
                        future_years,
                        available_future_years_of_gridded_data,
                        available_historical_years_of_gridded_data,
                        future_scenario,
                    )

                    # Extract the future population for the selected
                    # years.
                    selected_future_population = future_population.loc[
                        future_population.index.isin(future_years)
                    ]

                    # Convert the future population data from yearly to
                    # hourly values.
                    selected_future_population = (
                        utils.time_series.convert_from_yearly_to_hourly(
                            selected_future_population,
                            time_zone,
                        )
                    )

                    # Clean the time series.
                    selected_future_population = utils.time_series.clean_data(
                        selected_future_population,
                        "Population",
                    )

                    # Save the future population data to CSV and Parquet
                    # files.
                    selected_future_population.to_frame().to_parquet(
                        f"{file_path_without_ext}_{future_scenario}.parquet",
                    )
                    selected_future_population.to_csv(
                        f"{file_path_without_ext}_{future_scenario}.csv",
                    )

                    logging.info(
                        f"Future population data for {code} and "
                        f"scenario {future_scenario} has been extracted "
                        "and saved successfully."
                    )

                else:
                    logging.info(
                        f"Future population data for {code} and "
                        f"scenario {future_scenario} already exists. "
                        "Skipping extraction."
                    )
