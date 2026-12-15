"""Conservative 4.6 adjustment for routine property acquisitions."""
import math
import re

VERSION = '4.6'
ACQUIRE = r'förvärv(?:ar|at|ade)?|köper|acquir(?:es?|ed|ing)|purchase(?:s|d)?'
PROPERTY = r'fastighet|industrifastighet|logistikfastighet|property|properties|warehouse|real estate'
EXCEPTION = r'prognos|guidance|resultatprognos|vinstvarning|profit warning|strategisk|strategic|datacenter|data centre|data center|transformativ|transformational|portföljförvärv|portfolio acquisition|refinansier|refinanc|nyemission|rights issue'
AMOUNT = r'(?:(SEK)\s*)?(\d+(?:[.,]\d+)?)\s*(miljoner kronor|miljarder kronor|msek|bsek|million SEK|billion SEK|million|billion|mkr|mdkr)'
PRICE = r'(?:underliggande fastighetsvärde|fastighetsvärde|köpeskilling(?:en)?|förvärvspris(?:et)?|purchase price|property value|acquisition price|förvärvar.{0,100}?\bför|acquires.{0,100}?\bfor)\s*(?:om|på|uppgår till|of|is|about|cirka|approximately|ca\.?)?\s*[:=]?\s*'

def valid(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0

def property_adjustment(item):
    """Mutate only a narrow, verified positive routine acquisition; no upward bonus."""
    score = item.get('news_score')
    profile = item.get('company_profile') or {}
    title = str(item.get('title') or '')
    body = str(item.get('article_text') or '')
    industry = str(profile.get('industry') or '')
    company = str(item.get('company') or '')
    if (item.get('direction') != 'Positiv' or not valid(score)
            or item.get('article_status') != 'ok' or not body
            or not re.search(ACQUIRE, title, re.I) or not re.search(PROPERTY, title, re.I)
            or not re.search(r'real estate|reit|fastighet', industry+' '+company, re.I)):
        return item
    event = re.split(r'För ytterligare information|For further information|Om bolaget|About the company', body, maxsplit=1, flags=re.I)[0][:3500]
    if re.search(EXCEPTION, title+' '+event, re.I):
        return item
    matches = list(re.finditer(PRICE+AMOUNT, title+' '+event, re.I))
    prices = set()
    for m in matches:
        currency, number, unit = m.groups()
        unit = unit.lower()
        if unit in ('million', 'billion') and not currency:
            continue
        prices.add(float(number.replace(',', '.')) * (1e9 if unit in ('miljarder kronor','bsek','billion sek','billion','mdkr') else 1e6))
    cap = profile.get('marketCap')
    if len(prices) != 1 or str(profile.get('currency') or '').upper() != 'SEK' or not valid(cap):
        return item
    price = prices.pop()
    if not valid(price):
        return item
    ratio = 100*price/cap
    if ratio >= 3:
        return item
    # Purchase consideration is a capital deployment, not sales or profit.
    adjusted = min(score, 49)
    note = ('Rutinmässigt fastighetsförvärv: köpeskillingen är en investering, inte orderingång. '
            f'Priset motsvarar {ratio:.2f} % av börsvärdet (storleksproxy, inte resultatpåverkan). '
            'Finansiering, driftnetto och tidpunkt för full effekt behöver bedömas separat.')
    item['sector_v46'] = dict(version=VERSION, previous_score=score, adjusted_score=adjusted,
                             purchase_sek=price, market_cap_pct=round(ratio, 3), reason=note)
    if adjusted < score:
        parts = dict(item.get('score_components') or {})
        parts['4.6: rutinmässig kapitalinvestering'] = adjusted-score
        item.update(news_score=adjusted, analysis_signal='AVVAKTA', importance='Låg',
                    news_type='Fastighetsförvärv', potential_label='Begränsad kortsiktig kurstrigger',
                    economic_case=note, score_components=parts)
    return item

def apply_sector_v46(items):
    for item in items:
        property_adjustment(item)
