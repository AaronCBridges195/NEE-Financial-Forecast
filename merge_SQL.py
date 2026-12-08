# ---------- merge_SQL.py, chunk 1: load the four raw files into the database ----------

import sqlite3                       # built into Python: creates and talks to SQLite database files
import pandas as pd                  # your package: reads the files and writes them into the database
from pathlib import Path             # built into Python: builds file paths next to this script

HERE = Path(__file__).parent         # the folder this script sits in (NEE_Code), where all the raw files are
DB = HERE / "nee.db"                 # the database file; SQLite keeps the whole database in this one file

con = sqlite3.connect(DB)            # opens a connection to the database, creating nee.db if it doesn't exist yet

manual = pd.read_excel(HERE / "NEE_raw_manual.xlsx", sheet_name="raw_manual")  # reads the raw_manual sheet of the workbook
manual = manual.dropna(subset=["metric"])                                      # drops the shaded section-heading rows, which have no metric
manual.to_sql("raw_manual", con, if_exists="replace", index=False)             # writes it as table raw_manual, replacing any older copy

pd.read_csv(HERE / "raw_edgar_fpl.csv").to_sql("raw_edgar", con, if_exists="replace", index=False)    # FPL's EDGAR figures -> table raw_edgar
pd.read_csv(HERE / "raw_macro_fred.csv").to_sql("raw_macro", con, if_exists="replace", index=False)   # the FRED series -> table raw_macro
pd.read_csv(HERE / "raw_eia861.csv").to_sql("raw_eia861", con, if_exists="replace", index=False)     # EIA customers and sales -> table raw_eia861

for table in ["raw_manual", "raw_edgar", "raw_macro", "raw_eia861"]:                 # loops over the four new tables
    count = pd.read_sql(f"SELECT COUNT(*) AS row_count FROM {table}", con)          # asks the database, in SQL, how many rows the table holds
    print(table, count["row_count"].iloc[0])                                         # prints the table name and its row count

# ---------- merge_SQL.py, chunk 2a: create series_annual and load FPL's EDGAR figures ----------

CONCEPT_MAP = [                                                               # which EDGAR concept feeds which metric; priority 2 beats 1 when both exist
    ("revenue", "RegulatedAndUnregulatedOperatingRevenue", 1),               # operating revenues
    ("fuel", "FuelPurchasedPowerAndInterchangeExpense", 1),                  # fuel, purchased power and interchange
    ("om_nonfuel", "OtherOperationsAndMaintenanceExpenses", 1),              # non-fuel O&M, older name
    ("om_nonfuel", "UtilitiesOperatingExpenseMaintenanceAndOperations", 2),  # non-fuel O&M, newer name (wins where both exist)
    ("depreciation", "DepreciationAndAmortizationExcludingNuclearFuel", 1),  # depreciation and amortization
    ("interest", "InterestExpenseAggregateExpenses", 1),                     # interest expense
    ("income_tax", "IncomeTaxExpenseBenefit", 1),                            # income taxes
    ("net_income", "NetIncomeLoss", 1),                                      # net income, older name
    ("net_income", "ProfitLoss", 2),                                         # net income, newer name (wins where both exist)
    ("capex", "CapitalExpendituresOfPublicUtility", 1),                      # capital expenditures
    ("ppe_net", "PublicUtilitiesPropertyPlantAndEquipmentNet", 1),           # net plant at year end
]                                                                            # closes the list

pd.DataFrame(CONCEPT_MAP, columns=["metric", "concept", "priority"]).to_sql("concept_map", con, if_exists="replace", index=False)  # stores the map as a small table so SQL can join to it

