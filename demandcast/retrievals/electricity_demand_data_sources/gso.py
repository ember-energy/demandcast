# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module provides functions to retrieve the electricity demand
    data from the website of the Grid System Operator (GSO) of
    Peninsular Malaysia. The data has a 10-minute resolution and is
    available from Sep 01, 2016 up to the current date.

    The "Plot" button on the System Demand page calls the ASP.NET web
    method "GetChartDataSource", which accepts any date range as a JSON
    body. This module calls that web method directly, one month per
    request, so no browser automation is needed. If a request fails
    (e.g., 403 Forbidden when the website blocks the access), the latest
    saved file of the code ({code}_gso.csv in the most recent dated
    subfolder of the electricity demand folder) is used instead.

    For MYS_PEN, the load of each local year is then reshaped so that
    its peak is the maximum demand of TNB from MyEnergyStats
    (socio_economic_data_sources/myenergystats_malaysia.py), keeping the
    measured annual energy (utils.time_series.reshape_to_peak). Years
    without a maximum demand (e.g., the current year) are kept as
    measured. The load of MYS (national code) is not reshaped.

    Source: https://www.gso.org.my/SystemData/SystemDemand.aspx
"""  # noqa: W505

import io
import logging
import pathlib
import re
import time

import pandas
import requests
import utils.config
import utils.entities

from retrievals.socio_economic_data_sources import myenergystats_malaysia

# Earliest timestamp with data on the GSO website.
FIRST_AVAILABLE_DATE = pandas.Timestamp("2016-09-01")

# Codes for which the GSO data is valid (Peninsular Malaysia grid).
SUPPORTED_CODES = ["MYS", "MYS_PEN"]

# Codes whose load is reshaped to the MyEnergyStats maximum demand.
RESHAPED_CODES = ["MYS_PEN"]

PAGE_URL = "https://www.gso.org.my/SystemData/SystemDemand.aspx"


class GsoRequestError(Exception):
    """Raised when the GSO data cannot be downloaded."""


def find_latest_saved_file(code: str) -> pathlib.Path:
    """
    Find the latest saved GSO file of a code.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    pathlib.Path
        The {code}_gso.csv file in the most recent dated subfolder
        (YYYY-MM-DD) of the electricity demand folder.
    """
    folder = pathlib.Path(
        utils.config.read_folders_structure()["electricity_demand_folder"]
    )
    file_name = f"{code}_gso.csv"
    candidates = [
        subfolder / file_name
        for subfolder in folder.iterdir()
        if subfolder.is_dir()
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", subfolder.name)
        and (subfolder / file_name).exists()
    ]
    if not candidates:
        raise FileNotFoundError(
            f"No saved {file_name} found in the dated subfolders of {folder}."
        )
    return max(candidates, key=lambda path: path.parent.name)


def read_latest_saved_data(code: str) -> pandas.Series:
    """
    Read the latest saved GSO file of a code.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    pandas.Series
        The load in MW, indexed by local time (Asia/Kuala_Lumpur).
    """
    file_path = find_latest_saved_file(code)
    load = pandas.read_csv(
        file_path, index_col="Time (UTC)", parse_dates=True
    )["Load (MW)"]
    load.index = load.index.tz_localize("UTC").tz_convert("Asia/Kuala_Lumpur")
    logging.warning(
        f"{code}: using the saved GSO file {file_path} "
        f"({load.index.min():%Y-%m-%d} to {load.index.max():%Y-%m-%d})."
    )
    return load


def redistribute() -> bool:
    """
    Return a boolean indicating if the data can be redistributed.

    Returns
    -------
    bool
        True if the data can be redistributed, False otherwise.
    """
    logging.debug("Publicly available data; redistribution terms unclear.")
    logging.debug("Source: https://www.gso.org.my/SystemData/SystemDemand.aspx")
    return True


def _check_code(code: str) -> None:
    """
    Check that the GSO data is valid for the given code.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    """
    if code not in SUPPORTED_CODES:
        raise ValueError(
            f"GSO only publishes Peninsular Malaysia demand; code {code} is "
            f"not supported. Supported codes: {SUPPORTED_CODES}."
        )


def get_available_requests(code: str = "MYS") -> None:
    """
    Get the available requests.

    All the months are retrieved at once (download_and_extract_data),
    so that the load of MYS_PEN can be adjusted year by year.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    None
    """
    _check_code(code)
    return None


def get_monthly_requests(code: str = "MYS") -> list[tuple[int, int]]:
    """
    Get the monthly requests to the GSO web method.

    Each request is one calendar month between the configured start
    date (but not before Sep 2016) and the configured end date.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    requests : list[tuple[int, int]]
        List of tuples in the format (year, month).
    """
    _check_code(code)

    start_date, end_date = (
        utils.entities.read_date_ranges_of_electricity_demand_in_data_source(
            "gso"
        )[code]
    )
    start_date = max(pandas.Timestamp(start_date), FIRST_AVAILABLE_DATE)
    end_date = pandas.Timestamp(end_date)

    return [
        (date.year, date.month)
        for date in pandas.date_range(
            start=start_date.replace(day=1), end=end_date, freq="MS"
        )
    ]


def get_url() -> str:
    """
    Get the URL of the GSO web method that returns the demand data.

    Returns
    -------
    str
        The URL of the web method.
    """
    return f"{PAGE_URL}/GetChartDataSource"


def download_and_extract_data_for_request(
    year: int,
    month: int,
    code: str = "MYS",
    retries: int = 5,
    retry_delay: int = 5,
) -> pandas.Series:
    """
    Download and extract the electricity demand data for one month.

    Parameters
    ----------
    year : int
        The year of the data.
    month : int
        The month of the data.
    code : str
        The code of the country or subdivision.
    retries : int, optional
        The number of retries in case of request errors.
    retry_delay : int, optional
        The delay between retries in seconds.

    Returns
    -------
    electricity_demand_time_series : pandas.Series
        The electricity demand time series in MW.
    """
    _check_code(code)
    assert (year, month) in get_monthly_requests(code), (
        f"The {year}-{month:02d} request is not available."
    )

    logging.info(f"Retrieving electricity demand data for {year}-{month:02d}.")

    # The web method expects dates in dd/mm/yyyy format, both inclusive.
    first_day = pandas.Timestamp(year=year, month=month, day=1)
    last_day = first_day + pandas.offsets.MonthEnd(0)
    payload = {
        "Fromdate": first_day.strftime("%d/%m/%Y"),
        "Todate": last_day.strftime("%d/%m/%Y"),
    }
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Content-Type": "application/json; charset=utf-8",
        "Referer": PAGE_URL,
    }

    for attempt in range(retries):
        try:
            response = requests.post(
                get_url(), json=payload, headers=headers, timeout=60
            )
            response.raise_for_status()
            break
        except requests.exceptions.HTTPError as e:
            # Client errors (e.g., 403 Forbidden when the access is
            # blocked) do not go away by retrying.
            if 400 <= e.response.status_code < 500:
                raise GsoRequestError(
                    f"GSO refused the request for {year}-{month:02d}: {e}."
                ) from e
            logging.error(
                f"Request error: {e}. Retrying ({attempt + 1}/{retries})..."
            )
            time.sleep(retry_delay)
        except requests.exceptions.RequestException as e:
            logging.error(
                f"Request error: {e}. Retrying ({attempt + 1}/{retries})..."
            )
            time.sleep(retry_delay)
    else:
        raise GsoRequestError(
            f"Failed to fetch GSO data for {year}-{month:02d} after "
            f"{retries} retries."
        )

    # ASP.NET web methods wrap the result in {"d": "<JSON string>"}.
    records = pandas.read_json(
        io.StringIO(response.json()["d"]), orient="records"
    )

    if records.empty:
        logging.warning(f"No GSO data for {year}-{month:02d}.")
        return pandas.Series(dtype=float)

    # Timestamps are in Malaysia local time (UTC+8, no DST).
    index = pandas.to_datetime(records["DT"]).dt.tz_localize(
        "Asia/Kuala_Lumpur"
    )
    electricity_demand_time_series = pandas.Series(
        records["MW"].astype(float).values, index=index
    )

    return electricity_demand_time_series


def download_and_extract_data(code: str = "MYS") -> pandas.Series:
    """
    Download and extract the electricity demand data of all months.

    If a request fails (e.g., the GSO website blocks the access), the
    latest saved file of the code ({code}_gso.csv in the dated
    subfolders of the electricity demand folder) is used instead
    (read_latest_saved_data).

    For MYS_PEN, the load of each local year is reshaped to the maximum
    demand of TNB, keeping its measured energy
    (myenergystats_malaysia.reshape_load_to_maximum_demand). Reshaping
    a saved file that is already reshaped does not change it.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    electricity_demand_time_series : pandas.Series
        The electricity demand time series in MW, indexed by local time.
    """
    try:
        monthly_time_series = [
            download_and_extract_data_for_request(year, month, code)
            for year, month in get_monthly_requests(code)
        ]
        electricity_demand_time_series = pandas.concat(
            [
                time_series
                for time_series in monthly_time_series
                if not time_series.empty
            ]
        )
    except GsoRequestError as e:
        logging.warning(f"{e} Falling back to the latest saved GSO file.")
        electricity_demand_time_series = read_latest_saved_data(code)

    # Remove missing, zero, negative (e.g., -9 MW in Sep 2020) and
    # duplicated values before the reshaping, which requires a
    # positive load.
    non_positive = electricity_demand_time_series <= 0
    if non_positive.any():
        logging.warning(
            f"{code}: {non_positive.sum()} non-positive values removed."
        )
    electricity_demand_time_series = electricity_demand_time_series[
        electricity_demand_time_series > 0
    ]
    electricity_demand_time_series = electricity_demand_time_series[
        ~electricity_demand_time_series.index.duplicated()
    ].sort_index()

    if code in RESHAPED_CODES:
        electricity_demand_time_series = (
            myenergystats_malaysia.reshape_load_to_maximum_demand(
                electricity_demand_time_series, code
            )
        )

    return electricity_demand_time_series
