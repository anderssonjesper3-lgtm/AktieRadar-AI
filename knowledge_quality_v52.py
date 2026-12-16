"""Independent 5.2 quality gate. Never enables live forecasts."""
import json
from datetime import datetime,timezone
from collections import Counter
from knowledge_bank_v52 import read,write
from evaluation_journal import stamp,number
HORIZONS=('60m','1d','3d','5d','10d','20d')
def audit(bank):
    rows=[r for r in bank['records'].values() if not r.get('duplicate')]
    errors=[]; horizons={}
    for h in HORIZONS:
        eligible=[]; complete=0
        for r in rows:
            o=r.get('outcomes',{}).get(h)
            if not o:continue
            complete+=1
            if h=='60m':
                at=stamp(o.get('entry_at')); end=stamp(o.get('end'))
                good=at and end and stamp(r['at']) and stamp(r['at'])<at<end and number(o.get('favorable_pct')) and number(o.get('adverse_pct')) and o['favorable_pct']>=0>=o['adverse_pct']
            else:
                at=stamp(r['at']); available=stamp(o.get('available_at'))
                good=at and available and at<available and o.get('entry_date','')<=o.get('end_date','') and number(o.get('max_up_pct')) and number(o.get('max_down_pct')) and number(o.get('close_pct')) and o['max_up_pct']>=max(0,o['close_pct'])-1e-8 and o['max_down_pct']<=min(0,o['close_pct'])+1e-8
            if not good:errors.append({'id':r['id'],'horizon':h,'reason':'invalid chronology or outcome'});continue
            f=r.get('features') or {}
            if r.get('feature_status')=='observed_first_scan' and f.get('direction') in ('Positiv','Negativ') and number(f.get('score')):
                eligible.append(r)
        days={str(r['at'])[:10] for r in eligible}
        companies={r.get('company') for r in eligible}
        independent={(r.get('company'),str(r['at'])[:10]) for r in eligible}
        # Research entry threshold only. Actual validation is step 5.3.
        horizons[h]=dict(complete=complete,eligible=len(eligible),independent_company_days=len(independent),days=len(days),companies=len(companies),directions=dict(Counter(r['features']['direction'] for r in eligible)),research_ready=len(independent)>=120 and len(days)>=30 and len(companies)>=10)
    cov=bank['coverage']; ratio=cov['price_symbols']/max(1,cov['universe'])
    return dict(version='5.2',generated_at=datetime.now(timezone.utc).isoformat(),bank_generated_at=bank.get('generated_at'),price_coverage=ratio,coverage=cov,errors=errors,horizons=horizons,integrity_pass=not errors,all_horizons_research_ready=not errors and all(x['research_ready'] for x in horizons.values()),coverage_goal_met=ratio>=.95,news_goal_met=cov['news']>=5000,live_forecast_authorized=False)
def main():
    report=audit(read('knowledge_bank_v52.json',{}))
    write('knowledge_quality_v52.json',report)
    print(json.dumps(report,ensure_ascii=False))
    if not report['integrity_pass']:raise SystemExit('Knowledge bank integrity check failed')
if __name__=='__main__':main()

