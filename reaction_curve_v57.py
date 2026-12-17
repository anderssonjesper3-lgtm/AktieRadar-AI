"""App-only schematic of the 5.7 historical reaction estimates."""
from datetime import datetime,time
from html import escape
from reaction_v57 import stamp,num,TZ

def curve_data(model):
    """Three separate historical summaries, not a jointly fitted price path."""
    t=model.get('total') or {}
    peak,close,minute=(t.get(k) for k in ('potential','expected_close','peak_minutes'))
    start=stamp(model.get('anchor'))
    sign={'Positiv':1,'Negativ':-1}.get(model.get('direction'))
    if not start or not sign or not all(num(x) for x in (peak,close,minute)):
        return None
    length=(datetime.combine(start.date(),time(17,30),TZ)-start).total_seconds()/60
    if length<=0 or minute<0 or minute>length or sign*peak<=0 or sign*close>sign*peak:
        return None
    speed='Snabb reaktion' if minute<30 else 'Gradvis reaktion' if minute<120 else 'Sen reaktion'
    shape=('Återgång eller vändning' if sign*close<=0 else
           'Tydlig rekyl' if sign*close<abs(peak)*.5 else
           'Mer uthållig rörelse')
    risk=t.get('adverse_p90')
    risk=risk if num(risk) and sign*risk<0 else None
    return dict(peak=peak,close=close,minute=minute,length=length,risk=risk,high_risk=bool(model.get('risk_reference')),
                pre=model.get('phase')=='pre',profile=speed+' · '+shape,
                sign=sign)

def curve_html(model):
    d=curve_data(model)
    if not d:
        return '<div class="radar-small">Reaktionskurva: hög risk och otillräckliga hållpunkter för en ärlig kurva.</div>' if model.get('risk_reference') else ''
    peak,close,minute,length=(d[k] for k in ('peak','close','minute','length'))
    color='#4ADE80' if d['sign']==1 else '#FB7185'
    # Actual elapsed time on horizontal axis; first-minute peak has a small
    # visual separation from the pre-release reference. No pre-open trading path.
    x0,x1,x2=20,38+264*minute/length,302
    if minute==length:
        x1=x2
    risk=d['risk']
    low,high=min(0,peak,close,risk or 0),max(0,peak,close,risk or 0)
    span=max(high-low,0.01)
    def y(value):return 12+78*(high-value)/span
    y0,y1,y2=y(0),y(peak),y(close)
    # Dashed connecting segments are only a schematic guide.
    def fmt(x):return f'{x:+.1f}'.replace('.',',')+' %'
    start='Föreg. stängning' if d['pre'] else 'Före nyheten'
    peak_label='Topp: första stapeln' if minute==0 else f'Topp ca {minute:g} min'
    ref='föregående stängning' if d['pre'] else 'kurs före nyheten'
    timing='Tiden räknas från öppning. Öppningsgapets storlek är inte en separat prognos.' if d['pre'] else 'Tid från nyhetsrelease (Nyhetsrelease = 0 min).'
    title=escape(d['profile'])
    description=escape(f'{d["profile"]}. Referens 0 %, extrempunkt {fmt(peak)}, stängning {fmt(close)}. Illustrativ, inte en minutprognos.')
    # Adverse historical percentile is a horizontal reference, not a second price forecast.
    risk_line=''
    risk_note=''
    if risk is not None:
        yr=y(risk)
        risk_line=(f'<rect x="20" y="{min(y0,yr):.2f}" width="282" height="{abs(yr-y0):.2f}" fill="#F59E0B" opacity="0.11"/>'
                   f'<path d="M20 {yr:.2f} H302" stroke="#F59E0B" stroke-width="1.5" stroke-dasharray="4 4" fill="none"/>')
        risk_note=f'<div class="radar-small" style="color:#FBBF24">╌ Historisk motrörelse (90:e percentil): <strong>{escape(fmt(risk))}</strong> · inte en kursgräns.</div>'
    warning=''
    if d['high_risk']:
        atr=model.get('risk_atr_pct')
        atr_note=f' Bolagets ATR14: {atr:.1f} % av kursen (normal historisk dagsrörelse, ej nedsidesprognos).'.replace('.',',',1) if num(atr) and atr>=0 else ''
        warning=('<div class="radar-small" style="color:#FBBF24"><strong>Hög risk – endast historisk referens.</strong> '
                 'Jämförelserna är inte riskkalibrerade. Spread, likviditet och större motrörelser kan ge högre förluster.'
                 +escape(atr_note)+'</div>')
    svg=(f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 322 108" role="img" aria-label="{description}">'
         +risk_line+f'<path d="M20 {y0:.2f} H302" stroke="#64748B" stroke-width="1" stroke-dasharray="3 4" fill="none"/>'
         f'<path d="M{x0} {y0:.2f} L{x1:.2f} {y1:.2f} L{x2} {y2:.2f}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="5 3"/>'
         f'<circle cx="{x0}" cy="{y0:.2f}" r="3" fill="#B9C9DB"/>'
         f'<circle cx="{x1:.2f}" cy="{y1:.2f}" r="4" fill="{color}"/>'
         f'<circle cx="{x2}" cy="{y2:.2f}" r="4" fill="{color}"/>'
         '</svg>')
    labels=[(start,'0 % referens'),(peak_label,fmt(peak)),('Stängning',fmt(close))]
    columns=''.join(f'<div style="min-width:0"><div class="radar-label">{escape(label)}</div><strong style="font-size:15px;color:#F1F5F9">{escape(value)}</strong></div>' for label,value in labels)
    return (f'<div style="background:#17263B;border-radius:12px;padding:12px;margin:12px 0">'
            '<div class="radar-label">Illustrativ reaktionskurva</div>'
            f'<div style="font-size:15px;font-weight:700;color:{color};margin:4px 0">{title}</div>'
            +warning+svg+risk_note+f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px">{columns}</div>'
            f'<div class="radar-small">Från {ref}. Historiska hållpunkter, ej minutprognos eller verklig kurs. {timing}</div></div>')

