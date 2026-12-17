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
    return dict(peak=peak,close=close,minute=minute,length=length,
                pre=model.get('phase')=='pre',profile=speed+' · '+shape,
                sign=sign)

def curve_html(model):
    d=curve_data(model)
    if not d:
        return ''
    peak,close,minute,length=(d[k] for k in ('peak','close','minute','length'))
    color='#4ADE80' if d['sign']==1 else '#FB7185'
    # Actual elapsed time on horizontal axis; first-minute peak has a small
    # visual separation from the pre-release reference. No pre-open trading path.
    x0,x1,x2=20,38+264*minute/length,302
    if minute==length:
        x1=x2
    low,high=min(0,peak,close),max(0,peak,close)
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
    svg=(f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 322 108" role="img" aria-label="{description}">'
         f'<path d="M20 {y0:.2f} H302" stroke="#64748B" stroke-width="1" stroke-dasharray="3 4" fill="none"/>'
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
            +svg+f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px">{columns}</div>'
            f'<div class="radar-small">Från {ref}. Historiska hållpunkter, ej minutprognos eller verklig kurs. {timing}</div></div>')
