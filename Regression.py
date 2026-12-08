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
import sqlite3
from pathlib import Path

#========================================
#Load/Transform Data
#========================================

file = Path(__file__).parent  # the folder this script sits in, where nee.db is
con = sqlite3.connect( file / "nee.db")
fpl = pd.read_sql("SELECT * FROM v_fpl_model", con, index_col = "year")
neer = pd.read_sql("SELECT * FROM V_neer_model", con, index_col = "year")
assumptions = pd.read_sql('SELECT * FROM assumptions', con, index_col = 'name')
con.close()

fpl['ln_customers'] = np.log(fpl["customers"])
fpl['ln_population'] = np.log(fpl['population'])
fpl['ln_capex'] = np.log(fpl['capex'])
fpl['ln_om_nonfuel'] = np.log(fpl['om_nonfuel'])
fpl['ln_cpi'] = np.log(fpl['cpi'])
fpl['real_om_nonfuel'] = fpl['om_nonfuel'] / (fpl['cpi'] / fpl.loc[2025, 'cpi'])
fpl['ln_real_om_nonfuel'] = np.log(fpl['real_om_nonfuel'])
fpl['gulf_2019'] = (fpl.index == 2019).astype(int) #pulse indicator for gulf power
fpl['customer_growth'] = fpl['customers'].pct_change() #% change in customers between years

fpl_dep_rate = assumptions.loc['fpl_dep_rate', 'central']
fpl_equity_ratio = assumptions.loc['fpl_equity_ratio', 'central']
fpl_roe = assumptions.loc['fpl_roe', ['low', 'central', 'high']]

neer['ln_capex'] = np.log(neer['capex'])
neer['ln_backlog_added_prior'] = np.log(neer['backlog_added_prior'])
neer['ln_ppe_net_prior'] = np.log(neer['ppe_net']).shift(1)
neer['ln_capex_prior'] = np.log(neer['capex']).shift(1)
neer['avg_ppe_net'] = (neer['ppe_net'] + neer['ppe_net'].shift(1)) / 2
neer['ln_adj_earnings'] = np.log(neer['adj_earnings'])
neer['ln_avg_ppe_net'] = np.log(neer['avg_ppe_net'])
neer['post_2018'] = (neer.index >= 2018).astype(int)

pd.set_option("display.max_columns", None)  
pd.set_option("display.width", 250)


#========================================
#FPL Customer Forecast
#========================================

print("REGRESSION 1: CUSTOMERS")
fpl_customers = smf.ols('ln_customers ~ ln_population + gulf_dummy', data = fpl).fit()
print(fpl_customers.summary())

print("FORECAST: CUSTOMERS")
#in millions
FDEC = {2027: 23941.4, 2028: 24241.0, 2029: 24527.0, 2030: 24798.9, 2031: 25056.6}

fpl_projections = pd.DataFrame(index=pd.Index(range(2026, 2032), name="year"))  
fpl_projections["population"] = pd.Series(FDEC)                                    
fpl_projections.loc[2026, "population"] = np.sqrt(fpl.loc[2025, "population"]       
                                                  * fpl_projections.loc[2027, "population"]) 
fpl_projections["ln_population"] = np.log(fpl_projections["population"])          
fpl_projections["gulf_dummy"] = 1                                                 

#solving the anchoring issue
sigma2 = fpl_customers.mse_resid                                                 
fitted_2025 = np.exp(fpl_customers.predict(fpl.loc[[2025]]) + sigma2 / 2).iloc[0] 
anchor = fpl.loc[2025, "customers"] / fitted_2025                                  
fpl_projections["customers"] = (np.exp(fpl_customers.predict(fpl_projections) + sigma2 / 2) 
                                * anchor)                                         

fpl_projections["customer_growth"] = fpl_projections["customers"].pct_change()
fpl_projections.loc[2026, "customer_growth"] = (fpl_projections.loc[2026, "customers"]
                                                / fpl.loc[2025, "customers"] - 1)

print("anchor:", round(anchor, 5))
print(fpl_projections.round(4)) 

#========================================
#FPL Capex Forecast
#========================================

