import requests
from bs4 import BeautifulSoup
url = "https://www.screener.in/company/RELIANCE/consolidated/"
soup = BeautifulSoup(requests.get(url).text, 'html.parser')
tables = soup.find_all('table', class_='ranges-table')
for t in tables:
    header = t.find('th')
    if header:
        print(f"--- {header.text.strip()} ---")
        for tr in t.find_all('tr'):
            tds = tr.find_all('td')
            if len(tds) == 2:
                print(f"  {tds[0].text.strip()} {tds[1].text.strip()}")
