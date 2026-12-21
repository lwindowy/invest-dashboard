from datetime import date,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import json

from demand_archive import pair
from demand_study import matched
import research_signals as rs
import research_receipts as receipts
import management_guidance as guidance
import exit_study as study

TODAY = date(2026,12,20)
ACC = '0001321655-26-000045'
OLD = '0001321655-25-000131'
ROW = dict(cik=1321655, acc=ACC, end='2026-09-30', growth=20)


class DemandTests(TestCase):
    def setUp(self):
        self.current = dict(accn=ACC, end=ROW['end'], filed='2026-11-02', val=120, form='10-Q')
        self.old = dict(accn=OLD, end='2025-09-30', filed='2025-11-03', val=80, form='10-Q')

    def extract(self,*rows):
        return rs.read_live({rs.TAGS[1]: {'units':{'USD': list(rows)}}},ROW,TODAY)

    def test_match_and_limits(self):
        values=self.extract(self.old,self.current)
        result=rs.demand(ROW,values,TODAY)
        self.assertEqual((result['rate'],result['gap']),(50,30))
        for other in (dict(ROW,cik=0),dict(ROW,end='2026-08-31')):
            self.assertIsNone(rs.demand(other,values,TODAY))
        self.assertIsNone(rs.demand(ROW,values,TODAY+timedelta(days=150)))
        self.assertIsNone(rs.demand(ROW,values[:-1]+[0],TODAY))

    def test_ambiguity_and_future_filing(self):
        self.assertIsNone(self.extract(self.old,self.current,dict(self.current,val=400)))
        self.assertIsNone(self.extract(self.old,dict(self.current,filed='2026-12-21')))
        self.assertIsNone(self.extract(self.old,dict(self.current,accn=OLD)))
        self.assertIsNone(self.extract(self.old,dict(self.current,start='2026-07-01')))

    def test_archive_pair_does_not_mix_tags_or_duplicate_comparatives(self):
        a=(1,OLD,date(2025,11,3),date(2025,9,30),'us-gaap_DeferredRevenueCurrent',30)
        b=(1,ACC,date(2026,11,2),date(2026,9,30),a[4],40)
        self.assertEqual(pair([a,b])[ACC][-1],30)
        self.assertFalse(pair([a,a,b]))
        self.assertFalse(pair([a,(*b[:4],'us-gaap_ContractWithCustomerLiabilityCurrent',40)]))

    def test_outcome_missing_does_not_change_control_choice(self):
        def obs(cik,gap,rate,result):
            return (cik,'7372',2023,gap,result,TODAY,rate,TODAY)
        result=matched([obs(1,5,20,7),obs(2,-1,21,None),obs(3,-4,24,1)])
        self.assertEqual((result['total'],result['n']),(1,0))
        self.assertEqual(matched([obs(1,1,20,4),obs(1,0,21,1)])['total'],0)
        self.assertEqual(matched([obs(1,1,20,4),obs(2,0,26,1)])['total'],0)


