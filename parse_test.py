import requests
from bs4 import BeautifulSoup
import re

url = "https://www.screener.in/company/RELIANCE/consolidated/"
soup = BeautifulSoup(requests.get(url).text, 'html.parser')

def get_last_col(section_id, row_name):
    sec = soup.find('section', id=section_id)
    if not sec: return None
    for tr in sec.find_all('tr'):
        if tr.td and row_name.lower() in tr.td.text.lower():
            tds = tr.find_all('td')
            if len(tds) > 1:
                val = tds[-1].text.strip().replace(',','').replace('%','')
                try: return float(val)
                except: return None
    return None

print("Borrowings:", get_last_col("balance-sheet", "Borrowings"))
print("Share Capital:", get_last_col("balance-sheet", "Share Capital"))
print("Reserves:", get_last_col("balance-sheet", "Reserves"))
print("Operating Profit:", get_last_col("profit-loss", "Operating Profit"))
print("OPM:", get_last_col("profit-loss", "OPM %"))
print("CFO:", get_last_col("cash-flow", "Cash from Operating Activity"))
print("Capex:", get_last_col("cash-flow", "Fixed assets purchased"))
print("5Y Sales:", get_last_col("profit-loss", "5 Years:") ) # wait, sales is a separate table

# For growth tables, they are div class="ranges-table"
