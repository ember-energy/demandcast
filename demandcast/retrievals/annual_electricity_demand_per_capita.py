# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    1. Default setting (from demandcast)

    This module includes functions to download and extract historical
    annual electricity demand per capita data from Ember and the World
    Bank, and to calculate future annual electricity demand per capita
    based on growth rates from the IAMC scenarios. The electricity
    demand data is extracted for the countries and subdivisions of
    interest and saved into CSV and Parquet files.

    For subdivisions with regional gross power generation data (the
    grids of the Philippines, from the DOE), the historical annual
    electricity demand per capita is calculated by dividing the
    regional gross power generation by the regional population. For
    the years before the regional data starts, and for other
    subdivisions, the national value is used.

    2. For specific scenarios

    2.1. Philippines

    Historical gross power generation data by subdivisions are taken from the Philippines' Department of Energy (DOE) from 2003 - 2025.
    Historical population by subdivisions are taken from the Philippines Statistics Agency (PSA) from 2000 - 2024. 

    For the future, the Philippines and its grids do not use the growth
    rates of the IAMC scenarios. Instead, the projected annual
    electricity sales of the Philippine Energy Plan (PEP) are converted
    to annual electricity demand with the grid-load factors, and divided
    by the projected population of the PSA. The scenarios are named
    after the PEP scenario (REF or CES) and the PSA population scenario
    (PSA1, PSA2, or PSA3), e.g., PEP-REF-PSA2. Use the same PSA
    scenario for the population when assembling the data, so that the
    annual demand is retrieved.

    "For Singapore, Malaysia, and Vietnam (EMBER_ONLY_CODES), the 
    historical electricity demand per capita comes only from Ember. 
    Their subdivisions use the same national data, except the
    subdivisions of Malaysia (see 2.6).
    Indonesia and its grid nodes use PLN data instead (see 2.4).

    2.2. Singapore

    Historical data uses Ember only (see EMBER_ONLY_CODES), up to the
    last historical year.

    For the future, Singapore follows:
    - 2026 - 2034: the projected generation (GWh) of the Energy Market
      Authority (EMA), "Electricity Demand and Supply Outlook 2025",
      page 5, Table 1b, to meet either:
      - the Base Electricity Demand Forecast (Base EDF): EMA-BASE-..., or
      - the Upper-bound EDF: EMA-UPPER-...
      It is divided by the projected IIASA SSP population.
    - 2035 onwards: the value of 2034 is extrapolated with the growth
      rates of the IAMC scenario.
    - Any year between the last historical year and 2026: the last
      historical value is extrapolated with the growth rates of the
      IAMC scenario.
    The scenarios are named after the EMA scenario and the IAMC
    scenario, e.g., EMA-BASE-SSP2-45 or EMA-UPPER-SSP2-45. The SSP of
    the IAMC scenario is also used for the population, so use the same
    SSP for the population when assembling the data
    (scenario_for_population: SSP2).

    2.3. Thailand

    Historical data of Thailand uses the default setting (average of
    Ember and the World Bank, up to the last historical year). For the
    regions (THA_CEN, THA_NOR, THA_NEA, THA_SOU), no regional historical
    demand is available, so the national demand of Ember (TWh) is
    multiplied by the energy share of the region in the EGAT demand of
    2025 (the same share for all historical years, see
    electricity_demand_data_sources/egat.py), and divided by the
    historical population of the region (retrievals.population: World
    Bank total x NSO shares).

    For the future, Thailand and its regions follow:
    - 2026 - 2037: the projected annual electricity demand (GWh) of the
      draft Power Development Plan 2024 (PDP2024) of the Energy Policy
      and Planning Office (EPPO), BASE case, sheet "Regional_Energy".
      The national value is used as is. The regional values (derived
      by EPPO peak shares) are scaled by the EGAT share / EPPO share of
      each region in 2025 and rescaled to add up to the national value,
      see socio_economic_data_sources/eppo_thailand.py. It is divided by
      the projected population of retrievals.population (IIASA SSP,
      scaled to the regions by the NSO shares of the latest year).
    - 2038 onwards: the value of 2037 is extrapolated with the growth
      rates of the IAMC scenario.
    - Any year between the last historical year and 2026: the last
      historical value is extrapolated with the growth rates of the
      IAMC scenario.
    The scenarios are named after the EPPO and the IAMC scenario, e.g.,
    EPPO-SSP2-45. The SSP of the IAMC scenario is also used for the
    population, so use the same SSP for the population when assembling
    the data (scenario_for_population: SSP2).

    2.4. Indonesia

    The demand of Indonesia and its grid nodes (IDN_SUM, IDN_BTM,
    IDN_JAW, IDN_KAL, IDN_SUL, IDN_NUS, IDN_MAL, IDN_PAP) is an
    electricity production (losses included), not a consumption, so that
    its annual total is the annual energy of the hourly profiles of
    electricity_demand_data_sources/esdm.py and of the RUPTL projection.

    The historical data is currently available for 2017 - 2025 only
    (other years will be added later). The annual production of each
    node (GWh, get_esdm_node_production) is:
    - 2017 - 2024: the on-grid generation of Indonesia (HEESI 2025,
      esdm.NATIONAL_TARGETS) split into the nodes by their shares in the
      PLN net production of the nodes (block A of the
      "Grid_Node_Netto_GWh" tab of
      Indonesia_PLN_Peak_Energy_LoadFactor_2017-2025.xlsx), as in step 5
      of esdm;
    - 2025 (esdm.RUPTL_TARGET_YEARS): the RUPTL production of the nodes,
      the targets of the 2025 profiles of esdm (esdm.
      get_ruptl_node_targets, including PT PLN Batam in IDN_BTM).
    The production of each node is divided by the historical population
    of the node (retrievals.population: World Bank total x BPS shares).
    The national production is the sum of the nodes (343.9 TWh in 2024,
    353.6 TWh in 2025), divided by the World Bank population, so the
    demand of the nodes adds up to the national demand.

    For the future (all IAMC scenarios), Indonesia and its nodes follow
    the RUPTL 2025-2034 of PLN (socio_economic_data_sources/pln_ruptl.py,
    "Production (GWh)" table of the sheet "By_grid_node" of
    RUPTL_2025-2034_Provincial_Demand_1_2.xlsx, see
    pln_ruptl.read_node_production):
    - 2026 - 2034: the national demand is the RUPTL production of
      Indonesia (sum of the grid nodes, 371.3 TWh in 2026, +5.0% from
      2025), and the demand of a node is the RUPTL production of the
      node. The RUPTL only covers PLN assets, which is why the historical
      data uses the PLN and HEESI on-grid data instead of Ember (529 TWh
      in 2025): Ember also includes captive and off-grid generation, and
      would give a large drop between 2025 and 2026.
    - IDN_BTM, 2026 - 2030 (pln_ruptl.BTM_EXCLUDES_BATAM_UNTIL): the
      RUPTL row of Kepulauan Riau excludes PT PLN Batam until 2030, so
      the production of IDN_BTM is interpolated linearly between 2025
      (6.2 TWh, with Batam) and 2031 (6.0 TWh, first RUPTL year with
      Batam). The other nodes are the RUPTL values as they are.
    - 2035 onwards: the national demand per capita of 2034 is
      extrapolated with the growth rates of the IAMC scenario (default
      setting). The demand of a node is the national demand multiplied
      by the RUPTL share of the node in 2034.
    The demand is divided by the projected population of
    retrievals.population (IIASA SSP of the IAMC scenario, split into the
    nodes with the BPS shares), so use the same SSP for the population
    when assembling the data.

    2.5. Vietnam

    The historical data of Vietnam and its regions (VNM_NOR, VNM_CEN,
    VNM_SOU) uses the default setting, up to the last historical year:
    Ember only (see EMBER_ONLY_CODES), and the regions use the national
    electricity demand per capita.

    For the future (all IAMC scenarios), Vietnam and its regions follow
    the PDP VIII of the MOIT (base load scenario, 2030 adjusted to the
    lower bound of the revised PDP VIII, see
    socio_economic_data_sources/moit_vietnam.py, annual series of the
    sheet "Shares & produced" of
    PDP8_2023_base_case_demand_interpolated.xlsx):
    - 2026 - 2045: the projected produced electricity (Điện sản xuất,
      GWh) of Vietnam or of the region, divided by the projected
      population of retrievals.population (IIASA SSP of the IAMC
      scenario; gridded shares of the IIASA national population for the
      regions). The regions add up to the national value.
    - 2046 onwards: the value of 2045 is extrapolated with the growth
      rates of the IAMC scenario of Vietnam (default setting).
    - Any year between the last historical year and 2026: the last
      historical value is extrapolated with the growth rates of the IAMC
      scenario.
    Use the same SSP for the population when assembling the data.
    Note on the step between 2025 and 2026 (kept as is): the national
    demand per capita rises by about 24% from 2025 (Ember, 3,319 kWh) to
    2026 (PDP VIII, 4,118 kWh with SSP2), as the PDP VIII produced
    electricity of 2025 (378.6 TWh) is higher than the Ember demand. The
    step differs by region, as the historical demand per capita of the
    regions is the national one. In forecast.py, the forecasted load of each complete year of
    2026 - 2045 is reshaped to the projected Pmax and Pmin of the MOIT and
    scaled to the projected generation (see _adjust_load_to_pdp8).

    2.6. Malaysia (Peninsular, Sabah and Sarawak)

    The historical demand of MYS_PEN is the annual final electricity
    consumption of TNB from the "Consumption TNB" sheet of
    MyEnergyStats_electricity_extract.xlsx
    (socio_economic_data_sources/myenergystats_malaysia.py, sum of the
    sectors, 1990 - 2025), divided by the historical population of the
    subdivision. It is a consumption (sales), on the same basis as the
    Single Buyer projected sales used from 2026. Before 1990, the
    national value of Ember is scaled by the regional / national ratio
    of 1990.

    The historical demand of MYS_SAB and MYS_SAR is the annual
    generation of eStatistik (sum of the monthly generation, complete
    years only), the annual total of the profiles of
    electricity_demand_data_sources/estatistik.py, divided by the
    historical population of the subdivision. Before the eStatistik
    data starts, the national value of Ember is scaled by the regional /
    national ratio of the first eStatistik year. Sarawak's demand per
    capita (~12,400 kWh in 2025) is about twice the national value
    because of its energy-intensive industry and exports.

    For the future (all IAMC scenarios), MYS_PEN and MYS_SAB follow the
    projected energy of socio_economic_data_sources/tnb_malaysia.py
    (sheets "MYS_PEN" and "MYS_SAB" of
    Malaysia_generation_peak_by_region_projection_2026_2030.xlsx): the
    Single Buyer projected sales for MYS_PEN (not the generation, so that
    the load factor with the projected peak stays close to the measured
    one), the projected generation for MYS_SAB:
    - 2026 - 2030: the projected energy (GWh) divided by the
      projected population of retrievals.population (harmonised with
      the historical population, same SSP as the IAMC scenario);
    - 2031 onwards: the value of 2030 is extrapolated with the growth
      rates of the IAMC scenario of Malaysia (default mode).
    In forecast.py, the forecasted load of each complete year of
    2026 - 2030 is scaled to the projected energy and reshaped to the
    projected peak load (see _adjust_load_to_mys_projection).
    MYS_PEN grows by 7.6% from 2025 (TNB consumption, 133.4 TWh) to
    2026 (Single Buyer sales, 143.5 TWh).

    MYS and MYS_SAR follow the default setting: the last historical
    value is extrapolated with the growth rates of the IAMC scenario of
    Malaysia. There is no projection for Sarawak, and its forecast is
    not scaled or reshaped.

