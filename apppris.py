#!/usr/bin/env python3
"""
Prisen på en sekk ved kommer fra appen Nettsideferdig (Oppsett → Varer → varen APP_VARE i config.py).
Appen er den ene kilden til prisen. config.py (PRODUCT["price"]) brukes bare som reserve når appen ikke svarer.

    python3 apppris.py                      skriver prisen i appen nå (kr), eller feiler hvis appen ikke svarer
    python3 apppris.py --endret pris.json   skriver «endret=true» eller «endret=false»: er prisen i appen
                                            en annen enn den i pris.json (den publiserte siden)?

APP_URL i miljøet overstyrer adressen til appen (f.eks. en falsk app i testene).
"""
import json
import os
import sys
import urllib.request

import config as C


def app_url():
    return (os.environ.get("APP_URL") or C.APP_URL).rstrip("/")


def kroner(ore):
    """10900 øre → 109 (heltall når det går opp i hele kroner), 10950 → 109.5."""
    return ore // 100 if ore % 100 == 0 else ore / 100


def fra_appen(timeout=15):
    """Prisen på APP_VARE i appen, i kroner. Kaster feil hvis appen ikke svarer, eller varen eller prisen mangler."""
    req = urllib.request.Request(app_url() + "/api/oppsett", headers={"Accept": "application/json",
                                                                      "User-Agent": "follobjorkeved-bygging"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.load(r)
    navn = C.APP_VARE.strip().lower()
    vare = next((v for v in o.get("varer") or [] if str(v.get("navn", "")).strip().lower() == navn), None)
    if not vare:
        raise ValueError(f"fant ikke varen «{C.APP_VARE}» i appen")
    ore = vare.get("pris_ore")
    if isinstance(ore, bool) or not isinstance(ore, (int, float)) or ore <= 0:
        raise ValueError(f"varen «{C.APP_VARE}» har ingen gyldig pris i appen ({ore!r})")
    return kroner(int(round(ore)))


def sekkpris():
    """(pris i kr, kilde). Kilden er «app», eller «config» hvis appen ikke svarte. Prisen er aldri 0 eller tom."""
    try:
        return fra_appen(), "app"
    except Exception as e:  # noqa: BLE001 – appen kan feile på mange måter; da brukes config.py
        reserve = C.PRODUCT.get("price")
        print(f"::warning::Fikk ikke prisen fra appen ({e}). Bruker prisen i config.py: {reserve} kr.", file=sys.stderr)
        return reserve, "config"


def main(argv):
    if len(argv) >= 2 and argv[0] == "--endret":
        try:
            ny = fra_appen()
        except Exception as e:  # noqa: BLE001
            print(f"Appen svarte ikke ({e}). Bygger ikke på nytt.", file=sys.stderr)
            print("endret=false")
            return 0
        try:
            with open(argv[1], encoding="utf-8") as f:
                gammel = json.load(f).get("pris")
        except (OSError, ValueError):
            gammel = None
        print(f"Prisen i appen: {ny} kr. Publisert: {gammel} kr.", file=sys.stderr)
        print(f"endret={'true' if gammel is None or float(gammel) != float(ny) else 'false'}")
        return 0
    print(fra_appen())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
