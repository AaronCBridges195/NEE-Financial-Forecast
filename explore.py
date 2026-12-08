# ---------- explore.py, chunk 1: find the concepts the model needs ----------

import pandas as pd                  # your package: reads the CSV and summarizes it
from pathlib import Path             # built into Python: builds the path to the CSV next to this script

raw = pd.read_csv(Path(__file__).parent / "raw_edgar_fpl.csv")  # loads the file extract.py saved into a pandas table

summary = raw.groupby("concept").agg(            # groups the rows by concept name and computes, for each concept:
    first_year=("fiscal_year", "min"),           # the earliest year it appears
    last_year=("fiscal_year", "max"),            # the latest year it appears
    years=("fiscal_year", "nunique"),            # how many different years it appears in (17 means every year)
    latest_value=("value", "last"),              # its value in the latest year (the CSV is sorted by concept, then year)
)                                                # closes the summary
summary["latest_musd"] = (summary["latest_value"] / 1e6).round(0)  # converts the latest value to millions of dollars, rounded to whole millions

KEYWORDS = [                     # words that should appear in the concept names we're after:
    "Revenue",                   # operating revenues
    "Fuel",                      # fuel, purchased power and interchange
    "Maintenance",               # other operations and maintenance (non-fuel O&M)
    "Depreciation",              # depreciation and amortization
    "InterestExpense",           # interest expense
    "IncomeTax",                 # income taxes
    "PaymentsToAcquire",         # capital expenditures in the cash flow statement
    "CapitalExpenditure",        # an alternative name for capital expenditures
    "PropertyPlant",             # property, plant and equipment
    "UtilityPlant",              # an alternative name for a utility's plant
]                                # closes the list

pd.set_option("display.max_rows", 200)   # lets pandas print up to 200 rows instead of cutting long tables short
pd.set_option("display.width", 200)      # lets each printed line run wider before pandas wraps it

for word in KEYWORDS:                                                  # loops over each keyword
    hits = summary[summary.index.str.contains(word, case=False)]       # keeps concepts whose name contains the keyword, ignoring capitals
    print(f"\n--- {word} ---")                                         # prints a heading; "\n" adds a blank line before it
    print(hits[["first_year", "last_year", "years", "latest_musd"]])   # prints the matching concepts with their coverage and latest value

# ---------- explore.py, chunk 2: one table of the figures the model needs ----------

CONCEPTS = {                                                         # a dictionary: our short name for each figure -> its concept name in the CSV
    "revenue": "RegulatedAndUnregulatedOperatingRevenue",            # operating revenues
    "fuel": "FuelPurchasedPowerAndInterchangeExpense",               # fuel, purchased power and interchange
    "om_old": "OtherOperationsAndMaintenanceExpenses",               # non-fuel O&M, older concept name
    "om_new": "UtilitiesOperatingExpenseMaintenanceAndOperations",   # non-fuel O&M, newer concept name
    "depreciation": "DepreciationAndAmortizationExcludingNuclearFuel",  # depreciation and amortization, as on the income statement
    "dep_check": "DepreciationAndAmortization",                      # a second depreciation concept, printed only to compare
    "interest": "InterestExpenseAggregateExpenses",                  # interest expense
    "income_tax": "IncomeTaxExpenseBenefit",                         # income taxes
    "ni_old": "NetIncomeLoss",                                       # net income, older concept name
    "ni_new": "ProfitLoss",                                          # net income, newer concept name
    "capex": "CapitalExpendituresOfPublicUtility",                   # capital expenditures, from the cash flow statement
    "net_plant": "PublicUtilitiesPropertyPlantAndEquipmentNet",      # net utility plant at year end
}                                                                    # closes the dictionary

names = {concept: short for short, concept in CONCEPTS.items()}      # flips the dictionary so each concept name points to its short name
pick = raw[raw["concept"].isin(CONCEPTS.values())].copy()           # keeps only rows whose concept is one of the twelve above
pick["item"] = pick["concept"].map(names)                            # adds a column with each row's short name, looked up from the flipped dictionary
table = pick.pivot_table(index="fiscal_year", columns="item", values="value") / 1e6  # reshapes to one row per year, one column per figure, in millions
table = table.reindex(columns=list(CONCEPTS))                        # puts the columns in the same order as the dictionary above
pd.set_option("display.width", 250)                                  # widens the printout so all twelve columns fit on one line
print(table.round(0))                                                # prints the table rounded to whole millions

# ---------- explore.py, chunk 3: join the renamed figures and save FPL's table ----------

fpl = table[["revenue", "fuel", "depreciation", "interest", "income_tax", "capex", "net_plant"]].copy()  # copies the columns that need no joining
fpl["om_nonfuel"] = table["om_new"].fillna(table["om_old"])     # uses the newer O&M name and fills years where it is blank from the older name
fpl["net_income"] = table["ni_new"].fillna(table["ni_old"])     # same for net income: newer name first, older name for earlier years
fpl = fpl[["revenue", "fuel", "om_nonfuel", "depreciation", "interest", "income_tax", "net_income", "capex", "net_plant"]]  # puts the columns in a logical order
fpl.to_csv(Path(__file__).parent / "fpl_series.csv")             # saves the table next to this script; the years are saved as the first column
print(fpl.round(0))         

# ---------- explore.py, chunk 4: look for FPL's reserve amortization ----------

RESERVE_WORDS = ["Reserve", "Surplus", "Amortization"]               # words likely to appear in the concept name for the reserve amortization

for word in RESERVE_WORDS:                                             # loops over each word
    hits = summary[summary.index.str.contains(word, case=False)]       # keeps concepts whose name contains the word, ignoring capitals
    print(f"\n--- {word} ---")                                         # prints a heading, with a blank line before it
    print(hits[["first_year", "last_year", "years", "latest_musd"]])   # prints each match's coverage and latest value in millions
    
    # ---------- explore.py, chunk 5: the reserve amounts, year by year ----------

pd.set_option("display.width", 250)                                    # widens printed lines so no columns are hidden behind "..."
RESERVE = ["Amountofreserveamortizationrecognized", "ReserveAmortizationReversalRecognized"]  # the two concept names found above

res = raw[raw["concept"].isin(RESERVE)].copy()                         # keeps only rows for those two concepts
res["value_musd"] = res["value"] / 1e6                                 # adds the value in millions of dollars
print(res[["concept", "start", "end", "filing_year", "value_musd"]]    # prints which concept, the period it covers...
      .sort_values(["concept", "end"])                                 # ...sorted by concept, then by period end date...
      .to_string(index=False))                                         # ...in full, without pandas' row numbers
    
    
    
    
    