print("REGRESSION 1: CAPEX")
fpl_capex = smf.ols('capex ~ customer_growth + treasury_10y + gulf_dummy + gulf_2019', data = fpl).fit()
print(fpl_capex.summary())
#Data is too thin for this form

print("REGRESSION 2: CAPEX")
fpl_capex1 = smf.ols('ln_capex ~ ln_customers', data = fpl).fit()
print(fpl_capex1.summary())
#Better, but strong multicollinearity

print("REGRESSION 3: CAPEX")
fpl_capex2 = smf.ols('ln_capex ~ ln_customers + treasury_10y', data = fpl).fit()
print(fpl_capex2.summary())
#Little improvement at cost of adding another projection variable

print("FORECAST: CAPEX")
fpl_projections["ln_customers"] = np.log(fpl_projections["customers"])

sigma2_capex = fpl_capex1.mse_resid 
fitted_2025_capex = np.exp(fpl_capex1.predict(fpl.loc[[2025]]) 
                           + sigma2_capex / 2).iloc[0]
anchor_capex = fpl.loc[2025, "capex"] / fitted_2025_capex  
fpl_projections["capex"] = (np.exp(fpl_capex1.predict(fpl_projections) 
                                   + sigma2_capex / 2)         
                            * anchor_capex)  

fpl_projections["capex_growth"] = fpl_projections["capex"].pct_change() 
fpl_projections.loc[2026, "capex_growth"] = (fpl_projections.loc[2026, "capex"] 
                                             / fpl.loc[2025, "capex"] - 1)       

print("capex anchor:", round(anchor_capex, 5))   
print(fpl_projections[["customers", "capex", "capex_growth"]].round(4)) 
print("2027-2031 total:", round(fpl_projections.loc[2027:2031, "capex"].sum()))

#========================================
#FPL O&M Nonfuel Forecast
#========================================

print("REGRESSION 1: O&M NONFUEL")
om_nonfuel = smf.ols('ln_om_nonfuel ~ ln_customers + ln_cpi', data=fpl).fit()
print(om_nonfuel.summary())

print("REGRESSION 2: O&M NONFUEL")
om_nonfuel1 = smf.ols('ln_om_nonfuel ~ ln_customers', data=fpl).fit()
print(om_nonfuel1.summary())

print("REGRESSION 3: O&M NONFUEL")
om_nonfuel2 = smf.ols('ln_om_nonfuel ~ ln_cpi', data=fpl).fit()
print(om_nonfuel2.summary())

print("REGRESSION 4: O&M NONFUEL")
om_nonfuel3 = smf.ols('ln_real_om_nonfuel ~ ln_customers', data=fpl).fit()
print(om_nonfuel3.summary())

print("REGRESSION 5: O&M NONFUEL")
om_nonfuel4 = smf.ols('real_om_nonfuel ~ customers', data=fpl).fit()
print(om_nonfuel4.summary())

#All O&M regressions failed
#Revenue regressions no longer under consideration

#========================================
#FPL Net Income & Net PPE Forecast
#========================================

#loop starting with 2025 ppe_net, applying dep_rate and capex
#then replaces prior with the newly calculated ppe_net and continues for each year
prior = fpl.loc[2025, 'ppe_net']
for year in fpl_projections.index:
    fpl_projections.loc[year, 'depreciation'] = fpl_dep_rate * prior
    fpl_projections.loc[year, 'ppe_net'] = (prior
                                            - fpl_projections.loc[year,'depreciation']
                                            + fpl_projections.loc[year, 'capex'])
    prior = fpl_projections.loc[year, 'ppe_net']

#Finds rate base for each year, starting by calculating 2026's using 2025's actual value and tacking n capex + dep_rate
#The rate base of each year is the average of beginning and end as capex and dep_rate occur over the course of the year
opening = fpl_projections['ppe_net'].shift(1)
opening.loc[2026] = fpl.loc[2025, 'ppe_net']
fpl_projections['rate_base'] = (opening + fpl_projections['ppe_net']) / 2

for case, r in fpl_roe.items():
    fpl_projections[f'net_income_{case}'] = fpl_projections['rate_base'] * fpl_equity_ratio * r