def native_curve_payload(model):
    """Reuse the same tested schematic as a Streamlit image, with visible labels."""
    d=curve_data(model)
    if not d:
        return None
    # The SVG is generated by our own renderer; no input HTML or remote image.
    html=curve_html(model)
    before,sep,rest=html.partition('<svg ')
    svg,close,after=rest.partition('</svg>')
    if not sep or not close:
        return None
    svg=('<svg '+svg+close).replace('width="100%"','width="644" height="216"',1)
    def pct(x):
        return f'{x:+.1f}'.replace('.',',')+' %'
    start='Föregående stängning' if d['pre'] else 'Före nyheten'
    peak='Första stapeln' if d['minute']==0 else f'ca {d["minute"]:g} min'
    labels=f'{start}: 0 % · Topp {peak}: {pct(d["peak"])} · Stängning: {pct(d["close"])}'
    risk=f'Orange linje: historisk motrörelse (90:e percentil) {pct(d["risk"])} – inte en kursgräns.' if d['risk'] is not None else 'Ingen separat motrörelsenivå kan ritas.'
    warning=''
    if d['high_risk']:
        warning='Hög risk – endast historisk referens. Små jämförelseurval är inte riskkalibrerade; större förluster är möjliga.'
        atr=model.get('risk_atr_pct')
        if num(atr) and atr>=0:
            warning+=' ATR14: '+f'{atr:.1f}'.replace('.',',')+' % (historisk dagsrörelse, inte nedsidesprognos).'
    when='Tid från öppning.' if d['pre'] else 'Tid från nyhetsrelease.'
    return dict(svg=svg,title=d['profile'],labels=labels,risk=risk,warning=warning,
                caption=when+' Illustrativ historisk profil, ej minutprognos eller verklig kurs.')

def render_reaction_curve(item,now=None,*,model=None,ui=None):
    """Dedicated Streamlit image element; no dependence on inline SVG in Markdown."""
    if ui is None:
        import streamlit as ui
    from datetime import timezone
    from reaction_v57 import view
    if model is None:
        model=view(item,now or datetime.now(timezone.utc))
    ui.markdown('**Illustrativ reaktionskurva · '+escape(str(item.get('company') or 'nyheten'))+'**')
    payload=native_curve_payload(model)
    if payload is None:
        reason='Historiska hållpunkter går inte att rita som en jämförbar profil inom handelssessionen.' if model.get('total') else str(model.get('status') or 'Otillräckliga historiska hållpunkter.')
        ui.caption('Kurva saknas: '+reason)
        return False
    ui.caption(payload['title'])
    if payload['warning']:
        ui.caption(payload['warning'])
    try:
        # Supported in Streamlit >=1.32, including mobile clients.
        ui.image(payload['svg'],use_container_width=True)
    except Exception:
        # Preserve readable values and try the old renderer if a client rejects images.
        ui.markdown(curve_html(model),unsafe_allow_html=True)
        ui.caption('Bildvisningen föll tillbaka till HTML.')
    ui.caption(payload['labels'])
    ui.caption(payload['risk'])
    ui.caption(payload['caption'])
    return True
