"""Release gates on throwaway rooms only."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys

from test_objectives import RoomCase


class Adoption(RoomCase):
    def test_refresh(self):
        path = self.base / "guide.txt"
        manifest = self.base / "sources.json"
        manifest.write_text('{"ferry":"guide.txt"}')
        path.write_text("Meet Friday")
        self.act("ingest", "ferry", path)
        hit = self.act("recall", "Friday")[0]
        self.act("pin", "date", hit["passage"], "Friday", "--purpose", "decision")
        path.write_text("Meet Saturday")
        token = self.act("refresh-plan", manifest)["plan"]
        with self.assertRaises(ValueError):
            self.act("refresh", manifest, "--apply", token, who="other")
        path.write_text("Meet Sunday")
        with self.assertRaises(ValueError):
            self.act("refresh", manifest, "--apply", token)
        self.assertEqual(len(self.act("recall", "Friday")), 1)
        token = self.act("refresh-plan", manifest)["plan"]
        self.assertEqual(self.act("refresh", manifest, "--apply", token)["review_pins"], ["date"])
        self.assertEqual(self.act("refresh-plan", manifest)["changes"], [])
        self.assertFalse(self.act("recall", "Friday"))
        self.assertTrue(self.act("recall", "Sunday"))
        manifest.write_text('{"ferry":"../guide.txt"}')
        with self.assertRaises(ValueError):
            self.act("refresh-plan", manifest)

    def test_hybrid(self):
        path = self.base / "file"
        path.write_text("car\nvehicle")
        first = self.act("ingest", "list", path)
        snap = self.act("corpus")
        a, b = [str(row["passage"]) for row in snap["passages"]]
        vec = dict(corpus=snap["corpus"], query="car", model="toy", vector=[1,0],
                   passages={a:[1,1], b:[1,0]})

        def query(**kwargs):
            path.write_text(json.dumps(dict(vec, **kwargs)))
            return self.act("hybrid", "car", "--vectors", path)["hits"]

        self.assertEqual([h["body"] for h in query()], ["car", "vehicle"])
        for value in [dict(query="bus"),dict(vector=[0,0]),dict(vector=[1]),dict(passages={}),
                      dict(vector=[float("nan"),1])]:
            with self.assertRaises(ValueError):
                query(**value)
        path.write_text("train")
        self.act("ingest", "list", path, "--replaces", first["sha"])
        with self.assertRaises(ValueError):
            query()

    def crash(self, hook):
        script = ("import os,sys;sys.path.insert(0,sys.argv[1]);import aw;"
                  "aw." + hook + "=lambda *a,**k:os._exit(73);"
                  "aw.run(aw.SOURCE.parent,['--actor','op','add','Test','--key','once'])")
        result = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(self.room)], timeout=40)
        self.assertEqual(result.returncode, 73)

    def test_interruption(self):
        self.crash("storage.capacity")
        self.assertFalse(self.act("resume")["tasks"])
        self.crash("engine.checkpoint")
        self.assertEqual(len(self.act("resume")["tasks"]), 1)
        self.assertFalse(self.act("recovery-status")["covered"])
        self.assertTrue(self.act("repair-point")["covered"])
        self.assertEqual(self.act("add", "Test", "--key", "once")["task"], 1)
        self.assertEqual(len(self.act("resume")["tasks"]), 1)
        self.restore()

    def test_concurrent(self):
        def submit(i):
            return self.act("add", "Job " + str(i%6), "--key", "job"+str(i%6))["task"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(submit, range(18)))
        self.assertEqual(ids[:6]*3, ids)
        self.assertEqual(len(set(ids)), 6)
        self.assertTrue(self.act("recovery-status")["covered"])
        self.assertEqual(self.act("capacity")["limit"], 1024**3)
        self.restore()
        self.assertEqual(len(self.act("resume")["tasks"]), 6)