print(fpl_projections[["capex", "depreciation", "ppe_net", "rate_base", 
                       "net_income_low", "net_income_central", "net_income_high"]].round(0)) 

#========================================
#NEER Capex Forecast
#========================================

print("REGRESSION 1: CAPEX")
neer_capex = smf.ols('ln_capex ~ ln_backlog_added_prior + treasury_10y', data = neer).fit()
print(neer_capex.summary())

print("REGRESSION 2: CAPEX")
neer_capex1 = smf.ols('ln_capex ~ ln_ppe_net_prior', data = neer).fit()
print(neer_capex1.summary())

print("REGRESSION 3: CAPEX")
neer_capex2 = smf.ols('ln_capex ~ ln_capex_prior', data = neer).fit()
print(neer_capex2.summary())

neer_projections = pd.DataFrame(index = pd.Index(range(2026, 2032), name = 'year'))

b0 = neer_capex2.params['Intercept']
b1 = neer_capex2.params['ln_capex_prior']

ln_prior = neer.loc[2025, 'ln_capex']
for year in neer_projections.index:
    neer_projections.loc[year, "ln_capex"] = b0 + b1 * ln_prior
    ln_prior = neer_projections.loc[year, 'ln_capex']

neer_projections['capex'] = np.exp(neer_projections['ln_capex'])

neer_projections['capex_growth'] = neer_projections['capex'].pct_change()
neer_projections.loc[2026, 'capex_growth'] = (neer_projections.loc[2026, 'capex']
                                              / neer.loc[2025, 'capex'] - 1)

print(neer_projections.round(4)) 
print("2027-2031 total:", round(neer_projections.loc[2027:2031, "capex"].sum())) 

#========================================
#NEER Net Plant Roll-Forward
#========================================

neer_dep_rate = assumptions.loc['neer_dep_rate', 'central']
retention = assumptions.loc['neer_retention', ['low', 'central', 'high']]

for case, r in retention.items():
    prior = neer.loc[2025, 'ppe_net']
    for year in neer_projections.index:
        neer_projections.loc[year, f"depreciation_{case}"] = neer_dep_rate * prior
        neer_projections.loc[year, f'ppe_net_{case}'] = (prior
                                                         - neer_projections.loc[year, f"depreciation_{case}"]
                                                         + r * neer_projections.loc[year, 'capex'])
        prior = neer_projections.loc[year, f'ppe_net_{case}']

print(neer_projections.filter(like="ppe_net").round(0)) 

#========================================
#NEER Adjusted Earnings Forecast
#========================================

print("REGRESSION 1: ADJUSTED EARNINGS")
neer_earnings = smf.ols('ln_adj_earnings ~ ln_avg_ppe_net + post_2018', data = neer).fit()
print(neer_earnings.summary())

pred_2025 = neer_earnings.predict(neer.loc[[2025]]).iloc[0]    

for case in retention.index:                                       
    opening = neer_projections[f"ppe_net_{case}"].shift(1) 
    opening.loc[2026] = neer.loc[2025, "ppe_net"]                             
    neer_projections[f"avg_ppe_net_{case}"] = (opening                
                                               + neer_projections[f"ppe_net_{case}"]) / 2 
    inputs = pd.DataFrame({"ln_avg_ppe_net": np.log(neer_projections[f"avg_ppe_net_{case}"]), 
                           "post_2018": 1})                                 
    neer_projections[f"adj_earnings_{case}"] = (neer.loc[2025, "adj_earnings"] 
                                                * np.exp(neer_earnings.predict(inputs) - pred_2025)) 

print(neer_projections.filter(like="adj_earnings").round(0))    

#========================================
#Total NEE
#========================================

nee_projections = pd.DataFrame(index=pd.Index(range(2026, 2032), name="year")) 
corp_other = assumptions.loc["corp_other_adj_earnings", ["low", "central", "high"]] 

