"""Common checks for the scanner, saved alerts and Telegram."""
import math
import re

FACILITY = re.compile(
    r'\b(?:kreditfacilitet\w*|kreditram\w*|kreditlina\w*|kreditavtal\w*|låneavtal\w*|'
    r'finansieringsavtal\w*|refinansier\w*|revolverande kredit\w*|'
    r'(?:credit|loan|financing|debt|revolving) (?:facilit(?:y|ies)|agreement|line)s?|'
    r'line of credit|refinanc\w*)\b', re.I)
FUNDING = re.compile(
    r'\b(?:säkrar|säkrat|erhåller|upptar|ingått avtal om|ingår avtal om)\b.{0,45}\b(?:finansiering|lån)\b|'
    r'\b(?:secures?|secured|obtains?)\b.{0,35}\b(?:financing|funding|loan)\b', re.I)
EXPLANATION = 'Finansiering. Kreditbeloppet är ingen försäljningsintäkt. Resultateffekten beror på villkoren.'


def financing(item, body=None):
    if item.get('source') == 'TED':
        return False
    title = item.get('title') or ''
    if FACILITY.search(title) or FUNDING.search(title):
        return True
    # Look beyond a generic deal headline, but avoid incidental balance sheet text.
    if not re.search(r'\b(?:avtal|affär|agreement|deal|facility|finansiering)\b', title, re.I):
        return False
    if re.search(r'order|leverans|försäljning|supply|delivery|kundavtal|licensavtal', title, re.I):
        return False
    lead = ' '.join((body if body is not None else item.get('article_text') or '').split())
    lead = lead.removeprefix(title).strip()[:450]
    return bool(FUNDING.search(lead) or re.search(
        r'(?:ingår|ingått|tecknar|tecknat|avser|omfattar|avtal om|enters?|entered|signs?|signed|secures?|obtains?)'
        r'.{0,85}(?:' + FACILITY.pattern + ')', lead, re.I))


def blocked(item):
    return item.get('direction') != 'Negativ' and financing(item)


def limited(item):
    """Deduct priority only for a measured, weak intraday setup."""
    burst = (item.get('radar64') or item.get('radar62') or {}).get('burst')
    peak = ((item.get('reaction_v57') or {}).get('total') or {}).get('potential')
    def valid(x):
        return type(x) in (float, int) and math.isfinite(x)
    return (item.get('direction') == 'Positiv' and valid(burst) and burst < 60
            and valid(peak) and 0 <= peak < 2)


def trade_risk(item):
    if limited(item):
        prefix = 'Hög nyhetspoäng men ' if (item.get('news_score') or 0) >= 70 else ''
        return prefix + 'svag explosivitet och potential under 2 %. Låg intradagsprioritet.'
    return 'Ej bedömd separat. Bolagsrisk säger inte hur kursen kommer att gå.'
