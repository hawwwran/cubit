# Měřicí kostka 100 mm

[English](README.md)

Sada čtyř kostek s ArUco vzory. Z fotek, na kterých jsou, spočítá AI agent skutečné rozměry objektů a místností.

## Obsah
| Soubor | K čemu je |
|---|---|
| `K1` až `K4-body-white.3mf` | bílé tělo, tisk bez podpor |
| `K1` až `K4-inlays-black.3mf` | šest černých vkladů ke každé kostce |
| `K1` až `K4-assembly.sc` | sestavená kostka pro SolidCraft |
| `../toolbox/measuring-cube/` | skill pro AI agenta: návod, matematický popis, měřicí skript |
| `generator/` | skripty, které kostky vytvořily (`python build.py K1`) |
| `test-piece*` | díl na ověření vůlí a magnetů |
| `test-full-cube.3mf` | zkušební celá kostka |

## Tisk
- PLA, tryska 0,4 mm, vrstva **i první vrstva 0,2 mm**, bez podpor, 2 perimetry, výplň asi 15 %. Bílá i černá nejlépe matná.
- V náhledu zkontroluj vrstvu ve výšce 1,6 mm: mosty na spodní stěně mají vést šikmo pod 45°.
- Těla ani vklady neotáčej. Strana vkladu na podložce je pohledová.
- Na jednu kostku: asi 240 g bílé, 25 g černé, 12 magnetů 10 × 3 mm.

## Sestavení
1. Na každé stěně jsou dva otvory. **Drážka na dně = pól N ven. Bez drážky = pól S ven.** Póly si předem označ fixem.
2. Magnety zatlač až na dno a přilep. Na spodní stěně mohou vyčnívat asi o 0,4 mm do prohlubně.
3. Vklady vyzkoušej nasucho: každý pasuje jen do své stěny a jen jedním směrem.
4. Zkontroluj polaritu přiložením k hotové kostce, pak vklady vlep zarovnané s povrchem.
5. Změř posuvkou hranu (100 mm) a šířku černého vzoru (75 mm) a zapiš je v aplikaci Cubit: Nastavení, stránka Kostky.
   Používáš-li skill bez aplikace, patří do `scripts/sizes.json` v nainstalovaném skillu, ne v tomto repozitáři:
   `{"K1": {"edge": 99.9, "marker": 74.9}}`

## ID vzorů (slovník DICT_4X4_250)
| Kostka | +X | -X | +Y | -Y | +Z | -Z |
|---|---|---|---|---|---|---|
| K1 | 7 | 10 | 13 | 15 | 17 | 85 |
| K2 | 21 | 22 | 23 | 24 | 30 | 87 |
| K3 | 34 | 37 | 38 | 40 | 41 | 142 |
| K4 | 42 | 43 | 45 | 48 | 49 | 184 |

Stěna `-Z` je při tisku dole. Každá kostka se smí v jedné scéně objevit jen jednou.

## Jak fotit
| | Místnost | Objekt |
|---|---|---|
| Kostky | 3 na podlaze do trojúhelníku, čtvrtá do dveří | 1 na objektu nebo vedle něj, další na podlaze |
| Fotky | 8 až 12 z rohů a od stěn | 8 až 12 dokola, shora i zníž |

Každá fotka musí mít kostku společnou s jinou fotkou. Kostkami během focení nehýbej, foť jedním objektivem bez zoomu a předávej originály.
