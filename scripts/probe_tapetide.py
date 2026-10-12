"""Read a token from stdin; save only non-secret MCP responses for data QA."""
import json
import getpass
from pathlib import Path
import sys

import requests


def main():
    token = getpass.getpass('Tapetide token (hidden): ') if sys.stdin.isatty() else sys.stdin.readline().strip()
    if not token:
        raise ValueError('Supply token on stdin')
    session = requests.Session()
    session.headers.update({'Authorization': f'Bearer {token}',
                            'Accept': 'application/json, text/event-stream'})
    out = Path('data/external/tapetide-qa-2026-10-05')
    out.mkdir(parents=True, exist_ok=True)

    def rpc(method, params, number):
        response = session.post('https://mcp.tapetide.com/mcp',
            json={'jsonrpc': '2.0', 'id': number, 'method': method, 'params': params}, timeout=45)
        response.raise_for_status()
        if response.headers.get('Mcp-Session-Id'):
            session.headers['Mcp-Session-Id'] = response.headers['Mcp-Session-Id']
        if 'text/event-stream' in response.headers.get('Content-Type', ''):
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
            return next(event for event in events if event.get('id') == number)
        return response.json()

    initialized = rpc('initialize', {'protocolVersion': '2024-11-05', 'capabilities': {},
                      'clientInfo': {'name': 'backtest-data-qa', 'version': '1.0'}}, 1)
    if initialized.get('error'):
        print(json.dumps(initialized))
        return
    session.headers['MCP-Protocol-Version'] = initialized['result']['protocolVersion']
    session.post('https://mcp.tapetide.com/mcp', json={'jsonrpc': '2.0',
                 'method': 'notifications/initialized'}, timeout=45).raise_for_status()
    catalog = rpc('tools/list', {}, 2)
    (out/'tools.json').write_text(json.dumps(catalog, indent=2))
    print('Authenticated catalog saved; tool count:', len(catalog.get('result', {}).get('tools', [])), flush=True)
    for tool in catalog.get('result', {}).get('tools', []):
        if tool['name'] in {'read_me', 'get_price_history', 'get_observation_status', 'get_adjustment_factors', 'search_stocks'}:
            print(json.dumps(tool), flush=True)
    if len(sys.argv) > 1:
        jobs = json.loads(Path(sys.argv[1]).read_text())
        for number, job in enumerate(jobs, 3):
            result = rpc('tools/call', {'name': job['name'], 'arguments': job['arguments']}, number)
            (out/f'{number}-{job["name"]}.json').write_text(json.dumps(result, indent=2))
            print(job['name'], 'saved response bytes:', len(json.dumps(result)),
                  'error:', bool(result.get('error') or result.get('result', {}).get('isError')), flush=True)


if __name__ == '__main__':
    main()
