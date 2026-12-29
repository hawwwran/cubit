---
name: merici-kostka
description: Měření skutečných rozměrů a geometrie z fotek s bílo-černou měřicí kostkou 100 mm (ArUco). Použij, když fotka kostku obsahuje nebo uživatel chce z fotek rozměry, 3D model objektu či plán místnosti.
---

# Měřicí kostka

Kostka na fotce dává měřítko, polohu fotoaparátu a rovinu podlahy. Rozměry **počítej skriptem, neodhaduj okem**. Ty jen najdeš na fotce správné body.

- Krychle 100 mm, na každé stěně černý čtverec 75 mm s ArUco vzorem (`DICT_4X4_250`), pole 12,5 mm, bílý okraj 12,5 mm.
- Kostky K1 až K4, každá stěna má vlastní ID. Celý matematický popis a tabulka ID: `references/geometrie.md`.

## Postup
1. **Příprava:** `pip install numpy scipy opencv-contrib-python pillow` (pro HEIC i `pillow-heif`). Skript je `scripts/kostka.py`, nápověda v jeho hlavičce.
2. **Kontrola fotek:** `python scripts/kostka.py detect *.jpg`. Přečti `varovani`. Potřebuješ originály s EXIF, ne zmenšeniny z chatu. Když je fotka nepoužitelná, řekni to a popiš, jak ji přefotit.
3. **Zvol metodu:**

| Co měříš | Příkaz |
|---|---|
| Vzdálenosti na podlaze nebo stole, kde kostka stojí | `plane FOTO --on floor --pts "x,y x,y"` |
| Něco v rovině stěny kostky (kostka je přiložená ke zdi) | `plane FOTO --on=+X --pts ...` (vždy s `=`, jinak `-X` neprojde) |
| Rovina rovnoběžná s podlahou či stěnou, posunutá o známou vzdálenost | přidej `--offset` (mm ven z kostky ve směru té stěny; nad podlahu tedy záporný) |
| Svislá výška věci stojící na podlaze | `height FOTO --base x,y --top x,y` |
| Místnost, objekt ve 3D, cokoli mimo známou rovinu | `solve projekt.json` (více fotek) |

4. **Odečti body přesně:** nejdřív `zoom FOTO X Y --size 400 -o vyrez.png`, výřez si prohlédni a souřadnice čti ze sítě. Chyba odečtu bývá hlavní zdroj nepřesnosti. Roh zakrytý nábytkem zadej jako průsečík dvou přímek.
5. **Zkontroluj výsledek:** projdi `upozorneni` a `sigma_mm`, porovnej s něčím známým (dveřní křídlo bývá 600 až 900 × 1970 mm). Podezřelý bod odečti znovu.
6. **Předej výsledek:** rozměr vždy s nejistotou, např. „4998 ± 12 mm“ (2 × sigma). Odděl změřené od odhadnutého a nic si nedomýšlej.

## Více fotek: projekt.json
```json
{"fotky": ["a.jpg", "b.jpg"],
 "kostky_mimo_podlahu": ["K2"],
 "presnost_odectu_px": 4,
 "body": {
  "A":  {"on": "floor", "obs": {"a.jpg": [812, 2210], "b.jpg": [[100,2000,900,2100],[850,300,870,1900]]}},
  "A2": {"above": "A", "obs": {"a.jpg": [820, 310]}},
  "o1": {"wall": ["A", "B"], "obs": {"a.jpg": [1500, 900]}},
  "s":  {"obs": {"a.jpg": [2000, 1500], "b.jpg": [1800, 1450]}}},
 "rozmery": [["A", "A2"]],
 "mistnost": {"obrys": ["A", "B", "C", "D"], "otvory": [{"typ": "okno", "body": ["o1", "o2"]}]}}
```
- `on: floor` leží na podlaze, `above` je svisle nad jiným bodem (roh u stropu), `wall` leží ve svislé zdi mezi dvěma body. Těmto bodům stačí 1 fotka, ale víc je lepší. Bod bez vazby potřebuje aspoň 2 fotky z různých míst.
- Vazbu zadej, jen když opravdu platí. Špatná vazba pokazí i ostatní body.
- Pozorování je `[x, y]`, nebo dvě přímky `[[x1,y1,x2,y2],[x1,y1,x2,y2]]`, jejichž průsečík je hledaný bod.
- Kostky postavené na jiné kostce nebo na nábytku patří do `kostky_mimo_podlahu`. Aspoň jedna musí stát na podlaze (nebo na desce stolu, která je pak Z = 0).
- `mistnost.obrys` zadej po obvodu v pořadí. `--dxf plan.dxf` uloží půdorys.

