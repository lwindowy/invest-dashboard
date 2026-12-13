import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from research_digest import run, valid


class Research(unittest.TestCase):
    def test_notes(self):
        day="2026-12-13"
        c=dict(ticker="ABC",url="https://www.sec.gov/Archives/edgar/data/1/2/a.htm",fact="공시",question="확인")
        note=dict(date=day,sector="산업",title="제목",thesis="가설",counter="반론",next="점검",cases=[c])
        self.assertTrue(valid(note,day,["산업"]))
        for bad in [dict(note,date="2026-12-12"),dict(note,cases=[dict(c,url="https://example.org")]),
                    dict(note,cases=[c]*4),dict(note,title="<script>"),dict(note,private="x")]:
            self.assertFalse(valid(bad,day,["산업"]))
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            sub=folder/"sector-notes"
            sub.mkdir()
            (sub/(day+".json")).write_text(json.dumps(note))
            (sub/"2026-12-12.json").write_text("{")
            path=folder/"dashboard.json"
            path.write_text(json.dumps(dict(generated_at=day,sectors=[dict(name="산업")],watchlist=["private"])))
            run(folder,folder,dt.date.fromisoformat(day))
            self.assertEqual(json.loads(path.read_text())["sectorNotes"],[note])
            self.assertNotIn("private",(folder/"research_queue.json").read_text())
