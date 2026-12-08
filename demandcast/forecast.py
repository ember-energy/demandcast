# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This script produces forecasts using a trained machine learning
    model and input features, saving the predictions to a specified
    output file.

    Country-specific description explain the scaling and reshaping of the forecasted load
    to align with national/sub-national PDPs, electricity projections, etc

    1. Country-specific description

    a. Singapore

    For Singapore, if scenario_for_peak_load_sgp is set in the configuration
    (BASE or UPPER, default as BASE), the forecasted load of each complete local year of
    the EMA projection (2026-2034) is reshaped so that its peak is the
    projected system peak demand of the EMA scenario, keeping its annual
    energy (see _adjust_peak_load_to_ema). The annual energy must be the
    projected generation of the same EMA scenario, otherwise an error is
    raised.

    b. Vietnam 

    For Vietnam and its regions (VNM, VNM_NOR, VNM_CEN, VNM_SOU), if
    adjust_load_to_pdp8 is true in the configuration (default), the
    forecasted load of each complete local year of 2026 - 2045 is
    reshaped so that its maximum is the projected Pmax, its minimum the
    projected Pmin, and its annual energy the projected generation of
    the PDP VIII of the MOIT (see _adjust_load_to_pdp8).

    c. Indonesia

    For the grid nodes of Indonesia (IDN_JAW, IDN_SUM, IDN_BTM, IDN_KAL,
    IDN_SUL, IDN_NUS, IDN_MAL, IDN_PAP), if adjust_load_to_ruptl is true
    in the configuration (default), the forecasted load of each complete
    local year of 2026 - 2034 is scaled to the projected production and
    reshaped to the projected average node peak load of the RUPTL
    2025-2034 provincial data (see _adjust_load_to_ruptl).

    d. Malaysia

    For Peninsular Malaysia and Sabah (MYS_PEN, MYS_SAB), if
    adjust_load_to_mys_projection is true in the configuration
    (default), the forecasted load of each complete local year of
    2026 - 2030 is scaled to the projected energy (sales for MYS_PEN,
    generation for MYS_SAB) and reshaped to the projected peak load of
    tnb_malaysia (see
    _adjust_load_to_mys_projection). From 2031, and for MYS and MYS_SAR
    in all years, the forecast is not adjusted (default mode).