"""

import functools
import logging
import os

import pandas
import utils.config
import utils.entities
import utils.scenarios
import utils.time_series
from tqdm import tqdm

import retrievals.population
from retrievals.electricity_demand_data_sources import esdm, estatistik
from retrievals.socio_economic_data_sources import (
    doe_philippines,
    ema_singapore,
    eppo_thailand,
    moit_vietnam,
    myenergystats_malaysia,
    tnb_malaysia,
    pep_philippines,
    pln_ruptl,
    psa_philippines,
)
import retrievals.socio_economic_data_sources.ember as ember
import retrievals.socio_economic_data_sources.iiasa as iiasa
import retrievals.socio_economic_data_sources.world_bank as world_bank

# Define the countries whose historical electricity demand per capita
# comes only from Ember, instead of the average of Ember and the World
# Bank. Their subdivisions use the same national data. Indonesia uses
# the PLN data instead (see get_historical_data_from_esdm).
EMBER_ONLY_CODES = ["SGP", "MYS", "VNM", "THA"]

# Define the subdivisions whose historical demand is the annual final
# electricity consumption of MyEnergyStats (Peninsular Malaysia, TNB).
MYENERGYSTATS_CONSUMPTION_CODES = ["MYS_PEN"]

# Define the first year of the EMA projection used for Singapore.
FIRST_YEAR_OF_EMA_PROJECTION = ema_singapore.FIRST_YEAR_OF_PROJECTION

# Define the first and last years of the EPPO projection used for
# Thailand and its regions.
FIRST_YEAR_OF_EPPO_PROJECTION = eppo_thailand.FIRST_YEAR_OF_PROJECTION
LAST_YEAR_OF_EPPO_PROJECTION = eppo_thailand.LAST_YEAR_OF_PROJECTION


def get_available_scenarios() -> list[str]:
    """
    Get the available future scenarios.

    Returns
    -------
    list[str]
        The available IAMC scenarios and the country-specific scenarios.
    """
    return (
        get_iamc_scenarios()
        + get_pep_scenarios()
        + get_ema_scenarios()
        + get_eppo_scenarios()
    )


def get_iamc_scenarios() -> list[str]:
    """
    Get the IAMC scenarios.

    Returns
    -------
    list[str]
        The available IAMC scenarios.
    """
    return [
        "SSP1-Baseline",
        "SSP1-19",
        "SSP1-26",
        "SSP1-34",
        "SSP1-45",
        "SSP2-Baseline",
        "SSP2-19",
        "SSP2-26",
        "SSP2-34",
        "SSP2-45",
        "SSP2-60",
        "SSP3-Baseline",
        "SSP3-34",
        "SSP3-45",
        "SSP3-60",
        "SSP4-Baseline",
        "SSP4-26",
        "SSP4-34",
        "SSP4-45",
        "SSP4-60",
        "SSP5-Baseline",
        "SSP5-19",
        "SSP5-26",
        "SSP5-34",
        "SSP5-45",
        "SSP5-60",
    ]


def get_eppo_scenarios() -> list[str]:
    """
    Get the scenarios for Thailand based on the EPPO projection.

    Returns
    -------
    list[str]
        The IAMC scenarios prefixed with EPPO. The IAMC scenario gives
        the growth rates after the EPPO projection, and its SSP the
        population used to convert the demand to demand per capita.
    """
    return [f"EPPO-{scenario}" for scenario in get_iamc_scenarios()]


def uses_eppo_projection(code: str) -> bool:
    """
    Check if the future demand of a code comes from the EPPO.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for Thailand and its regions.
    """
    return code in eppo_thailand.get_codes()


def get_future_data_from_eppo(
    code: str,
    scenario: str,
    growth_rates: pandas.DataFrame,
    last_historical_value: float,
    last_historical_year: int,
) -> pandas.Series:
    """
    Get the future electricity demand per capita from the EPPO.

    The projected demand of the EPPO is divided by the projected
    population of retrievals.population from FIRST_YEAR_OF_EPPO_PROJECTION
    to LAST_YEAR_OF_EPPO_PROJECTION. Before, the last historical value is
    extrapolated with the growth rates of the IAMC scenario. After, the
    value of LAST_YEAR_OF_EPPO_PROJECTION is extrapolated with them.

    Parameters
    ----------
    code : str
        The code of Thailand or one of its regions.
    scenario : str
        The scenario, with the format EPPO-{IAMC scenario}.
    growth_rates : pandas.DataFrame
        The IIASA growth rates of electricity demand per capita.
    last_historical_value : float
        The last historical electricity demand per capita in kWh.
    last_historical_year : int
        The last historical year.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        from the year after the last historical year to 2100 as index.
    """
    iamc_scenario = scenario.split("-", 1)[1]
    population_scenario = iamc_scenario.split("-")[0].upper()
    iso_alpha_3_code = code.split("_")[0]

    # Get the annual electricity demand of the EPPO in GWh.
    demand = eppo_thailand.read_projected_demand().loc[code]
    demand = demand[
        (demand.index >= FIRST_YEAR_OF_EPPO_PROJECTION)
        & (demand.index <= LAST_YEAR_OF_EPPO_PROJECTION)
        & (demand.index > last_historical_year)
    ]

    # Get the projected population, as in retrievals.population.
    population = retrievals.population._extract_future_population(
        code, _read_future_population(), [], [], [], population_scenario
    )

    # Calculate the electricity demand per capita, converting GWh to
    # kWh.
    eppo_demand_per_capita = (demand * 1e6 / population).dropna()

    return _extend_with_iamc_growth_rates(
        eppo_demand_per_capita,
        iso_alpha_3_code,
        iamc_scenario,
        growth_rates,
        last_historical_value,
        last_historical_year,
    )


def _extend_with_iamc_growth_rates(
    projection: pandas.Series,
    iso_alpha_3_code: str,
    iamc_scenario: str,
    growth_rates: pandas.DataFrame,
    last_historical_value: float,
    last_historical_year: int,
) -> pandas.Series:
    """
    Extend a projection of electricity demand per capita to 2100.

    Before the projection, the last historical value is extrapolated
    with the growth rates of the IAMC scenario. After the projection,
    its last value is extrapolated with them.

    Parameters
    ----------
    projection : pandas.Series
        The projected electricity demand per capita in kWh, with the
        years as index.
    iso_alpha_3_code : str
        The ISO Alpha-3 code of the country whose growth rates are used.
    iamc_scenario : str
        The IAMC scenario of the growth rates, e.g., SSP2-45.
    growth_rates : pandas.DataFrame
        The IIASA growth rates of electricity demand per capita.
    last_historical_value : float
        The last historical electricity demand per capita in kWh.
    last_historical_year : int
        The last historical year.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        from the year after the last historical year to 2100 as index.
    """
    parts = []

    # Extrapolate the last historical value to the years before the
    # projection.
    years_before = list(range(last_historical_year + 1, projection.index.min()))
    if years_before:
        parts.append(
            iiasa.extrapolate(
                growth_rates,
                iso_alpha_3_code,
                iamc_scenario,
                last_historical_value,
                last_historical_year,
                years_before,
            )
        )

    parts.append(projection)

    # Extrapolate the last value of the projection to the years after
    # it.
    last_projected_year = projection.index.max()
    years_after = list(range(last_projected_year + 1, 2101))
    if years_after:
        parts.append(
            iiasa.extrapolate(
                growth_rates,
                iso_alpha_3_code,
                iamc_scenario,
                projection.loc[last_projected_year],
                last_projected_year,
                years_after,
            )
        )

    return pandas.concat(parts).sort_index()


def uses_ruptl_projection(code: str) -> bool:
    """
    Check if the future demand of a code comes from the RUPTL of PLN.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for Indonesia and its grid nodes.
    """
    return code == pln_ruptl.CODE or code in pln_ruptl.get_codes()


def get_future_data_from_ruptl(
    code: str,
    scenario: str,
    growth_rates: pandas.DataFrame,
    national_last_historical_value: float,
    last_historical_year: int,
) -> pandas.Series:
    """
    Get the future electricity demand per capita of Indonesia or one of
    its grid nodes from the RUPTL.

    The national demand follows:
    - from the year after the last historical year to
      pln_ruptl.LAST_YEAR_OF_PROJECTION (2034): the RUPTL production of
      Indonesia (sum of the grid nodes, "By_grid_node" sheet);
    - after: the national demand per capita of 2034 is extrapolated with
      the growth rates of the IAMC scenario of Indonesia.

    The demand of a grid node is the national demand multiplied by the
    share of the node in the RUPTL production of the same year (the share
    of 2034 after 2034, see pln_ruptl.get_node_production_shares). Until
    2034, this is the RUPTL production of the node, except IDN_BTM until
    pln_ruptl.BTM_EXCLUDES_BATAM_UNTIL (2030), whose production is
    interpolated between 2025 (with PT PLN Batam) and 2031 (see
    pln_ruptl.read_node_production). The demand is divided by
    the projected population of retrievals.population (IIASA SSP, split
    into the nodes with the BPS shares), so that the demand of the nodes
    adds up to the national demand.

    Parameters
    ----------
    code : str
        The code of Indonesia or of one of its grid nodes.
    scenario : str
        The IAMC scenario, e.g., SSP2-45. Its SSP is used for the
        population.
    growth_rates : pandas.DataFrame
        The IIASA growth rates of electricity demand per capita.
    national_last_historical_value : float
        The last historical electricity demand per capita of Indonesia
        in kWh, used if the last historical year is before the RUPTL
        projection.
    last_historical_year : int
        The last historical year.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        from the year after the last historical year to 2100 as index.
    """
    population_scenario = scenario.split("-")[0].upper()

    # Get the projected national demand in TWh: the RUPTL production of
    # Indonesia (sum of the grid nodes), converting GWh to TWh.
    national_production = pln_ruptl.read_national_production()
    projection_years = [
        year
        for year in national_production.index
        if last_historical_year < year <= pln_ruptl.LAST_YEAR_OF_PROJECTION
    ]
    national_demand = national_production.loc[projection_years] / 1000

    # Get the projected national population, and calculate the national
    # electricity demand per capita, converting TWh to kWh.
    national_population = retrievals.population._extract_future_population(
        pln_ruptl.CODE, _read_future_population(), [], [], [], population_scenario
    )
    national_demand_per_capita = _extend_with_iamc_growth_rates(
        national_demand * 1e9 / national_population.reindex(projection_years),
        pln_ruptl.CODE,
        scenario,
        growth_rates,
        national_last_historical_value,
        last_historical_year,
    )
    if code == pln_ruptl.CODE:
        return national_demand_per_capita

    # Split the national demand (in kWh) into the node with the RUPTL
    # shares, and divide it by the population of the node.
    years = national_demand_per_capita.index.tolist()
    regional_demand = (
        national_demand_per_capita
        * national_population.reindex(years)
        * pln_ruptl.get_node_production_shares(years).loc[code]
    )
    regional_population = retrievals.population._extract_future_population(
        code, _read_future_population(), [], [], [], population_scenario
    )
    return (regional_demand / regional_population.reindex(years)).dropna()


def uses_pdp8_projection(code: str) -> bool:
    """
    Check if the future demand of a code comes from the PDP VIII of the
    MOIT.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for Vietnam and its regions.
    """
    return code in moit_vietnam.get_codes()


def get_future_data_from_pdp8(
    code: str,
    scenario: str,
    growth_rates: pandas.DataFrame,
    last_historical_value: float,
    last_historical_year: int,
) -> pandas.Series:
    """
    Get the future electricity demand per capita of Vietnam or one of its
    regions from the PDP VIII of the MOIT.

    The projected generation of the MOIT is divided by the projected
    population of retrievals.population from
    moit_vietnam.FIRST_YEAR_OF_PROJECTION (2026) to
    moit_vietnam.LAST_YEAR_OF_PROJECTION (2045). Before, the last
    historical value is extrapolated with the growth rates of the IAMC
    scenario of Vietnam. After, the value of 2045 is extrapolated with
    them.

    Parameters
    ----------
    code : str
        The code of Vietnam or one of its regions.
    scenario : str
        The IAMC scenario, e.g., SSP2-45. Its SSP is used for the
        population.
    growth_rates : pandas.DataFrame
        The IIASA growth rates of electricity demand per capita.
    last_historical_value : float
        The last historical electricity demand per capita in kWh.
    last_historical_year : int
        The last historical year.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        from the year after the last historical year to 2100 as index.
    """
    scenario = scenario.upper()
    population_scenario = scenario.split("-")[0]

    # Get the projected generation of the MOIT in GWh.
    demand = moit_vietnam.read_projected_generation().loc[code]
    demand = demand[
        (demand.index >= moit_vietnam.FIRST_YEAR_OF_PROJECTION)
        & (demand.index <= moit_vietnam.LAST_YEAR_OF_PROJECTION)
        & (demand.index > last_historical_year)
    ]

    # Get the projected population, as in retrievals.population.
    population = retrievals.population.get_future_population(
        code,
        demand.index.tolist(),
        population_scenario,
        _read_future_population(),
    )

    # Calculate the electricity demand per capita, converting GWh to
    # kWh.
    pdp8_demand_per_capita = (demand * 1e6 / population).dropna()

    return _extend_with_iamc_growth_rates(
        pdp8_demand_per_capita,
        moit_vietnam.CODE,
        scenario,
        growth_rates,
        last_historical_value,
        last_historical_year,
    )


def uses_tnb_projection(code: str) -> bool:
    """
    Check if the future demand of a code comes from the projection of
    Peninsular Malaysia and Sabah (tnb_malaysia).

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for MYS_PEN and MYS_SAB.
    """
    return code in tnb_malaysia.get_codes()


def get_future_data_from_tnb(
    code: str,
    scenario: str,
    growth_rates: pandas.DataFrame,
    last_historical_value: float,
    last_historical_year: int,
) -> pandas.Series:
    """
    Get the future electricity demand per capita of Peninsular Malaysia
    or Sabah from their projected energy.

    The projected energy of tnb_malaysia (sales for MYS_PEN, generation
    for MYS_SAB) is divided by the projected
    population of retrievals.population (harmonised with the historical
    population) from tnb_malaysia.FIRST_YEAR_OF_PROJECTION (2026) to
    tnb_malaysia.LAST_YEAR_OF_PROJECTION (2030). Before, the last
    historical value is extrapolated with the growth rates of the IAMC
    scenario of Malaysia. After, the value of 2030 is extrapolated with
    them (default mode).

    Parameters
    ----------
    code : str
        The code of the subdivision (MYS_PEN or MYS_SAB).
    scenario : str
        The IAMC scenario, e.g., SSP2-45. Its SSP is used for the
        population.
    growth_rates : pandas.DataFrame
        The IIASA growth rates of electricity demand per capita.
    last_historical_value : float
        The last historical electricity demand per capita in kWh.
    last_historical_year : int
        The last historical year.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        from the year after the last historical year to 2100 as index.
    """
    scenario = scenario.upper()
    population_scenario = scenario.split("-")[0]

    # Get the projected energy in GWh.
    energy = tnb_malaysia.read_projected_energy().loc[code]
    energy = energy[energy.index > last_historical_year]

    # Get the projected population, as in retrievals.population.
    population = retrievals.population.get_future_population(
        code,
        energy.index.tolist(),
        population_scenario,
        _read_future_population(),
    )

    # Calculate the electricity demand per capita, converting GWh to
    # kWh.
    projected_demand_per_capita = (energy * 1e6 / population).dropna()

    return _extend_with_iamc_growth_rates(
        projected_demand_per_capita,
        code.split("_")[0],
        scenario,
        growth_rates,
        last_historical_value,
        last_historical_year,
    )


def get_ema_scenarios() -> list[str]:
    """
    Get the scenarios for Singapore based on the EMA projection.

    Returns
    -------
    list[str]
        The combinations of the EMA scenario and the IAMC scenario. The
        IAMC scenario gives the growth rates after the EMA projection,
        and its SSP the population used to convert the demand to demand
        per capita.
    """
    return [
        f"EMA-{ema_scenario}-{iamc_scenario}"
        for ema_scenario in ema_singapore.get_scenarios()
        for iamc_scenario in get_iamc_scenarios()
    ]


def uses_ema_projection(code: str) -> bool:
    """
    Check if the future demand of a code comes from the EMA.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for Singapore.
    """
    return code == ema_singapore.CODE


@functools.lru_cache(maxsize=1)
def _read_future_population() -> pandas.DataFrame:
    """
    Read the future population of IIASA once.

    Returns
    -------
    pandas.DataFrame
        The future population data of IIASA.
    """
    return iiasa.read("population")


def get_future_data_from_ema(
    code: str,
    scenario: str,
    growth_rates: pandas.DataFrame,
    last_historical_value: float,
    last_historical_year: int,
) -> pandas.Series:
    """
    Get the future electricity demand per capita from the EMA.

    The projected generation to meet the EDF of the EMA is used as the
    annual electricity demand from FIRST_YEAR_OF_EMA_PROJECTION to the
    last year of the EMA projection, and divided by the projected
    population of IIASA (the same projection as in
    retrievals.population). Before, the last historical value is
    extrapolated with the growth rates of the IAMC scenario. After, the
    value of the last year of the EMA projection is extrapolated with
    them.

    Parameters
    ----------
    code : str
        The code of Singapore.
    scenario : str
        The scenario, with the format EMA-{EMA scenario}-{IAMC
        scenario}, e.g., EMA-BASE-SSP2-45.
    growth_rates : pandas.DataFrame
        The IIASA growth rates of electricity demand per capita.
    last_historical_value : float
        The last historical electricity demand per capita in kWh.
    last_historical_year : int
        The last historical year.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        from the year after the last historical year to 2100 as index.
    """
    __, ema_scenario, iamc_scenario = scenario.upper().split("-", 2)
    population_scenario = iamc_scenario.split("-")[0]

    # Get the annual electricity demand in GWh.
    demand = ema_singapore.read_projected_generation(ema_scenario)
    demand = demand[
        (demand.index >= FIRST_YEAR_OF_EMA_PROJECTION)
        & (demand.index > last_historical_year)
    ]

    # Get the projected population.
    population = iiasa.extract_and_interpolate(
        _read_future_population(), code, population_scenario
    )

    # Calculate the electricity demand per capita, converting GWh to
    # kWh.
    ema_demand_per_capita = (demand * 1e6 / population).dropna()

    return _extend_with_iamc_growth_rates(
        ema_demand_per_capita,
        code,
        iamc_scenario,
        growth_rates,
        last_historical_value,
        last_historical_year,
    )


def get_pep_scenarios() -> list[str]:
    """
    Get the scenarios for the Philippines based on the PEP.

    Returns
    -------
    list[str]
        The combinations of the PEP scenario and the PSA population
        scenario used to convert the demand to demand per capita.
    """
    return [
        f"PEP-{pep_scenario}-{population_scenario}"
        for pep_scenario in pep_philippines.get_scenarios()
        for population_scenario in psa_philippines.get_projection_scenarios()
    ]


def uses_pep_projection(code: str) -> bool:
    """
    Check if the future demand of a code comes from the PEP.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for the Philippines and its grids.
    """
    return code == "PHL" or code in pep_philippines.get_codes()


def get_available_scenarios_for_code(code: str) -> list[str]:
    """
    Get the available future scenarios of a country or subdivision.

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    list[str]
        The PEP-based scenarios for the Philippines and its grids, the
        EMA-based scenarios for Singapore, and the IAMC scenarios for
        the other countries and subdivisions.
    """
    if uses_pep_projection(code):
        return get_pep_scenarios()

    if uses_ema_projection(code):
        return get_ema_scenarios()

    if uses_eppo_projection(code):
        return get_eppo_scenarios()

    return get_iamc_scenarios()


def get_future_data_from_pep(code: str, scenario: str) -> pandas.Series:
    """
    Get the future electricity demand per capita from the PEP.

    The projected annual electricity sales of the grids are multiplied
    by the grid-load factors to get the annual electricity demand. The
    demand of the Philippines is the sum of the demand of the grids.
    The demand is divided by the projected population of the PSA.

    Parameters
    ----------
    code : str
        The code of the Philippines or one of its grids.
    scenario : str
        The scenario, with the format PEP-{PEP scenario}-{PSA scenario}.

    Returns
    -------
    pandas.Series
        The future electricity demand per capita in kWh, with the years
        as index. It covers the years in which both the PEP and the PSA
        projections are available.
    """
    __, pep_scenario, population_scenario = scenario.split("-")

    # Get the annual electricity demand in MWh.
    demand = pep_philippines.read_annual_electricity_demand(pep_scenario)
    demand = demand.sum() if code == "PHL" else demand.loc[code]

    # Get the projected population.
    population = retrievals.population.get_future_population_from_psa(
        code, population_scenario
    )

    # Calculate the electricity demand per capita, converting MWh to
    # kWh.
    return (demand * 1000 / population).dropna()


def get_historical_data() -> pandas.DataFrame:
    """
    Get historical electricity demand per capita data.

    Returns
    -------
    pandas.DataFrame
        The historical electricity demand per capita data.
    """
    # Download the electricity demand per capita from Ember.
    ember_electricity_demand_per_capita = (
        ember.download_electricity_demand_per_capita()
    )

    # Download the electricity demand per capita from the World Bank.
    world_bank_electricity_demand_per_capita = world_bank.download(
        "electricity_demand_per_capita"
    )

    # Merge the two datasets by averaging them.
    electricity_demand_per_capita = (
        world_bank_electricity_demand_per_capita
        + ember_electricity_demand_per_capita
    ) / 2

    # Where the combined DataFrame is NaN because one of the datasets is
    # missing, use the other dataset.
    electricity_demand_per_capita = electricity_demand_per_capita.fillna(
        world_bank_electricity_demand_per_capita
    ).fillna(ember_electricity_demand_per_capita)

    # For the countries in EMBER_ONLY_CODES, use only the Ember data.
    ember_only_codes = [
        code
        for code in EMBER_ONLY_CODES
        if code in ember_electricity_demand_per_capita.index
    ]
    electricity_demand_per_capita.loc[ember_only_codes] = (
        ember_electricity_demand_per_capita.reindex(
            index=ember_only_codes,
            columns=electricity_demand_per_capita.columns,
        )
    )

    return electricity_demand_per_capita


def get_regional_codes() -> list[str]:
    """
    (MANUAL SOURCE FOR PHL SUBNATIONALS)
    Get the codes of the subdivisions with regional data.

    Returns
    -------
    list[str]
        The codes of the subdivisions for which regional gross power
        generation data is available.
    """
    return [code for code in doe_philippines.get_codes() if "_" in code]


def get_regional_historical_data(
    regional_gross_generation: pandas.DataFrame,
    code: str,
    global_historical_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the historical electricity demand per capita of a subdivision.

    This function divides the regional gross power generation by the
    regional population of the subdivision.

    Parameters
    ----------
    regional_gross_generation : pandas.DataFrame
        The regional gross power generation in MWh, with the codes as
        index and the years as columns.
    code : str
        The code of the subdivision of interest.
    global_historical_population : pandas.DataFrame | None, optional
        The global historical population data from the World Bank.

    Returns
    -------
    pandas.Series
        The historical electricity demand per capita in kWh.
    """
    # Get the gross power generation of the subdivision.
    gross_generation = regional_gross_generation.loc[
        code
    ].dropna()

    # Get the population of the subdivision for the same years.
    population = retrievals.population.get_historical_population(
        code,
        gross_generation.index.tolist(),
        global_historical_population,
    )

    # Calculate the electricity demand per capita, converting MWh to
    # kWh.
    return (gross_generation * 1000 / population).dropna()