con.execute("DROP TABLE IF EXISTS series_annual")    # deletes any older series_annual, so each run rebuilds it from scratch
con.execute("""
CREATE TABLE series_annual (      -- creates the table with six columns:
    entity TEXT,                  -- the company or region, e.g. FPL, NEER, Florida
    metric TEXT,                  -- the measure, e.g. revenue, customers, population
    year INTEGER,                 -- the calendar year
    value REAL,                   -- the number (REAL means a decimal number)
    unit TEXT,                    -- the unit, e.g. USD millions
    source TEXT,                  -- where the value came from
    PRIMARY KEY (entity, metric, year)   -- forbids two rows for the same entity, metric and year
)
""")                                                 # closes the SQL text; triple quotes let it run over several lines

con.execute("""
INSERT INTO series_annual (entity, metric, year, value, unit, source)   -- adds rows to series_annual, filling these six columns
SELECT 'FPL', metric, fiscal_year, value / 1e6, 'USD millions',         -- entity is always FPL; converts dollars to millions
       'EDGAR: ' || concept                                             -- source records the concept used; || joins text in SQL
FROM (                                                                  -- reads from the inner query below:
    SELECT m.metric, e.fiscal_year, e.value, e.concept,                 -- the columns we need from both tables
           ROW_NUMBER() OVER (                                          -- numbers the rows 1, 2, ... within each group:
               PARTITION BY m.metric, e.fiscal_year                     -- a group is one metric in one year
               ORDER BY m.priority DESC                                 -- highest priority (newest name) gets number 1
           ) AS pick                                                    -- calls that number "pick"
    FROM raw_edgar AS e                                                 -- starts from FPL's EDGAR figures, nicknamed e
    JOIN concept_map AS m ON e.concept = m.concept                      -- keeps only concepts in the map, and attaches each one's metric and priority
)                                                                       -- closes the inner query
WHERE pick = 1                                                          -- keeps only the top-priority row for each metric and year
""")                                                                    # closes the SQL text
con.commit()                                                            # saves the changes to the database file

check = pd.read_sql("SELECT * FROM series_annual", con)                 # reads the new table back into pandas
print(check.pivot_table(index="year", columns="metric", values="value").round(0))  # lays it out one row per year, one column per metric

# ---------- merge_SQL.py, chunk 2b: add the hand-entered, EIA and FRED data ----------

con.execute("""
INSERT INTO series_annual (entity, metric, year, value, unit, source)   -- adds rows to series_annual
SELECT entity, metric, fiscal_year, value, unit, 'Manual: ' || filing   -- copies the hand-entered figures; source names the filing
FROM raw_manual                                                         -- from the workbook table
WHERE period = 'FY'                                                     -- full years only: leaves out 2026 year-to-date and guidance
  AND value IS NOT NULL                                                 -- skips blank cells (figures not reported)
  AND NOT (entity = 'FPL' AND metric IN ('net_income', 'adj_earnings')) -- FPL's earnings come from EDGAR, so the release copies are left out
  AND entity <> 'Gulf Power'                                            -- Gulf Power's 2019-2020 earnings are already inside EDGAR's FPL figures
""")                                                                    # closes the SQL text

con.execute("""
INSERT INTO series_annual (entity, metric, year, value, unit, source)   -- adds NEER's net plant for the years reported only as gross minus depreciation
SELECT g.entity, 'ppe_net', g.fiscal_year, g.value - a.value,           -- net plant = gross plant minus accumulated depreciation
       'USD millions', 'Computed: ppe_gross minus accum_depreciation'   -- unit, and a source saying it was computed
FROM raw_manual AS g                                                    -- g = the gross plant rows
JOIN raw_manual AS a                                                    -- a = the accumulated depreciation rows, from the same table
  ON a.entity = g.entity                                                -- matched on the same company...
 AND a.fiscal_year = g.fiscal_year                                      -- ...and the same year
 AND a.metric = 'accum_depreciation'                                    -- a must be accumulated depreciation
 AND a.period = 'FY'                                                    -- full-year rows only
WHERE g.metric = 'ppe_gross'                                            -- g must be gross plant
  AND g.period = 'FY'                                                   -- full-year rows only
  AND g.value IS NOT NULL AND a.value IS NOT NULL                       -- both numbers must be present (2009-2019)
""")                                                                    # closes the SQL text

