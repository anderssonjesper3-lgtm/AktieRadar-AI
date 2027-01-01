"""Small, manually selected comparators. Never included in the candidate pool."""

from concurrent.futures import ThreadPoolExecutor
import subprocess, time

PEERS = {
    "Nvidia": ["amd", "avgo"],
    "Microsoft": ["orcl", "googl"],
    "AstraZeneca": ["mrk", "pfe"],
    "Novo Nordisk": ["lly", "mrk"],
    "ASML": ["amat", "lrcx"],
    "Atlas Copco": ["ir", "dov"],
    "Tele2": ["quote/sto/TELIA", "vod"],
    "NKT": ["quote/epa/NEX", "quote/bit/PRY"],
}


def path(symbol):
    return symbol if "/" in symbol else "stocks/" + symbol


def file(folder, symbol):
    return folder / ("peer-" + symbol.replace("/", "_"))


def url(symbol):
    return "https://stockanalysis.com/" + path(symbol) + "/financials/ratios/"


def fetch(folder):
    def get(symbol):
        p = subprocess.run(
            ["curl", "-fsSL", "--max-time", "35", url(symbol)], capture_output=True
        )
        if p.returncode == 0:
            file(folder, symbol).write_bytes(p.stdout)
        time.sleep(1)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(get, sorted(set(sum(PEERS.values(), [])))))
