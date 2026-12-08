#========================================
#Import Packages
#========================================

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
import matplotlib.pyplot as plt
import seaborn as sns
from linearmodels.iv import IV2SLS
from linearmodels.panel import PanelOLS

import os #Reads settings stored on this computer, such as the User-Agent below
import json #Converts EDGAR's file listings from JSON text to Python dictionaries
import time #Allows the script to pause between requests
import urllib.request #Reads webpages anf files
import xml.etree.ElementTree as ET #Reads XML files from EDGAR
from pathlib import Path #builds file paths that work on Windows, so the output saves next to extract.py

#========================================
#set extraction function & test pulls
#========================================

USER_AGENT = os.environ.get("NEE_USER_AGENT") #Name and email given to SEC, read from an environment variable so they stay out of the code
if not USER_AGENT:
        raise SystemExit('Set NEE_USER_AGENT to "Your Name your.email@example.com" first. SEC requires it to draw from the API')
HEADERS = {"User-Agent": USER_AGENT} #Required to draw from API
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/753308/" #The EDGAR folder holding NextEra's filings- 753308 is ID

def get_bytes(url): #Defining reusable function
        request = urllib.request.Request(url, headers = HEADERS) #Builds request requiring the url and including headers- allows SEC to accept user-agent query
        with urllib.request.urlopen(request) as response: #Sends request to EDGAR, storing it response. With closes the connection when done
                data = response.read() #Reads response and stores information in data
        time.sleep(0.2) #Pauses 0.2 seconds to keep under SEC's request limit
        return data #hands the downloaded bytes back to the line that called the function

test = json.loads(get_bytes(ARCHIVE + "000075330826000015/index.json")) #downloads the file for fiscal 2025 10-K and converts it into a dictionary
names = [item["name"] for item in test['directory']['item']] #pulls the file name out of that listing. nee-20251231_htm.xml is the 10-K for 2025

#========================================
#pull all 10-Ks and find each data file
#========================================
FILINGS = {                       
    2009: "000075330810000025",  
    2010: "000075330811000025",  
    2011: "000075330812000025",   
    2012: "000075330813000023",  
    2013: "000075330814000025", 
    2014: "000075330815000079",  
    2015: "000075330816000337", 
    2016: "000075330817000060",  
    2017: "000075330818000013",  
    2018: "000075330819000039",   
    2019: "000075330820000021",   
    2020: "000075330821000014",   
    2021: "000075330822000014",   
    2022: "000075330823000019",   
    2023: "000075330824000008",   
    2024: "000075330825000011",   
    2025: "000075330826000015",   
} #creates a dictionary- each fiscal year points to the accession number (EDGAR's ID) of that year's 10-K                                 

def find_instance(accession): #defines a function that finds the data file inside of one filing
    listing = json.loads(get_bytes(ARCHIVE + accession + '/index.json')) #downloads the filing's file list and coverts it into a dictionary
    names = [item['name'] for item in listing['directory']['item']] #keeps just the fil names from that list
    schemas = [name for name in names if name.endswith('.xsd')] #finds the schmema file, which shares the base name of the data file
    if not schemas: 
           return None #if the filing has no schema file, it has no tagged data, so the function returns nothing
    base = schemas [0] [:-4] #cuts ".xsd" from the schema's name, leaving only something akin to "nee-20251231"
    for candidate in [base + '_htm.xml', base + '.xml']: #distinguishes between new and old filing data types
           if candidate in names: 
                  return candidate
    for name in names:                 #fallback- looks through every file name in the filing
        if name.endswith("_htm.xml"):  #an "_htm.xml" ending marks the data file even when its base name differs (as in 2019)
            return name                # returns that file's name, which also ends the function
    return None 

#========================================
#Read contexts
#========================================
XBRLI = "{http://www.xbrl.org/2003/instance}"  # the namespace of core XBRL tags; Python stores each tag name as "{namespace}name"
XBRLDI = "{http://xbrl.org/2006/xbrldi}"       # the namespace of the tags that mark dimensions, such as which legal entity


def parse_contexts(root):                                                # defines a function that collects the single-entity contexts in one file
    contexts = {}                                                        # starts an empty dictionary: context ID -> its company and period
    for context in root.iter(XBRLI + "context"):                         # loops over every <context> element anywhere in the file
        members = context.findall(".//" + XBRLDI + "explicitMember")     # finds every dimension tag inside this context
        if len(members) != 1:                                            # keeps only contexts with exactly one dimension...
            continue                                                     # ...and skips the rest (no dimension = NextEra; 2 or more = a slice)
        if members[0].get("dimension") != "dei:LegalEntityAxis":         # checks that the single dimension is the legal-entity one
            continue                                                     # skips it if the dimension is something else, such as a segment
        start = context.findtext(".//" + XBRLI + "startDate")            # reads the period's start date (present only for full-period figures)
        end = context.findtext(".//" + XBRLI + "endDate")                # reads the period's end date (present only for full-period figures)
        instant = context.findtext(".//" + XBRLI + "instant")            # reads the single date (present only for balance-sheet figures)
        contexts[context.get("id")] = {                                  # stores this context under its ID with three pieces of information:
            "member": members[0].text.strip(),                           # the legal-entity name, e.g. "nee:FloridaPowerLightCompanyMember"
            "start": start,                                              # the start date, or None for a balance-sheet figure
            "end": end if end else instant,                              # the end date, or the balance date when there is no end date
        }                                                                # closes the dictionary for this context
    return contexts                                                      # hands back every context that was kept

