# NextEra Energy Financial Forecast

A driver-based, five-year earnings forecast for **NextEra Energy (NEE)**, the largest electric power and energy infrastructure company in North America. Regression models predict a small set of earnings drivers for each business segment. Accounting identities then turn those drivers into net plant and earnings under low, central and high scenarios. The results feed a Power BI dashboard that shows actuals alongside the forecast.

- **History:** fiscal 2009–2025 (17 annual observations)
- **Bridge year:** 2026, estimated from management guidance and quarterly results already filed
- **Forecast:** 2027–2031

## Approach

The goal is not a single regression output. It is a driver-based model in three steps:

1. **Regress the drivers.** Drivers depend on outside economic factors and shape how the rest of the financial statements move.
2. **Tie secondary items to drivers with ratios.** For example, depreciation as a share of net plant.
3. **Let the accounting identities produce the rest.**

NEE has two businesses that behave very differently, so each is modeled on its own. The two are then combined with a "Corporate and Other" segment, which is mostly interest on holding-company debt.

### Florida Power & Light (FPL): regulated utility

FPL's prices are set by regulators from a revenue requirement, and fuel and operating costs pass through to customers at cost. Profit therefore comes from **rate base × equity ratio × earned ROE**, not from revenue.

- **Rate base:** FPL doesn't report rate base, so the model uses net plant as a proxy: `net plant(t) = net plant(t-1) + capex − depreciation`.
- **ROE:** the 2025 rate agreement authorizes a 10.95% ROE within a 9.95%–11.95% band and a 59.6% equity ratio. FPL can amortize a reserve to keep earned ROE near the top of the band. Whether that reserve runs out is the main risk, so it is covered by three scenarios: low, mid and top of the band.
- **Gulf Power:** acquired in 2019 and merged into FPL by 2021. An indicator variable controls for the jump this causes in FPL's figures.

### NextEra Energy Resources (NEER): competitive renewables

NEER builds and owns solar, wind, battery storage, nuclear and pipeline assets, and sells their output under long-term contracts. It has no rate base or allowed ROE, so its return on invested capital has to be estimated from history.

- **Backlog:** signed contracts not yet built (about 35.1 GW) stand in for future capex and capacity.
- **Adjusted earnings:** reported earnings swing with unrealized gains and losses on hedging derivatives, so the model uses NextEra's adjusted earnings, which remove them. Adjusted earnings aren't in EDGAR's structured data, so they were collected by hand from 8-K earnings releases.
- **Tax credits:** production and investment tax credits make up a large share of NEER's earnings. Tax law is assumed to stay as of the latest reporting date, with pipeline projects qualifying.

## Model

| Segment | Driver | Specification used | Forward inputs |
|---|---|---|---|
| FPL | Customer accounts | log customers ~ log Florida population + Gulf Power indicator | Florida Demographic Estimating Conference population projections |
| FPL | Capex | log capex ~ log customers | Customer forecast from the regression above |
| FPL | Net plant | Roll-forward: prior net plant + capex − depreciation | Depreciation at its historical rate |
| FPL | Net income | Average rate base × equity ratio × ROE, for each ROE scenario | 9.95% / 10.95% / 11.95% |
| NEER | Capex | log capex ~ log prior-year capex | 2025 actual capex |
| NEER | Net plant | Roll-forward, with low / central / high shares of capex added to plant | Depreciation at its historical rate |
| NEER | Adjusted earnings | log adjusted earnings ~ log average net plant + post-2018 indicator | Net plant from the roll-forward |
| Corporate and Other | Adjusted earnings | 2023–2025 average (min and max for low and high) | — |

The original plan also regressed FPL non-fuel O&M on customers and CPI inflation, FPL fuel cost per kWh on natural gas prices, and NEER capex on the prior-year backlog and the 10-year Treasury yield. Those specifications were tested in `Regression.py` and replaced. Every candidate O&M model failed, and the backlog series wasn't long enough to support a regression. Forecasts are anchored to 2025 actuals so each series continues from its last reported value.