for column, unit in [("customers", "count"), ("sales_mwh", "MWh")]:     # repeats the next statement for customers and for sales
    con.execute(f"""
    INSERT INTO series_annual (entity, metric, year, value, unit, source)   -- adds FPL's customers or sales from EIA
    SELECT 'FPL', '{column}', year, SUM({column}), '{unit}',                 -- adds the utilities' values together within each year
           'EIA-861' || CASE WHEN year BETWEEN 2019 AND 2021                 -- for 2019-2021 the source notes that Gulf Power is included
                             THEN ' (FPL + Gulf Power)' ELSE '' END
    FROM raw_eia861                                                          -- from the EIA table
    WHERE utility = 'FPL'                                                    -- always includes FPL's row...
       OR (utility = 'Gulf Power' AND year BETWEEN 2019 AND 2021)            -- ...and Gulf's only for 2019-2021, matching the EDGAR basis
    GROUP BY year                                                            -- one total per year
    """)                                                                     # closes the SQL text; the f-string filled in {column} and {unit}

con.execute("""
UPDATE series_annual                                                    -- changes an existing row instead of adding one
SET value = (SELECT AVG(value) FROM series_annual                       -- the new value: the average of...
             WHERE entity = 'FPL' AND metric = 'customers'              -- ...FPL's customer counts...
               AND year IN (2014, 2016)),                               -- ...in the years either side of 2015
    source = 'EIA-861, interpolated: published 2015 count repeats 2014' -- records that the value was filled in, and why
WHERE entity = 'FPL' AND metric = 'customers' AND year = 2015           -- applies only to FPL's 2015 customer count
""")                                                                    # closes the SQL text

con.execute("""
INSERT INTO series_annual (entity, metric, year, value, unit, source)   -- adds the FRED series as annual averages
SELECT CASE series WHEN 'FLPOP' THEN 'Florida' ELSE 'US' END,           -- entity: Florida for population, US for the rest
       CASE series WHEN 'FLPOP' THEN 'population'                       -- metric names in place of FRED's codes
                   WHEN 'DGS10' THEN 'treasury_10y'
                   WHEN 'CPIAUCSL' THEN 'cpi'
                   WHEN 'MHHNGSP' THEN 'henry_hub' END,
       CAST(substr(date, 1, 4) AS INTEGER) AS yr,                       -- the year: first four characters of the date, as a number
       AVG(value),                                                      -- the average of all values in that year
       CASE series WHEN 'FLPOP' THEN 'thousands of people'              -- the unit for each series
                   WHEN 'DGS10' THEN 'percent'
                   WHEN 'CPIAUCSL' THEN 'index, 1982-84 = 100'
                   WHEN 'MHHNGSP' THEN 'USD per MMBtu' END,
       'FRED: ' || series                                               -- source names the FRED code
FROM raw_macro                                                          -- from the FRED table
WHERE substr(date, 1, 4) <= '2025'                                      -- leaves out 2026, which is only a partial year
GROUP BY series, yr                                                     -- one average per series per year
""")                                                                    # closes the SQL text
con.commit()                                                            # saves everything to the database file

pd.set_option("display.width", 250)                                     # widens printed lines
pd.set_option("display.max_rows", 200)                                  # lets long tables print in full
coverage = pd.read_sql("""
SELECT entity, metric, MIN(year) AS first_year, MAX(year) AS last_year, COUNT(*) AS years  -- each series' span and how many years it has
FROM series_annual
GROUP BY entity, metric                                                 -- one line per entity and metric
ORDER BY entity, metric                                                 -- sorted alphabetically
""", con)                                                               # runs the query and returns a DataFrame
print(coverage.to_string(index=False))                                  # prints the coverage table without pandas' row numbers

