"""Private, per-session quote checks. No writes to the scanner or alert history."""
import re
from datetime import timedelta
from entry_v61 import stamp, session, snapshot, reprice
from guard_v62 import blocked
from news_presentation import sv_number, price, pct


def parse_price(raw):
    value = raw.strip().replace('\u00a0', ' ').replace('\u202f', ' ')
    if not re.fullmatch(r'(?:[0-9]{1,10}|[0-9]{1,3}(?: [0-9]{3}){1,2})(?:[,.][0-9]{1,6})?', value):
        raise ValueError('Ange pris i kronor, till exempel 76,30.')
    result = float(value.replace(' ', '').replace(',', '.'))
    if result <= 0:
        raise ValueError('Priserna måste vara större än noll.')
    return result


def quote(bid, ask, last=''):
    bid, ask = parse_price(bid), parse_price(ask)
    if bid > ask:
        raise ValueError('Köp är högre än sälj. Kontrollera ordningen i Avanza.')
    return dict(bid=bid, ask=ask, last=parse_price(last) if last.strip() else None,
                spread=200*(ask-bid)/(ask+bid))


def pause(item, view):
    if blocked(item):
        return 'Finansiering · tidigare köpsignal spärrad'
    for source in (item, view):
        risk = source.get('risk_v49') or {}
        if risk.get('forecast_hold') or risk.get('level') in ('Hög', 'Mycket hög'):
            return 'Hög risk · ingen entrébedömning'
    if (item.get('direction'), view.get('side')) not in (('Positiv', 'BULL'), ('Negativ', 'BEAR')):
        return 'Ingen entydig signalriktning'
    return ''


def check(row, q, at, fetch):
    item = row['item']
    view = row['sends'][0][1].get('view') or {}
    reason = pause(item, view)
    if reason:
        return dict(status=reason)
    f, a = snapshot(view)
    start = stamp(a.get('entry_at'))
    bars = []
    if (start and start.date() == at.date() and start <= at and session(at)
            and f.get('ticker') and a.get('model') and not a.get('hold')):
        try:
            bars = fetch(f['ticker'])
        except Exception:
            return dict(status='Referenskurs saknas')
    side = 'ask' if view['side'] == 'BULL' else 'bid'
    return reprice(view, bars, at, manual_price=q[side])


def render_manual(row, now):
    import streamlit as st
    item = row['item']
    now = stamp(now)
    identity = item.get('event_key') or item.get('id') or item.get('title')
    key = f"manual62_{identity}_{row['first_sent'].isoformat()}"
    with st.expander('Manuell kurs · ' + item.get('company', 'Avanza')):
        with st.form(key + '_form', clear_on_submit=True):
            left, right = st.columns(2)
            bid = left.text_input('Köp (kr)', placeholder='76,30', key=key+'_bid', max_chars=22)
            ask = right.text_input('Sälj (kr)', placeholder='76,40', key=key+'_ask', max_chars=22)
            last = st.text_input('Senaste avslut (valfritt)', key=key+'_last', max_chars=22)
            submitted = st.form_submit_button('Beräkna')
        history = st.session_state.get(key, [])
        if submitted:
            try:
                q = quote(bid, ask, last)
            except ValueError as exc:
                st.warning(str(exc))
                return
            from entry_view_v61 import quotes
            result = check(row, q, now, quotes)
            history = (history + [(now, q, result)])[-2:]
            st.session_state[key] = history
        if not history:
            st.caption('Fyll i bästa köp och sälj från Avanza. Bara i din session.')
            return
        at, q, result = history[-1]
        if st.button('Rensa', key=key+'_reset'):
            st.session_state.pop(key, None)
            return
        st.caption('Manuellt inmatat '+at.strftime('%H:%M:%S')+' · ingen livekoppling')
        st.write('Köp '+price(q['bid'])+' · Sälj '+price(q['ask']))
        spread = sv_number(q['spread'], 3 if 0 < q['spread'] < .01 else 2)
        st.write('Spread '+price(q['ask']-q['bid'])+' · '+spread+' %')
        if q['last'] is not None:
            st.caption('Senaste avslut '+price(q['last']))
        if len(history) == 2 and history[0][0].date() == at.date():
            prev_at, prev, _ = history[0]
            def delta(k):
                return price(round(q[k]-prev[k], 6)) if q[k]<=prev[k] else '+'+price(q[k]-prev[k])
            st.caption('Sedan '+prev_at.strftime('%H:%M:%S')+' · Köp '+delta('bid')+' · Sälj '+delta('ask'))
        if not timedelta(0) <= now-at < timedelta(minutes=3):
            st.warning('Äldre inmatning · ange nya priser')
            return
        view = row['sends'][0][1].get('view') or {}
        reason = pause(item, view)
        if reason or result.get('current') is None or not session(now):
            st.info(reason or ('Utanför handelstid' if not session(now) else result['status']))
            return
        label = 'Säljkurs' if view['side']=='BULL' else 'Köpkurs'
        st.write(f"Manuell entré {result['current']}/100 · Kvar {pct(result['remaining'])}")
        st.caption(label+' '+price(result['price'])+' · Modellnivå '+price(round(result['target'], 6)))
        st.caption('Referens '+result['base_at'].strftime('%H:%M')+' · '+price(round(result['base'], 6))+
                   ' · Före courtage. Ingen bekräftad vändning.')