### Regression rules

With only 17 annual observations:

- Use no more than two predictors in any regression.
- Prefer growth rates or log forms over levels, since trending series produce misleadingly high R² values.
- Check residuals for serial correlation.
- Report scenarios rather than a single point forecast.

Annual data is used throughout. Q4 is not filed separately, and slow-moving items such as net plant are highly correlated from one quarter to the next. Data before 2009 is excluded because those filings have no structured XBRL data and the company was very different before it became NextEra.

### Key assumptions

- The proposed Dominion Energy acquisition is excluded.
- FPL's 2025 rate settlement holds through 2031.
- Depreciation rates, cost of debt and effective tax rates follow recent historical averages.
- Clean-energy tax credits stay in NEER's earnings, with no policy change.
- Energy use per customer stays at current levels.

## Data pipeline

```mermaid
flowchart TD
    A[raw_edgar<br/>FPL 10-K XBRL, pulled by script] --> E
    B[raw_manual<br/>hand-entered from 10-Ks and 8-Ks] --> E
    C[raw_eia861<br/>FPL customers and kWh sales] --> E
    D[raw_macro<br/>FRED: population, 10Y Treasury, CPI, Henry Hub] --> E
    E[series_annual<br/>cleaned long table] --> F[v_fpl_model]
    E --> G[v_neer_model]
    H[assumptions<br/>ROE band, equity ratio, depreciation rates] --> I
    F --> I[results<br/>written by Regression.py]
    G --> I
    I --> J[Power BI dashboard<br/>actuals plus forecast]
```

All tables live in a single SQLite database, `nee.db`.

### Data sources

| Source | Data |
|---|---|
| SEC EDGAR (NextEra and FPL 10-K filings, XBRL) | FPL revenue, fuel, O&M, depreciation, interest, taxes, net income, capex, net plant |
| NextEra 10-K segment notes and 8-K earnings releases (hand-entered) | NEER capex, net plant, backlog, adjusted earnings; Corporate and Other |
| EIA Form 861 | FPL and Gulf Power customer counts and retail sales |
| FRED | Florida population, 10-year Treasury yield, CPI, Henry Hub natural gas price |
| Florida Demographic Estimating Conference | Population projections, 2027–2031 |

## Scripts

Run them in this order:

| Script | What it does | Output |
|---|---|---|
| `extract.py` | Downloads NextEra's 2009–2025 10-K XBRL files from EDGAR and keeps FPL's full-year figures | `raw_edgar_fpl.csv` |
| `explore.py` | Finds the XBRL concepts the model needs and checks their coverage across years | `fpl_series.csv` |
| `EIA_FRED_pull.py` | Downloads FRED macro series and EIA Form 861 files, and extracts FPL and Gulf Power customers and sales | `raw_macro_fred.csv`, `raw_eia861.csv` |
| `merge_SQL.py` | Loads all raw data into SQLite, builds `series_annual`, the model views and the `assumptions` table | `nee.db` |
| `Regression.py` | Fits the regressions, rolls net plant forward, builds the scenarios and exports the results | `results` table in `nee.db`, `nee_results.csv` |

### Running it yourself

```bash
pip install numpy pandas statsmodels matplotlib seaborn linearmodels openpyxl xlrd
```

Before running:

- **SEC and EIA identification:** both require a `User-Agent` header with your name and email. The scripts read it from the `NEE_USER_AGENT` environment variable, for example `setx NEE_USER_AGENT "Your Name your.email@example.com"` on Windows (then open a new terminal).
- **FRED download:** the FRED section of `EIA_FRED_pull.py` is commented out because the data was already saved. Uncomment it to download fresh data.
- **Hand-entered data:** `merge_SQL.py` reads `NEE_raw_manual.xlsx`, which holds the NEER and earnings-release figures collected by hand. That workbook isn't in this repository.

## Author

A. Cordas Bridges