spots = pd.read_sql("""
SELECT entity, metric, year, value, source FROM series_annual          -- spot-checks the adjusted values
WHERE (entity = 'FPL' AND metric IN ('ppe_net', 'customers') AND year IN (2009, 2014, 2015, 2016, 2019))
   OR (entity = 'NEER' AND metric = 'ppe_net' AND year IN (2019, 2020))
ORDER BY entity, metric, year
""", con)                                                               # runs the query
print(spots.to_string(index=False))      
# ---------- merge_SQL.py, chunk 3: the two model views ----------

con.execute("DROP VIEW IF EXISTS v_fpl_model")       # deletes any older version of the view, so the script can rerun
con.execute("""
CREATE VIEW v_fpl_model AS                           -- saves the query below as a view named v_fpl_model
WITH macro AS (                                      -- step 1: the four macro series, one row per year
    SELECT year,                                                          -- the year
           MAX(CASE WHEN metric = 'population' THEN value END) AS population,      -- Florida population
           MAX(CASE WHEN metric = 'treasury_10y' THEN value END) AS treasury_10y,  -- 10-year Treasury yield
           MAX(CASE WHEN metric = 'cpi' THEN value END) AS cpi,                    -- consumer price index
           MAX(CASE WHEN metric = 'henry_hub' THEN value END) AS henry_hub         -- natural gas price
    FROM series_annual                                                    -- from the central table
    WHERE entity IN ('Florida', 'US')                                     -- macro rows only
    GROUP BY year                                                         -- collapses each year's rows into one
),                                                   -- ends step 1; the comma starts the next step
macro_lagged AS (                                    -- step 2: adds inflation, which needs the prior year's CPI
    SELECT *,                                                             -- keeps every column from step 1
           cpi / LAG(cpi) OVER (ORDER BY year) - 1 AS inflation           -- this year's CPI over last year's, minus 1 = inflation rate
    FROM macro                                                            -- reads step 1; it starts in 2005, so 2009 has a prior year
),                                                   -- ends step 2
fpl AS (                                             -- step 3: FPL's series, one row per year
    SELECT year,                                                          -- the year
           MAX(CASE WHEN metric = 'customers' THEN value END) AS customers,        -- customer count
           MAX(CASE WHEN metric = 'sales_mwh' THEN value END) AS sales_mwh,        -- retail sales, MWh
           MAX(CASE WHEN metric = 'revenue' THEN value END) AS revenue,            -- operating revenues, USD millions
           MAX(CASE WHEN metric = 'fuel' THEN value END) AS fuel,                  -- fuel and purchased power, USD millions
           MAX(CASE WHEN metric = 'om_nonfuel' THEN value END) AS om_nonfuel,      -- non-fuel O&M, USD millions
           MAX(CASE WHEN metric = 'depreciation' THEN value END) AS depreciation,  -- depreciation, USD millions
           MAX(CASE WHEN metric = 'interest' THEN value END) AS interest,          -- interest expense, USD millions
           MAX(CASE WHEN metric = 'income_tax' THEN value END) AS income_tax,      -- income taxes, USD millions
           MAX(CASE WHEN metric = 'net_income' THEN value END) AS net_income,      -- net income, USD millions
           MAX(CASE WHEN metric = 'capex' THEN value END) AS capex,                -- capital expenditures, USD millions
           MAX(CASE WHEN metric = 'ppe_net' THEN value END) AS ppe_net             -- net plant, USD millions
    FROM series_annual                                                    -- from the central table
    WHERE entity = 'FPL'                                                  -- FPL rows only
    GROUP BY year                                                         -- one row per year
)                                                    -- ends step 3; no comma, because the final query follows
SELECT f.year,                                                            -- the final columns, grouped by regression:
       f.customers, m.population,                                         -- customers ~ population
       f.capex, m.treasury_10y,                                           -- capex ~ customer growth + Treasury yield
       f.om_nonfuel, m.cpi, m.inflation,                                  -- O&M ~ customers + inflation
       f.fuel, f.sales_mwh,                                               -- fuel cost and sales...
       f.fuel * 1e6 / f.sales_mwh AS fuel_usd_per_mwh,                    -- ...combined: dollars of fuel per MWh sold
       m.henry_hub,                                                       -- fuel cost per MWh ~ gas price
       f.revenue, f.depreciation, f.interest, f.income_tax, f.net_income, f.ppe_net,  -- accounting items for the roll-forward
       CASE WHEN f.year >= 2019 THEN 1 ELSE 0 END AS gulf_dummy           -- 1 from 2019, when Gulf Power joins FPL's figures
FROM fpl AS f                                                             -- FPL's rows (2009-2025) drive the view
JOIN macro_lagged AS m ON m.year = f.year                                 -- attaches the macro values for the same year
ORDER BY f.year                                                           -- sorted by year
""")                                                 # closes the SQL text