for case in ["low", "central", "high"]:                                       
    nee_projections[f"fpl_{case}"] = fpl_projections[f"net_income_{case}"] 
    nee_projections[f"neer_{case}"] = neer_projections[f"adj_earnings_{case}"] 
    nee_projections[f"corp_other_{case}"] = corp_other[case]                
    nee_projections[f"nee_{case}"] = (nee_projections[f"fpl_{case}"]        
                                      + nee_projections[f"neer_{case}"]   
                                      + nee_projections[f"corp_other_{case}"]) 

print(nee_projections.filter(like="nee_").round(0))            
print(nee_projections.filter(like="nee_").pct_change().round(4)) 

#========================================
#Export History
#========================================

con = sqlite3.connect(file / "nee.db")                                         
nee_actual = pd.read_sql("SELECT year, value FROM series_annual WHERE entity = 'NEE' AND metric = 'adj_earnings'", 
                         con, index_col="year")["value"]                       
con.close()                                                                   

fpl_earnings_actual = fpl["net_income"].copy()                                 
fpl_earnings_actual.loc[2017] = 1930                                           
fpl_earnings_actual.loc[2023] = 4251                                           

history_wide = pd.DataFrame({                                                  
    "FPL|earnings": fpl_earnings_actual,                                      
    "NEER|earnings": neer["adj_earnings"],                                     
    "Corporate and Other|earnings": nee_actual - fpl_earnings_actual - neer["adj_earnings"], 
    "NEE|earnings": nee_actual,                                               
    "FPL|capex": fpl["capex"],                                      
    "NEER|capex": neer["capex"],                                       
    "FPL|net_plant": fpl["ppe_net"],                                
    "NEER|net_plant": neer["ppe_net"],                   
    "FPL|customers": fpl["customers"],                 
})

history_long = history_wide.reset_index().melt(id_vars="year",   
                                               var_name="series",       
                                               value_name="value") 
history_long[["entity", "metric"]] = history_long["series"].str.split("|", expand=True) 

scenarios = pd.DataFrame({"scenario": ["low", "central", "high"]})      
history_long = history_long.merge(scenarios, how="cross") 

#========================================
#Export Forecasts
#========================================

forecast_wide = pd.DataFrame(index=fpl_projections.index)                 
for case in ["low", "central", "high"]:                                    
    forecast_wide[f"FPL|earnings|{case}"] = fpl_projections[f"net_income_{case}"] 
    forecast_wide[f"NEER|earnings|{case}"] = neer_projections[f"adj_earnings_{case}"]    
    forecast_wide[f"Corporate and Other|earnings|{case}"] = corp_other[case]   
    forecast_wide[f"NEE|earnings|{case}"] = nee_projections[f"nee_{case}"]    
    forecast_wide[f"FPL|capex|{case}"] = fpl_projections["capex"]                       
    forecast_wide[f"NEER|capex|{case}"] = neer_projections["capex"]                  
    forecast_wide[f"FPL|net_plant|{case}"] = fpl_projections["ppe_net"]                 
    forecast_wide[f"NEER|net_plant|{case}"] = neer_projections[f"ppe_net_{case}"]       
    forecast_wide[f"FPL|customers|{case}"] = fpl_projections["customers"]               

forecast_long = forecast_wide.reset_index().melt(id_vars="year",          
                                                 var_name="series",
                                                 value_name="value")
forecast_long[["entity", "metric", "scenario"]] = forecast_long["series"].str.split("|", expand=True)

#========================================
#Combine & Save
#========================================

results = pd.concat([history_long, forecast_long], ignore_index=True)      
results["type"] = np.where(results["year"] <= 2025, "actual",              
                           np.where(results["year"] == 2026, "bridge", "forecast"))  
results["unit"] = np.where(results["metric"] == "customers", "accounts", "USD millions") 
results = results[["year", "entity", "metric", "scenario", "type", "value", "unit"]] 
results = results.sort_values(["entity", "metric", "scenario", "year"]).reset_index(drop=True) 

con = sqlite3.connect(file / "nee.db")                                
results.to_sql("results", con, if_exists="replace", index=False)          
con.close()                                                                
results.to_csv(file / "nee_results.csv", index=False)                      

print(results.shape)                                                         
print(results.groupby(["entity", "metric", "type"]).size().unstack())











