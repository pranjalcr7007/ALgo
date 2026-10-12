import requests
from bs4 import BeautifulSoup

url = "https://www.screener.in/company/RELIANCE/"
soup = BeautifulSoup(requests.get(url, headers={"User-Agent": "Mozilla/5.0"}).text, 'html.parser')

q_sec = soup.find('section', id='quarters')
table = q_sec.find('table')

headers = [th.text.strip() for th in table.find('thead').find_all('th')]
print("Headers:", headers)

for tr in table.find('tbody').find_all('tr'):
    tds = tr.find_all('td')
    if tds:
        name = tds[0].text.strip().replace('+', '').strip()
        if name in ['Sales', 'OPM %', 'Net Profit', 'EPS in Rs']:
            vals = [td.text.strip() for td in tds[1:]]
            print(f"{name}: {vals}")
