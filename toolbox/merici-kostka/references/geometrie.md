# Matematický popis měřicí kostky

Všechny délky v mm. Jmenovité hodnoty; skutečné po změření patří do `scripts/rozmery.json`.

## Těleso
- Krychle o hraně **E = 100**, hrany sražené 1 × 45°. Bílé tělo, černé vklady zarovnané s povrchem.
- Počátek soustavy kostky je v jejím středu, osy kolmé na stěny, pravotočivá soustava. Stěna `+X` leží v rovině x = +50 atd.
- Na každé stěně je mřížka 8 × 8 polí po **12,5** (E/8): obvod je bílý okraj (1 pole), uvnitř je vzor 6 × 6 polí, tedy čtverec **75 × 75** uprostřed stěny.
- Vzor = ArUco ze slovníku `DICT_4X4_250` (4 × 4 datová pole + černý rámeček).

## Souřadnice na stěně
Při pohledu zvenku míří `u` doprava a `v` nahoru, `u × v = n`. Bod stěny: `P = 50·n + a·u + b·v`.

| Stěna | n | u (vpravo) | v (nahoru) |
|---|---|---|---|
| +X | (1,0,0) | (0,1,0) | (0,0,1) |
| -X | (-1,0,0) | (0,-1,0) | (0,0,1) |
| +Y | (0,1,0) | (-1,0,0) | (0,0,1) |
| -Y | (0,-1,0) | (1,0,0) | (0,0,1) |
| +Z | (0,0,1) | (1,0,0) | (0,1,0) |
| -Z | (0,0,-1) | (1,0,0) | (0,-1,0) |

Rohy vzoru v pořadí OpenCV (LH, PH, PD, LD): (a,b) = (-37.5, 37.5), (37.5, 37.5), (37.5, -37.5), (-37.5, -37.5).

## Tabulka vzorů
Bity po řádcích shora, zleva doprava, při `v` nahoru; 1 = bílá, 0 = černá.

| Kostka | Stěna | ID | Bity 4 × 4 |
|---|---|---|---|
| K1 | +X | 7 | `1100 0100 1111 0010` |
| K1 | -X | 10 | `1111 1001 1001 0001` |
| K1 | +Y | 13 | `0010 1010 0000 1111` |
| K1 | -Y | 15 | `0010 0110 0011 1110` |
| K1 | +Z | 17 | `0110 0110 0000 0000` |
| K1 | -Z | 85 | `1111 1011 1011 1011` |
| K2 | +X | 21 | `1011 0000 0010 1011` |
| K2 | -X | 22 | `1100 1100 1101 0101` |
| K2 | +Y | 23 | `1101 1101 1000 0010` |
| K2 | -Y | 24 | `1111 1110 0100 0111` |
| K2 | +Z | 30 | `0100 0100 0001 0101` |
| K2 | -Z | 87 | `1111 0111 0100 1101` |
| K3 | +X | 34 | `0000 1000 1010 1110` |
| K3 | -X | 37 | `0000 0100 1111 1111` |
| K3 | +Y | 38 | `0000 1101 1111 0110` |
| K3 | -Y | 40 | `0001 0111 0001 1000` |
| K3 | +Z | 41 | `0010 1010 0010 1000` |
| K3 | -Z | 142 | `0001 1111 1000 1011` |
| K4 | +X | 42 | `0011 0010 1000 1100` |
| K4 | -X | 43 | `0011 1000 1011 0010` |
| K4 | +Y | 45 | `0010 1110 1110 1011` |
| K4 | -Y | 48 | `0101 0000 0010 1110` |
| K4 | +Z | 49 | `0101 0000 0001 0011` |
| K4 | -Z | 184 | `0011 1111 0110 1100` |

Jedna kostka má šest různých ID, takže jediná přečtená stěna určí kostku, stěnu i natočení.

## Stohování
V každé stěně jsou dva skryté magnety (na úhlopříčce, a, b = ±31,25). Stejně orientované kostky se přitahují ve všech osách. Středy sousedních kostek jsou pak přesně 100 mm od sebe. Jinak natočené kostky se mohou spojit s pootočením o násobek 90°; skript proto polohu každé kostky počítá samostatně a na stohování nespoléhá.

## Promítání
Kamera: `x = K·(R·P + t)`, `K = [[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1]]`. Z EXIF: `f_px = f35 / 43,27 · √(w² + h²)`.
- **Vzdálenost** (orientačně): `Z ≈ f_px · 75 / velikost_vzoru_px`, platí pro čelní pohled.
- **Rovina:** paprsek pixelu `d = Rᵀ·K⁻¹·(x,y,1)`, střed kamery `C = -Rᵀt`, bod v rovině `n·X = D`: `X = C + d·(D - n·C)/(n·d)`. Podlaha je rovina stěny, na které kostka stojí (D = 50 ve směru její normály).
- **Homografie** (bez znalosti f): ze 4 rohů vzoru se spočítá H z pixelů do (a,b). Platí jen pro body v rovině té stěny.
- Chyba délky roste úměrně vzdálenosti od kostky a nepřímo úměrně velikosti vzoru v pixelech.
