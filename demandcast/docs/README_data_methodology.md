# Data retrieval and projection methodology

**Last updated: 8 December 2026** (see [Version history](#13-version-history))

This note explains how DemandCast retrieves historical data and builds
future projections for each input variable. For each variable, it
describes the **default method** used for all countries, and then the
**country-specific methods** used for the Philippines (`PHL`),
Singapore (`SGP`), Thailand (`THA`), Malaysia (`MYS`), Viet Nam (`VNM`)
and Indonesia (`IDN`).

More detail on the Philippines and on data centres is in:

- [README_PHL_subnational.md](README_PHL_subnational.md)
- [README_data_centre_demand.md](README_data_centre_demand.md)

## Contents

1. [How the variables fit together](#1-how-the-variables-fit-together)
2. [Hourly electricity demand](#2-hourly-electricity-demand)
3. [Subdivision shapes](#3-subdivision-shapes)
4. [Population](#4-population)
5. [Annual electricity demand per capita](#5-annual-electricity-demand-per-capita)
6. [GDP PPP per capita](#6-gdp-ppp-per-capita)
7. [Temperature and gridded data](#7-temperature-and-gridded-data)
8. [Calendar and holiday features](#8-calendar-and-holiday-features)
9. [Data centre demand profiles](#9-data-centre-demand-profiles)
10. [Scenarios and how to combine them](#10-scenarios-and-how-to-combine-them)
11. [Summary by country](#11-summary-by-country)
12. [Known limitations](#12-known-limitations)
13. [Version history](#13-version-history)

---

## 1. How the variables fit together

The pipeline runs in four steps:

```
retrieve.py  →  assemble.py  →  train.py  →  forecast.py
```

1. **Retrieve** each variable for each country or subdivision
   (`config/retrieve_config.yaml`). Yearly variables are expanded to an
   hourly series in local time: every hour of a year holds that year's
   value.
2. **Assemble** the variables into one table, joined on `Time (UTC)`
   and `Entity code` (`config/assemble_config.yaml`).
3. **Train** an XGBoost model to predict the hourly load as a
   **fraction of the annual total** (`Load (fraction of annual total)`).
   The features are listed in [`config/ml_config.yaml`](../config/ml_config.yaml).
4. **Forecast** the hourly fractions, normalise them so that each entity
   sums to 1 over each complete local year (or to the share of the
   hours of the year that are in the data, for a partial year, as for
   the training target), and scale them to MW:

```
load (MW) = fraction × annual electricity demand per capita (kWh) × population / 1000
```

5. **Adjust to the official projections** (`config/forecast_config.yaml`).
   For `SGP`, `VNM`, `IDN`, `MYS_PEN` and `MYS_SAB`, the forecasted load of each complete
   local year in the projection horizon is reshaped to the peak (and,
   for `VNM`, the minimum) of the national plan, with the annual energy
   of the plan. The order of the hours, and so the timing of the peak
   and of the daily and weekly patterns, is kept:

   | Country | Config key | Targets | Years | Method | Section |
   |---|---|---|---|---|---|
   | `SGP` | `scenario_for_peak_load_sgp` (`BASE`/`UPPER`, or `null` for none) | EMA peak; energy kept | 2026–2034 | `reshape_to_peak` | 5.4 |
   | `VNM` and regions | `adjust_load_to_pdp8` | PDP VIII Pmax, Pmin and produced electricity | 2026–2045 | `reshape_to_peak_and_minimum` | 5.8 |
   | `IDN` grid nodes | `adjust_load_to_ruptl` | RUPTL average node peak and production | 2026–2034 | scaled to the production, then `reshape_to_peak` | 5.7 |
   | `MYS_PEN`, `MYS_SAB` | `adjust_load_to_mys_projection` | Projected peak load and energy (Single Buyer sales for Peninsular, RAMP 2040 generation for Sabah) | 2026–2030 | scaled to the energy, then `reshape_to_peak` | 5.6 |

   The annual energy of the forecast must already be the plan value,
   which is the case when the data is assembled with the plan-based
   demand per capita and the same SSP for the population (Section 10).
   Otherwise, `forecast.py` **stops with an error** (difference above
   0.05% for all, `ENERGY_TOLERANCE` in `forecast.py` for `VNM`, `IDN`
   and `MYS`). Annual demand per capita is
   also a feature of the model, so a wrong value changes the predicted
   shape, which rescaling the energy afterwards would not correct.

   The output keeps each step: `Raw forecast load fraction (%)` (model
   output), `Normalized forecast load fraction (%)`, `Forecast Load
   before peak adjustment (MW)` (when an adjustment is applied) and
   `Forecast Load (MW)` (final results).

So the model sets **the shape** of the load profile, and two variables
set **the total energy**:

| Variable | Role |
|---|---|
| Hourly electricity demand | Target for training (shape only) |
| Annual electricity demand per capita | Feature, and scaling variable for total energy |
| Population | Scaling variable for total energy |
| GDP PPP per capita | Feature |
| Temperature | Features (several statistics) |
| Calendar and holidays | Features |

Any error in annual demand per capita or population carries straight
into the level of the forecast, except where the forecast is adjusted
to an official projection (step 5), which then stops with an error.

---

## 2. Hourly electricity demand

Module: [`retrievals/electricity_demand.py`](../retrievals/electricity_demand.py),
with one module and one yaml file per source in
[`retrievals/electricity_demand_data_sources/`](../retrievals/electricity_demand_data_sources/).
The yaml file lists the entities, start and end dates, and time zones
of each source.

### 2.1 Default method

Hourly or sub-hourly demand is downloaded from a public source (system
operator, utility or market operator), cleaned and saved in
`data/electricity_demand/<date>/<code>.csv` and `.parquet`, with time
in UTC and load in MW. This is used only for training: the model learns
the shape of the profile from it.

### 2.2 Country-specific sources

Type of profile:

- **Real data**: demand measured and published at this resolution for
  the entity itself.
- **Derived from real data**: measured demand of the same system,
  split or summed into the entity (e.g., national demand × regional
  shares).
- **Synthetic**: a load shape from another year or region, fitted to
  annual or monthly statistics of the entity.

| Code | Source | Module | Coverage | Type of profile | Method |
|---|---|---|---|---|---|
| `PHL`, `PHL_LU`, `PHL_VI`, `PHL_MI` | National Grid Corporation of the Philippines (NGCP) | [`ngcp.py`](../retrievals/electricity_demand_data_sources/ngcp.py) | 2013 – 2025 | Real data (`PHL`: derived from real data, sum of the grids) | Measured demand of each grid. `PHL` is the sum of the three grids. |
| `SGP` | Energy Market Authority (EMA) | [`ema.py`](../retrievals/electricity_demand_data_sources/ema.py) | 6 Jan 2014 – today, half-hourly | Real data | Measured system demand, downloaded in one-week requests. |
| `THA` | Electricity Generating Authority of Thailand (EGAT) | [`egat.py`](../retrievals/electricity_demand_data_sources/egat.py) | 1 Jul 2024 – today | Real data | Measured national demand from the EGAT API. |
| `THA_CEN`, `THA_NOR`, `THA_NEA`, `THA_SOU` | EGAT (derived) | [`egat.py`](../retrievals/electricity_demand_data_sources/egat.py) | 1 Jul 2024 – today | Derived from real data | National demand × regional share (see below). |
| `MYS`, `MYS_PEN` | Grid System Operator (GSO) | [`gso.py`](../retrievals/electricity_demand_data_sources/gso.py) | Sep 2016 – today, 10-minute | Real data (`MYS_PEN` adjusted) | Measured demand of **Peninsular Malaysia only**; `MYS_PEN` reshaped to the TNB maximum demand, energy kept (see below). |
| `MYS_SAB`, `MYS_SAR` | DOSM eStatistik + GSO (synthetic) | [`estatistik.py`](../retrievals/electricity_demand_data_sources/estatistik.py) | Monthly totals | Synthetic | Peninsular shape × monthly generation, reshaped to the SESB/SEB maximum demand (Sarawak 2023–2025 estimated from the 2021–2022 load factor) (see below). |
| `VNM`, `VNM_NOR`, `VNM_CEN`, `VNM_SOU` | National Power System and Market Operator (NSMO) | [`nsmo.py`](../retrievals/electricity_demand_data_sources/nsmo.py) | Sep 2022 – Dec 2025, half-hourly | Real data (missing months left as gaps) | Measured demand of each region, from monthly files downloaded manually. |
| `IDN` and 8 grid nodes | 2017 Indonesian load shapes + PLN/HEESI statistics, and RUPTL for 2025 (synthetic) | [`esdm.py`](../retrievals/electricity_demand_data_sources/esdm.py) | 2017 – 2025, hourly | Synthetic | 2017–2024: 2017 node shapes fitted to the national peak load and on-grid generation, split into nodes by energy share. 2025: each node fitted to its own RUPTL production and peak load, from the RUPTL provincial data (see below). |

#### Philippines and its regions (NGCP)

NGCP publishes the hourly demand profile of the national ("PHL") and three main grids: Luzon ("PHL_LU"), Visayas ("PHL_VI") or Mindanao ("PHL_MI"). The data is downloadable from Jan 1 2013 to today's date. 

#### Thailand and its regions (EGAT)

EGAT publishes only the national hourly demand. The regional demand is:

```
demand(region, hour) = national demand(hour) × share(region, month, day, hour)
```

The shares come from the EGAT regional demand of 2023 and 2024
(`system_2023.csv`, `system_2024.csv` in
`socio_economic_data_sources/manual_downloads`), downloaded from a [dataset collected from EGAT](https://zenodo.org/records/17109911): the share of each
region is calculated for each hour, and averaged over the two years at
the same month, day and hour. Metropolitan and Central are combined
into `THA_CEN` in the dataset.

`egat.get_annual_energy_shares(2025)` gives each region's share of
annual energy. The year is set by `SHARE_YEAR = 2025` in
[`eppo_thailand.py`](../retrievals/socio_economic_data_sources/eppo_thailand.py).
2025 is used because it is the **only complete calendar year** of EGAT
national data: the data starts on 1 July 2024, and a partial year would
bias the shares towards the seasons it covers. The function raises an
error unless all 8,760 hours (8,784 in a leap year) of the year are
downloaded, so retrieve the whole of 2025 first.

The function takes each hour of the 2025 national demand, splits it
with the 2023–2024 hourly regional shares above, and sums each region
over the year. So 2025 sets the **weight of each hour** in the annual
total, and 2023–2024 set **how each hour is split** between the
regions.

The 2025 shares are used in two places (Section 5.5):

1. to **calibrate the EPPO regional projection**, so that it starts
   from the EGAT regional split in 2025 and follows the EPPO trend
   afterwards;
2. to **split the historical national demand** of Ember into the
   regions, with the same 2025 share for every historical year.
   
#### Malaysia and its regions
##### Malaysian Peninsular (GSO)

GSO publishes the 10-minute demand profile of the Malaysian Peninsular ("MYS_PEN"). The data is downloadable from 2020-01-01 to today's date. The hourly demand profile is resampled.  

For `MYS_PEN` (not `MYS`), the GSO load of each local year is then
**reshaped** so that its peak is the maximum demand of TNB from the
MyEnergyStats data of the Energy Commission (sheet "Maximum demand" of
`Malaysia_generation_by_region_2006_2025.xlsx`, manual download in
`manual_downloads/tnb`, read by
[`myenergystats_malaysia.py`](../retrievals/socio_economic_data_sources/myenergystats_malaysia.py)).
The measured annual energy of GSO is kept; the load is **not scaled**
to an annual generation (`utils.time_series.reshape_to_peak`):

```
load(t) = maximum demand × (GSO load(t) / max GSO load) ^ k,   k such that the annual energy is unchanged
```

The peak is matched at the 10-minute resolution, so the hourly peak is
slightly lower. The GSO 10-minute peaks are already within 0.4% of the
TNB maximum demand, so the reshaping is small (k close to 1). Years
without a maximum demand (the current year) or with less than 90% of
their 10-minute steps are kept as measured. Non-positive GSO values
(e.g., -9 MW in Sep 2020) are removed before the reshaping.


##### Malaysian Sabah and Sarawak (eStatistik)

No hourly data is published for Sabah and Sarawak grid in Malaysia, so a synthetic profile
is built:

1. The monthly **electricity generation** of Sabah and Sarawak is read
   from table "Jadual 18.3 Sbh & Swk" of the [DOSM eStatistik](https://newss.statistics.gov.my/newss-portalx/ep/epProductFreeDownloadSearch.seam) "B18 Pertanian &
   Elektrik" workbooks (manual downloads). Each row gives, in order,
   Sabah generation, Sabah consumption, Sarawak generation and Sarawak
   consumption; only the generation columns are used, so the profiles
   include network losses and the own use of power plants (as for
   Indonesia). Where vintages overlap, the latest vintage of each month
   is kept.
2. The shape of each month is taken from the 10-minute Peninsular load
   (`MYS_PEN_gso.csv`, already reshaped to the TNB maximum demand, see above):
   the share of each 10-minute step in the monthly total energy.
   Months with less than 95% coverage are not used.
3. Load = share × monthly generation, converted to MW.
4. The load of each local year is **reshaped** to the maximum demand of
   SESB (Sabah) or SEB (Sarawak) from MyEnergyStats (sheet "Maximum
   demand"), keeping the annual eStatistik energy
   (`utils.time_series.reshape_to_peak`, as for `MYS_PEN`). The monthly
   energy can therefore differ slightly from the eStatistik values.
5. The maximum demand of SEB is 0 (missing) for 2023–2025. It is
   **estimated** from the load factor (mean load / maximum demand) of
   the last two reported years (2021–2022, `NUMBER_OF_REFERENCE_YEARS` in
   [`myenergystats_malaysia.py`](../retrievals/socio_economic_data_sources/myenergystats_malaysia.py)),
   assumed constant:

```
maximum demand (MW) = mean load of the year (MW) / average load factor of the reference years
```

   The reference load factor of Sarawak is 0.888, and the estimated
   maximum demand is 4,460 MW (2023), 4,659 MW (2024) and 4,785 MW
   (2025), continuing from the 4,398 MW reported for 2022. Without it,
   the peak of the unreshaped Peninsular shape (5,036 MW in 2023) would
   jump by about 15% from 2022 to 2023. Years after the MyEnergyStats
   table (the current year) are not reshaped.
6. `resample_to_hourly` averages to hourly values, fills gaps by linear
   interpolation, and rescales to match the eStatistik total: the whole
   year by one factor in reshaped years (so that the reshaping is kept),
   each month otherwise.

**Why generation rather than consumption.** Generation is on the same
basis as the maximum demand of SESB and SEB and as the GSO load of the
Peninsula (losses included), so the reshaped profiles have plausible
load factors (about 0.70–0.76 for Sabah and 0.89–0.91 for Sarawak);
with consumption they would be understated (about 0.57–0.64 and
0.84–0.87). The consumption series also has implausible values that
the generation series does not have: Sabah Mar and Apr 2022 (147 and
168 GWh, against about 470 GWh in other months; generation 586 and
577 GWh) and Sarawak 2023 in the latest vintages (about 2,100 GWh per
month; generation about 2,900 GWh). Its ratio to generation is also
erratic for Sabah (1.10–1.34 from year to year). The downside is that
Sarawak's generation includes its exports to West Kalimantan and Sabah.

No data corrections are applied: the values of the latest vintage are
used as reported (`VINTAGE_OVERRIDES` can select an older vintage for a
region and year). Data caveats:

- **Sarawak, 2022**: the values are flagged as estimates and are almost
  flat (about 2,850 GWh every month), so the seasonality of that year
  comes only from the Peninsular shape.
- **Sarawak, 2024 and 2025**: several months repeat the 2023 values
  exactly (e.g., Jun–Jul and Oct–Dec 2024, Sep–Oct 2025), which suggests
  placeholder estimates.
- **Sabah, Dec 2023**: 444 GWh, against about 610 GWh in the
  surrounding months. But this repeat in both latest and vintage files, so kept as it is.
- The most recent months of both regions are flagged as estimates and
  may be revised in later vintages.

#### Indonesia (ESDM / PLN)

There is no public multi-year high-resolution demand data for
Indonesia, so one year of hourly load shapes is fitted to the annual
statistics of each year, 2017–2025. The inputs are in
`manual_downloads/pln`:

| Input | File / source | Used for |
|---|---|---|
| Hourly load shape by node, 2017 | `Indonesia_Load_Shapes_Peaks_GridNodes.xlsx`, tab `Load_Shape_pu` (from the RUPTL-based *Indonesia Load Profile-AEO* workbook) | Shape of the curves |
| Net production by node | `Indonesia_PLN_Peak_Energy_LoadFactor_2017-2025.xlsx`, tab `Grid_Node_Netto_GWh`, block A (Statistik PLN net production minus energy received from other PLN units, counted once) | Base profiles and split of the energy between nodes |
| National on-grid generation | ESDM Handbook of Energy & Economic Statistics of Indonesia 2025 (HEESI 2025), section 6.4.2A | Annual energy of `IDN`, 2017–2024 |
| National peak load | HEESI 2025, section 6.4.6; Statistik PLN, Table 1, for 2018, 2020, 2022 | Annual peak of `IDN`, 2017–2024 |
| Production, load factor and average peak load by node | `RUPTL_2025-2034_Provincial_Demand_1_2.xlsx`, tab `By_grid_node` (RUPTL 2025–2034 provincial tables; read by [`pln_ruptl.py`](../retrievals/socio_economic_data_sources/pln_ruptl.py)) | Annual energy and peak of each node, 2025; Kepulauan Riau without Batam in `IDN_BTM` |
| PT PLN Batam net production | `Indonesia_PLN_Peak_Energy_LoadFactor_2017-2025.xlsx`, tab `Grid_Node_Netto_GWh`, block A (Statistik PLN 2025) | Batam added to `IDN_BTM`, 2025 |

##### Hourly profile development for historical years:

1. **Load shapes.** Read the 2017 hourly shape of each node: 8,736
   hours (52 weeks from Sunday 1 January to Saturday 30 December 2017),
   in per unit of the node's own annual peak, in local time.
2. **Calendar alignment.** Since demand profile depends on the day of the week and holidays, we cannot immediately use the shape of 2017 on other historical years without aligning.
  Map the 2017 shape onto the calendar of the
   year so that holidays fall on their dates of that year, which match
   the holiday indicators of `assemble.py`:
   - **Holidays** take the 2017 day of the same holiday (names from the
     `holidays` package). Lebaran (Idul Fitri) moves with the 7 days
     before and after it (collective leave and *mudik*), Christmas with
     24 and 26 December, and New Year with 2 January
     (`HOLIDAY_WINDOWS`). These days keep their offset from the
     holiday, not their weekday. For example, the Lebaran of 31 March
     2025 takes the Lebaran of 25 June 2017.
   - **Other non-holidays** take the 2017 day with the same weekday and the
     closest day of the year (a shift of −3 to +3 days for the whole
     year). If that day is a 2017 holiday (or in its window), or falls
     outside the 364 days of the shape, the same weekday in the closest
     week that is not is used. For example, 31 December 2018 (Monday)
     takes 18 December 2017 (Monday) rather than Christmas Day.
   - Holidays of the year that are not in 2017 (election days, Easter
     Sunday from 2024) are treated as normal days.
3. **Base profiles.** Scale the shape of each node to its annual net
   production (`Grid_Node_Netto_GWh`, block A):
   `base_node(h) = E_node × shape(h) / Σ shape`. The base
   profile of `IDN` is the sum of the nodes (load factor ≈ 78%).
4. **National target (2017–2024).** The base `IDN`
   profile is divided by its peak and raised to a power `k`:

   ```
   IDN(h) = P × (base_IDN(h) / max base_IDN) ^ k
   ```
    Integrating `IDN(h)` = `E`, dividing both side for `P * T_year`(where `T_year = N_intervals * deltaT`, `N_intervals` = 8760 and `deltat` = 1h), we have:

    ```
    1/8760 * sum((base_IDN(h) / max base_IDN)) ^ k = LF_target
    ```
    where `LF_target = E / (P × hours)`, `P` and `E` are respectivel?y peak load and total on-grid generation from HEESI 2025.  

   The peak hour equals 1, and 1 to any power is 1, so the peak is exactly `P`. The other hours move: `k > 1` lowers them (peakier curve, lower load factor) and `k < 1` raises them (flatter curve,
   higher load factor), more so for the lowest hours. A single `k`
   gives the target load factor, so the annual energy is exactly `E`.
   The order of the hours, and so the timing of the daily and weekly
   patterns, is kept.

   | Year | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
   |---|---|---|---|---|---|---|---|---|
   | Peak load (MW) | 38,797 | 38,770 | 41,671 | 40,060 | 42,785 | 41,801 | 58,282 | 61,288 |
   | On-grid generation (GWh) | 254,660 | 267,085 | 278,942 | 274,851 | 289,471 | 308,095 | 323,321 | 343,892 |
   | Load factor (8,760 h) | 74.9% | 78.6% | 76.4% | 78.3% | 77.2% | 84.1% | 63.3% | 64.1% |
   | `k` | 1.19 | 0.99 | 1.11 | 1.01 | 1.06 | 0.70 | 1.90 | 1.87 |

5. **Breakdown into nodes (2017–2024).** Split the national target
   into the nodes by iterative proportional fitting of the base node
   profiles, so that the nodes add up to `IDN` in every hour, and each
   node's annual energy is its share of the node net production ×
   `E`. 
   
6. **2025: node targets from the RUPTL.** 

  For 2025 (`RUPTL_TARGET_YEARS`
  in `esdm.py`), steps 4 and 5 are replaced by a fit of each node to its
  own targets: the production `E_node`, the load factor
  (production-weighted), and the average peak load
  `P_node = E_node × 1000 / (load factor × 8,760)`. The base profile of
  each node is reshaped as in step 4, with its own exponent:

  ```
  node(h) = P_node × (base_node(h) / max base_node) ^ k_node
  ```

  so that the node's peak is exactly `P_node` and its energy `E_node`.

  The targets are the RUPTL provincial demand tables, summed by node in
  the `By_grid_node` tab of `RUPTL_2025-2034_Provincial_Demand_1_2.xlsx`
  (`get_ruptl_node_targets` in `esdm.py`). The node load factor is the
  production-weighted average of the provincial load factors implied by
  the RUPTL production and peaks. The RUPTL row of `IDN_BTM` is **PLN
  Kepulauan Riau without Batam island**: Batam is supplied by PT PLN
  Batam, which is not in the RUPTL. With `ADD_BATAM_TO_BTM = True`, PT
  PLN Batam is added to `IDN_BTM`, so that it covers the whole of
  Kepulauan Riau in 2025:

- **Production**: RUPTL Kepulauan Riau (1,171 GWh) + PT PLN Batam, whose
  production is its PLN net production in 2025 (`Grid_Node_Netto_GWh`,
  block A, 5,015 GWh) = 6,186 GWh.
- **Load factor**: that of Kepulauan Riau in the RUPTL (70.7%), for both
  parts.
- **Peak**: production × 1000 / (load factor × 8,760), as in the sheet.

All the other nodes, including `IDN_SUM`, are the RUPTL rows as they
are. With `ADD_BATAM_TO_BTM = False`, `IDN_BTM` is the RUPTL row only
(1,171 GWh, 189 MW, without Batam island).

The summary for the 2025 demand profiles is:
| Node | Production (GWh) | Load factor | Peak (MW) | `k_node` |
|---|---|---|---|---|
| `IDN_JAW` | 241,435 | 81.7% | 33,733 | 0.87 |
| `IDN_SUM` | 56,212 | 71.3% | 8,997 | 1.31 |
| `IDN_KAL` | 18,899 | 72.4% | 2,979 | 0.94 |
| `IDN_SUL` | 20,542 | 71.7% | 3,269 | 1.21 |
| `IDN_BTM` (Kepulauan Riau incl. PT PLN Batam) | 6,186 | 70.7% | 998 | 0.88 |
| `IDN_NUS` | 5,264 | 73.3% | 819 | 0.78 |
| `IDN_MAL` | 2,379 | 72.9% | 373 | 0.80 |
| `IDN_PAP` | 2,669 | 68.7% | 444 | 0.95 |
| **`IDN`** (sum) | **353,586** | **78.7%** | **51,279** (sum of node peaks 51,612) | – |

Choice of targets:

- **On-grid generation** (2017 - 2024) : the "Total On Grid" of HEESI section 6.4.2A
  (PLN production + PLN purchases from captive power and IPP). 
- **On-grid generation** (2025): RUPTL provincial production (2025 - 2034).
- **Peak load** (2017 - 2024): HEESI section 6.4.8 values, except in 2018, 2020
  and 2022, where the HEESI peak and load factor do not match the
  on-grid generation (by −5.7%, +4.2% and +2.4%). The Statistik PLN
  peaks are used for these years: with the published load factors,
  they reproduce the on-grid generation.
- With these targets, the load factors equal the published values over
  8,760 hours in 2017–2024 (about 0.2 points lower over the actual
  hours of the leap years 2020 and 2024). \
- **Peak load** (2025): RUPTL (2025 - 2034)

Data caveats:

- **2023 break.** From 2023 the published peak includes the generation
  subsidiaries: the peak rises by about 40% between 2022 and 2023 and
  the 2023–2024 curves are much peakier (`k` ≈ 2, with night-time load
  falling from about 52% to about 27% of the peak).
- **2024 → 2025 break.** 2025 uses a different source and basis from
  2017–2024:
  - **Energy basis.** The RUPTL provincial production is mainly sales
    plus distribution losses, about 4% below the RUPTL system
    production in Jawa-Bali (closer to generation). `IDN` is 353.6 TWh
    in 2025 (with Batam), against 343.9 TWh (HEESI on-grid generation)
    in 2024.
  - **Peak and shape.** The 2025 national peak (51.3 GW) is much lower
    than the 2023–2024 HEESI peaks (58.3 and 61.3 GW), and the 2025
    curve much flatter (load factor 78.7% against 64.1% in 2024).
  - **Peak definition.** The RUPTL average node peaks do not model the
    coincidence between provinces (they are at or slightly below the
    sum of the provincial peaks), so the 2025 node peaks may be
    slightly high.
- **Node definitions of `IDN_BTM` and `IDN_SUM` change in 2025.** In
  2017–2024 (`Grid_Node_Netto_GWh`), `IDN_BTM` is PT PLN Batam only,
  and Kepulauan Riau outside Batam is in `IDN_SUM` (it is part of the
  PLN unit "UID Riau dan Kepulauan Riau", not separable in the energy
  balance). In 2025, `IDN_BTM` is the whole of Kepulauan Riau and
  `IDN_SUM` excludes it, as in the RUPTL. About 1.2 TWh (2% of
  `IDN_SUM`, 21% of `IDN_BTM`) moves from `IDN_SUM` to `IDN_BTM`
  between 2024 and 2025, so `IDN_BTM` jumps (4.5 TWh in 2024; 6.2 TWh
  and 998 MW in 2025).
- **PT PLN Batam in 2025 is not a RUPTL value**: its Statistik PLN net
  production (`Grid_Node_Netto_GWh`, block A), with the Kepulauan Riau
  load factor of the RUPTL.

Future improvements:

- Work on the targets annual net production and peak load based on PLN Statistiks for year 2017 - 2024 and fix the provincial divisions

The nodes are `IDN_JAW` (Jawa-Bali), `IDN_SUM` (Sumatera), `IDN_BTM`
(Batam-Riau Islands), `IDN_KAL` (Kalimantan), `IDN_SUL` (Sulawesi),
`IDN_NUS` (Nusa Tenggara), `IDN_MAL` (Maluku) and `IDN_PAP` (Papua).
`IDN_BTM`, `IDN_NUS`, `IDN_MAL` and `IDN_PAP` share the same 2017
shape. All nodes use the time zone `Asia/Jakarta` (`esdm.yaml`).

#### Viet Nam (NSMO)

The monthly NSMO files (`manual_downloads/nsmo/<YYYY-MM-01>`) hold the
half-hourly load of the North (Bắc), Central (Trung), South (Nam) and
the whole country (Quốc gia). The hour labels are period-ending, so
they are shifted to period-starting before being averaged into hourly
values.

Within the retrieval period (September 2022 – December 2025), the
following data are missing. The gaps are the same for all four nodes
(`VNM`, `VNM_NOR`, `VNM_CEN`, `VNM_SOU`), and dates are in local time
(`Asia/Ho_Chi_Minh`).

| Month | Missing dates | Missing hours | Cause |
|---|---|---|---|
| October 2022 | Whole month (1–31 Oct) | 744 | No monthly file downloaded |
| July 2023 | 23 Jul | 24 | Empty load profile on that day |
| June 2024 | 15 Jun | 24 | Empty load profile on that day |
| August 2024 | 24 Aug | 24 | Empty load profile on that day |
| October 2024 | 6 Oct | 24 | Empty load profile on that day |
| September 2025 | 28 Sep | 24 | Empty load profile on that day |

In total, 864 of the 29,208 hours (3.0%) are missing. All the other
months are complete.

These gaps are not filled: the output contains only measured hours, so
that the model is never trained on its own predictions. Missing hours
do not affect the training target, because the load fraction of each
year is calculated from the hours actually present.

---

## 3. Subdivision shapes

Shapes of non-standard subdivisions are generated by the scripts in
[`shapes/`](../shapes/) (run all with `shapes/run_all.sh`). They are
used to aggregate gridded data (population, GDP, temperature) for each
subdivision. Provinces are grouped so that each shape matches the area
covered by the demand or population data.

| Script | Country | Subdivisions | Grouping |
|---|---|---|---|
| [`ngcp.py`](../shapes/ngcp.py) | PHL | `LU`, `VI`, `MI` | PSA administrative regions. MIMAROPA (largely off-grid) is in Luzon. |
| [`egat.py`](../shapes/egat.py) | THA | `CEN`, `NOR`, `NEA`, `SOU` | The 77 provinces, grouped as in the NSO population data (not the Natural Earth regions). |
| [`gso.py`](../shapes/gso.py) | MYS | `PEN`, `SAB`, `SAR` | States by ISO 3166-2 code. Labuan is in Sabah. |
| [`nsmo.py`](../shapes/nsmo.py) | VNM | `NOR`, `CEN`, `SOU` | The 63 provinces before the 2025 reform, grouped by the Northern, Central and Southern Power Corporations. |
| [`esdm.py`](../shapes/esdm.py) | IDN | `JAW`, `SUM`, `BTM`,`KAL`, `SUL`,`NUS`,`MAL`,`PAP`| Provinces grouped as in the ASEAN Data Centre report. |

---

## 4. Population

Module: [`retrievals/population.py`](../retrievals/population.py).
Stored as **Population** (number of people).

### 4.1 Default method

| Entity | Historical | Future |
|---|---|---|
| Country | World Bank (`SP.POP.TOTL`). The last available value is held for later years. | IIASA SSP projection of the selected scenario (`SSP1`–`SSP5`), interpolated to every year. The default scenario used in ASEAN DC Study is `SSP2`.|
| Subdivision | National World Bank value × the subdivision's share of the national **gridded** population (SEDAC GPW v4, 2000–2020). | National IIASA value × the subdivision's share of the national gridded SSP population (Wang X. et al., 2025–2100). |

Gridded population is available only every 5 years from 2000 to 2020,
so each year uses the closest gridded year, and **years after 2020 use
the 2020 shares**. Because only the shares come from the gridded data,
the subdivisions always add up to the national total.

This default is used for the subdivisions of **Malaysia** (historical
years; future years are harmonised, Section 4.5) and **Viet Nam**, for
**Singapore** (country only) and for the national population of
**Indonesia**. The grid nodes of Indonesia use the BPS shares instead
(Section 4.4).

The same method gives the projected population used as denominator of
the plan-based annual demand per capita (e.g., PDP VIII for Viet Nam,
`population.get_future_population`), so that demand per capita ×
population gives back the plan value when the same SSP is used.

### 4.2 Philippines

Source: [Philippine Statistics Authority (PSA)](https://psa.gov.ph/statistics/population-and-housing),
[`psa_philippines.py`](../retrievals/socio_economic_data_sources/psa_philippines.py).

- **Historical**: national World Bank value × the grid's share of the
  PSA census population (censuses of 2000, 2010, 2015, 2020 and 2024).
  Shares are linearly interpolated between censuses, and held at the
  first or last census outside that range.
- **Future**: the PSA national projection ([2020 Census-Based Population
  Projections](https://psa.gov.ph/statistics/population-and-housing/node/165009)) replaces IIASA, with scenarios `PSA1` (Default), `PSA2` and
  `PSA3`. The grids use the 2024 census shares.

### 4.3 Thailand

Source: [National Statistical Office (NSO)](https://www.nso.go.th/nsoweb/index#gsc.tab=0), registered population by provinces and regions
2012–2025,
[`nso_thailand.py`](../retrievals/socio_economic_data_sources/nso_thailand.py).

| Period | National (`THA`) | Regions |
|---|---|---|
| Before 2012 | World Bank | World Bank × average NSO share of 2012–2025 |
| 2012–2025 | World Bank (default, `USE_NSO_NATIONAL_TOTAL = False`) | World Bank × NSO share of the same year |
| Future | IIASA SSP | IIASA SSP × NSO share of 2025 |

The NSO registered population is about 8–10% lower than the World Bank
estimate, possibly exluding unregistered residents such as migrants.
With the default setting, the NSO is used **only to split** the
national population, so there is no step in the national series. Set
`USE_NSO_NATIONAL_TOTAL = True` to use the NSO national total in
2012–2025 instead.

### 4.4 Indonesia

Source: [BPS-Statistics Indonesia](https://www.bps.go.id), population
of the 34 provinces aggregated into the grid nodes as in
[`shapes/esdm.py`](../shapes/esdm.py),
[`bps_indonesia.py`](../retrievals/socio_economic_data_sources/bps_indonesia.py):

- 2015–2019: BPS Web API, var 1886 (Indonesia Population Projection
  2015–2045, based on SUPAS 2015). Requires `BPS_API_KEY` in
  `demandcast/.env`.
- 2020–2050: Indonesia Population Projection 2020–2050 (2020 Census,
  trend scenario), from
  `manual_downloads/bps/Indonesia_Population_Projection_by_Province_2020-2050.xlsx`.

| Period | National (`IDN`) | Grid nodes |
|---|---|---|
| Before 2015 | World Bank | World Bank × BPS share of 2015 |
| 2015 – last historical year | World Bank | World Bank × BPS share of the same year |
| Future, to 2050 | IIASA SSP | IIASA SSP × BPS share of the same year |
| After 2050 | IIASA SSP | IIASA SSP × BPS share of 2050 |

BPS is used **only to split** the national population, which stays the
default one, so the nodes add up to `IDN` in every year. Kalimantan
Utara is in `IDN_KAL`. The two BPS projections have different bases,
so the shares have a small break between 2019 and 2020.

### 4.5 Malaysia

The national population (`MYS`) and the historical population of the
subdivisions (`MYS_PEN`, `MYS_SAB`, `MYS_SAR`) use the default method
(Section 4.1).

With the default method alone, the future population of the
subdivisions would step down between 2025 and 2026, because the IIASA
national total is about 3.5% lower than the World Bank (34.7 M vs
36.0 M in 2025), and the gridded SSP share of a subdivision differs from
its historical gridded share (Sarawak: 7.6% vs 8.3%). For Sarawak,
the two effects give a step of about −12% (2.98 M historical in 2025,
2.64 M SSP2 in 2026).

For the codes in `HARMONIZED_FUTURE_POPULATION_CODES` (`MYS`,
`MYS_PEN`, `MYS_SAB`, `MYS_SAR`), the default future population is therefore
multiplied by a constant ratio
(`population._harmonize_with_historical_population`):

```
ratio            = historical population (base year) / SSP population (base year)
population(year) = SSP population(year) × ratio,   for every future year
```

The base year is the last year of the World Bank data (2025). The
future population continues from the historical population and keeps
the year-on-year growth of the SSP projection. For `MYS_SAR` with
`SSP2`, the ratio is about 1.13, giving about 3.03 M in 2030 (2.67 M
without the ratio).

The ratio is kept for all future years: the difference between the
historical and SSP data is treated as a permanent difference in level,
which does not converge over time. `MYS` itself is also harmonised
(ratio = World Bank / IIASA population of 2025, about 1.04 with `SSP2`),
so the national population also continues from the World Bank. The
subdivisions are harmonised separately, so they do not add up exactly
to the harmonised national population in future years.

---

## 5. Annual electricity demand per capita

Module: [`retrievals/annual_electricity_demand_per_capita.py`](../retrievals/annual_electricity_demand_per_capita.py).
Stored as **Annual electricity demand per capita (kWh)**. Future files
are named `<code>_<scenario>.csv`, with `-` replaced by `_`.

### 5.1 Default historical method

The national value is the **average of Ember and the World Bank**, or
whichever one is available:

- **Ember**
  ([`ember.py`](../retrievals/socio_economic_data_sources/ember.py)):
  total electricity demand (TWh, the "Demand" row of the yearly global
  dataset) divided by the World Bank population.
- **World Bank**
  ([`world_bank.py`](../retrievals/socio_economic_data_sources/world_bank.py)):
  electric power consumption per capita (`EG.USE.ELEC.KH.PC`).

**Subdivisions use the national value** unless a country-specific
method exists. This applies to the subdivisions of Viet Nam and to
Peninsular Malaysia (`MYS_PEN`): these subdivisions have the same demand
per capita as their country. Sabah and Sarawak use their own values
(Section 5.6).

### 5.2 Default future method

The IIASA growth rates of electricity demand per capita
(`IAM_regional_annual_electricity_demand_per_capita_growth.xlsx`) are
applied year by year to the last historical value
(`iiasa.extrapolate`). The growth rates are given for IAM regions and
mapped to countries in
[`iam_regions_mapping.yaml`](../retrievals/socio_economic_data_sources/iam_regions_mapping.yaml).
All six countries covered here are in **`R5.2ASIA`**, so they share the
same growth rates.

Default scenario: `SSP2-Baseline`. See `get_iamc_scenarios` on `annual_electricity_demand_per_capita.py` for full lists

### 5.3 Philippines

| | National (`PHL`) | Grids (`PHL_LU`, `PHL_VI`, `PHL_MI`) |
|---|---|---|
| Historical | Default (Ember/World Bank average) | 2003–2025: DOE gross generation of the grid / grid population. Before 2003: national value × (grid / national ratio in 2003). |
| Future | Sum of the grid demands / PSA projected population | PEP demand of the grid / PSA projected population of the grid |

- **DOE**
  ([`doe_philippines.py`](../retrievals/socio_economic_data_sources/doe_philippines.py)):
  "Gross Power Generation per Grid in GWh", parsed from the DOE Power
  Statistics summary PDF on each run.
- **PEP**
  ([`pep_philippines.py`](../retrievals/socio_economic_data_sources/pep_philippines.py)):
  projected electricity sales of each grid from the Philippine Energy
  Plan, Reference (`REF` as default) and Clean Energy (`CES`) scenarios. Sales are
  converted to demand with grid-load factors (gross generation / sales,
  from NGCP generation and DOE sales): Luzon 1.14, Visayas 1.23,
  Mindanao 1.19.

```
demand per capita (kWh/capita) = PEP sales (MWh) × grid-load factor × 1000 / PSA population
```

Scenarios: `PEP-<REF|CES>-<PSA1|PSA2|PSA3>`, for example
`PEP-REF-PSA1` (Default). The future series covers only the years where both the
PEP and the PSA projections exist. It does not use the IIASA growth
rates. (**Need to update this for future years as Singapore (oh my low cortisol country)**)

### 5.4 Singapore

- **Historical**: as default.
- **Future**
  ([`ema_singapore.py`](../retrievals/socio_economic_data_sources/ema_singapore.py)):
  EMA "Electricity Demand and Supply Outlook 2025", Table 1b (page 5),
  projected total generation (GWh) to meet either the **Base**
  Electricity Demand Forecast (`BASE` as Default) or the **Upper-bound** EDF
  (`UPPER`). It is read from the PDF in `manual_downloads/ema`.

| Years | Value |
|---|---|
| Last historical year + 1 to 2025 | Last historical value × IIASA growth rates |
| 2026–2034 | EMA generation × 10⁶ / IIASA SSP population |
| 2035 onwards | 2034 value × IIASA growth rates |

Scenarios: `EMA-<BASE|UPPER>-<IAMC scenario>`, for example
`EMA-BASE-SSP2-45`. The SSP in the name (here `SSP2`) also sets the
population used as denominator.

**Peak load of the forecast.** The same EMA paper gives the
projected system peak demand, Table 1a (page 4), in GW to one decimal,
for 2025–2034 and the same two scenarios. With
`scenario_for_peak_load_sgp: BASE` (default in the config) or `UPPER`
in `forecast_config.yaml`,
`forecast.py` reshapes the forecasted load of `SGP` in each complete
local year of 2026–2034 so that its peak is the EMA projected peak,
keeping its annual energy (`utils.time_series.reshape_to_peak`):

```
load'(h) = P_EMA × (load(h) / max load) ^ k
```

`k` is chosen so that the annual energy is unchanged; the timing of the
peak and of the daily and weekly patterns is kept. Plain scaling by
`P_EMA / max load` is not used, as it would change the annual energy
(the EMA generation). Before reshaping, the annual energy of `SGP` must
be the EMA generation of the **same scenario** (Table 1b, within
0.05%): if the peak is `BASE` and the energy is the `UPPER` generation
(or not an EMA generation at all, e.g., an IIASA-only scenario or a
different SSP for the population), `forecast.py` stops with an error.
Years outside 2026–2034 and partial years are not adjusted. The load
before the adjustment is kept in the column `Forecast Load before peak
adjustment (MW)`.

### 5.5 Thailand

| | National (`THA`) | Grid nodes |
|---|---|---|
| Historical | Default (Ember/World Bank average) | Ember national demand (TWh) × EGAT 2025 energy share of the region / regional population |
| Future, 2026–2037 | EPPO national demand / projected population | EPPO regional demand (calibrated to EGAT) / projected regional population |
| Future, other years | IIASA growth rates (see Singapore) | IIASA growth rates of `THA` |

- **EPPO**
  ([`eppo_thailand.py`](../retrievals/socio_economic_data_sources/eppo_thailand.py)):
  draft [Power Development Plan 2024 (PDP2024)](https://www.oap.go.th/wp-content/uploads/2025/02/%E0%B8%A3%E0%B9%88%E0%B8%B2%E0%B8%87-%E0%B9%81%E0%B8%9C%E0%B8%99%E0%B8%9E%E0%B8%B1%E0%B8%92%E0%B8%99%E0%B8%B2%E0%B8%81%E0%B8%B3%E0%B8%A5%E0%B8%B1%E0%B8%87%E0%B8%81%E0%B8%B2%E0%B8%A3%E0%B8%9C%E0%B8%A5%E0%B8%B4%E0%B8%95%E0%B9%84%E0%B8%9F%E0%B8%9F%E0%B9%89%E0%B8%B2-Power-Development-Plan-PDP.pdf), BASE case, sheet
  `Regional_Energy` of a manually prepared Excel file. The national
  value is the generation requirement of the 3-utility system (EGAT,
  MEA, PEA). It is printed in the PDP for 2024, 2030 and 2037 and read
  from the PDP charts for the other years.
- The **regional EPPO values are not published by EPPO**. They are
  estimated by allocating the national value with regional peak shares.
  They are then calibrated so that 2025 matches EGAT:

```
regional demand'(region, year) = EPPO regional(region, year) × EGAT share(region, 2025) / EPPO share(region, 2025)
regional demand(region, year)  = regional demand' rescaled so that the regions add up to the EPPO national value
```

So the regions start from the EGAT 2025 shares and follow the EPPO
trend afterwards. The national projection is not changed.

- The **historical regional shares** are the EGAT 2025 shares, held
  constant for all historical years.

Scenarios: `EPPO-<IAMC scenario>`, for example `EPPO-SSP2-Baseline` (Default). The SSP
also sets the population used as denominator.

### 5.6 Malaysia

| | National (`MYS`) | Peninsular (`MYS_PEN`) | Sabah (`MYS_SAB`) and Sarawak (`MYS_SAR`) |
|---|---|---|---|
| Historical | Ember only (`EMBER_ONLY_CODES`) | 1990–2025: annual MyEnergyStats final electricity consumption of TNB / population of the subdivision. Earlier years: national value × (regional / national ratio in 1990). | Years with eStatistik data: annual eStatistik generation / population of the subdivision. Earlier years: national value × (regional / national ratio in the first eStatistik year). |
| Future, 2026–2030 | IIASA growth rates of `MYS` (default) | Projected Single Buyer sales (`tnb_malaysia.py`) / projected population | Sabah: projected generation (`tnb_malaysia.py`) / projected population. Sarawak: IIASA growth rates of `MYS`, applied to the last historical **regional** value (default) |
| Future, 2031 onwards | IIASA growth rates of `MYS` (default) | 2030 value × IIASA growth rates of `MYS` | Sabah: 2030 value × IIASA growth rates of `MYS`. Sarawak: default |

- **MyEnergyStats final electricity consumption of TNB**
  ([`myenergystats_malaysia.py`](../retrievals/socio_economic_data_sources/myenergystats_malaysia.py),
  `read_annual_consumption`): sheet "Consumption TNB" of
  `manual_downloads/tnb/MyEnergyStats_electricity_extract.xlsx`
  (Suruhanjaya Tenaga, MyEnergyStats Database tab, Electricity > Final
  Energy Consumption by Sectors > Utility > TNB, GWh, 1990–2025). The
  annual consumption is the sum of the published sectors (domestic,
  commercial, industrial, public lighting, mining, export, agriculture),
  because the "Total" column of the sheet is a formula without a saved
  value. Selected in `get_regional_historical_data_from_myenergystats`
  (`MYENERGYSTATS_CONSUMPTION_CODES`):

```
demand per capita (kWh/capita) = annual TNB final electricity consumption (GWh) × 10⁶ / population of the subdivision
```

- **Consumption, not generation.** The consumption is on the same basis
  (sales) as the Single Buyer projected sales used from 2026 (see below):
  2025 is 133,352 GWh, against 133,350 GWh of TNB units sold, and the
  annual demand grows by 7.6% from 2025 to 2026. With the MyEnergyStats
  generation of Peninsular Malaysia (165,903 GWh in 2025, losses and own
  use included), it would fall by 13.5%, a change of basis only.
- In 2023, the public lighting (226 GWh), mining (734 GWh) and
  agriculture (1,549 GWh) values look swapped between the columns; the
  total is not affected.
- Before 1990, the national value of Ember is scaled by the
  Peninsular / national ratio of 1990 (0.918).
- The Peninsular demand per capita is below the national value (4,569
  against 5,859 kWh in 2025), as it excludes losses and own use and as
  the demand per capita of Sarawak is high.
- `MYS_PEN` + `MYS_SAB` + `MYS_SAR` do not add up to `MYS`: Peninsular
  Malaysia is a consumption, Sabah and Sarawak are eStatistik
  generations, and the national value of Ember is a demand.

- **eStatistik**
  ([`estatistik.py`](../retrievals/electricity_demand_data_sources/estatistik.py)):
  the annual generation is the sum of the monthly generation (GWh) of
  Section 2.2, **complete years only** (12 months), so the annual total
  is that of the hourly profiles used for training
  (`get_regional_historical_data_from_estatistik`):

```
demand per capita (kWh/capita) = annual eStatistik generation (GWh) × 10⁶ / population of the subdivision
```

- The population is the historical population of Section 4.5, so the
  annual demand per capita × population gives back the eStatistik
  generation.
- Sarawak's demand per capita (about 12,400 kWh in 2025) is about twice
  the national value (about 5,800 kWh), because of its energy-intensive
  industry (e.g., aluminium smelting in the SCORE corridor) and
  exports to Sabah and West Kalimantan. With the national value, the
  annual demand of Sarawak was about half of its generation (17.3 TWh
  against 37.1 TWh in 2025).
- Like Indonesia (Section 5.7), the demand of Sabah and Sarawak is a
  **generation** (losses and own use included), while the national value
  of Ember is a demand.

**Projection of Peninsular Malaysia and Sabah, 2026–2030**
([`tnb_malaysia.py`](../retrievals/socio_economic_data_sources/tnb_malaysia.py)).
The projected annual energy (GWh) and peak load (MW) are read from the
sheets `MYS_PEN` and `MYS_SAB` of
`manual_downloads/tnb/Malaysia_generation_peak_by_region_projection_2026_2030.xlsx`
(`read_projected_energy`, `read_projected_peak_load`). Only
2026–2030 (`FIRST_YEAR_OF_PROJECTION`, `LAST_YEAR_OF_PROJECTION`) are
used, although the `MYS_PEN` tables go to 2035.

| | Energy | Peak load |
|---|---|---|
| `MYS_PEN` | Single Buyer projected electricity **sales** (table "MYS_PEN : Electricity sales"; 2026 and 2035, interpolated with a constant growth rate of 5.7%) | Single Buyer peak demand of 2026 (21,102 MW) and 2035 (33,474 MW), interpolated with a constant growth rate (5.3%) |
| `MYS_SAB` | Projected **generation**: consumption grown at the RAMP 2040 CAGR (4.8%), divided by 1 − the average eStatistik generation / consumption losses (15.1%) | 2025 peak (1,221 MW) grown at the RAMP 2040 CAGR (3.36%) |

| Year | `MYS_PEN` sales (GWh) | `MYS_PEN` peak (MW) | `MYS_PEN` load factor | `MYS_SAB` generation (GWh) | `MYS_SAB` peak (MW) | `MYS_SAB` load factor |
|---|---|---|---|---|---|---|
| 2026 | 143,473 | 21,102 | 77.6% | 8,195 | 1,262 | 74.1% |
| 2027 | 151,651 | 22,220 | 77.9% | 8,589 | 1,305 | 75.1% |
| 2028 | 160,295 | 23,398 | 78.0% | 9,001 | 1,349 | 76.0% |
| 2029 | 169,432 | 24,638 | 78.5% | 9,433 | 1,394 | 77.3% |
| 2030 | 179,090 | 25,944 | 78.8% | 9,886 | 1,441 | 78.3% |

- **Why sales, not generation, for `MYS_PEN`.** The sheet also gives a
  projected generation (sales × the average TNB generation / sales
  factor of 2020–2024, 1.244), which includes losses and own use, while
  the projected peak is a system demand. With the generation, the load
  factor would be 96.6–98.0%, against about 78% for the measured GSO
  load: reshaped to the peak, the daily swing would almost disappear
  (exponent about 0.08–0.14, minimum about 91% of the peak, against
  about 50% in the GSO load). With the sales, the load factor is
  77.6–78.8% and the reshaping keeps the measured shape (exponent about
  1.0, minimum about 50% of the peak).
- **Annual demand per capita**
  (`get_future_data_from_tnb`, all IAMC scenarios): the projected
  energy of 2026–2030 / the projected population of Section 4.5
  (harmonised, same SSP as the IAMC scenario), so demand per capita ×
  population gives back the projected energy. From 2031, the 2030
  value is extrapolated with the IIASA growth rates of `MYS` (default
  mode).
- **Forecast** (`forecast.py`, `_adjust_load_to_mys_projection`,
  `adjust_load_to_mys_projection: true` by default): for each complete
  local year of 2026–2030, the forecasted load of `MYS_PEN` and
  `MYS_SAB` is scaled to the projected energy, then reshaped to the
  projected peak load (`reshape_to_peak`, energy kept), as for the grid
  nodes of Indonesia. Partial years and 2031 onwards are not adjusted.
- **Step at 2026.** `MYS_PEN` rises by 7.6% (TNB consumption of
  133,352 GWh in 2025 to Single Buyer sales of 143,473 GWh in 2026, both
  sales) and `MYS_SAB` by 9.8% (7,462 to 8,195 GWh, generation in both).
- **Step at 2031.** After 2030 the growth falls from about 5.7%
  (`MYS_PEN`) and 4.5% (`MYS_SAB`) a year to the IIASA rate (about 2.7%
  in total energy with `SSP2-45`), while the workbook's own 2031 sales
  of `MYS_PEN` are 5.7% above 2030.

There is no regional projection for Sarawak, so there is no forecast
adjustment (Section 1, step 5): the forecast follows the default mode of
the model, with the annual energy given by the future demand per capita
× the harmonised population of Section 4.5. For all subdivisions, use
the same SSP for both, e.g., `SSP2-Baseline` and `SSP2`.

### 5.7 Indonesia

> **Note:** Indonesia's historical annual electricity demand is
> currently available for **2017 – 2025 only**. Other years will be
> added later.

The annual demand of Indonesia and its grid nodes is an **electricity
production** (losses included), not a consumption. Its annual total is
the same as the annual energy of the hourly profiles of
[`esdm.py`](../retrievals/electricity_demand_data_sources/esdm.py)
(Section 2.2, the training data) and as the RUPTL projection, so the
forecast and the training data are on the same basis.

| | National (`IDN`) | Grid nodes |
|---|---|---|
| Historical, 2017–2024 | HEESI on-grid generation / World Bank population | HEESI on-grid generation × the node's share in the PLN node net production / node population (World Bank × BPS share, Section 4.4) |
| Historical, 2025 | RUPTL production of Indonesia (sum of the nodes) / World Bank population | RUPTL production of the node (2025 targets of `esdm.py`, `IDN_BTM` with PT PLN Batam) / node population |
| Historical, other years | Not available yet | Not available yet |
| Future, 2026–2034 | RUPTL production of Indonesia (sum of the nodes) / projected population | RUPTL production of the node / projected node population (`IDN_BTM` interpolated until 2030, see below) |
| Future, 2035 onwards | 2034 value × IIASA growth rates | National demand × RUPTL 2034 share of the node / projected node population |

- **HEESI on-grid generation, 2017–2024**: `NATIONAL_TARGETS` in
  `esdm.py` (HEESI 2025, section 6.4.2A, see Section 2.2). It is split
  into the nodes by their shares in the PLN net production of the
  nodes (tab `Grid_Node_Netto_GWh`, block A, of
  `manual_downloads/pln/Indonesia_PLN_Peak_Energy_LoadFactor_2017-2025.xlsx`),
  as in the profiles (`get_esdm_node_production` in
  [`annual_electricity_demand_per_capita.py`](../retrievals/annual_electricity_demand_per_capita.py)).
  `IDN_JAW` includes Bali, and in 2017–2024 `IDN_SUM` includes
  Kepulauan Riau outside Batam.
- **RUPTL production, 2025–2034**
  ([`pln_ruptl.py`](../retrievals/socio_economic_data_sources/pln_ruptl.py),
  `read_node_production`): "Production (GWh)" table of tab
  `By_grid_node` of
  `manual_downloads/pln/RUPTL_2025-2034_Provincial_Demand_1_2.xlsx`
  (RUPTL 2025–2034 provincial values summed into the nodes). 2025 is
  the node targets of the 2025 profiles (`esdm.get_ruptl_node_targets`),
  so it follows `ADD_BATAM_TO_BTM`.

> **Why production rather than consumption?** The hourly profiles used
> for training are scaled to production: the HEESI on-grid generation
> (2017–2024) and the RUPTL production (2025). With the PLN energy
> consumption (313.6 TWh in 2025), the forecast annual energy was
> 10–32% below the profiles in the 2025 backcast, depending on the
> node. Strictly, a demand per capita would be based on consumption,
> which is about 10% lower than production.

> **Why PLN and HEESI rather than Ember for the historical data?** The
> RUPTL only covers PLN assets. Ember (529 TWh in 2025) also includes
> captive and off-grid generation, so switching from Ember in 2025 to
> the RUPTL in 2026 would create a large drop.

> **Note: steps between 2024, 2025 and 2026.** The national demand
> rises by 2.8% from 2024 (HEESI, 343.9 TWh) to 2025 (RUPTL,
> 353.6 TWh), and by 5.0% to 2026 (RUPTL, 371.3 TWh). Some nodes jump
> between 2024 and 2025, because the basis changes (HEESI split by PLN
> net production, then RUPTL) and because Kepulauan Riau outside Batam
> moves from `IDN_SUM` to `IDN_BTM` in 2025 (Section 2.2):
>
> | Node | 2024 (TWh) | 2025 (TWh) | 2026 (TWh) | 2024–2025 | 2025–2026 |
> |---|---|---|---|---|---|
> | `IDN_JAW` | 239.0 | 241.4 | 252.7 | +1.0% | +4.7% |
> | `IDN_SUM` | 55.9 | 56.2 | 58.3 | +0.6% | +3.8% |
> | `IDN_BTM` | 4.5 | 6.2 | 6.2 | +36.3% | −0.4% |
> | `IDN_KAL` | 17.8 | 18.9 | 20.4 | +6.5% | +8.1% |
> | `IDN_SUL` | 17.6 | 20.5 | 22.6 | +16.5% | +10.1% |
> | `IDN_NUS` | 4.9 | 5.3 | 5.7 | +7.5% | +7.6% |
> | `IDN_MAL` | 1.7 | 2.4 | 2.5 | +39.4% | +4.9% |
> | `IDN_PAP` | 2.4 | 2.7 | 2.8 | +9.3% | +6.1% |
> | **`IDN`** | **343.9** | **353.6** | **371.3** | **+2.8%** | **+5.0%** |
>
> The same steps are in the hourly profiles of `esdm.py`.

- **`IDN_BTM` interpolation**: the RUPTL row of Kepulauan Riau
  excludes PT PLN Batam before 2031 (1.2 TWh in 2026, against 6.2 TWh
  for Kepulauan Riau and PT PLN Batam in 2025, then 6.0 TWh in 2031).
  Until 2030 (`BTM_EXCLUDES_BATAM_UNTIL` in `pln_ruptl.py`), the
  production of `IDN_BTM` is interpolated linearly between 2025
  (6,186 GWh) and 2031 (6,039 GWh). The other nodes are the RUPTL
  values as they are, and the national total is the sum of the nodes.
  Set `BTM_EXCLUDES_BATAM_UNTIL = None` to use the RUPTL value of
  `IDN_BTM` as it is.

**Load of the forecast.** With `adjust_load_to_ruptl: true` in
`forecast_config.yaml` (default), `forecast.py` reshapes the forecasted
load of each grid node (`IDN_JAW`, `IDN_SUM`, `IDN_BTM`, `IDN_KAL`,
`IDN_SUL`, `IDN_NUS`, `IDN_MAL`, `IDN_PAP`) in each complete local year
of 2026–2034 to the RUPTL provincial data (tab `By_grid_node` of
`RUPTL_2025-2034_Provincial_Demand_1_2.xlsx`, read by
`pln_ruptl.read_projected_node_targets`). The load is first scaled to
the RUPTL **production** of the node, then reshaped so that its peak is
the RUPTL **average node peak load**, keeping that energy
(`utils.time_series.reshape_to_peak`):

```
load'(h) = P_RUPTL × (load(h) / max load) ^ k
```

`k` is chosen so that the annual energy is the RUPTL production; the
timing of the peak and of the daily and weekly patterns is kept. The
annual energy of the forecast is already the RUPTL production when the
data is assembled with the demand per capita above and the same SSP for
the population. If it differs by more than 1%, `forecast.py` **stops
with an error** (assemble the data again with consistent scenarios);
within 1%, the load is scaled exactly to the RUPTL production.

`IDN_BTM` uses the interpolated production above (with PT PLN Batam).
Until 2030 its peak is that production at the RUPTL load factor of
Kepulauan Riau (about 1,000 MW), as the RUPTL peak of the row excludes
Batam (197 MW in 2026); from 2031 the RUPTL peak is used (980 MW).

| Node | 2026 production (GWh) | 2026 peak (MW) | 2034 production (GWh) | 2034 peak (MW) |
|---|---|---|---|---|
| `IDN_JAW` | 252,731 | 35,276 | 346,247 | 48,122 |
| `IDN_SUM` | 58,332 | 9,342 | 88,639 | 13,779 |
| `IDN_BTM` | 6,162 | 997 | 6,316 | 1,026 |
| `IDN_KAL` | 20,423 | 3,215 | 32,281 | 5,031 |
| `IDN_SUL` | 22,624 | 3,640 | 48,411 | 7,755 |
| `IDN_NUS` | 5,666 | 882 | 9,213 | 1,415 |
| `IDN_MAL` | 2,497 | 391 | 5,112 | 830 |
| `IDN_PAP` | 2,831 | 470 | 4,238 | 691 |

Notes:

- 2025 and earlier years are not adjusted (2025 is a training and
  backcast year), nor are years after 2034 and partial years. The load
  before the adjustment is kept in the column `Forecast Load before peak
  adjustment (MW)`.
- The RUPTL peaks are defined over 8,760 hours. In leap years (2028,
  2032), the peak and the energy are still matched exactly, so the load
  factor is about 0.3% lower than the RUPTL value.
- The RUPTL load factor of `IDN_MAL` drops to 57.2% in 2030 (about 73%
  in the other years), so its peak jumps that year (715 MW). This comes
  from the RUPTL provincial data.
- The RUPTL average node peaks do not model the coincidence between
  provinces, so the node peaks may be slightly high (see Section 2.2).

Scenarios: the IAMC scenarios, for example `SSP2-Baseline`. The SSP
also sets the population used as denominator.

### 5.8 Viet Nam

| | National (`VNM`) | Grid_nodes |
|---|---|---|
| Historical | Default (Ember only) | National value (default) |
| Future, last historical year + 1 to 2025 | Last historical value × IIASA growth rates | Same, from the national value |
| Future, 2026–2045 | PDP VIII produced electricity of Viet Nam × 10⁶ / projected population | PDP VIII produced electricity of the region × 10⁶ / projected regional population |
| Future, 2046 onwards | 2045 value × IIASA growth rates of `VNM` | 2045 value of the region × IIASA growth rates of `VNM` |

- **PDP VIII**
  ([`moit_vietnam.py`](../retrievals/socio_economic_data_sources/moit_vietnam.py)):
  annual series (from row 25) of tab `Shares & produced` of
  `manual_downloads/moit/PDP8_2023_base_case_demand_interpolated.xlsx`,
  built from the PDP VIII explanatory report of the Institute of Energy
  (base load scenario), with 2030 set to the lower bound of the revised
  PDP VIII (2025). The regions of the file are mapped to the model codes
  with tab `Grid_code_mapping`.
  - National produced electricity (Điện sản xuất), Pmax and Pmin are
    published for 2025, 2030, 2035, 2040 and 2045 (Table 6.5) and
    interpolated with the Table 6.4 growth rates for the other years.
  - Regional produced electricity = national value × regional share of
    commercial electricity (Điện thương phẩm, Table 6.6). The regions
    add up to the national value.
  - Regional Pmax and Pmin are **calculated, not published**: from the
    regional produced electricity with the national load factor and
    Pmin/Pmax ratio. The national Pmax and Pmin used in the model are
    the sums of the regions (equal to Table 6.5, within 0.1%).
- The projected population is that of `retrievals.population` (IIASA
  SSP; gridded shares of the IIASA national population for the
  regions), so the assembled annual demand of each entity equals the
  PDP VIII value when the same SSP is used for the population.

> **Note: step between 2025 and 2026 (kept as is).** The PDP VIII
> produced electricity of 2025 (378.6 TWh) is higher than the Ember
> demand of 2025, so the demand per capita (SSP2) steps up from 2025 to
> 2026:
>
> | Entity | 2025, Ember (kWh) | 2026, PDP VIII (kWh) | Change |
> |---|---|---|---|
> | `VNM` | 3,319 | 4,118 | +24% |
> | `VNM_NOR` | 3,319 | 4,076 | +23% |
> | `VNM_CEN` | 3,319 | 3,153 | −5% |
> | `VNM_SOU` | 3,319 | 4,468 | +35% |

**Load of the forecast.** With `adjust_load_to_pdp8: true` in
`forecast_config.yaml` (default), `forecast.py` reshapes the forecasted
load of `VNM`, `VNM_NOR`, `VNM_CEN` and `VNM_SOU` in each complete
local year of 2026–2045 so that its maximum is the PDP VIII Pmax, its
minimum the PDP VIII Pmin, and its annual energy the PDP VIII produced
electricity (`utils.time_series.reshape_to_peak_and_minimum`):

```
s(h)     = (load(h) − min load) / (max load − min load)
load'(h) = Pmin + (Pmax − Pmin) × s(h) ^ k
```

`k` is chosen so that the annual energy is the PDP VIII value; the
timing of the peak, of the minimum and of the daily and weekly patterns
is kept. If the annual energy of the forecast differs from the PDP VIII
value by more than 1% (e.g., a different SSP for the population),
`forecast.py` **stops with an error** (assemble the data again with
consistent scenarios); within 1%, the load is reshaped exactly to the
PDP VIII value.
Years outside 2026–2045 and partial years are not adjusted. The load
before the adjustment is kept in the column `Forecast Load before peak
adjustment (MW)`.

Scenarios: the IAMC scenarios, for example `SSP2-Baseline`. The SSP
also sets the population used as denominator.

---

## 6. GDP PPP per capita

Module: [`retrievals/gdp_ppp_per_capita.py`](../retrievals/gdp_ppp_per_capita.py).
Stored as **GDP PPP per capita (2021 international $)**. No
country-specific method is used: all countries follow the default.

| Entity | Historical | Future |
|---|---|---|
| Country | Average of the World Bank (`NY.GDP.PCAP.PP.KD`) and IMF WEO, or whichever is available, up to the year before the current year | IIASA SSP projection, interpolated |
| Subdivision | National value × (gridded GDP per capita of the subdivision / that of the country) | Same, with the gridded SSP data |

The gridded GDP is from Wang T. et al. (2022), divided by the gridded
population. Years outside the gridded range use the ratio of the
closest gridded year.

---

## 7. Temperature and gridded data

Modules: [`gridded_weather.py`](../retrievals/gridded_weather.py),
[`temperature.py`](../retrievals/temperature.py),
[`gridded_population.py`](../retrievals/gridded_population.py),
[`gridded_gdp_ppp.py`](../retrievals/gridded_gdp_ppp.py). No
country-specific method is used.

| Data | Historical | Future |
|---|---|---|
| Temperature | ERA5 reanalysis (Copernicus CDS) | CMIP6 projections, by climate model and scenario (for example `CNRM-ESM2-1`, `SSP2-4.5`) |
| Gridded population | SEDAC GPW v4 (2000–2020, every 5 years) | Wang X. et al. (2022), SSPs, 2025–2100 |
| Gridded GDP PPP | Wang T. et al. (2022) | Wang T. et al. (2022), SSPs |

All gridded data is extracted for each country or subdivision shape at
0.25° resolution. Temperature is taken at the **most populous grid
cells** in the shape, and the following features are built:

- hourly temperature of the most populous cell (Top 1) and the average
  of the 3 most populous cells (Top 3);
- monthly average temperature (Top 1) and its rank among the 12 months;
- annual average temperature (Top 1);
- 5th and 95th percentile temperature (Top 1).

Specify the climate model in `retrieve_config.yaml` for future years,
or every model is processed, which is slow.

---

## 8. Calendar and holiday features

Built in [`assemble.py`](../assemble.py) from the local time of each
entity:

- local hour of the day, local month of the year, weekend indicator;
- **major holiday indicator**: holidays when most economic activity
  stops for several days (`MAJOR_HOLIDAYS`);
- **other holiday indicator**: all other public holidays from the
  `holidays` package, including special non-working days.

Country-specific major holidays (To be updated for other countries):

| Country | Major holidays |
|---|---|
| PHL | Holy Week (Maundy Thursday, Good Friday, Black Saturday); 24 Dec – 1 Jan |
| SGP | Chinese New Year (both days and any observed day), plus the eve and the day after, when load is still 7–13% lower than usual |
| THA | New Year (29 Dec – 3 Jan) and Songkran (12 – 17 Apr), when load drops by 15–35%, against about 10% on a normal Sunday |
| VNM | Tet and Hung Kings Commemoration Day (see below); the official days off of New Year, Reunification Day, Labour Day and National Day, with their observed (substitute) days (`holidays` package, training and forecasting); the bridge days off ("Day off (substituted from …)") are other holidays |
| IDN | Lebaran (Idul Fitri, both days), with the collective leave and "mudik" days before and after it (6 days before, 2 days after); Labour Day (1 May) and Lunar New Year (Imlek), on the day itself only (`unextended_names`), when load drops by 20–30%; Christmas (24 – 26 Dec) and New Year (1 – 2 Jan) |
| MYS | Hari Raya Aidilfitri (Eid al-Fitr, both days, with its "additional holiday" and observed days) and Chinese New Year (both days), plus the day before and after (`days_before` = `days_after` = 1); Labour Day, Hari Raya Haji (Eid al-Adha), National Day (and its observed day), Malaysia Day, Prophet Muhammad's Birthday and the one-off "Additional holiday" declared by the government, on the day itself only (`unextended_names`). Federal holidays only, see the note on Sabah and Sarawak below |

The major holidays named in `MAJOR_HOLIDAYS` are matched on the names
of the `holidays` package, in the language set for each country
(`language`: `id` for IDN, `en_SG` for SGP, `en_PH` for PHL, `en_US` for
VNM and MYS). Without it, the `holidays` package takes the language from the
locale of the environment (`LANGUAGE`, `LC_ALL`, `LC_MESSAGES`, `LANG`),
and the names may not match (e.g., "Eid al-Fitr" instead of "Hari Raya
Idul Fitri" with `LANG=en_US.UTF-8`). The days before and after
(`days_before`, `days_after`) extend only the holidays in `names`, not
their observed days nor the holidays in `unextended_names`.

Tet and the Hung Kings Commemoration Day of `VNM` depend on the target
use of the assembled data:

- **Training (historical data):** the official days off of the
  `holidays` package (`training_names` in `MAJOR_HOLIDAYS`, matched on
  the English names): Tet from "29 of Lunar New Year" (when it is a day
  off) or the eve to the 4th or 5th day, and Hung Kings with its
  observed (substitute) day.
- **Forecasting (future data, no official days off yet):** periods of
  the Vietnamese lunar calendar (`forecasting_lunar_periods`): Tet from
  lunar 26/12 to 5/1 (9 or 10 days, depending on whether the 12th lunar
  month has 29 or 30 days) and Hung Kings on lunar 10/3. They are
  converted with
  [`utils/vietnamese_lunar_calendar.py`](../utils/vietnamese_lunar_calendar.py)
  ([Hồ Ngọc Đức's algorithm](https://www.xemamlich.uhm.vn/calrules.html), new moons computed for UTC+7), which can
  differ by a day from the Chinese calendar (e.g., the Lunar New Year of
  2030 is on 2 February in Viet Nam, against 3 February in China) and
  matches the Lunar New Year and Hung Kings dates of the `holidays`
  package for 1950–2099.

With these definitions, the other holidays of `VNM` are the bridge
days off swapped with a working day ("Day off (substituted from …)",
e.g., 31 Dec 2018, 29 Apr 2019 and 29 Apr 2024) and, in forecasting,
the Hung Kings substitute days of the `holidays` package (e.g., 27 Apr
2026). The days off
of New Year, Reunification Day, Labour Day and National Day in future
years follow the rules of the `holidays` package (fixed dates and
substitute days), without the bridge days, which are announced each
year.

For `MYS`, the major holidays are those when the measured Peninsular
load (GSO, 2020–2025) drops clearly more than on a normal weekday:

| Holiday | Daily load against the same weekday of the surrounding weeks |
|---|---|
| Hari Raya Aidilfitri | −20 to −23% on the day; lower for 2 days before ("balik kampung") and 3 or more days after |
| Chinese New Year | −17% on the day; eve −12%, the following days −14% and −10% |
| Labour Day, Hari Raya Haji, National Day, Malaysia Day | −12 to −15% on the day (more on long weekends, e.g., −17 to −18% on 15–16 Sep 2025) |
| Prophet Muhammad's Birthday | −7 to −8% |

A normal Sunday is about −11% against the weekday mean. Christmas,
Awal Muharram (Islamic New Year), Wesak and the Birthday of the Yang
di-Pertuan Agong remain other holidays.

**Note on Sabah and Sarawak (`MYS_SAB`, `MYS_SAR`).** Their hourly
profiles take the shape of the Peninsular load (`MYS_PEN`, Section 2.2),
so the effect of holidays in their profiles is that of the Peninsula.
Their holiday indicators must therefore follow `MYS_PEN`:

- Only the **national** holidays of Malaysia are tagged: the `holidays`
  package is called without a state (`subdiv`), so the state holidays
  of Sarawak (e.g., Gawai Dayak on 1–2 Jun, Sarawak Day on 22 Jul, the
  Governor's Birthday, Good Friday) and of Sabah (e.g., Pesta Kaamatan
  on 30–31 May) are **not tagged**.
- They should not be added: the profiles do not show a drop on these
  days, as the Peninsular load does not, so a tag would teach the model
  an effect that is not in the training data.
- Deepavali, which the `holidays` package lists by state, is not tagged
  either.

If a measured profile of Sabah or Sarawak becomes available, their own
state holidays should be added (e.g., with `subdiv` "12" for Sabah and
"13" for Sarawak in the `holidays` package).

For all countries, the public holidays that are not major are "other
holidays" (e.g., for `IDN`, Nyepi, Waisak, Idul Adha and Independence
Day, unless they fall in the Lebaran window, as Nyepi on 29 Mar 2025).

Every entity to be modelled must be listed under `categorical_values`
→ `Entity code` in [`config/ml_config.yaml`](../config/ml_config.yaml).
Numeric categorical features (hour, month, holiday indicators) also use
fixed categories, so that training and forecasting sets use the same
codes even when a set does not cover every month.

---

## 9. Data centre demand profiles

Data centre profiles are built separately from the main pipeline. They
are not features of the model and are not run by `retrieve.py`.

1. [`ukpn_data_centres.py`](../retrievals/electricity_demand_data_sources/ukpn_data_centres.py)
   downloads the half-hourly utilisation of UK data centres (UK Power
   Networks) and builds normalised weekday and weekend shapes (mean = 1).
   See [README_data_centre_demand.md](README_data_centre_demand.md).
2. [`iso_data_centre_demand.py`](../retrievals/electricity_demand_data_sources/iso_data_centre_demand.py)
   maps those shapes onto the local calendar of **any** country or
   subdivision (previously only the Philippines):
   - weekdays use the weekday shape; weekends and public holidays use
     the weekend shape (`TREAT_HOLIDAYS_AS_WEEKENDS = True`);
   - each hour is matched by local clock hour;
   - the shape weights are `DC_TYPE_WEIGHTS` (default: co-located only);
   - the profile covers the calendar of 2025 (`START_DATE` and
     `END_DATE`, 1 January – 31 December 2025);
3. **Only for ASEAN DC Study**: The profile is scaled to MW with the capacity scenarios of
   [`dc_scenarios.py`](../retrievals/socio_economic_data_sources/dc_scenarios.py),
   read from `DC Demand Scenarios - ASEAN.xlsx`:

```
demand (MW, t) = IT capacity × occupancy × utilisation × PUE × normalised profile(t)
```

| Setting | Values |
|---|---|
| Countries | PHL, IDN, MYS, SGP, THA, VNM, by grid node |
| Scenarios | `Low` (C&W full book), `Mid` (existing + 50% of pipeline), `High` (existing + 100% of pipeline), `Suitable sites` (High capacity reallocated by suitability scores) |
| Years | `2026`: existing capacity (same in all scenarios). `2030`: **only the capacity added** between 2026 and 2030 are made from the script. To find total 2030 capacity, use 2026 + 2030 values. |
| Occupancy, utilisation, PUE | From the workbook for each country and scenario (`USE_WORKBOOK_PARAMETERS = True`) |

`run_all()` builds the profiles of `YEAR` (2030: added capacity) for
all scenarios, countries and nodes, skipping nodes without capacity.
`run()` builds only `SCENARIO`, `YEAR` and `COUNTRY`.

The capacity tables are found by their exact label (e.g.,
"Commissioned IT capacity 2026", optionally followed by "(MW)"). Tables
with another suffix, such as "Commissioned IT capacity 2026 (MW) -
RUPTL" in the Indonesia sheet, are ignored.

The UKPN shapes are measured at the grid connection, so they already
include cooling. Do not apply PUE to the shape, only to an IT capacity.

---

## 10. Scenarios and how to combine them

Future data needs one scenario per variable. Choose them consistently
in `assemble_config.yaml`: the population used for scaling should be
the same as the one used as denominator of annual demand per capita.

| Country | `scenario_for_population` | `scenario_for_annual_electricity_demand_per_capita` | GDP and temperature |
|---|---|---|---|
| Default | `SSP2` | `SSP2-45` (or any IAMC scenario) | `SSP2`; `SSP2-4.5` |
| PHL and grids | `PSA2` | `PEP-REF-PSA2` or `PEP-CES-PSA2` | `SSP2`; `SSP2-4.5` |
| SGP | `SSP2` | `EMA-BASE-SSP2-45` or `EMA-UPPER-SSP2-45` | `SSP2`; `SSP2-4.5` |
| THA and regions | `SSP2` | `EPPO-SSP2-45` | `SSP2`; `SSP2-4.5` |
| VNM and regions | `SSP2` | `SSP2-45` (or any IAMC scenario with `SSP2`): PDP VIII in 2026–2045 | `SSP2`; `SSP2-4.5` |
| IDN and grid nodes | `SSP2` | `SSP2-45` (or any IAMC scenario with `SSP2`): RUPTL in 2026–2034 | `SSP2`; `SSP2-4.5` |
| MYS_SAR | `SSP2` | `SSP2-Baseline` (or any IAMC scenario with `SSP2`); no forecast adjustment | `SSP2`; `SSP2-4.5` |

For `SGP`, `VNM` and `IDN`, the scenarios must be consistent for the
forecast adjustment (Section 1, step 5): the SSP of the population must
be that of the annual demand per capita, and for `SGP` the EMA scenario
of `scenario_for_peak_load_sgp` must be that of the annual demand.
Otherwise `forecast.py` stops with an error.

If a scenario is requested for an entity that does not support it (for
example, `SSP2` population for `PHL`), a warning is logged and no
future data is produced for that entity.

Output files already in the dated folder are skipped. Delete them, or
run on another day, after changing a source or a method. This includes
future files, because they are built from the last historical value.

---

## 11. Summary by country

| | Hourly demand | Population | Annual demand per capita (historical) | Annual demand per capita (future) | Major holidays |
|---|---|---|---|---|---|
| **Default** | Public source | World Bank / IIASA; gridded shares for subdivisions | Ember + World Bank; national value for subdivisions | IIASA growth rates | None |
| **PHL** | NGCP (by grid) | PSA census shares; PSA projections | DOE generation by grid (from 2003) | PEP sales × grid-load factor / PSA population | Holy Week, Christmas–New Year |
| **SGP** | EMA | Default | Default | EMA 2026–2034, then IIASA growth; forecast reshaped to the EMA peak | Chinese New Year ± 1 day |
| **THA** | EGAT (regions from EGAT 2023–2024 shares) | NSO shares; IIASA × NSO 2025 shares | Ember × EGAT 2025 shares for regions | EPPO PDP2024 2026–2037, then IIASA growth | New Year, Songkran |
| **MYS** | GSO (Peninsula, reshaped to the TNB maximum demand); eStatistik monthly generation × GSO shape, reshaped to the SESB/SEB maximum demand (Sabah, Sarawak) | Default; future of the subdivisions scaled to continue from the 2025 historical population | Ember only; eStatistik generation / population for Sabah and Sarawak | IIASA growth rates (from the regional value for Sabah and Sarawak); no forecast adjustment | Hari Raya Aidilfitri and Chinese New Year ± 1 day; Labour Day, Hari Raya Haji, National Day, Malaysia Day, Prophet Muhammad's Birthday and one-off additional holidays (the day only); national holidays only, Sabah and Sarawak follow the Peninsula |
| **VNM** | NSMO (by region) | Default | Default (Ember only; national value for regions) | MOIT PDP VIII 2026–2045, then IIASA growth; forecast reshaped to PDP VIII Pmax, Pmin and energy | Tet and Hung Kings (official days off for training, lunar periods for forecasting); official days off of New Year, Reunification Day, Labour Day and National Day |
| **IDN** | Synthetic: 2017 node shapes fitted to HEESI peak load and on-grid generation, split by PLN node net production (2017–2024); fitted to RUPTL node production and peak (2025) | Default for `IDN`; BPS province shares for the nodes | Production of the nodes, as in the profiles: HEESI on-grid generation split by PLN node net production (2017–2024), RUPTL node production (2025); 2017–2025 only (other years to be added) | RUPTL production 2026–2034 (`IDN_BTM` interpolated until 2030), then IIASA growth; forecast reshaped to RUPTL node production and average peak 2026–2034 | Lebaran (Idul Fitri, both days), with the collective leave and "mudik" days before and after it; Labour Day and Lunar New Year (the day only); Christmas (24 – 26 Dec) and New Year (1 – 2 Jan) |

---

## 12. Known limitations

- **Indonesia's historical demand covers 2017–2025 only.** Years
  before 2017 are not available yet and will be added later.
- **Indonesia's annual demand is a production, not a consumption.**
  It includes network losses (about 10%), so that it matches the
  hourly profiles and the RUPTL projection. Some nodes step up between
  2024 and 2025 (e.g., `IDN_BTM` +36%, `IDN_MAL` +39%, `IDN_SUL` +17%),
  where the basis changes from HEESI and PLN net production to the
  RUPTL (see Section 5.7).
- **Subdivisions of VNM share the national demand per capita** in the
  historical years. Differences in total energy between them come only
  from population. The subdivisions of Malaysia use their own data
  (Section 5.6): the MyEnergyStats final consumption of TNB for
  `MYS_PEN` (sales, losses excluded), and the eStatistik generation for
  Sabah and Sarawak (losses included), with several estimated or
  repeated months (Section 2.2).
- **Viet Nam steps up between 2025 and 2026.** The demand per capita
  rises by about 24% from Ember (2025) to the PDP VIII (2026), with
  different steps by region (see Section 5.8).
- **Shared IIASA growth rates.** All six countries are in `R5.2ASIA`,
  so the default future growth of demand per capita is the same for all
  of them.
- **Synthetic profiles.** Sabah and Sarawak use the Peninsular
  Malaysia shape. They do not capture local differences in climate,
  industry or daily routine, nor the local time of sunrise and sunset
  (beyond the shift between time zones), nor their own state holidays
  (e.g., Gawai Dayak, Pesta Kaamatan), which are not tagged (Section 8). Indonesia reuses its 2017
  load shapes for every year, so changes in the daily pattern over
  time are not captured, and the peak always falls on the same weekday
  and hour. Holidays are moved to their dates of each year, but Ramadan
  (27 May – 24 June in 2017) keeps its 2017 dates, as its effect on the
  load is small compared with the major holidays.
- **Thai regional demand is derived.** EGAT regional profiles come from
  the national demand and 2023–2024 average shares. The historical
  regional demand per capita uses the 2025 EGAT shares for all years.
  The EPPO regional projection is an estimate based on peak shares, not
  published by EPPO.
- **Frozen shares.** Regional population shares are held at their last
  observed value in future years (PSA 2024, NSO 2025, BPS 2050), and
  gridded shares at 2020 for other subdivisions. The BPS shares of the
  Indonesian nodes have a small break between 2019 and 2020 (two
  projections with different bases).
- **Harmonised population of Malaysia.** The future population of `MYS`
  and its subdivisions is scaled by a constant ratio to continue from
  2025 (Section 4.5), so it differs from the IIASA projection, the
  subdivisions do not add up exactly to the national value, and the gap
  between the historical and SSP data is assumed permanent.
- **Strict scenario consistency for SGP, VNM and IDN.** The forecast
  stops with an error if the annual energy does not match the official
  projection (Section 1, step 5). Data assembled with inconsistent
  scenarios must be assembled again.
- **Different definitions.** For the Philippine grids, DOE gross
  generation includes own use and losses, while national values follow
  the Ember/World Bank average. The population-weighted grid values do
  not add up to the national value. Generation by grid also differs
  from demand by grid because of inter-grid transfers.
- **Projection horizons.** The PEP-based Philippine projection covers
  only the years with both PEP and PSA data. EMA (Singapore) and EPPO
  (Thailand) are extended with IIASA growth rates after 2034 and 2037.
- **Short records.** EGAT data starts in July 2024 and NSMO data has
  missing months, so Thailand and Viet Nam have few training years.
- **Manual downloads.** Many country-specific inputs are Excel or PDF
  files in `socio_economic_data_sources/manual_downloads`. They must be
  updated by hand when a new edition is published, and parsers raise
  errors if the format changes.

---

## 13. Version history

Update the date at the top and add a row here with each revision.

| Date | Changes |
|---|---|
| 8 Dec 2026 | **Malaysia, Peninsular consumption basis** (Section 5.6): the historical demand of `MYS_PEN` is the MyEnergyStats final electricity consumption of TNB (sheet "Consumption TNB" of `MyEnergyStats_electricity_extract.xlsx`, sum of the sectors, 1990–2025) / population, instead of the MyEnergyStats generation, on the same basis as the Single Buyer projected sales (2025 to 2026: +7.6% instead of −13.5%) (`myenergystats_malaysia.read_annual_consumption`). |
| 8 Dec 2026 | **Malaysia projection, 2026–2030** (Sections 1 and 5.6): the future annual demand of `MYS_PEN` (Single Buyer projected sales, not the generation, to keep a realistic load factor with the projected peak) and `MYS_SAB` (projected generation) comes from `Malaysia_generation_peak_by_region_projection_2026_2030.xlsx` (`tnb_malaysia.py`, `get_future_data_from_tnb`), then the IIASA growth rates of `MYS` from 2031; the forecast of each complete year of 2026–2030 is scaled to the projected energy and reshaped to the projected peak load (`_adjust_load_to_mys_projection`, config `adjust_load_to_mys_projection`). `MYS_SAR` unchanged (default mode). Energy tolerance of step 5 corrected to 0.05% in Section 1. |
| 8 Dec 2026 | **Malaysia annual demand per capita** (Section 5.6): the historical demand of `MYS_PEN` is the MyEnergyStats generation of Peninsular Malaysia (2006–2025, 2025 estimated) / population, instead of the national value of Ember; earlier years scaled from the national value (`myenergystats_malaysia.read_annual_generation`, `annual_electricity_demand_per_capita.py`). |
| 7 Dec 2026 | **Malaysia hourly demand** (Section 2.2): the GSO load of `MYS_PEN` is reshaped to the TNB maximum demand of MyEnergyStats, keeping its measured energy (`myenergystats_malaysia.py`, `gso.py`). Sabah and Sarawak profiles (eStatistik monthly **generation**, kept after comparing with consumption, see Section 2.2) reshaped to the SESB/SEB maximum demand; the missing SEB maximum demand of 2023–2025 is estimated from the 2021–2022 load factor (0.888). |
| 2 Dec 2026 | Complete methodology for Sarawak Malaysia (MYS_SAR). **Hourly demand** (Section 2.2, `estatistik.py`): Sabah and Sarawak profiles built from the eStatistik monthly **generation** instead of consumption; the data corrections of Sabah Mar–Apr 2022 and Sarawak 2023 removed (values used as reported); data caveats revised for the generation series. **Population** (Section 4.5, `population.py`): future population of `MYS`, `MYS_PEN`, `MYS_SAB` and `MYS_SAR` scaled by a constant ratio (`HARMONIZED_FUTURE_POPULATION_CODES`) to continue from the 2025 historical population, harmonizing with IIASA's SSP projections. **Annual demand per capita** (Sections 5.1, 5.6, `annual_electricity_demand_per_capita.py`): historical value of Sabah and Sarawak from the eStatistik annual generation / regional population instead of the national value (Sarawak ~12,400 against ~5,800 kWh), extrapolated with the IIASA growth rates of `MYS`; no post-forecast adjustment for MYS_SAR. **Holidays** (Section 8, `assemble.py`): major holidays of `MYS` defined (Hari Raya Aidilfitri and Chinese New Year ± 1 day; Labour Day, Hari Raya Haji, National Day, Malaysia Day, Prophet Muhammad's Birthday and one-off additional holidays on the day only), with the Peninsular load drops; note that `MYS_SAB` and `MYS_SAR` follow the national holidays of `MYS_PEN`, whose shape they take, so their state holidays (e.g., Gawai Dayak, Pesta Kaamatan) are not tagged. `MYS` added to the scenario and summary tables (Sections 10, 11) and limitations (Section 12). |
| 1 Dec 2026 | Forecast step 5 (adjustment to EMA, PDP VIII and RUPTL) added to Section 1, with the output columns and the normalisation of partial years. A forecast whose annual energy does not match the PDP VIII or RUPTL now stops with an error instead of logging a warning (Sections 5.7, 5.8); leap years are now adjusted for `IDN`. Section 4.4 added (BPS population shares of the Indonesian grid nodes). `VNM` and `IDN` added to the scenario table (Section 10). Config key `scenario_for_peak_load_sgp` corrected. Data centre profile year (2025) and table-label matching documented (Section 9). Links and section references fixed. "Type of profile" column added to the table of hourly demand sources (Section 2.2) (commit `16150f9`). |
| 25 Nov 2026 | Revised methodology: Indonesia synthetic profiles and RUPTL 2025 targets, Viet Nam PDP VIII and lunar-calendar holidays, holiday language settings (commit `2ac7145`). |
