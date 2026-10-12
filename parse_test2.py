import requests
from bs4 import BeautifulSoup
url = "https://www.screener.in/company/RELIANCE/consolidated/"
soup = BeautifulSoup(requests.get(url).text, 'html.parser')
for sec_id in ["balance-sheet", "cash-flow"]:
    sec = soup.find('section', id=sec_id)
    if sec:
        print(f"--- {sec_id} ---")
        for tr in sec.find_all('tr'):
            if tr.td:
                print(tr.td.text.strip().replace('\n', '').replace('+', ''))
