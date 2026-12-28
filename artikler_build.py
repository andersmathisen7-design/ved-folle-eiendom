"""
Artikler («Råd om ved»). Hver artikkel er en Markdown-fil i artikler/ med et hode:

    ---
    title: Hvor mye ved trenger jeg i vinter?
    description: Kort tekst til Google (maks ca. 155 tegn).
    date: 2026-09-25
    updated: 2026-09-25          (valgfri)
    kort: Kort svar som vises øverst og som Google/KI kan sitere.
    faq: Spørsmål? || Svar.       (valgfri, kan gjentas)
    ---
    Markdown-tekst …

Støttet Markdown: ## / ### overskrifter, avsnitt, - og 1. lister, tabeller med |,
**fet**, *kursiv*, [lenke](url), > sitat/faktaboks, og disse spesialblokkene på egen linje:
    [[bestill]]      – knapp/boks som leder til bestillingsskjemaet
    [[kalkulator]]   – «hvor mye ved trenger jeg»-kalkulator
    [[kilder]]       – (ikke nødvendig) kilder skrives som vanlig liste under «## Kilder»

Vår egen pris skrives aldri som tall i artiklene, men som plassholder. Byggingen fyller inn prisen fra appen
(se apppris.py), så tekst og summer følger prisen når den endres. Konkurrentenes priser skrives som vanlige tall.
    {pris}                    prisen på en sekk, f.eks. 109
    {pris*10+levering}        regnestykke med pris og levering (DELIVERY_FEE i config.py): 1 589
    {pris*47 ~10}             avrundet til nærmeste 10 (~100 til nærmeste 100): 5 120
    {pris/(14*4.3*0.75) ,2}   med 2 desimaler og komma: 2,41
Bare tall, pris, levering, + - * / // og parenteser er lov. Svaret må være over 0, ellers stopper byggingen
(da stemmer ikke teksten lenger med prisen, og den må skrives om).
"""
import ast
import html
import operator
import re
from pathlib import Path

ROOT = Path(__file__).parent
DIR = ROOT / "artikler"
esc = html.escape


def inline(t):
    t = esc(t, quote=False)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: _link(m.group(1), m.group(2)), t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", t)
    return t


def _link(text, url):
    ext = url.startswith("http")
    rel = ' rel="noopener"' if ext else ""
    return f'<a href="{url}"{rel}>{text}</a>'


def markdown(md, blocks):
    lines = md.strip("\n").split("\n")
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        m = re.fullmatch(r"\[\[(\w+)\]\]", s)
        if m:
            out.append(blocks.get(m.group(1), ""))
            i += 1
            continue
        m = re.match(r"(#{2,3}) (.+)", s)
        if m:
            lvl = len(m.group(1))
            text = m.group(2)
            hid = slugify(text)
            out.append(f'<h{lvl} id="{hid}">{inline(text)}</h{lvl}>')
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], [r for r in rows[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
            th = "".join(f"<th>{inline(c)}</th>" for c in head)
            tb = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
            out.append(f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>')
            continue
        if re.match(r"[-*] ", s) or re.match(r"\d+\. ", s):
            ordered = bool(re.match(r"\d+\. ", s))
            items = []
            while i < len(lines) and (re.match(r"\s*[-*] ", lines[i]) if not ordered else re.match(r"\s*\d+\. ", lines[i])):
                items.append(re.sub(r"^\s*([-*]|\d+\.) ", "", lines[i]))
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        if s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append('<aside class="callout">' + "".join(f"<p>{inline(x)}</p>" for x in buf if x) + "</aside>")
            continue
        buf = []
        while i < len(lines) and lines[i].strip() and not re.match(r"(#{2,3} |[-*] |\d+\. |\||>|\[\[)", lines[i].strip()):
            buf.append(lines[i].strip())
            i += 1
        out.append(f"<p>{inline(' '.join(buf))}</p>")
    return "\n".join(out)


def slugify(t):
    t = t.lower()
    for a, b in (("æ", "ae"), ("ø", "o"), ("å", "a")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60]


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv}


def _regn(node, verdier):
    if isinstance(node, ast.Expression):
        return _regn(node.body, verdier)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in verdier:
        return verdier[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_regn(node.left, verdier), _regn(node.right, verdier))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_regn(node.operand, verdier)
    raise ValueError("ikke lov i en plassholder")


def tall(x, desimaler=0):
    """1389 → «1 389», 2.4141 med 2 desimaler → «2,41» (norsk skrivemåte)."""
    if desimaler:
        return f"{x:,.{desimaler}f}".replace(",", " ").replace(".", ",")
    return f"{int(round(x)):,}".replace(",", " ")


def fyll_inn(tekst, verdier, hvor=""):
    """Bytter {pris}, {pris*10+levering ~10}, {pris/45.15 ,2} osv. med tall regnet fra verdiene."""
    def bytt(m):
        uttr, rund, des = m.group(1).strip(), m.group(2), m.group(3)
        try:
            x = _regn(ast.parse(uttr, mode="eval"), verdier)
        except (SyntaxError, ValueError, ZeroDivisionError) as e:
            raise ValueError(f"{hvor}: kan ikke regne ut {{{m.group(0)[1:-1]}}} ({e})") from None
        if x <= 0:
            raise ValueError(f"{hvor}: {{{m.group(0)[1:-1]}}} blir {x} med pris {verdier.get('pris')} kr. Skriv teksten om.")
        if rund:
            x = round(x / int(rund)) * int(rund)
        return tall(x, int(des) if des else (0 if float(x).is_integer() else 2))
    return re.sub(r"\{([^{}~,]+?)(?:\s*~(\d+))?(?:\s*,(\d))?\}", bytt, tekst)


def load(verdier=None):
    """Leser artiklene. verdier = {"pris": …, "levering": …} fyller inn plassholderne for vår egen pris."""
    arts = []
    for f in sorted(DIR.glob("*.md")):
        raw = f.read_text(encoding="utf-8")
        if verdier is not None:
            raw = fyll_inn(raw, verdier, f.name)
        elif re.search(r"\{[^{}]*pris[^{}]*\}", raw):
            raise ValueError(f"{f.name}: har plassholdere for prisen, men ingen pris ble gitt")
        m = re.match(r"---\n(.*?)\n---\n(.*)", raw, re.S)
        if not m:
            raise ValueError(f"{f.name}: mangler hode (---)")
        meta, faq = {}, []
        for line in m.group(1).splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip()
            if k == "faq":
                q, a = v.split("||", 1)
                faq.append((q.strip(), a.strip()))
            else:
                meta[k] = v
        for req in ("title", "description", "date"):
            if req not in meta:
                raise ValueError(f"{f.name}: mangler «{req}»")
        meta.setdefault("updated", meta["date"])
        meta["order"] = int(meta.get("order", 50))
        arts.append(dict(meta, slug=f.stem, body=m.group(2), faq=faq))
    arts.sort(key=lambda a: (a["order"], a["title"]))
    return arts