#========================================
#Pull numbers into a table
#========================================
COLUMNS = ["member", "taxonomy", "concept", "start", "end", "unit", "value"]  # the column names for the table of facts


def parse_facts(root, contexts):                                           # defines a function that pulls every number tied to a kept context
    rows = []                                                              # starts an empty list; each fact becomes one row in it
    for element in root:                                                   # loops over the elements directly under the file's top; facts sit there
        context_id = element.get("contextRef")                             # reads which context this element points to (None if it isn't a fact)
        if context_id not in contexts:                                     # skips anything not tied to a single-entity context from chunk 3
            continue                                                       # moves straight on to the next element
        try:                                                               # attempts the next line, which can fail...
            value = float(element.text)                                    # ...converts the fact's text to a number
        except (TypeError, ValueError):                                    # if the fact is empty or is text rather than a number...
            continue                                                       # ...skips it, since we only want numbers
        namespace, concept = element.tag[1:].split("}")                    # splits "{namespace}Name" into its namespace and its concept name
        info = contexts[context_id]                                        # looks up the company and period this fact's context describes
        rows.append([                                                      # adds one row to the list, in the same order as COLUMNS:
            info["member"],                                                # the legal-entity name
            "us-gaap" if "fasb.org/us-gaap" in namespace else "company",   # whether the concept is a standard one or one NextEra created itself
            concept,                                                       # the concept name, e.g. "NetIncomeLoss"
            info["start"],                                                 # the period start date (None for balance-sheet figures)
            info["end"],                                                   # the period end date, or the balance-sheet date
            element.get("unitRef"),                                        # the unit, e.g. U.S. dollars or shares
            value,                                                         # the number itself, in full dollars (not millions)
        ])                                                                 # closes this row
    return pd.DataFrame(rows, columns=COLUMNS).drop_duplicates()           # turns the list into a pandas table and removes exact repeats

#========================================
#Saves FPL's yearly figures to a file
#========================================

def fpl_label(filing_year):                       # defines a function that returns FPL's label in a given year's filing
    if filing_year <= 2010:                       # the fiscal 2010 filing (and fiscal 2009, which has no labels at all)...
        return "nee:FplMember"                    # ...labels FPL as "FplMember"
    if filing_year <= 2016:                       # the filings for fiscal 2011 to 2016...
        return "us-gaap:SubsidiariesMember"       # ...use the generic label "SubsidiariesMember" for FPL
    return "nee:FloridaPowerLightCompanyMember"   # filings from fiscal 2017 on use FPL's full name


frames = []                                                                 # starts an empty list to collect one table per filing
for year, accession in FILINGS.items():                                     # loops over every fiscal year and its accession number
    name = find_instance(accession)                                         # finds this filing's data file (chunk 2)
    root = ET.fromstring(get_bytes(ARCHIVE + accession + "/" + name))       # downloads the data file and turns it into an XML tree
    facts = parse_facts(root, parse_contexts(root))                         # reads the contexts (chunk 3) and pulls their numbers (chunk 4)
    facts = facts[facts["member"] == fpl_label(year)].copy()                # keeps only FPL's facts; .copy() makes a separate table we can add columns to
    facts["filing_year"] = year                                             # records which year's 10-K each fact came from
    facts["accession"] = accession                                          # records the filing's accession number, so any figure can be traced back
    frames.append(facts)                                                    # adds this filing's FPL table to the list
    print(year, len(facts), "FPL facts")                                    # reports progress and how many FPL facts this filing held

raw = pd.concat(frames, ignore_index=True)                                  # stacks all the filings' tables into one, renumbering the rows from 0
raw["fiscal_year"] = raw["end"].str[:4].astype(int)                         # takes the year from the end date ("2025-12-31" becomes 2025)
annual = raw["end"].str[5:] == "12-31"                                      # True where the period ends on December 31
full_year = raw["start"].isna() | (raw["start"] == raw["end"].str[:4] + "-01-01")  # True for balances (no start date) or periods starting Jan 1 of the same year
raw = raw[annual & full_year]                                               # keeps only year-end balances and full calendar-year figures (drops quarters)
raw = raw.sort_values("filing_year")                                        # puts older filings first and newer filings last
raw = raw.drop_duplicates(subset=["concept", "start", "end"], keep="last")  # for each concept and period, keeps only the newest filing's value
raw = raw.sort_values(["concept", "fiscal_year"])                           # orders the final table by concept, then by year, for easy reading

OUTPUT = Path(__file__).parent / "raw_edgar_fpl.csv"                        # builds the save path: a file in the same folder as extract.py
raw.to_csv(OUTPUT, index=False)                                             # saves the table as a CSV file, leaving out pandas' row numbers
print("Saved", len(raw), "rows to", OUTPUT)                                 # confirms how many rows were saved and where

check = raw[raw["concept"].isin(["NetIncomeLoss", "ProfitLoss"])]           # picks out FPL's net income rows under either concept name
print(check.pivot_table(index="fiscal_year", columns="concept", values="value") / 1e6)