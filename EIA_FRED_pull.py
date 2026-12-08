# ---------- download.py, chunk 1: FRED series ----------

import pandas as pd                  # your package: downloads and reshapes the data
from pathlib import Path             # built into Python: builds the save path next to this script
import urllib.request                # built into Python: downloads files (same tool as in extract.py)
import zipfile                       # built into Python: opens .zip archives and lists or reads the files inside
import io                            # built into Python: lets bytes held in memory be read as if they were a file on disk
import os                            # built into Python: reads settings stored on this computer, such as the User-Agent below

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="   # FRED's address for downloading any series as a CSV; the series code goes on the end

SERIES = {                                                             # a dictionary: FRED series code -> what it measures
    "FLPOP": "Florida resident population, thousands of people, annual",   # explains customer growth
    "DGS10": "10-year Treasury yield, percent, daily",                     # explains capex (cost of borrowing)
    "CPIAUCSL": "Consumer price index, all urban consumers, monthly",       # explains O&M (inflation)
    "MHHNGSP": "Henry Hub natural gas spot price, dollars per MMBtu, monthly",  # explains fuel cost per kWh
}                                                                      # closes the dictionary

#frames = []                                                            # starts an empty list to collect one table per series
#for code, description in SERIES.items():                               # loops over each series code and its description
#    data = pd.read_csv(FRED + code, na_values=".")                     # downloads the CSV; FRED writes "." for missing days such as holidays
#    data.columns = ["date", "value"]                                   # renames the two columns, since FRED's name for the date column has changed over time
#    data["date"] = pd.to_datetime(data["date"])                        # converts the date text into real dates pandas can work with
#    data = data[data["date"] >= "2005-01-01"].dropna()                 # keeps 2005 onward and drops missing values
#    data["series"] = code                                              # adds a column naming the series, so all four can share one table
#    frames.append(data)                                                # adds this series to the list
#    print(code, "-", description, "-", len(data), "rows to", data["date"].max().date())  # reports what arrived and the latest date

#raw_macro = pd.concat(frames, ignore_index=True)                       # stacks the four series into one long table
#raw_macro.to_csv(Path(__file__).parent / "raw_macro_fred.csv", index=False)  # saves it next to this script, without pandas' row numbers

#raw_macro["year"] = raw_macro["date"].dt.year                          # pulls the year out of each date, for the check below
#annual = raw_macro.pivot_table(index="year", columns="series", values="value", aggfunc="mean")  # averages each series within each year
#print(annual.round(2))                  

# ---------- download.py, chunk 2: EIA Form 861 files ----------

HEADERS = {"User-Agent": os.environ.get("NEE_USER_AGENT", "")}  # identifies you to EIA, as with SEC; read from the same environment variable as extract.py
EIA_DIR = Path(__file__).parent / "eia861"                     # a folder named eia861 next to this script, to hold the downloaded zips
EIA_DIR.mkdir(exist_ok=True)                                   # creates that folder; exist_ok=True means no error if it already exists


def eia_url(year):                                                                          # defines a function that returns the download address for one year
    if year == 2025:                                                                        # the newest year sits in EIA's main folder...
        return "https://www.eia.gov/electricity/data/eia861/zip/f8612025.zip"              # ...so it has its own address
    if year <= 2011:                                                                        # 2009-2011 use a two-digit year in the file name...
        return f"https://www.eia.gov/electricity/data/eia861/archive/zip/f861{str(year)[2:]}.zip"  # ...e.g. f86109.zip; str(year)[2:] turns 2009 into "09"
    return f"https://www.eia.gov/electricity/data/eia861/archive/zip/f861{year}.zip"       # 2012-2024 use the full year, e.g. f8612012.zip


for year in range(2009, 2026):                                         # loops over 2009 to 2025 (range stops before 2026)
    path = EIA_DIR / f"f861_{year}.zip"                                # where this year's zip is saved, e.g. eia861/f861_2009.zip
    if not path.exists():                                              # downloads only if the file isn't already saved from an earlier run
        request = urllib.request.Request(eia_url(year), headers=HEADERS)  # builds the request with your identification attached
        with urllib.request.urlopen(request) as response:             # sends the request; "with" closes the connection when done
            path.write_bytes(response.read())                          # reads the whole zip and writes it to the file on disk                           

# ---------- download.py, chunk 3: find FPL's rows in each year's sales workbook ----------

def sales_file(names):                                                 # defines a function that picks the sales workbook out of a zip's file list
    for name in names:                                                 # loops over every file name in the zip
        short = name.split("/")[-1].lower()                            # drops any folder prefix (as in 2009) and lower-cases the name
        if short.startswith("sales_ult_cust_") and not short.startswith("sales_ult_cust_cs"):  # the 2012-2025 workbook, but not the customer-sited one
            return name                                                # returns the full name, which also ends the function
        if short.startswith("file2_"):                                 # the 2009-2011 workbook
            return name                                                # returns its full name
    return None                                                        # returns None if neither was found, so we notice


pd.set_option("display.width", 250)                                    # widens printed lines, since these rows have many columns


# ---------- download.py, chunk 4: extract FPL's and Gulf Power's totals and save ----------

UTILITIES = {6452: "FPL", 7801: "Gulf Power"}                     # EIA's utility numbers for the two companies, from the output above

records = []                                                       # starts an empty list; each utility-year becomes one entry
for year in range(2009, 2026):                                     # loops over 2009 to 2025
    with zipfile.ZipFile(EIA_DIR / f"f861_{year}.zip") as archive: # opens that year's saved zip
        name = sales_file(archive.namelist())                      # finds the sales workbook inside it (chunk 3's function)
        sheet = pd.read_excel(io.BytesIO(archive.read(name)), header=None)  # reads the workbook, keeping header rows as plain rows
    ids = pd.to_numeric(sheet[1], errors="coerce")                 # reads column 1 (utility number) as numbers; header text becomes blank instead of an error
    for utility_id, utility in UTILITIES.items():                  # loops over FPL and Gulf Power
        for row in sheet[ids == utility_id].values.tolist():       # loops over this utility's rows (Gulf has none from 2022 on, so this is simply skipped)
            records.append({                                       # adds one entry with:
                "year": year,                                      # the data year
                "utility_id": utility_id,                          # EIA's utility number
                "utility": utility,                                # our short name for the utility
                "revenue_thousand_usd": row[-3],                   # third-to-last column: total revenues, thousands of dollars
                "sales_mwh": row[-2],                              # second-to-last column: total sales, megawatt-hours
                "customers": row[-1],                              # last column: total customers
            })                                                     # closes this entry

eia = pd.DataFrame(records)                                        # turns the list of entries into a table
eia.to_csv(Path(__file__).parent / "raw_eia861.csv", index=False)  # saves it next to this script, without pandas' row numbers
print(eia.pivot_table(index="year", columns="utility", values=["customers", "sales_mwh"]))  # shows customers and sales by year, one column per utility

