def uses_estatistik_historical_data(
        code: str
) -> bool:
    """
    Check if the historical demand of a Sabah and Sarawak comes from the monthly
    generation of eStatistik.

    Parameters
    ----------
    code : str
        The code of the country/subdivision of interest.
    Returns
    ----------
    bool
        True for MYS_SAB and MYS_SAR    
    """
    return code in estatistik.CODE_TO_REGION

def get_regional_historical_data_from_estatistik(
    code: str,
    global_historical_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the historical electricity demand per capita of Sabah or Sarawak.

    The annual generation (sum of the monthly generation of eStatistik,
    complete years only) is divided by the historical population of the
    subdivision, so that the annual total is that of the hourly profiles
    of electricity_demand_data_sources/estatistik.py.

    Parameters
    ----------
    code : str
        The code of the subdivision (MYS_SAB or MYS_SAR).
    global_historical_population : pandas.DataFrame | None, optional
        The global historical population data from the World Bank.

    Returns
    -------
    pandas.Series
        The historical electricity demand per capita in kWh.
    """
    # Sum the monthly generation (GWh) into complete years.
    monthly_generation = estatistik.read_monthly_generation()[
        estatistik.CODE_TO_REGION[code]
    ].dropna()
    by_year = monthly_generation.groupby(monthly_generation.index.year)
    annual_generation = by_year.sum()[by_year.count() == 12]

    # Get the population of the subdivision for the same years.
    population = retrievals.population.get_historical_population(
        code, annual_generation.index.tolist(), global_historical_population
    )

    # Calculate the electricity demand per capita, converting GWh to
    # kWh.
    return (annual_generation * 1e6 / population).dropna()

def uses_myenergystats_historical_data(code: str) -> bool:
    """
    Check if the historical demand comes from the annual final
    electricity consumption of MyEnergyStats.

    Parameters
    ----------
    code : str
        The code of the country/subdivision of interest.

    Returns
    -------
    bool
        True for MYS_PEN.
    """
    return code in MYENERGYSTATS_CONSUMPTION_CODES


def get_regional_historical_data_from_myenergystats(
    code: str,
    global_historical_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the historical electricity demand per capita of Peninsular
    Malaysia.

    The annual final electricity consumption of TNB of MyEnergyStats
    (GWh, sum of the sectors, 1990 - 2025) is divided by the historical
    population of the subdivision.

    Parameters
    ----------
    code : str
        The code of the subdivision (MYS_PEN).
    global_historical_population : pandas.DataFrame | None, optional
        The global historical population data from the World Bank.

    Returns
    -------
    pandas.Series
        The historical electricity demand per capita in kWh.
    """
    annual_consumption = myenergystats_malaysia.read_annual_consumption(code)

    # Get the population of the subdivision for the same years.
    population = retrievals.population.get_historical_population(
        code, annual_consumption.index.tolist(), global_historical_population
    )

    # Calculate the electricity demand per capita, converting GWh to
    # kWh.
    return (annual_consumption * 1e6 / population).dropna()


def _prepend_scaled_national_data(
    regional: pandas.Series, national: pandas.Series
) -> pandas.Series:
    """
    Extend a regional series back in time with the national series.

    The national values before the first regional year are scaled by
    the ratio between the regional and national values in that year, to
    avoid a discontinuity.

    Parameters
    ----------
    regional : pandas.Series
        The regional electricity demand per capita in kWh.
    national : pandas.Series
        The national electricity demand per capita in kWh.

    Returns
    -------
    pandas.Series
        The regional series, preceded by the scaled national values.
    """
    first_regional_year = regional.index.min()
    ratio = regional.loc[first_regional_year] / national.loc[first_regional_year]
    return pandas.concat(
        [national.loc[national.index < first_regional_year] * ratio, regional]
    ) 

def get_regional_historical_data_from_eppo(
    code: str,
    national_electricity_demand: pandas.DataFrame,
    global_historical_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the historical electricity demand per capita of a Thai region.

    The national demand of Ember is multiplied by the energy share of
    the region in the EGAT demand of eppo_thailand.SHARE_YEAR and
    divided by the historical population of the region.

    Parameters
    ----------
    code : str
        The code of the region of Thailand.
    national_electricity_demand : pandas.DataFrame
        The national electricity demand of Ember in TWh, with the ISO
        Alpha-3 codes as index and the years as columns.
    global_historical_population : pandas.DataFrame | None, optional
        The global historical population data from the World Bank.

    Returns
    -------
    pandas.Series
        The historical electricity demand per capita in kWh.
    """
    # Get the national demand and split it into the region.
    national_demand = national_electricity_demand.loc[
        code.split("_")[0]
    ].dropna()
    years = national_demand.index.tolist()
    regional_demand = national_demand * eppo_thailand.get_energy_share(
        code, years
    )

    # Get the population of the region for the same years.
    population = retrievals.population.get_historical_population(
        code, years, global_historical_population
    )

    # Calculate the electricity demand per capita, converting TWh to
    # kWh.
    return (regional_demand * 1e9 / population).dropna()


def uses_pln_historical_data(code: str) -> bool:
    """
    Check if the historical demand of a code comes from the production
    of the grid nodes of Indonesia (get_esdm_node_production).

    Parameters
    ----------
    code : str
        The code of the country or subdivision of interest.

    Returns
    -------
    bool
        True for Indonesia and its grid nodes.
    """
    return code == pln_ruptl.CODE or code in esdm.CODES_OF_NODES.values()

def get_esdm_node_production() -> pandas.DataFrame:
    """
    Get the historical electricity production of the grid nodes in GWh.

    The annual production of each node is the annual energy of the
    hourly profiles of esdm, so that the demand per capita is consistent
    with them:

    - 2017-2024: the on-grid generation of Indonesia (HEESI 2025,
      esdm.NATIONAL_TARGETS) split into the nodes by their shares in the
      PLN net production of the nodes (block A of the
      "Grid_Node_Netto_GWh" tab of esdm.ENERGY_FILE_PATH), as in step 5
      of esdm. The shares are taken from the sum of the nodes.
    - esdm.RUPTL_TARGET_YEARS (2025): the RUPTL production of the nodes
      (pln_ruptl.read_node_production, including PT PLN Batam in
      IDN_BTM), the annual energy of the 2025 profiles of esdm.

    Returns
    -------
    pandas.DataFrame
        The production in GWh, with the years as index and the codes of
        the grid nodes as columns.
    """
    #Get the share of each node in the net production of the nodes
    net_production = esdm.read_annual_net_production()
    shares = net_production.div(net_production.sum(axis = 1), axis = 0)

    #Split the national on-grid generation into the nodes,
    #for the years with a national target that are not fitted to the RUPTL
    on_grid_generation = esdm.NATIONAL_TARGETS['on_grid_generation']
    years = [
        year
        for year in on_grid_generation.index
        if year in shares.index and year not in esdm.RUPTL_TARGET_YEARS
    ]    
    production = shares.loc[years].mul(on_grid_generation.loc[years],axis = 0)

    #Add the RUPTL production of the nodes for the RUPTL target years
    ruptl = pln_ruptl.read_node_production()
    for year in esdm.RUPTL_TARGET_YEARS:
        production.loc[year] = ruptl[year].reindex(production.columns)
    production.index.name = "year"
    
    return production.sort_index()

def get_esdm_national_production() -> pandas.Series:
    """
    Get the historical national electricity production of Indonesia.

    The national production is the sum of the annual production of the
    grid nodes (get_esdm_node_production): the HEESI on-grid generation
    in 2017 - 2024 and the RUPTL production in 2025.

    Returns
    -------
    pandas.Series
        The national electricity production in TWh, with the years as
        index.
    """
    return get_esdm_node_production().sum(axis = 1, min_count = 1).dropna() / 1000


def get_historical_data_from_esdm(
    code: str,
    global_historical_population: pandas.DataFrame | None = None,
) -> pandas.Series:
    """
    Get the historical electricity demand per capita of Indonesia or one
    of its grid nodes from the HEESI (ESDM) on-grid generation
    (2017 - 2024) and the RUPTL production (2025).

    The annual electricity production of the grid node
    (get_esdm_node_production), or of Indonesia (sum of the nodes,
    get_esdm_national_production), is divided by the historical
    population of the node (World Bank population of Indonesia x BPS
    share of the node, see retrievals.population) or of Indonesia (World
    Bank). The data is currently available for 2017 - 2025 only.

    Note: the electricity production (losses included) is used instead
    of the electricity consumption, so that the annual total of the
    demand is that of the hourly profiles of esdm (the training data)
    and of the RUPTL projection (production). Strictly, a demand per
    capita would be based on consumption, which is about 10% lower.

    Parameters
    ----------
    code : str
        The code of Indonesia or of one of its grid nodes.
    global_historical_population : pandas.DataFrame | None, optional
        The global historical population data from the World Bank.

    Returns
    -------
    pandas.Series
        The historical electricity demand per capita in kWh.
    """
    # Get the demand of Indonesia or of the node in TWh.
    if code == pln_ruptl.CODE:
        demand = get_esdm_national_production()
    else:
        demand = get_esdm_node_production()[code].dropna() / 1000
    years = demand.index.tolist()

    # Get the population for the same years.
    population = retrievals.population.get_historical_population(
        code, years, global_historical_population
    )

    # Calculate the electricity demand per capita, converting TWh to
    # kWh.
    return (demand * 1e9 / population).dropna()


def run_data_retrieval(
    code: str | None,
    file: str | None,
    year: int | None,
    start_year: int | None,
    end_year: int | None,
    scenario: str | None,
) -> None:
    """
    Download and extract annual electricity demand per capita.

    This function downloads historical electricity demand per capita
    data from Ember and the World Bank, extracts the electricity data
    for the countries and subdivisions of interest, calculates future
    electricity demand per capita based on growth rates from the IAMC
    scenarios, and saves it into CSV and Parquet files.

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
    # Get the directory to store the annual electricity demand per
    # capita data.
    # Files are saved in a subfolder named after the current date.
    result_directory = utils.config.get_dated_folder(
        "annual_electricity_demand_per_capita_folder"
    )

    # Download the historical electricity demand per capita data.
    global_historical_electricity_demand_per_capita = get_historical_data()

    # Read the growth rates of future electricity demand per capita.
    global_future_electricity_demand_per_capita_growth_rates = iiasa.read(
        "annual_electricity_demand_per_capita"
    )

    # Get the list of codes of the countries and subdivisions of
    # interest.
    codes = utils.entities.check_and_get_codes_with(
        "all_data", code=code, file_path=file
    )

    # If any subdivision has regional data, download the regional
    # gross power generation and the population data.
    if set(codes) & set(get_regional_codes()):
        regional_gross_generation = (
            doe_philippines.download_gross_generation()
        )
        global_historical_population = world_bank.download("population")

    # If any region of Thailand is of interest, download the national
    # demand of Ember and the population data.
    if any(uses_eppo_projection(code) and "_" in code for code in codes):
        national_electricity_demand = ember.download_electricity_demand()
        global_historical_population = world_bank.download("population")

    # If Sabah and Sarawak is of interest, download the population data
    if any(
        uses_estatistik_historical_data(code)
        or uses_myenergystats_historical_data(code)
        for code in codes
    ):
        global_historical_population = world_bank.download("population")

    # If Indonesia or any of its grid nodes is of interest, get the
    # national PLN demand per capita and the population data.
    if any(uses_pln_historical_data(code) for code in codes):
        global_historical_population = world_bank.download("population")
        esdm_national_demand_per_capita = get_historical_data_from_esdm(
            pln_ruptl.CODE, global_historical_population
        )

    # Loop over the countries and subdivisions.
    for code in tqdm(codes, desc="Countries and subdivisions"):
        # Get the ISO Alpha-3 code of the country itself or the country
        # to which the subdivision belongs.
        iso_alpha_3_code = code.split("_")[0]

        # Get the time zone of the country or subdivision.
        time_zone = utils.entities.get_time_zone(code)

        # Extract the electricity data for the country.
        historical_electricity_demand_per_capita = (
            global_historical_electricity_demand_per_capita.loc[
                iso_alpha_3_code
            ]
        ).dropna()

        if code in get_regional_codes():
            # Calculate the electricity demand per capita from the
            # regional gross power generation and population.
            logging.info(
                f"Using regional gross power generation data for {code}."
            )
            regional_electricity_demand_per_capita = (
                get_regional_historical_data(
                    regional_gross_generation,
                    code,
                    global_historical_population,
                )
            )

            # For the years before the regional data starts, fall back
            # to the national electricity demand per capita, scaled by
            # the ratio between the regional and national values in the
            # first year of the regional data to avoid a discontinuity.
            first_regional_year = (
                regional_electricity_demand_per_capita.index.min()
            )
            ratio = (
                regional_electricity_demand_per_capita.loc[first_regional_year]
                / historical_electricity_demand_per_capita.loc[
                    first_regional_year
                ]
            )
            earlier_national_electricity_demand_per_capita = (
                historical_electricity_demand_per_capita.loc[
                    historical_electricity_demand_per_capita.index
                    < first_regional_year
                ]
            )
            historical_electricity_demand_per_capita = pandas.concat(
                [
                    earlier_national_electricity_demand_per_capita * ratio,
                    regional_electricity_demand_per_capita,
                ]
            )
        elif uses_eppo_projection(code) and "_" in code:
            # Split the national demand of Ember into the region with
            # the energy share of the region in the EGAT demand.
            logging.info(
                f"Using the national demand of Ember and the EGAT energy "
                f"share of {eppo_thailand.SHARE_YEAR} for {code}."
            )
            historical_electricity_demand_per_capita = (
                get_regional_historical_data_from_eppo(
                    code,
                    national_electricity_demand,
                    global_historical_population,
                )
            )
        elif uses_estatistik_historical_data(code):
            #Divide the eStatistik generation by the population of the 
            #subdivisions, and use the scaled national value before the 
            #eStatistik data starts
            logging.info(
                f"Using the eStatistik generation and the population of {code}."
            )
            historical_electricity_demand_per_capita = (
                _prepend_scaled_national_data(
                    get_regional_historical_data_from_estatistik(
                        code, global_historical_population
                    ),
                    historical_electricity_demand_per_capita,
                )
            )
        elif uses_myenergystats_historical_data(code):
            # Divide the MyEnergyStats consumption by the population of
            # the subdivision, and use the scaled national value before
            # the MyEnergyStats data starts.
            logging.info(
                f"Using the MyEnergyStats final electricity consumption "
                f"and the population of {code}."
            )
            historical_electricity_demand_per_capita = (
                _prepend_scaled_national_data(
                    get_regional_historical_data_from_myenergystats(
                        code, global_historical_population
                    ),
                    historical_electricity_demand_per_capita,
                )
            )
        elif uses_pln_historical_data(code):
            # Use the HEESI on-grid generation and RUPTL of Indonesia or the grid
            # node (currently 2017 - 2025 only).
            logging.info(
                f"Using the HEESI 2025 on-grid generation (2017 - 2024) and the RUPTL (2025) electricity production projection "
                f"for {code}."
            )
            historical_electricity_demand_per_capita = (
                get_historical_data_from_esdm(
                    code, global_historical_population
                )
            )

        # Get the years of available historical data.
        available_historical_years = (
            historical_electricity_demand_per_capita.index.tolist()
        )

        # Get the years of available future data.
        available_future_years = list(
            range(max(available_historical_years) + 1, 2101)
        )

        # Get the available scenarios of the country or subdivision. If
        # an unavailable scenario that is requested, no
        # future data is retrieved for it.
        available_scenarios = get_available_scenarios_for_code(code)
        scenario_of_code = (
            scenario
            if scenario is None
            or scenario.upper() in [s.upper() for s in available_scenarios]
            else None
        )
        if scenario_of_code is None:
            logging.warning(
                f"The scenario {scenario} is not available for {code}. "
                f"Available scenarios: {available_scenarios}."
            )

        # Get the list of year and scenario combinations.
        year_scenario_list = (
            utils.scenarios.get_year_and_scenario_combinations(
                year,
                start_year,
                end_year,
                available_historical_years,
                available_future_years,
                scenario_of_code,
                available_scenarios,
            )
        )
        if scenario_of_code is None and scenario is not None:
            year_scenario_list = [
                (year, scenario_of_year)
                for year, scenario_of_year in year_scenario_list
                if scenario_of_year is None
            ]

        # Define the file path of the electricity demand per capita
        # data of the country or subdivision.
        file_path_without_ext = os.path.join(result_directory, code)

        # Get the selcted historical years.
        selected_historical_years = list(
            set(
                [
                    year
                    for year, scenario in year_scenario_list
                    if scenario is None
                ]
            )
        )

        # Get the selected future years.
        selected_future_years = list(
            set(
                [
                    year
                    for year, scenario in year_scenario_list
                    if scenario is not None
                ]
            )
        )

        # Get the selected scenarios.
        selected_scenarios = list(
            set(
                [
                    scenario
                    for __, scenario in year_scenario_list
                    if scenario is not None
                ]
            )
        )

        if selected_historical_years:
            if not os.path.exists(
                file_path_without_ext + ".parquet"
            ) or not os.path.exists(file_path_without_ext + ".csv"):
                logging.info(
                    f"Extracting historical annual electricity per capita data "
                    f"for {code}."
                )

                # Extract the respective electricity demand per capita.
                selected_historical_electricity_demand_per_capita = (
                    historical_electricity_demand_per_capita[
                        historical_electricity_demand_per_capita.index.isin(
                            selected_historical_years
                        )
                    ]
                )

                # Convert the historical electricity demand per capita
                # data from yearly to hourly values.
                selected_historical_electricity_demand_per_capita = (
                    utils.time_series.convert_from_yearly_to_hourly(
                        selected_historical_electricity_demand_per_capita,
                        time_zone,
                    )
                )

                # Clean the time series.
                selected_historical_electricity_demand_per_capita = (
                    utils.time_series.clean_data(
                        selected_historical_electricity_demand_per_capita,
                        "Annual electricity demand per capita (kWh)",
                    )
                )

                # Save the electricity demand per capita data to parquet
                # and CSV files.
                selected_historical_electricity_demand_per_capita.to_frame().to_parquet(
                    file_path_without_ext + ".parquet"
                )
                selected_historical_electricity_demand_per_capita.to_csv(
                    file_path_without_ext + ".csv",
                )

                logging.info(
                    f"Historical annual electricity per capita data for {code} "
                    "has been extracted and saved successfully."
                )

            else:
                logging.info(
                    f"Historical annual electricity per capita data of {code} "
                    "already exists. Skipping retrieval."
                )

        if selected_future_years:
            for future_scenario in selected_scenarios:
                if not os.path.exists(
                    f"{file_path_without_ext}_"
                    f"{future_scenario.replace('-', '_')}.parquet"
                ) or not os.path.exists(
                    f"{file_path_without_ext}_{future_scenario.replace('-', '_')}.csv"
                ):
                    logging.info(
                        f"Extracting future annual electricity demand per "
                        f"capita data for {code} and {future_scenario}."
                    )

                    if uses_pep_projection(code):
                        # Calculate the future electricity demand per
                        # capita from the projected electricity sales
                        # of the PEP and the projected population of
                        # the PSA.
                        future_electricity_demand_per_capita = (
                            get_future_data_from_pep(code, future_scenario)
                        )
                    elif uses_ema_projection(code):
                        # Calculate the future electricity demand per
                        # capita from the projected generation of the
                        # EMA and the projected population of IIASA,
                        # extended with the growth rates of the IAMC
                        # scenario.
                        last_historical_year = max(available_historical_years)
                        future_electricity_demand_per_capita = (
                            get_future_data_from_ema(
                                code,
                                future_scenario,
                                global_future_electricity_demand_per_capita_growth_rates,
                                historical_electricity_demand_per_capita.loc[
                                    last_historical_year
                                ],
                                last_historical_year,
                            )
                        )
                    elif uses_eppo_projection(code):
                        # Calculate the future electricity demand per
                        # capita from the projected demand of the EPPO
                        # and the projected population, extended with
                        # the growth rates of the IAMC scenario.
                        last_historical_year = max(available_historical_years)
                        future_electricity_demand_per_capita = (
                            get_future_data_from_eppo(
                                code,
                                future_scenario,
                                global_future_electricity_demand_per_capita_growth_rates,
                                historical_electricity_demand_per_capita.loc[
                                    last_historical_year
                                ],
                                last_historical_year,
                            )
                        )
                    elif uses_ruptl_projection(code):
                        # Calculate the future electricity demand per
                        # capita from the growth of the RUPTL production and
                        # the RUPTL shares of the nodes, extended with
                        # the growth rates of the IAMC scenario.
                        last_historical_year = max(available_historical_years)
                        future_electricity_demand_per_capita = (
                            get_future_data_from_ruptl(
                                code,
                                future_scenario,
                                global_future_electricity_demand_per_capita_growth_rates,
                                esdm_national_demand_per_capita.loc[
                                    last_historical_year
                                ],
                                last_historical_year,
                            )
                        )
                    elif uses_pdp8_projection(code):
                        # Calculate the future electricity demand per
                        # capita from the projected generation of the
                        # PDP VIII and the projected population,
                        # extended with the growth rates of the IAMC
                        # scenario.
                        last_historical_year = max(available_historical_years)
                        future_electricity_demand_per_capita = (
                            get_future_data_from_pdp8(
                                code,
                                future_scenario,
                                global_future_electricity_demand_per_capita_growth_rates,
                                historical_electricity_demand_per_capita.loc[
                                    last_historical_year
                                ],
                                last_historical_year,
                            )
                        )
                    elif uses_tnb_projection(code):
                        # Calculate the future electricity demand per
                        # capita of Peninsular Malaysia or Sabah from
                        # the projected energy (2026 - 2030) and the
                        # projected population, extended with the
                        # growth rates of the IAMC scenario.
                        last_historical_year = max(available_historical_years)
                        future_electricity_demand_per_capita = (
                            get_future_data_from_tnb(
                                code,
                                future_scenario,
                                global_future_electricity_demand_per_capita_growth_rates,
                                historical_electricity_demand_per_capita.loc[
                                    last_historical_year
                                ],
                                last_historical_year,
                            )
                        )
                    else:
                        # Get the last year and value of the historical
                        # electricity demand per capita.
                        last_historical_year = max(available_historical_years)
                        last_historical_value = (
                            historical_electricity_demand_per_capita.loc[
                                last_historical_year
                            ]
                        )

                        # Calculate the future electricity demand per
                        # capita.
                        future_electricity_demand_per_capita = (
                            iiasa.extrapolate(
                                global_future_electricity_demand_per_capita_growth_rates,
                                iso_alpha_3_code,
                                future_scenario,
                                last_historical_value,
                                last_historical_year,
                                available_future_years,
                            )
                        )

                    # Extract the electricity demand per capita for
                    # the selected future years.
                    selected_future_electricity_demand_per_capita = (
                        future_electricity_demand_per_capita[
                            future_electricity_demand_per_capita.index.isin(
                                selected_future_years
                            )
                        ]
                    )

                    # Convert the future electricity demand per capita
                    # data from yearly to hourly values.
                    selected_future_electricity_demand_per_capita = (
                        utils.time_series.convert_from_yearly_to_hourly(
                            selected_future_electricity_demand_per_capita,
                            time_zone,
                        )
                    )

                    # Clean the time series.
                    selected_future_electricity_demand_per_capita = (
                        utils.time_series.clean_data(
                            selected_future_electricity_demand_per_capita,
                            "Annual electricity demand per capita (kWh)",
                        )
                    )

                    # Save the electricity demand per capita data to
                    # parquet and CSV files.
                    selected_future_electricity_demand_per_capita.to_frame().to_parquet(
                        f"{file_path_without_ext}_{future_scenario.replace('-', '_')}.parquet"
                    )
                    selected_future_electricity_demand_per_capita.to_csv(
                        f"{file_path_without_ext}_{future_scenario.replace('-', '_')}.csv",
                    )

                    logging.info(
                        f"Future annual electricity demand per capita data "
                        f"for {code} and {future_scenario} has been extracted "
                        "and saved successfully."
                    )

                else:
                    logging.info(
                        f"Future annual electricity demand per capita data "
                        f"for {code} and {future_scenario} already exists. "
                        "Skipping retrieval."
                    )
