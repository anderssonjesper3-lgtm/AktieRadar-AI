"""Private, per-session quote checks. No writes to the scanner or alert history."""
import re
from html import escape
from news_presentation import number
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


def reference(row, at):
    """Use a recorded pre-publication close, never a later trade as the anchor."""
    item = row['item']
    published = stamp(item.get('published'))
    if item.get('publication_precision') != 'exact' or not published or published > at:
        return None
    observations = (row.get('entry') or {}).get('observations') or {}
    for obs in sorted(observations.values(), key=lambda o: o.get('checked_at') or ''):
        checked = stamp(obs.get('checked_at'))
        base = obs.get('baseline_close')
        if (obs.get('status') == 'OK' and obs.get('baseline_type') == 'publication'
                and checked and published <= checked <= at and number(base) and base > 0):
            return round(base, 6 if base < 1 else 4)
    return None


def result_html(row, history, now):
    at, q, result = history[-1]
    item = row['item']
    view = row['sends'][0][1].get('view') or {}
    reason = pause(item, view)
    stale = not timedelta(0) <= now-at < timedelta(minutes=3)
    spread = sv_number(q['spread'], 3 if 0 < q['spread'] < .01 else 2)
    stats = [('Spread', spread+' %')]
    lines = ['Köp '+price(q['bid'])+' · Sälj '+price(q['ask'])]
    lines.append('Spread i kronor '+price(q['ask']-q['bid']))
    if q['last'] is not None:
        lines.append('Senaste avslut '+price(q['last']))
    from zone_ui_v63 import zone_for
    from zone_v63 import bind, compare, window, zone_line
    z=zone_for(row)
    if z.get('wait') and not z.get('ref') and q.get('manual_ref'):
        z=bind(z,q['manual_ref'])
    delayed=((view.get('zone63') or {}).get('quote_before') or {}).get('ref')
    ref = z.get('ref') or delayed or reference(row, at)
    if ref and not blocked(item):
        value, label = q['last'], 'Senaste avslut'
        if value is None:
            value, label = (q['bid'], 'Köpbud') if view.get('side')=='BEAR' else (q['ask'], 'Säljkurs')
        diff = 100*(value/ref-1)
        stats.append((label+' mot referens', f'{diff:+.2f} %'.replace('.',',')))
        lines.append('Referens före nyheten '+price(ref))
    if len(history) == 2 and history[0][0].date() == at.date():
        prev_at, prev, _ = history[0]
        def delta(k):
            d = round(q[k]-prev[k], 6)
            return ('+' if d > 0 else '')+price(d)
        lines.append('Sedan '+prev_at.strftime('%H:%M:%S')+' · Köp '+delta('bid')+' · Sälj '+delta('ask'))
    if stale:
        note = 'Äldre inmatning. Ange nya priser för en aktuell beräkning.'
    elif reason:
        note = reason
    elif not session(now):
        note = 'Utanför handelstid · ingen entrébedömning'
        if z.get('high') and now<stamp(z['begin']):
            note='Testzon '+zone_line(z)+' · '+window(z)+' · inför öppning'
    elif z.get('high'):
        comparison=compare(z,q['ask'],now)
        if comparison and compare(z,q['ask'],at):
            status, remaining=comparison
            stats=[('Säljkurs',price(q['ask'])),('Till mål',pct(remaining)),('Spread',spread+' %')]
            lines=['Testzon '+zone_line(z)+' · Mål '+price(z['target']),
                   'Referens '+price(ref)+(' · manuellt angiven' if q.get('manual_ref') else '')]
            note=status+' · '+window(z)
            if remaining<=q['spread']:note+=' · marginal högst spreaden'
            elif q['spread']>z['cost']:note+=' · spread över kostnadsantagandet'
        else:
            note='Zonen har stängt' if now>=stamp(z['end']) else 'Zonens tid · '+window(z)+' · '+zone_line(z)
    elif z:
        note='Ingen entrézon · '+z.get('reason','Underlag saknas')
        if result.get('current') is not None:
            stats.extend([('Entrépoäng',str(result['current'])+'/100'),
                          ('Kvar till modellmål',pct(result['remaining']))])
    elif result.get('current') is None:
        note = result['status']
        if note.startswith('Ingen fryst entréprognos'):
            note = 'Första notisen saknade entréprognos. Därför kan vi inte räkna ut entrépoäng eller kvarvarande potential.'
    else:
        stats.extend([('Manuell entré', str(result['current'])+'/100'),
                      ('Kvar till modellnivån', pct(result['remaining']))])
        label = 'Säljkurs' if view['side']=='BULL' else 'Köpkurs'
        lines.append(label+' '+price(result['price'])+' · Modellnivå '+price(round(result['target'],6)))
        note = 'Före courtage · ingen bekräftad vändning'
    title = ('Tidigare kurs' if stale else 'Manuell kurs')+' · '+item.get('company','')+' · '+at.strftime('%H:%M:%S')
    tiles = ''.join(f'<div class="manual-stat">{escape(k)}<strong>{escape(v)}</strong></div>' for k,v in stats)
    return (f'<section class="manual-result" aria-live="polite"><div class="manual-title">{escape(title)}</div>'
            f'<div class="manual-stats">{tiles}</div>'+''.join('<div>'+escape(line)+'</div>' for line in lines)
            +f'<div class="manual-note">{escape(note)}</div></section>')