"""

import logging
import os
from typing import Optional

import ml_models.xgboost
import pandas
import retrievals.socio_economic_data_sources.ema_singapore as ema_singapore
import retrievals.socio_economic_data_sources.moit_vietnam as moit_vietnam
import retrievals.socio_economic_data_sources.pln_ruptl as pln_ruptl
import retrievals.socio_economic_data_sources.tnb_malaysia as tnb_malaysia
import utils.config
import utils.ml
import utils.time_series
from pydantic import BaseModel, ValidationError
import pandas as pd
import numpy as np

# Define the relative difference between the annual energy of the
# forecast and the projected generation above which an error is raised
# for VNM, IDN and MYS (see _adjust_load_to_pdp8, _adjust_load_to_ruptl
# and _adjust_load_to_mys_projection).
ENERGY_TOLERANCE = 0.0005

def _read_and_check_configuration() -> BaseModel:
    """
    Read and check the configuration for forecasting.

    Returns
    -------
    config : BaseModel
        A Pydantic model containing the validated configuration.

    Raises
    ------
    ValueError
        If the configuration is invalid.
    """

    # Define the configuration model.
    class ConfigModel(BaseModel):
        model_path: Optional[str] = None
        data_path: Optional[str] = None
        scenario_for_peak_load_sgp: Optional[str] = None
        adjust_load_to_pdp8: bool = True
        adjust_load_to_ruptl: bool = True
        adjust_load_to_mys_projection: bool = True

    # Read the configuration.
    raw_config = utils.config.read_configuration(
        "forecast",
        "Produce forecasts using the specified preprocessed data "
        "and trained model.",
    )

    try:
        # Validate the configuration.
        config = ConfigModel(**raw_config)

        logging.info("Configuration validated successfully:")
        for field, value in config.model_dump().items():
            logging.info(f" - {field}: {value}")

        return config
    except ValidationError as e:
        raise ValueError(f"Configuration validation error: {e}") from e


def _normalize_predictions(
    raw_predictions: pandas.Series,
    entity_codes: pandas.Series,
    local_years: pandas.Series,
) -> pandas.Series:
    """
    Normalize the predictions for each entity and local year.

    The predicted fractions of each entity are rescaled so that they sum
    to the share of the hours of the local year that are in the dataset,
    which is 1.0 for a complete year. This is the same definition as the
    load fraction used as target during training (see assemble.py), and
    it avoids assigning the energy of a whole year to a partial year.

    Parameters
    ----------
    raw_predictions : pandas.Series
        The predicted load fractions from the model.
    entity_codes : pandas.Series
        The entity code of each prediction.
    local_years : pandas.Series
        The local year of each prediction.

    Returns
    -------
    pandas.Series
        The normalized load fractions, with the same index as the raw
        predictions.
    """
    logging.info(
        "Normalizing the predictions so that the hourly fractions of each "
        "entity sum to 1.0 over each local year."
    )

    # Group the predictions by entity and local year.
    keys = [
        np.asarray(entity_codes),
        np.asarray(local_years).astype(int),
    ]
    groups = raw_predictions.groupby(keys)

    # Get the share of the hours of each local year in the dataset.
    years = keys[1]
    is_leap_year = (years % 4 == 0) & ((years % 100 != 0) | (years % 400 == 0))
    hours_in_year = np.where(is_leap_year, 8784, 8760)
    share_of_hours = groups.transform("count") / hours_in_year

    return raw_predictions / groups.transform("sum") * share_of_hours


def _construct_output_dataset(
    prepared_dataset: dict[str, pandas.Series | pandas.DataFrame],
    raw_predictions: pandas.Series,
    normalized_predictions: pandas.Series
) -> pandas.DataFrame:
    """
    Construct the output dataset containing forecasts.

    Parameters
    ----------
    prepared_dataset : dict[str, pandas.Series | pandas.DataFrame]
        The prepared dataset containing features and other relevant
        data.
    raw_predictions : pandas.Series
        The predicted values from the model, before normalization.
    normalized_predictions: pandas.Series 
        The normalized values, such that the sum of them equals to 1 for each local year

    Returns
    -------
    output_dataset : pandas.DataFrame
        The output dataset with forecasts.
    """
    # Scale the normalized predictions to MW using the annual electricity
    # demand per capita (kWh) and population, so that the hourly load of
    # each entity adds up to its annual demand.
    forecasted_demand = (
        normalized_predictions * prepared_dataset["scaling_factor"] / 1000
    )

    # Construct the output dataset.
    output_dataset = prepared_dataset["time"].copy()
    output_dataset = pandas.concat(
        [output_dataset, prepared_dataset["group"]], axis=1
    )
    # The group column can also be a feature (e.g., "Entity code"), so
    # leave it out of the features to avoid a duplicate column.
    features = prepared_dataset["features"].drop(
        columns=prepared_dataset["group"].name, errors="ignore"
    )
    output_dataset = pandas.concat([output_dataset, features], axis=1)
    if "others" in prepared_dataset:
        output_dataset = pandas.concat(
            [output_dataset, prepared_dataset["others"]], axis=1
        )

    output_dataset = pandas.concat(
        [output_dataset, raw_predictions.rename("Raw forecast load fraction (%)")], axis=1
    )

    output_dataset = pandas.concat(
       [output_dataset, normalized_predictions.rename("Normalized forecast load fraction (%)")], axis=1
    )

    output_dataset = pandas.concat(
        [output_dataset, forecasted_demand.rename('Forecast Load (MW)')],axis= 1
    )
    return output_dataset


def _adjust_peak_load_to_ema(
    output_dataset: pandas.DataFrame,
    group_column: str,
    scenario: str,
) -> pandas.DataFrame:
    """
    Reshape the forecasted load of Singapore to the EMA projected peak.

    For each complete local year of Singapore from
    ema_singapore.FIRST_YEAR_OF_PROJECTION to the last year of the EMA
    projection (2034), the forecasted load is reshaped so that its peak
    is the projected system peak demand of the scenario (Table 1a),
    keeping its annual energy (utils.time_series.reshape_to_peak):
        load'(h) = P x (load(h) / max load) ** k
    The order of the hours, and so the timing of the daily and weekly
    patterns and of the peak, is kept. Before, the annual energy is
    checked to be the projected generation of the same scenario (Table
    1b), as it is when the data is assembled with that EMA scenario.

    The other entities and years are not changed. The load before the
    adjustment is kept in the column "Forecast Load before peak
    adjustment (MW)".

    Parameters
    ----------
    output_dataset : pandas.DataFrame
        The output dataset, with the group column, "Local year" and
        "Forecast Load (MW)".
    group_column : str
        The column of the entity codes (e.g., "Entity code").
    scenario : str
        The EMA scenario of the peak load: BASE or UPPER.

    Returns
    -------
    pandas.DataFrame
        The output dataset, with the adjusted forecast load of Singapore.

    Raises
    ------
    ValueError
        If the scenario is not an EMA scenario, or if the annual energy
        of a year is not the projected generation of the same scenario
        (see ema_singapore.check_scenario_of_generation).
    """
    scenario = scenario.upper()
    if scenario not in ema_singapore.get_scenarios():
        raise ValueError(
            f"scenario_for_peak_load_sgp must be one of {ema_singapore.get_scenarios()} "
            f"or null, not {scenario!r}."
        )

    is_singapore = output_dataset[group_column] == ema_singapore.CODE
    if not is_singapore.any():
        logging.warning(
            f"scenario_for_peak_load_sgp is {scenario}, but {ema_singapore.CODE} "
            "is not in the dataset: no peak load is adjusted."
        )
        return output_dataset

    peak_loads = ema_singapore.read_projected_peak_load(scenario)
    _keep_load_before_adjustment(output_dataset)

    local_years = output_dataset.loc[is_singapore, "Local year"].astype(int)
    for year, index in local_years.groupby(local_years).groups.items():
        if not (
            ema_singapore.FIRST_YEAR_OF_PROJECTION <= year <= peak_loads.index.max()
        ):
            logging.info(
                f"{ema_singapore.CODE} {year}: outside the EMA projection used "
                f"for the annual demand ({ema_singapore.FIRST_YEAR_OF_PROJECTION}"
                f"-{peak_loads.index.max()}), the peak load is not adjusted."
            )
            continue

        hours_in_year = 8784 if pandas.Timestamp(year=year, month=1, day=1).is_leap_year else 8760
        if len(index) != hours_in_year:
            logging.warning(
                f"{ema_singapore.CODE} {year}: {len(index)} of {hours_in_year} "
                "hours in the dataset (partial year), the peak load is not "
                "adjusted."
            )
            continue

        # Check that the annual energy is the generation of the scenario.
        load = output_dataset.loc[index, "Forecast Load (MW)"]
        ema_singapore.check_scenario_of_generation(load.sum() / 1000, year, scenario)

        # Reshape the load to the projected peak, keeping its energy.
        adjusted_load, exponent = utils.time_series.reshape_to_peak(
            load, peak_loads[year]
        )
        output_dataset.loc[index, "Forecast Load (MW)"] = adjusted_load
        logging.info(
            f"{ema_singapore.CODE} {year}: peak load adjusted to the EMA "
            f"{scenario} projection, from {load.max():,.0f} MW to "
            f"{adjusted_load.max():,.0f} MW (exponent {exponent:.3f}, load "
            f"factor {load.mean() / load.max():.1%} -> "
            f"{adjusted_load.mean() / adjusted_load.max():.1%}, energy "
            f"{adjusted_load.sum() / 1000:,.0f} GWh)."
        )

    return output_dataset


def _keep_load_before_adjustment(output_dataset: pandas.DataFrame) -> None:
    """
    Keep the forecast load before any adjustment, in place.

    The column "Forecast Load before peak adjustment (MW)" is created
    only once, so that it keeps the unadjusted load if several
    adjustments (e.g., EMA and PDP VIII) are applied.

    Parameters
    ----------
    output_dataset : pandas.DataFrame
        The output dataset, with "Forecast Load (MW)".
    """
    column = "Forecast Load before peak adjustment (MW)"
    if column not in output_dataset.columns:
        output_dataset[column] = output_dataset["Forecast Load (MW)"]


def _adjust_load_to_pdp8(
    output_dataset: pandas.DataFrame,
    group_column: str,
) -> pandas.DataFrame:
    """
    Reshape the forecasted load of Vietnam and its regions to the PDP VIII.

    For each entity of moit_vietnam.get_codes() and each complete local
    year from moit_vietnam.FIRST_YEAR_OF_PROJECTION (2026) to
    moit_vietnam.LAST_YEAR_OF_PROJECTION (2045), the forecasted load is
    reshaped so that its maximum is the projected Pmax, its minimum the
    projected Pmin, and its annual energy the projected generation of the
    MOIT (utils.time_series.reshape_to_peak_and_minimum):
        s(h) = (load(h) - min load) / (max load - min load)
        load'(h) = Pmin + (Pmax - Pmin) x s(h) ** k
    The order of the hours, and so the timing of the daily and weekly
    patterns, of the peak and of the minimum, is kept.

    The annual energy of the forecast is already the projected generation
    when the data is assembled with the annual electricity demand per
    capita of retrievals.annual_electricity_demand_per_capita and the
    same SSP for the population. An error is raised if it differs by
    more than ENERGY_TOLERANCE, because the annual electricity demand
    per capita is also a feature of the model: a different value changes
    the predicted shape, which rescaling the energy does not correct.
    Within ENERGY_TOLERANCE, the load is scaled to the projected
    generation.

    The other entities and years are not changed. The load before the
    adjustment is kept in the column "Forecast Load before peak
    adjustment (MW)".

    Parameters
    ----------
    output_dataset : pandas.DataFrame
        The output dataset, with the group column, "Local year" and
        "Forecast Load (MW)".
    group_column : str
        The column of the entity codes (e.g., "Entity code").

    Returns
    -------
    pandas.DataFrame
        The output dataset, with the adjusted forecast load of Vietnam
        and its regions.

    Raises
    ------
    ValueError
        If the annual energy of a year differs from the projected
        generation by more than ENERGY_TOLERANCE.
    """
    is_vietnam = output_dataset[group_column].isin(moit_vietnam.get_codes())
    if not is_vietnam.any():
        return output_dataset

    generation = moit_vietnam.read_projected_generation()
    peak_loads = moit_vietnam.read_projected_peak_load()
    minimum_loads = moit_vietnam.read_projected_minimum_load()
    _keep_load_before_adjustment(output_dataset)

    keys = output_dataset.loc[is_vietnam, [group_column, "Local year"]].astype(
        {"Local year": int}
    )
    for (code, year), index in keys.groupby(
        [group_column, "Local year"]
    ).groups.items():
        if not (
            moit_vietnam.FIRST_YEAR_OF_PROJECTION
            <= year
            <= moit_vietnam.LAST_YEAR_OF_PROJECTION
        ):
            continue

        hours_in_year = (
            8784 if pandas.Timestamp(year=year, month=1, day=1).is_leap_year else 8760
        )
        if len(index) != hours_in_year:
            logging.warning(
                f"{code} {year}: {len(index)} of {hours_in_year} hours in the "
                "dataset (partial year), the load is not adjusted to the PDP "
                "VIII."
            )
            continue

        # Compare the annual energy of the forecast with the projected
        # generation.
        load = output_dataset.loc[index, "Forecast Load (MW)"]
        energy = load.sum() / 1000
        target_energy = generation.loc[code, year]
        if abs(energy / target_energy - 1) > ENERGY_TOLERANCE:
            raise ValueError(
                f"{code} {year}: the annual energy of the forecast "
                f"({energy:,.0f} GWh) differs from the PDP VIII generation "
                f"({target_energy:,.0f} GWh) by "
                f"{energy / target_energy - 1:+.1%}. Check the scenario of the "
                "annual electricity demand per capita and of the population "
                "used when assembling the data, and assemble the data again."
            )

        # Reshape the load to the projected Pmax, Pmin and generation.
        adjusted_load, exponent = utils.time_series.reshape_to_peak_and_minimum(
            load,
            peak_loads.loc[code, year],
            minimum_loads.loc[code, year],
            target_energy * 1000 / hours_in_year,
        )
        output_dataset.loc[index, "Forecast Load (MW)"] = adjusted_load
        logging.info(
            f"{code} {year}: load adjusted to the PDP VIII, peak "
            f"{load.max():,.0f} -> {adjusted_load.max():,.0f} MW, minimum "
            f"{load.min():,.0f} -> {adjusted_load.min():,.0f} MW, energy "
            f"{energy:,.0f} -> {adjusted_load.sum() / 1000:,.0f} GWh "
            f"(exponent {exponent:.3f})."
        )

    return output_dataset


def _adjust_load_to_ruptl(
        output_dataset: pandas.DataFrame,
        group_column:  str,
) ->  pandas.DataFrame:
    """
    Reshape the forecasted load of IDN's grid nodes to the RUPTL projections.

    For each grid node (pln_ruptl.get_codes()) and each complete local
    year from pln_ruptl.FIRST_YEAR_OF_PROJECTION (2026) to
    pln_ruptl.LAST_YEAR_OF_PROJECTION (2034), the forecasted load is
    scaled to the projected production of the node, then reshaped so
    that its peak is the projected average node peak load, keeping that
    energy (utils.time_series.reshape_to_peak):
        load'(h) = P x (load(h) / max load) ** k
    The order of the hours, and so the timing of the daily and weekly
    patterns and of the peak, is kept. The targets are the RUPTL
    provincial production and average node peak load of the sheet
    "By_grid_node" (pln_ruptl.read_projected_node_targets).

    The annual energy of the forecast is already the RUPTL production
    when the data is assembled with the annual electricity demand per
    capita of retrievals.annual_electricity_demand_per_capita and the
    same SSP for the population. An error is raised if it differs by
    more than ENERGY_TOLERANCE, because the annual electricity demand
    per capita is also a feature of the model: a different value changes
    the predicted shape, which rescaling the energy does not correct.
    Within ENERGY_TOLERANCE, the load is scaled to the RUPTL production.

    The other entities and years are not changed. The load before the
    adjustment is kept in the column "Forecast Load before peak
    adjustment (MW)".

    Parameters
    ----------
    output_dataset : pandas.DataFrame
        The output dataset, with the group column, "Local year" and
        "Forecast Load (MW)".
    group_column : str
        The column of the entity codes (e.g., "Entity code").

    Returns
    -------
    pandas.DataFrame
        The output dataset, with the adjusted forecast load of the grid
        nodes of Indonesia.

    Raises
    ------
    ValueError
        If the annual energy of a year differs from the RUPTL production
        by more than ENERGY_TOLERANCE.
    """
    is_idn = output_dataset[group_column].isin(pln_ruptl.get_codes())
    if not is_idn.any():
        return output_dataset

    targets = pln_ruptl.read_projected_node_targets()
    production, peak_loads  = targets["production"],targets['peak_load']
    _keep_load_before_adjustment(output_dataset)

    keys = output_dataset.loc[is_idn, [group_column, "Local year"]].astype(
        {"Local year":int}
    )

    for (code, year),  index in keys.groupby(
        [group_column, "Local year"]
    ).groups.items():
        if year not in production.columns:
            continue

        hours_in_year = (
            8784 if pandas.Timestamp(year = year,month = 1, day=1).is_leap_year else 8760
        )

        if len(index) !=hours_in_year:
            logging.warning(
                f"{code} {year}: {len(index)} of {hours_in_year} hours in the "
                "dataset (partial year), the load is not adjusted to the RUPTL."
            )
            continue

        # Compare the forecast's annual electricity vs RUPTL's projected production
        load = output_dataset.loc[index, "Forecast Load (MW)"]
        energy = load.sum()/1000
        target_energy = production.loc[code,  year]
        if abs(energy / target_energy - 1) > ENERGY_TOLERANCE:
            raise ValueError(
                f"{code} {year}: the annual energy of the forecast "
                f"({energy:,.0f} GWh) differs from the RUPTL production "
                f"({target_energy:,.0f} GWh) by "
                f"{energy / target_energy - 1:+.1%}. Check the scenario of the "
                "annual electricity demand per capita and of the population "
                "used when assembling the data, and assemble the data again."
            )

        #Scale the load to the RUPTL's production, then reshape to the peak
        scaled_load = load * target_energy / energy
        adjusted_load, exponent = utils.time_series.reshape_to_peak(scaled_load, peak_loads.loc[code, year])
        output_dataset.loc[index, "Forecast Load (MW)"] = adjusted_load
        logging.info(
            f"{code} {year}: load adjusted to the RUPTL, peak "
            f"{load.max():,.0f} -> {adjusted_load.max():,.0f} MW, energy "
            f"{energy:,.0f} -> {adjusted_load.sum() / 1000:,.0f} GWh, load "
            f"factor {load.mean() / load.max():.1%} -> "
            f"{adjusted_load.mean() / adjusted_load.max():.1%} "
            f"(exponent {exponent:.3f})."        
        )            
    return output_dataset


def _adjust_load_to_mys_projection(
    output_dataset: pandas.DataFrame,
    group_column: str,
) -> pandas.DataFrame:
    """
    Reshape the forecasted load of Peninsular Malaysia and Sabah to their
    projections.

    For each subdivision of tnb_malaysia.get_codes() (MYS_PEN, MYS_SAB)
    and each complete local year from tnb_malaysia.FIRST_YEAR_OF_PROJECTION
    (2026) to tnb_malaysia.LAST_YEAR_OF_PROJECTION (2030), the forecasted
    load is scaled to the projected energy (sales for MYS_PEN, generation
    for MYS_SAB, see tnb_malaysia), then reshaped so that its peak is the
    projected peak load, keeping that energy
    (utils.time_series.reshape_to_peak):
        load'(h) = P x (load(h) / max load) ** k
    The order of the hours, and so the timing of the daily and weekly
    patterns and of the peak, is kept.

    The annual energy of the forecast is already the projected generation
    when the data is assembled with the annual electricity demand per
    capita of retrievals.annual_electricity_demand_per_capita and the
    same SSP for the population. An error is raised if it differs by
    more than ENERGY_TOLERANCE, because the annual electricity demand
    per capita is also a feature of the model: a different value changes
    the predicted shape, which rescaling the energy does not correct.
    Within ENERGY_TOLERANCE, the load is scaled to the projected
    generation.

    MYS, MYS_SAR, the years after 2030 and partial years are not changed
    (default mode). The load before the adjustment is kept in the column
    "Forecast Load before peak adjustment (MW)".

    Parameters
    ----------
    output_dataset : pandas.DataFrame
        The output dataset, with the group column, "Local year" and
        "Forecast Load (MW)".
    group_column : str
        The column of the entity codes (e.g., "Entity code").

    Returns
    -------
    pandas.DataFrame
        The output dataset, with the adjusted forecast load of MYS_PEN
        and MYS_SAB.

    Raises
    ------
    ValueError
        If the annual energy of a year differs from the projected
        generation by more than ENERGY_TOLERANCE.
    """
    is_mys = output_dataset[group_column].isin(tnb_malaysia.get_codes())
    if not is_mys.any():
        return output_dataset

    projected_energy = tnb_malaysia.read_projected_energy()
    peak_loads = tnb_malaysia.read_projected_peak_load()
    _keep_load_before_adjustment(output_dataset)

    keys = output_dataset.loc[is_mys, [group_column, "Local year"]].astype(
        {"Local year": int}
    )
    for (code, year), index in keys.groupby(
        [group_column, "Local year"]
    ).groups.items():
        if not (
            tnb_malaysia.FIRST_YEAR_OF_PROJECTION
            <= year
            <= tnb_malaysia.LAST_YEAR_OF_PROJECTION
        ):
            continue

        hours_in_year = (
            8784 if pandas.Timestamp(year=year, month=1, day=1).is_leap_year else 8760
        )
        if len(index) != hours_in_year:
            logging.warning(
                f"{code} {year}: {len(index)} of {hours_in_year} hours in the "
                "dataset (partial year), the load is not adjusted to the "
                "projection."
            )
            continue

        # Compare the annual energy of the forecast with the projected
        # generation.
        load = output_dataset.loc[index, "Forecast Load (MW)"]
        energy = load.sum() / 1000
        target_energy = projected_energy.loc[code, year]
        if abs(energy / target_energy - 1) > ENERGY_TOLERANCE:
            raise ValueError(
                f"{code} {year}: the annual energy of the forecast "
                f"({energy:,.0f} GWh) differs from the projected energy "
                f"({target_energy:,.0f} GWh) by "
                f"{energy / target_energy - 1:+.1%}. Check the scenario of the "
                "annual electricity demand per capita and of the population "
                "used when assembling the data, and assemble the data again."
            )

        # Scale the load to the projected energy, then reshape it to
        # the projected peak load.
        scaled_load = load * target_energy / energy
        adjusted_load, exponent = utils.time_series.reshape_to_peak(
            scaled_load, peak_loads.loc[code, year]
        )
        output_dataset.loc[index, "Forecast Load (MW)"] = adjusted_load
        logging.info(
            f"{code} {year}: load adjusted to the projection, peak "
            f"{load.max():,.0f} -> {adjusted_load.max():,.0f} MW, energy "
            f"{energy:,.0f} -> {adjusted_load.sum() / 1000:,.0f} GWh, load "
            f"factor {load.mean() / load.max():.1%} -> "
            f"{adjusted_load.mean() / adjusted_load.max():.1%} "
            f"(exponent {exponent:.3f})."
        )
    return output_dataset


def run_forecasting(
    model_path: str | None,
    data_path: str | None,
    algorithm: str,
    scenario_for_peak_load_sgp: str | None = None,
    adjust_load_to_pdp8: bool = True,
    adjust_load_to_ruptl: bool = True,
    adjust_load_to_mys_projection: bool = True,
) -> None:
    """
    Run the model forecasting process.

    Parameters
    ----------
    model_path : str | None
        The path to the trained model file. If None, the latest file
        in the default directory will be used.
    data_path : str | None
        The path to the assembled data file. If None, the latest file
        in the default directory will be used.
    algorithm : str
        The machine learning algorithm to use for validation.
    scenario_for_peak_load_sgp : str | None, optional
        The EMA scenario (BASE or UPPER) of the projected peak load of
        Singapore. If None, the peak load is not adjusted.
    adjust_load_to_pdp8 : bool, optional
        Whether to reshape the load of Vietnam and its regions to the
        Pmax, Pmin and generation of the PDP VIII in 2026 - 2045.
    adjust_load_to_ruptl : bool, optional
        Whether to reshape the load of the grid nodes of Indonesia to the
        production and average node peak load of the RUPTL in
        2026 - 2034.
    adjust_load_to_mys_projection : bool, optional
        Whether to scale the load of MYS_PEN and MYS_SAB to the projected
        generation and reshape it to the projected peak load in
        2026 - 2030.

    Raises
    ------
    ValueError
        If an unsupported algorithm is specified, if there is a
        mismatch between model features and data features, if the
        scenario of the peak load is not the scenario of the annual
        demand of Singapore, or if the annual energy of Vietnam or of the
        grid nodes of Indonesia differs from the PDP VIII or RUPTL
        projection by more than ENERGY_TOLERANCE.
    """
    logging.info("Starting model validation process.")

    # Get the assembled data path.
    data_path = utils.ml.get_assemble_data_path(data_path)

    # Read and prepare the dataset.
    prepared_dataset: dict[str, pandas.Series | pandas.DataFrame] = (
        utils.ml.prepare_dataset(
            data_path,
            False,
            False,
            False,
        )
    )

    if algorithm.lower() == "xgboost":
        # Get the trained model path.
        trained_model_path = utils.ml.get_trained_model_path(
            model_path, algorithm.lower()
        )

        # Load the trained model.
        model = ml_models.xgboost.load(trained_model_path)

        # Check that the model was trained with the same features of the
        # prepared dataset.
        data_features = prepared_dataset["features"].columns.tolist()
        model_features = model.feature_names_in_.tolist()
        if data_features != model_features:
            raise ValueError(
                "The features used in the prepared dataset do not match "
                "those used during model training."
            )
        
        # Make predictions.
        raw_predictions = ml_models.xgboost.predict(model, prepared_dataset)

        # Normalize the predictions so that the hourly fractions of each
        # entity sum to 1.0 over each local year. This prevents the model
        # from predicting more or less than 100% of the annual demand.
        normalized_predictions = _normalize_predictions(
            raw_predictions,
            prepared_dataset["group"],
            prepared_dataset["others"]["Local year"],
        )
        logging.info("Forecasting completed successfully.")

    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")

    # Construct the output dataset.
    #output_dataset = _construct_output_dataset(
    #    prepared_dataset,
    #    predictions,
    #)

    # Construct the output dataset 
    output_dataset = _construct_output_dataset(
        prepared_dataset,
        raw_predictions,
        normalized_predictions,
    )

    # Adjust the peak load of Singapore to the EMA projection.
    if scenario_for_peak_load_sgp:
        output_dataset = _adjust_peak_load_to_ema(
            output_dataset, prepared_dataset["group"].name, scenario_for_peak_load_sgp
        )

    # Adjust the load of Vietnam and its regions to the PDP VIII.
    if adjust_load_to_pdp8:
        output_dataset = _adjust_load_to_pdp8(
            output_dataset, prepared_dataset["group"].name
        )

    # Adjust the load of the grid nodes of Indonesia to the RUPTL.
    if adjust_load_to_ruptl:
        output_dataset = _adjust_load_to_ruptl(
            output_dataset, prepared_dataset["group"].name
        )

    # Adjust the load of Peninsular Malaysia and Sabah to their
    # projections.
    if adjust_load_to_mys_projection:
        output_dataset = _adjust_load_to_mys_projection(
            output_dataset, prepared_dataset["group"].name
        )

    # Save the output dataset.
    utils.ml.save_results(
        "forecasts",
        output_dataset,
        os.path.basename(trained_model_path).split(".")[0],
        os.path.basename(data_path).split(".")[0],
        "all_raw_normalized",
    )


if __name__ == "__main__":
    # Set up the logging configuration.
    utils.config.set_up_logging("model_validation")

    # Read and check the configuration.
    config = _read_and_check_configuration()

    # Read and check machine learning configuration.
    ml_config = utils.ml.read_and_check_ml_configuration()

    # Run the forecasting process.
    run_forecasting(
        config.model_path,
        config.data_path,
        ml_config.algorithm,
        config.scenario_for_peak_load_sgp,
        config.adjust_load_to_pdp8,
        config.adjust_load_to_ruptl,
        config.adjust_load_to_mys_projection,
    )