con.execute("DROP VIEW IF EXISTS v_neer_model")      # deletes any older version of the NEER view
con.execute("""
CREATE VIEW v_neer_model AS                          -- saves the query below as a view named v_neer_model
WITH neer AS (                                       -- step 1: NEER's series, one row per year
    SELECT year,                                                          -- the year
           MAX(CASE WHEN metric = 'capex' THEN value END) AS capex,                  -- capital expenditures, USD millions
           MAX(CASE WHEN metric = 'backlog_added' THEN value END) AS backlog_added,  -- MW added to the backlog that year
           MAX(CASE WHEN metric = 'backlog_total' THEN value END) AS backlog_total,  -- year-end backlog, MW (2022 on)
           MAX(CASE WHEN metric = 'ppe_net' THEN value END) AS ppe_net,              -- net plant, USD millions
           MAX(CASE WHEN metric = 'depreciation' THEN value END) AS depreciation,    -- depreciation, USD millions
           MAX(CASE WHEN metric = 'adj_earnings' THEN value END) AS adj_earnings,    -- adjusted earnings, USD millions
           MAX(CASE WHEN metric = 'net_income' THEN value END) AS net_income         -- GAAP net income, USD millions
    FROM series_annual                                                    -- from the central table
    WHERE entity = 'NEER'                                                 -- NEER rows only
    GROUP BY year                                                         -- one row per year
)                                                    -- ends step 1
SELECT n.year, n.capex,                                                   -- the year and this year's capex
       LAG(n.backlog_added) OVER (ORDER BY n.year) AS backlog_added_prior,  -- last year's MW added: the planned explanatory variable
       LAG(n.backlog_total) OVER (ORDER BY n.year) AS backlog_total_prior,  -- last year's total backlog (only exists from 2023 on)
       t.value AS treasury_10y,                                           -- this year's Treasury yield
       n.ppe_net, n.depreciation, n.adj_earnings, n.net_income            -- plant and earnings, for the earnings regression
FROM neer AS n                                                            -- NEER's rows drive the view
JOIN series_annual AS t                                                   -- attaches the Treasury yield...
  ON t.year = n.year AND t.entity = 'US' AND t.metric = 'treasury_10y'    -- ...for the same year
ORDER BY n.year                                                           -- sorted by year
""")                                                 # closes the SQL text
con.commit()                                         # saves both views to the database

fpl_view = pd.read_sql("SELECT * FROM v_fpl_model", con)    # reads the FPL view like any table
print(fpl_view.round(3).to_string(index=False))             # prints it in full, rounded to 3 decimals
neer_view = pd.read_sql("SELECT * FROM v_neer_model", con)  # reads the NEER view
print(neer_view.round(1).to_string(index=False))            

# ---------- merge_SQL.py, chunk 4: the assumptions table ----------