class OutlookTests(TestCase):
    def test_inclusive_bounds_missing_and_original(self):
        guides={'1321655':[['2026-08-01',ROW['end'],10,20],['2026-08-10',ROW['end'],15,25],
                          ['2026-11-02','2026-12-31',26,30]]}
        def check(actual):
            q=dict(end=ROW['end'],revenue=actual)
            return rs.execution(ROW,dict(cik=ROW['cik'],currency='USD',quarterly=[q]),TODAY,guides)
        self.assertEqual([v['state'] for v in check(10e6)],['inside','pending'])
        self.assertEqual(check(20e6)[0]['state'],'inside')
        self.assertEqual(check(21e6)[0]['state'],'above')
        self.assertEqual(check(0)[0]['state'],'below')
        self.assertEqual(check(None)[0]['state'],'unknown')
        self.assertFalse(check(20e6)[0]['linked'])

    def test_revenue_only(self):
        def parse(body):
            url='https://www.sec.gov/Archives/edgar/data/1321655/000132165526000045/guide.htm'
            return guidance.extract('PLTR',1321655,'2026-11-02',url,'For Q4 2026, we expect: • '+body)
        self.assertEqual(parse('Revenue of between $2.649 - $2.653 billion.')[0][1][2:4],[2649,2653])
        self.assertFalse(parse('Commercial revenue of between $2.649 - $2.653 billion.'))
        self.assertFalse(parse('Revenue of $1 billion. Operating income between $1 and $2 million.'))

    @patch('research_receipts.sec.stopped',return_value=False)
    @patch('research_receipts.sec.recent')
    @patch('research_receipts.sec.get')
    def test_only_exact_exhibit_and_date_once_per_day(self,get,recent,stopped):
        day='2022-05-25'
        recent.return_value=[dict(form='8-K',items='2.02',reportDate=day,filingDate=day,accessionNumber=ACC)]
        get.side_effect=[SimpleNamespace(text='<tr><td>1</td><td>x</td><td>guide.htm</td><td>EX-99.1</td></tr>'),
                         SimpleNamespace(text='NVIDIA’s outlook for the second quarter of fiscal 2023 is as follows: '
                                              '• Revenue is expected to be $8.1 billion, plus or minus 2%.')]
        old=receipts.refresh({},TODAY)
        self.assertTrue(any(r.get('url','').endswith('/guide.htm') for r in old.values()))
        self.assertEqual(receipts.refresh(old,TODAY),old)
        self.assertEqual(get.call_count,2)
        self.assertEqual(recent.call_count,1)
        get.side_effect=[SimpleNamespace(text='<tr><td>1</td><td>x</td><td>guide.htm</td><td>EX-99.1</td></tr>'),
                         SimpleNamespace(text='NVIDIA’s outlook for the third quarter of fiscal 2023 is as follows: '
                                              '• Revenue is expected to be $8.1 billion, plus or minus 2%.')]
        self.assertFalse(any(r.get('url') for r in receipts.refresh({},TODAY).values()))

    def test_wrong_issuer_receipt_not_promoted(self):
        k='1321655/2023-02-13/2023-03-31/503/507'
        receipt=dict(day='2026-10-10',url='https://www.sec.gov/Archives/edgar/data/99/000132165526000045/z.htm')
        company=dict(cik=ROW['cik'],currency='USD')
        self.assertFalse(rs.execution(ROW,company,TODAY,receipts={k:receipt})[0]['linked'])
        receipt['url']=receipt['url'].replace('/99/','/1321655/')
        self.assertFalse(rs.execution(ROW,company,TODAY,receipts={k:receipt})[0]['linked'])
        receipt['periodChecked']=True
        self.assertTrue(rs.execution(ROW,company,TODAY,receipts={k:receipt})[0]['linked'])


class ExitStudyTests(TestCase):
    def setUp(self):
        self.start=date(2023,6,9)
        self.end=self.start+timedelta(weeks=156)
        self.prices={day:{'ABC':20} for day in study.monthly_dates(self.start)}
        self.prices[self.end]={}
        self.item=dict(t='ABC',cik=1,clue=None,row=dict(acc=OLD,signal='scale',sic='7372',clear=8))

    def result(self,amount=0,cik=1,day='2024-02-01'):
        terms=study.exits([['ABC',cik,day,amount,'buyer' if amount else '기존 보통주 소각']])
        return study.outcome(self.item,self.start,self.prices,{}, {},terms)

    def test_delisting_and_cash(self):
        self.assertEqual(self.result()['gain'],-100)
        self.assertEqual(self.result(25)['gain'],25)
        self.assertNotIn('gain',self.result(cik=2))
        self.assertNotIn('gain',self.result(day='2026-06-06'))
        self.prices[self.end]['ABC']=100
        self.assertEqual(self.result()['status'],'conflict')

    def test_monthly_discontinuities_are_not_gains(self):
        points = study.monthly_dates(self.start)
        self.assertEqual(len(points),37)
        self.prices[points[1]]['ABC']=10
        self.assertEqual(self.result(25)['drawdown'],-50)
        self.prices[points[1]]['ABC']=100
        self.assertEqual(self.result(25)['status'],'jump')
        self.prices[points[1]]={}
        self.assertEqual(self.result(25)['status'],'interrupted')
        self.assertEqual(self.result()['drawdown'],-100)

    def test_bounds_include_unknowns(self):
        v=study.summarize([self.result(25),self.result(),self.result(cik=9)],10)
        self.assertEqual((v['known'],v['total'],v['low'],v['high']),(2,3,33.33,66.67))
        self.assertIsNone(v['survivors'])

    def test_reproduce_disclosed_statistics(self):
        data=json.loads((Path(study.__file__).with_suffix('.json')).read_text())
        for p in data['periods']:
            rows=p['rows']
            self.assertEqual(len(rows),len({x['cik'] for x in rows}))
            self.assertEqual(p['stats'][0],study.summarize(rows,p['spy']))
            self.assertEqual(p['stats'][1],study.summarize([r for r in rows if r['signal']],p['spy']))
            self.assertEqual(len(rows),p['stats'][0]['known']+sum(p['missing'].values()))
            for r in rows:
                if r['status']=='close':
                    self.assertEqual(len(r['chain']),3)
                if 'gain' in r:
                    self.assertAlmostEqual(r['gain'],100*(r['final']/r['entry']-1),places=3)