def render_manual(row, now):
    import streamlit as st
    item = row['item']
    now = stamp(now)
    identity = item.get('event_key') or item.get('id') or item.get('title')
    key = f"manual62_{identity}_{row['first_sent'].isoformat()}"
    from day_ui_v65 import render
    v=row['sends'][0][1].get('view') or {}
    day=bool(v.get('radar64') and v.get('side')=='BULL')
    with st.expander('Manuell kurs · ' + item.get('company', 'Avanza')):
        history = st.session_state.get(key, [])
        with st.form(key + '_form', clear_on_submit=True):
            left, right = st.columns(2)
            bid = left.text_input('Köp (valfritt)' if day else 'Köp (kr)', placeholder='76,30', key=key+'_bid', max_chars=22)
            ask = right.text_input('Sälj (kr)', placeholder='76,40', key=key+'_ask', max_chars=22)
            last = st.text_input('Senaste avslut (valfritt)', key=key+'_last', max_chars=22)
            from zone_ui_v63 import zone_for
            z=zone_for(row)
            extra=''
            if (z.get('wait') and not z.get('ref') and stamp(z['end'])>now) or (day and not (z.get('ref') or (z.get('quote_before') or {}).get('ref') or reference(row,now))):
                saved=history[-1][1].get('manual_ref') if history else None
                extra=st.text_input('Kurs precis före nyheten (kr)',key=key+'_ref',max_chars=22,
                                    placeholder='Behåll '+price(saved) if saved else 'Ange tidigare kurs',
                                    help='Endast en verifierad tidigare kurs. Vid förhandsnyhet används föregående stängning.')
            submitted = st.form_submit_button('Beräkna')
        if submitted:
            try:
                if day and not bid.strip():
                    q=dict(ask=parse_price(ask),spread=None,last=parse_price(last) if last.strip() else None)
                else:q = quote(bid, ask, last)
                if extra.strip():q["manual_ref"]=parse_price(extra)
                elif history and (day or z.get('wait')) and not z.get('ref'):
                    q['manual_ref']=history[-1][1].get('manual_ref')
            except ValueError as exc:
                st.warning(str(exc))
                render(row,[],now)
                return
            from entry_view_v61 import quotes
            result = {} if day or z.get('wait') or (z and not z.get('ticker')) else check(row, q, now, quotes)
            history = (history + [(now, q, result)])[-2:]
            st.session_state[key] = history
        if not history:
            st.caption('Ange säljkurs från Avanza. Den används i tre minuter. Köpbud ger även spread.' if day else 'Fyll i bästa köp och sälj från Avanza. Bara i din session.')
    if day:
        render(row,history,now)
    if not history:return
    if day and history[-1][1].get('spread') is not None and 0<=now-history[-1][0]<timedelta(minutes=3):
        q=history[-1][1]
        st.caption('Manuell spread '+sv_number(q['spread'])+' % · '+history[-1][0].strftime('%H:%M:%S'))
    elif not day:
        st.markdown(result_html(row, history, now), unsafe_allow_html=True)
    st.button('Rensa resultat', key=key+'_reset', on_click=st.session_state.pop, args=(key, None))