## Objekt s kostkou na něm (stůl, skříňka)
Kostka stojí na desce, takže rovina `floor` a Z = 0 je **deska stolu**, ne podlaha. Vše pod deskou má záporné Z.
- Rohy desky zadej s `on: floor`. Spodní hrany desky, paty nohou a jejich hrany jsou body bez vazby, každý aspoň na 2, lépe na 3 a více fotkách z různých stran.
- Výška stolu = -Z pat nohou. Porovnej všechny nohy, rozdíl ukazuje skutečnou přesnost.
- Malé rozměry (tloušťka desky, průřez nohou) mívají chybu několik mm. Zprůměruj víc stejných prvků, nebo si vyžádej míru z posuvky.
- Pravé úhly a shodnost nohou nejdřív ověř na změřených bodech, teprve potom je v modelu srovnej. Uživateli řekni, co jsi srovnal.
- Druhá kostka na podlaze patří do `kostky_mimo_podlahu` a propojí fotky zespodu.

## Výstup do CADu
**Objekt → SolidCraft.** Změř hlavní rozměry, průměry a rozteče, zaokrouhli je jen tam, kde to nejistota dovolí, a postav parametrický model s pojmenovanými parametry. Pokud jsou dostupné nástroje SolidCraft (MCP), načti nejdřív jeho skill `solidcraft-modeling`. Zakryté části označ jako odhad.

**Místnost, dům → CadCraft.** `solve ... --dxf plan.dxf` vytvoří půdorys v mm s vrstvami STENY, OKNA, DVERE, KOTY. Otevři ho v CadCraftu, nebo podle hodnot kresli jeho MCP nástroji, jsou-li dostupné. Ve výkresu jsou vnitřní líce zdí; tloušťku zdi z fotek jedné místnosti nezjistíš, zeptej se na ni. Místnosti spojíš přes kostku ve dveřích, která je vidět z obou.

## Jak má uživatel fotit
- Místnost: 3 kostky na podlaze do trojúhelníku, 8 až 12 fotek z rohů a od stěn, klidně širokým objektivem (0,5×), vždy stejným. Objekt: 1 až 2 kostky těsně vedle, 6 a více fotek dokola.
- Každá fotka musí mít kostku společnou s jinou fotkou. Kostky se během focení nesmí pohnout.
- Na kostce mají být vidět 2 až 3 stěny a vzor má mít aspoň 30 px, lépe 60 px.
- Bez digitálního zoomu, ořezu, filtrů a rozmazání. Posílat originály.

## Meze
- Jedna fotka neurčí hloubku bodu, který neleží ve známé rovině ani svisle nad ní.
- Na jedné viditelné stěně je náklon nejistý (`DVE MOZNA RESENI`): výsledek neber, vyžádej jinou fotku.
- `sigma_mm` nezahrnuje špatně určený bod, křivé zdi ani nerovnou podlahu.
- Pro nábytek na míru a stavební práce rozměry ověř metrem nebo laserem.
- **Bez spouštění kódu:** přečti vzor podle tabulky a odhadni rozměr poměrem k hraně 100 mm (vzor 75 mm) jen pro věci ve stejné vzdálenosti a rovině. Výsledek označ jako hrubý odhad.

## Kalibrace kostky
Změř posuvkou hranu a šířku černého vzoru a ulož je do `scripts/rozmery.json`: `{"K1": {"edge": 99.9, "marker": 74.9}}`. Bez souboru platí 100 a 75 mm. Chyba 0,1 mm na vzoru dělá asi 7 mm na 5 metrech.