ASSUMPTIONS = [                                                       # one entry per assumption: name, central value, low, high, unit, note
    ("fpl_dep_rate", 0.047, 0.035, 0.051, "share of prior-year net plant",
     "Reported 2010-2025 average; backtest error 0.2%. Low = 2025 depreciation study basis, high = reserve amortization stripped out"),
    ("fpl_roe", 0.1095, 0.0995, 0.1195, "share of equity",
     "2025 rate agreement: midpoint and band, assumed to hold through 2031"),
    ("fpl_equity_ratio", 0.596, None, None, "share of investor capital",
     "2025 rate agreement capital structure"),
    ("neer_dep_rate", 0.045, None, None, "share of prior-year net plant",
     "2010-2025 average; steady, standard deviation 0.35 points"),
    ("neer_retention", 0.75, 0.60, 0.90, "share of capex",
     "Net plant change plus depreciation over capex, 2010-2025 excluding 2018; low and high about one standard deviation"),
    ("bridge_year", 2026, None, None, "year",
     "Estimated from guidance and year-to-date results before the forecast starts"),
    ("forecast_first_year", 2027, None, None, "year", "First forecast year"),
    ("forecast_last_year", 2031, None, None, "year", "Last forecast year"),
]                                                                     # closes the list; None means the assumption has no low/high case

assumptions = pd.DataFrame(ASSUMPTIONS, columns=["name", "central", "low", "high", "unit", "note"])  # turns the list into a table
assumptions.to_sql("assumptions", con, if_exists="replace", index=False)                           # writes it to the database, replacing any older copy

con.execute("""
INSERT INTO assumptions (name, central, low, high, unit, note)        -- adds one more row, computed from the data instead of typed in
SELECT 'corp_other_adj_earnings', AVG(value), MIN(value), MAX(value), -- average of recent years as the central case, with their min and max
       'USD millions', 'Average of Corporate and Other adjusted earnings, 2023-2025'
FROM series_annual                                                    -- from the central table
WHERE entity = 'Corp and Other' AND metric = 'adj_earnings'           -- Corporate and Other's adjusted earnings
  AND year BETWEEN 2023 AND 2025                                      -- the three most recent years
""")                                                                  # closes the SQL text
con.commit()                                                          # saves the table to the database

# ---------- merge_SQL.py, chunk 4b: FPL's cost of debt and tax rate ----------

con.execute("""
INSERT INTO assumptions (name, central, low, high, unit, note)            -- adds the cost of debt row
SELECT 'fpl_cost_of_debt',                                                -- the assumption's name
       SUM(interest) / (SUM(prior_ppe)                                    -- interest over prior-year net plant...
         * (1 - (SELECT central FROM assumptions WHERE name = 'fpl_equity_ratio'))),  -- ...times the debt share (1 - equity ratio), read from this table
       0.037, 0.047,                                                      -- low and high cases, typed in
       'share of debt',                                                   -- the unit
       'Interest / (prior-year net plant x debt share), 2023-2025. Low = 2018-2025 average; high allows for refinancing at higher rates'
FROM (                                                                    -- reads from the inner query below:
    SELECT year, interest,                                                -- each year's interest expense...
           LAG(ppe_net) OVER (ORDER BY year) AS prior_ppe                 -- ...and the previous year's net plant
    FROM v_fpl_model                                                      -- from the FPL model view
)
WHERE year BETWEEN 2023 AND 2025                                          -- the three most recent years
""")                                                                      # closes the SQL text

con.execute("""
INSERT INTO assumptions (name, central, low, high, unit, note)            -- adds the tax rate row
SELECT 'fpl_tax_rate',                                                    -- the assumption's name
       SUM(income_tax) / SUM(income_tax + net_income),                    -- taxes over pre-tax income (taxes plus net income)
       0.125, 0.20,                                                       -- low (2025 level) and high (2018-2022 level), typed in
       'share of pre-tax income',                                         -- the unit
       'Effective rate 2023-2025, after the 2017 tax cut. Falling as solar and battery tax credits grow'
FROM v_fpl_model                                                          -- from the FPL model view
WHERE year BETWEEN 2023 AND 2025                                          -- the three most recent years
""")                                                                      # closes the SQL text
con.commit()                                                              # saves both rows

print(pd.read_sql("SELECT name, central, low, high, unit FROM assumptions", con).to_string(index=False))  # prints the full table again

con.close()  

