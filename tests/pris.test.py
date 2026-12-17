#!/usr/bin/env python3
"""
Tester at byggingen tar prisen på sekken fra appen (GET /api/oppsett), og bruker config.py når appen ikke svarer.
Bygger siden i midlertidige mapper (OUT_DIR) mot en falsk app på 127.0.0.1, så public/ og den ekte appen ikke røres.

    python3 tests/pris.test.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import apppris  # noqa: E402
import artikler_build as AB  # noqa: E402
import config as C  # noqa: E402

SVAR = {}  # det den falske appen svarer på /api/oppsett: (status, json)


class FalskApp(BaseHTTPRequestHandler):
    def do_GET(self):
        status, j = SVAR.get("oppsett", (404, {}))
        if self.path != "/api/oppsett":
            status, j = 404, {}
        body = json.dumps(j).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def oppsett(pris_ore, navn=None, utsolgt=False):
    return 200, {"varer": [{"id": 1, "navn": navn or C.APP_VARE, "pris_ore": pris_ore, "utsolgt": utsolgt}],
                 "levering": {"gebyr_ore": 49900, "tillegg": []}}


def ledig_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def bygg(app_url, out, ekstra=None):
    env = dict(os.environ, APP_URL=app_url, OUT_DIR=str(out))
    kode = ["build.py"] if ekstra is None else ["-c", ekstra]
    return subprocess.run([sys.executable] + kode, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)


def les(out, rel):
    return (Path(out) / rel).read_text(encoding="utf-8")


class Bygging(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FalskApp)
        cls.app = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_prisen_kommer_fra_appen(self):
        SVAR["oppsett"] = oppsett(12300)
        with tempfile.TemporaryDirectory() as out:
            r = bygg(self.app, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("123 kr (fra appen)", r.stdout)
            self.assertEqual(json.loads(les(out, "pris.json"))["pris"], 123)
            self.assertEqual(json.loads(les(out, "pris.json"))["kilde"], "app")
            forside = les(out, "index.html")
            self.assertIn("123 kr/sekk", forside)
            self.assertIn('"price": "123"', forside)            # JSON-LD Offer
            self.assertIn('"price": 123', forside)              # window.SITE (app.js)
            self.assertNotRegex(forside, r"\b89 kr")
            self.assertIn("Pris: 123 kr per sekk", les(out, "llms.txt"))
            self.assertIn("10 sekker = 1 230 kr", les(out, "llms.txt"))
            widget = les(out, "widget/vedkalkulator/index.html")
            self.assertIn("pris=123", widget)
            # Artiklene: våre priser og summer er regnet fra 123 kr, konkurrentenes står urørt.
            a = les(out, "artikler/bjorkeved-pris-follo/index.html")
            self.assertIn("Follo Bjørkeved (oss)</td><td>123 kr</td><td>499 kr</td><td><strong>1 729 kr</strong></td>"
                          "<td><strong>2 959 kr</strong></td>", a)
            self.assertIn("billigst totalt fra 9 sekker", a)    # 123n + 499 < 135n + 400 når n ≥ 9
            self.assertIn("Ved24 (Kolbotn/Oppegård)</td><td>89 kr", a)
            self.assertIn("Berger Gård, Nesodden</td><td>89 kr", a)
            self.assertIn("= <strong>3 439 kr</strong>", les(out, "artikler/ved-levert-til-leilighet/index.html"))
            g = les(out, "artikler/gammel-eller-ny-vedovn/index.html")
            self.assertIn("ca. 5 780 kr", g)                    # 47 × 123 = 5 781
            self.assertIn("ca. 8 610 kr", g)                    # 70 × 123
            self.assertIn("ca. 2 800 kr ekstra", g)             # 23 × 123 = 2 829
            v = les(out, "artikler/ved-eller-strom/index.html")
            self.assertIn("ca. 2,72 kr", v)                     # 123 / (14 × 4,3 × 0,75)
            self.assertIn("Pris per kWh (123 kr sekk)", v)
            self.assertIn("ca. 2,2–2,7 kr per kWh", les(out, "artikler/vedovn-ved-strombrudd/index.html"))
            self.assertIn("Vår pris er 123 kr per sekk", les(out, "artikler/nar-er-det-lurt-a-kjope-ved/index.html"))
            self.assertIn("Follo Bjørkeved,Follo,Bjørkeved 40 L,40,123.00,", les(out, "data/vedpriser-2026.csv"))
            # Ingen plassholder er glemt.
            for f in Path(out).rglob("*"):
                if f.suffix in (".html", ".txt", ".xml", ".csv"):
                    self.assertNotRegex(f.read_text(encoding="utf-8"), r"\{(pris|levering)", f.name)

    def test_utsolgt_i_appen(self):
        SVAR["oppsett"] = oppsett(10900, utsolgt=True)
        with tempfile.TemporaryDirectory() as out:
            r = bygg(self.app, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("UTSOLGT", r.stdout)
            self.assertIs(json.loads(les(out, "pris.json"))["utsolgt"], True)
            forside = les(out, "index.html")
            self.assertIn("schema.org/OutOfStock", forside)
            self.assertNotIn("schema.org/InStock", forside)
        SVAR["oppsett"] = oppsett(10900)
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(bygg(self.app, out).returncode, 0)
            self.assertIs(json.loads(les(out, "pris.json"))["utsolgt"], False)
            self.assertIn("schema.org/InStock", les(out, "index.html"))

    def test_appen_svarer_ikke_da_brukes_config(self):
        with tempfile.TemporaryDirectory() as out:
            r = bygg(f"http://127.0.0.1:{ledig_port()}", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Fikk ikke prisen fra appen", r.stderr)
            p = json.loads(les(out, "pris.json"))
            self.assertEqual((p["pris"], p["kilde"]), (C.PRODUCT["price"], "config"))
            self.assertIn(f"{C.PRODUCT['price']} kr/sekk", les(out, "index.html"))

    def test_ukjent_vare_eller_pris_0_da_brukes_config(self):
        for svar in (oppsett(12300, navn="Noe annet"), oppsett(0), oppsett(None), (500, {"feil": ["nede"]})):
            SVAR["oppsett"] = svar
            with tempfile.TemporaryDirectory() as out:
                r = bygg(self.app, out)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(les(out, "pris.json"))["pris"], C.PRODUCT["price"], svar)

    def test_stopper_heller_enn_aa_publisere_0(self):
        with tempfile.TemporaryDirectory() as out:
            r = bygg(f"http://127.0.0.1:{ledig_port()}", out,
                     "import config; config.PRODUCT['price'] = 0; import runpy; runpy.run_path('build.py', run_name='__main__')")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Stopper byggingen", r.stderr)
            self.assertFalse((Path(out) / "index.html").exists())

    def test_endret_sammenligner_med_publisert_pris(self):
        SVAR["oppsett"] = oppsett(10900)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "pris.json"
            env = dict(os.environ, APP_URL=self.app)
            sjekk = lambda: subprocess.run([sys.executable, "apppris.py", "--endret", str(f)], cwd=ROOT, env=env,
                                           capture_output=True, text=True).stdout.strip()
            f.write_text('{"pris": 109}')
            self.assertEqual(sjekk(), "endret=false")
            f.write_text('{"pris": 89}')
            self.assertEqual(sjekk(), "endret=true")
            # Utsolgt eller på lager igjen: siden bygges på nytt (JSON-LD), også når prisen er den samme.
            f.write_text('{"pris": 109, "utsolgt": false}')
            SVAR["oppsett"] = oppsett(10900, utsolgt=True)
            self.assertEqual(sjekk(), "endret=true")
            f.write_text('{"pris": 109, "utsolgt": true}')
            self.assertEqual(sjekk(), "endret=false")
            SVAR["oppsett"] = oppsett(10900)
            self.assertEqual(sjekk(), "endret=true")
            f.unlink()
            self.assertEqual(sjekk(), "endret=true")
            env["APP_URL"] = f"http://127.0.0.1:{ledig_port()}"   # appen nede: ikke bygg på nytt
            self.assertEqual(sjekk(), "endret=false")


class Plassholdere(unittest.TestCase):
    V = {"pris": 89, "levering": 499}

    def test_tall_og_avrunding(self):
        f = lambda t: AB.fyll_inn(t, self.V)
        self.assertEqual(f("{pris} kr"), "89 kr")
        self.assertEqual(f("{pris*10+levering}"), "1 389")
        self.assertEqual(f("{pris*20+levering}"), "2 279")
        self.assertEqual(f("{pris*47 ~10}"), "4 180")
        self.assertEqual(f("{pris*23 ~100}"), "2 000")
        self.assertEqual(f("{pris/(14*4.3*0.75) ,2}"), "1,97")
        self.assertEqual(f("{(levering-400)//(135-pris)+1}"), "3")
        self.assertEqual(AB.fyll_inn("{pris}", {"pris": 109.5, "levering": 0}), "109,50")

    def test_feil_stopper_byggingen(self):
        for t in ("{pris-200}", "{(levering-400)//(135-pris)+1}", "{import os}", "{pris*x}"):
            with self.assertRaises(ValueError, msg=t):
                AB.fyll_inn(t, {"pris": 140, "levering": 499})

    def test_artiklene_har_ingen_egne_priser_som_tall(self):
        # Vår egen pris skal stå som {pris}. «89 kr» i artiklene er bare konkurrenter, butikker og Norsk Skogbruk.
        tillatt = ("Ved24", "Berger Gård", "Felleskjøpet", "79–89 kr", "89–135 kr", "fra 86 til 89 kr")
        for f in (ROOT / "artikler").glob("*.md"):
            for n, linje in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"\b89 kr|× 89\b", linje):
                    self.assertTrue(any(t in linje for t in tillatt), f"{f.name}:{n}: {linje[:100]}")

    def test_kroner_fra_ore(self):
        self.assertEqual(apppris.kroner(10900), 109)
        self.assertIsInstance(apppris.kroner(10900), int)
        self.assertEqual(apppris.kroner(10950), 109.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
