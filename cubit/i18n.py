"""Czech on a Czech system, English everywhere else. The English text is the key;
tests/test_i18n.py fails when a text in the code has no translation."""

from __future__ import annotations

import os


def _language() -> str:
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name)
        if value:
            return value.split(":")[0][:2].lower()
    return "en"


CS = {
    "DATE": "cs",
    # window
    "New project": "Nový projekt", "Projects": "Projekty", "Project menu": "Nabídka projektu", "Menu": "Nabídka",
    "Preferences": "Nastavení", "Setup": "Příprava", "About Cubit": "O aplikaci Cubit", "Rename": "Přejmenovat",
    "Open folder": "Otevřít složku", "Delete": "Smazat", "Cancel": "Zrušit", "Create": "Vytvořit", "Rename project": "Přejmenovat projekt",
    "Kitchen table": "Kuchyňský stůl", "Yesterday": "Včera", "Today": "Dnes", "Waiting for your answer": "Čeká na tvoji odpověď", "Write your answer": "Napiš odpověď", "Working…": "Pracuje…",
    "Open the project's folder": "Otevřít složku projektu",
    "Measure the world from photos": "Změř svět z fotek",
    "Put a cube in the picture, take photos, and get real dimensions, 3D models and plans.":
        "Postav do záběru kostku, vyfoť to a získej skutečné rozměry, 3D modely a plány.",
    "Drop photos or models here": "Pusť fotky nebo modely sem",
    "These files cannot be read. Try the + button.": "Tyhle soubory nejdou přečíst. Zkus tlačítko +.",
    "Delete “{name}”?": "Smazat „{name}“?",
    "Its photos, conversation and results will be deleted for good.": "Jeho fotky, konverzace i výsledky se nenávratně smažou.",
    "The result is ready": "Výsledek je hotový",
    "A few things are needed before Cubit can work": "Než může Cubit pracovat, je potřeba pár věcí",
    "Could not prepare the tools: {error}": "Nepodařilo se připravit nástroje: {error}",
    "The agent is still working": "Agent ještě pracuje",
    "If you close Cubit now, the work stops. What is finished stays in the project.":
        "Když teď Cubit zavřeš, práce se zastaví. Co je hotové, v projektu zůstane.",
    "Keep working": "Pokračovat v práci", "Stop and close": "Zastavit a zavřít",
    "Real dimensions, 3D models and plans from photos with a measuring cube.":
        "Skutečné rozměry, 3D modely a plány z fotek s měřicí kostkou.",
    # composer
    "Add photos": "Přidat fotky", "Message": "Zpráva", "What do you need? Drop photos here too.": "Co potřebuješ? Fotky sem můžeš rovnou přetáhnout.",
    "Only photos can be added": "Přidat jde jen fotky", "Could not add {name}": "Nepodařilo se přidat {name}", "Photos": "Fotky",
    "Stop": "Zastavit", "Send": "Odeslat", "Remove": "Odebrat",
    # chat
    "3D model of an object": "3D model objektu", "Measure something": "Něco změřit", "Floor plan of a room": "Půdorys místnosti",
    "Make a 3D model of the object in the photos, with its real dimensions.": "Udělej 3D model objektu na fotkách ve skutečných rozměrech.",
    "Measure the main dimensions of what is in the photos.": "Změř hlavní rozměry toho, co je na fotkách.",
    "Draw a floor plan of the room in the photos, with windows, doors and dimensions.":
        "Nakresli půdorys místnosti na fotkách i s okny, dveřmi a kótami.",
    "Drop in photos that show a measuring cube and say what you need.": "Přetáhni sem fotky, na kterých je měřicí kostka, a napiš, co potřebuješ.",
    "How to take the photos": "Jak fotit",
    "Take 8 to 12 photos from different sides, with the same lens and no zoom.": "Udělej 8 až 12 fotek z různých stran, stejným objektivem a bez zoomu.",
    "Every photo must show a cube, best with two or three of its faces.": "Na každé fotce musí být kostka, nejlépe dvě až tři její stěny.",
    "Do not move the cubes while you take photos.": "Během focení s kostkami nehýbej.",
    "In a room, put three cubes on the floor in a triangle.": "V místnosti polož tři kostky na podlahu do trojúhelníku.",
    "Use the original files; messengers shrink photos.": "Použij původní soubory, chatovací aplikace fotky zmenšují.",
    "No cube yet? Print one": "Ještě nemáš kostku? Vytiskni si ji",
    "https://github.com/hawwwran/cubit/blob/main/cube/README.md": "https://github.com/hawwwran/cubit/blob/main/cube/README.cs.md",
    "No cube": "Bez kostky",
    "No cube was found in this photo. It can only be used for looking, not for measuring.":
        "Na téhle fotce není vidět kostka. Poslouží jen k prohlédnutí, ne k měření.",
    "Stopped": "Zastaveno", "Done in {time}": "Hotovo za {time}", "The work was not finished": "Práce není dokončená",
    "Try again": "Zkusit znovu", "Cubit was closed before the work was finished": "Cubit se zavřel dřív, než byla práce hotová",
    # results
    "Save a copy": "Uložit kopii", "Open": "Otevřít", "Click to enlarge": "Kliknutím zvětšíš", "Saved as {name}": "Uloženo jako {name}",
    "Show in photos": "Ukázat na fotkách", "The model over the photos, where the real thing stands": "Model přes fotky, na místě skutečné věci",
    "This project has no photos": "Tenhle projekt nemá fotky", "The agent is still working. Try it when it is done.": "Agent ještě pracuje. Zkus to, až bude hotový.",
    "Find where the model {name} stands in the photos, so that I can see it over them.": "Najdi, kde na fotkách stojí model {name}, ať ho vidím přes ně.",
    "Find where the model {name} stands in the photo {photo} too, so that I can see it over it.": "Najdi, kde stojí model {name} i na fotce {photo}, ať ho vidím i přes ni.",
    "Move": "Posunout",
    "Rotate": "Otočit",
    "Arrows that move the chosen model (G)": "Šipky, kterými se posouvá vybraný model (G)",
    "Rings that turn and tilt the chosen model (R). They catch at right angles and every 15°; with Shift they do not.": "Kruhy, kterými se vybraný model otáčí a naklání (R). Zachytí se v pravých úhlech a po 15°, se Shiftem ne.",
    "Undo (Ctrl+Z)": "Zpět (Ctrl+Z)", "Redo (Ctrl+Shift+Z)": "Znovu (Ctrl+Shift+Z)",
    "Models": "Modely",
    "Add your own model: STEP, STL, 3MF or OBJ": "Přidat vlastní model: STEP, STL, 3MF nebo OBJ",
    "Hide the model (Space)": "Skrýt model (mezerník)",
    "Show the model over the photos": "Ukázat model na fotkách",
    "Click a model in the photo or in the list to change it, or choose what to do.": "Klikni na model na fotce nebo v seznamu, když ho chceš upravit, nebo vyber, co dělat.",
    "Add another photo": "Přidat další fotku",
    "Put it back beside the cube, upright": "Vrátit vedle kostky, postavený rovně",
    "Choose a model in the list.": "Vyber model v seznamu.",
    "The agent measured where this model stands, so it cannot be moved here.": "Kde tenhle model stojí, změřil agent, takže se tu posunout nedá.",
    "Choose a model first: click it in the photo or in the list.": "Nejdřív vyber model: klikni na něj na fotce nebo v seznamu.",
    "Pull a ring to turn the model.": "Zatáhni za kruh a model se otočí.",
    "Pull an arrow or a square, or drag the model along the surface.": "Zatáhni za šipku nebo čtverec, nebo táhni model po ploše.",
    "Hidden": "Skrytý",
    "Not in this photo": "Na téhle fotce není",
    "Working out how the photos fit together, for a more exact place.": "Zjišťuje se, jak fotky patří k sobě, aby místo bylo přesnější.",
    "Delete {name}?": "Smazat {name}?",
    "It will be deleted from this project. The file you added it from stays.": "Smaže se z tohohle projektu. Soubor, ze kterého byl přidaný, zůstane.",
    "Only here": "Jen tady", "The model stands elsewhere in this photo than in the others": "Na téhle fotce stojí model jinde než na ostatních",
    "Add a model": "Přidat model", "Models (STEP, STL, 3MF, OBJ)": "Modely (STEP, STL, 3MF, OBJ)",
    "Only photos and models (STEP, STL, 3MF, OBJ) can be added": "Přidat jde jen fotky a modely (STEP, STL, 3MF, OBJ)", "Preparing the model": "Připravuji model",
    "There is no model yet. Add your own, or let the agent make one.": "Zatím tu není žádný model. Přidej vlastní, nebo ho nech vytvořit agenta.",
    "Put the model into the photo, or have its place found if the real thing is there.": "Dej model do fotky, nebo nech najít jeho místo, pokud na ní ta věc opravdu je.",
    "{name} is added": "{name} je přidaný",
    "Finish the setup of Cubit first; it is needed for this kind of model": "Nejdřív dokonči nastavení Cubitu, pro tenhle druh modelu je potřeba",
    "This model has too many details to be shown": "Tenhle model má příliš mnoho detailů, nejde ukázat",
    "Outline": "Obrys", "Only the edges of the model (O)": "Jen hrany modelu (O)", "Opacity": "Krytí",
    "Find its place": "Najít jeho místo", "The agent works it out from what it measured": "Agent ho zjistí z toho, co naměřil", "Loading the model": "Načítám model",
    "It is not known yet where this model stands in the photos.": "Zatím se neví, kde tenhle model na fotkách stojí.",
    "It is not known where the model stands in this photo.": "Neví se, kde model stojí na téhle fotce.",
    "Try it here": "Zkusit ho tady",
    "Puts the model on the surface the cube stands on; then drag it": "Postaví model na plochu, na které stojí kostka; pak ho přetáhni",
    "Turn": "Otočení", "Lift": "Zvednutí", "How high above 0, the bottom of the marked cube (mm)": "Jak vysoko nad nulou, tedy spodkem označené kostky (mm)",
    "Click a cube to have 0 at its bottom.": "Kliknutím na kostku bude nula na jejím spodku.",
    "The cube with 0 is hard to read here, so the height may be off.": "Kostka s nulou je tu špatně čitelná, takže výška nemusí sedět.",
    "There is no cube in this photo, so the model cannot be shown in it.": "Na téhle fotce není kostka, takže na ní model nejde ukázat.",
    "Height": "Výška", "Looking for the cube": "Hledám kostku",
    "There is no cube in this photo": "Na téhle fotce není kostka",
    "It is the cube that gives the scale.": "Měřítko dává právě kostka.", "Now what is right above it": "Teď na to, co je přímo nad tím",
    "Click one end": "Klikni na jeden konec", "Now the other end": "Teď na druhý konec",
    "Distances, heights, angles and areas on the photos (M)": "Vzdálenosti, výšky, úhly a plochy na fotkách (M)", "Any places that two photos show": "Libovolná místa, která jsou vidět na dvou fotkách",
    "Places in the plane of a side of a cube, for which one photo is enough": "Místa v rovině některé strany kostky, na to stačí jedna fotka",
    "With a photo from another side, anything that both show can be measured. On surface works with one.": "S fotkou z jiné strany půjde změřit cokoli, co je vidět na obou. Na ploše stačí jedna.",
    "Photos can be used together while the cube stays where it is. On surface works with one.": "Fotky jdou použít společně, dokud kostka zůstává na místě. Na ploše stačí jedna.",
    "Nothing right above can be there": "Tam nic přímo nad tím být nemůže", "The line shows what is above the lower end.": "Čára ukazuje, co je nad dolním koncem.",
    "This place is not on the surface": "Tohle místo na té ploše není",
    "It is measured in the plane of the highlighted side, up to 3 m from the cube. For anything else choose Anywhere.": "Měří se v rovině zvýrazněné strany, nejdál 3 m od kostky. Na cokoli jiného zvol Kdekoli.",
    "One place is not on the surface": "Jedno z míst na té ploše neleží", "Other photos show it elsewhere. Click it in the other photo, or choose Anywhere.": "Podle ostatních fotek je jinde. Klikni na něj na druhé fotce, nebo zvol Kdekoli.",
    "The top is not above the lower end": "Horní konec není nad dolním", "A height goes straight up. For anything slanted measure a distance.": "Výška jde kolmo nahoru. U šikmých věcí měř vzdálenost.",
    "This cannot be told from these photos": "Tohle se z těchhle fotek poznat nedá", "Zoom in on the places, or add a photo from another side.": "Ta místa si přibliž, nebo přidej fotku z jiné strany.",
    "Click the lower end": "Klikni na dolní konec", "Click one arm of the angle": "Klikni na jedno rameno úhlu", "Now its corner": "Teď na jeho vrchol", "Now the other arm": "Teď na druhé rameno",
    "In the other photo the mark has to be on the same thing. If it is not, click the right place there.": "Na druhé fotce musí být značka na stejné věci. Když není, klikni tam na správné místo.",
    "Looking for the cube in the photos": "Hledám kostku na fotkách", "Looking for details that the photos share": "Hledám detaily, které mají fotky společné",
    "Working out where each photo was taken from": "Počítám, odkud byla která fotka vyfocená",
    "It takes up to a minute or two, and only the first time.": "Trvá to nejvýš minutu nebo dvě, a jen poprvé.",
    "Looking for the place in the other photos": "Hledám to místo na ostatních fotkách", "Looking for the last place in the other photos.": "Poslední místo zatím hledám na ostatních fotkách.",
    "If not, click the right place there. The app is not sure of it.": "Když ne, klikni tam na správné místo. Aplikace si jím není jistá.",
    "Right if the marks are on the same things in both photos": "Platí, pokud jsou značky na obou fotkách na stejných věcech",
    "Is the mark on the same thing in the other photo?": "Je značka na druhé fotce na stejné věci?",
    "If not, click the right place there. No photo confirms yet that it lies on the surface.": "Když ne, klikni tam na správné místo. Zatím žádná fotka nepotvrzuje, že leží na ploše.",
    "Places have to lie in the plane with the grid. Click a side of a cube to choose it, once more for the side behind it.": "Místa musí ležet v rovině s mřížkou. Stranu kostky vybereš kliknutím, druhým kliknutím tu za ní.",
    "Compare with the previous photo": "Porovnat s předchozí fotkou", "Compare with the next photo": "Porovnat s další fotkou",
    "Measurements": "Naměřeno", "Right if its places lie on the surface": "Platí, pokud jeho místa leží na ploše",
    "Show it in the photos": "Ukázat na fotkách", "Hide it in the photos": "Skrýt na fotkách",
    "Copy the measurements as text": "Kopírovat měření jako text", "The measurements are copied": "Měření jsou zkopírovaná",
    "Write to the agent about the measurements": "Napsat agentovi o měřeních", "Measurements: {count}": "Měření: {count}",
    "Save the photo with the models and measurements that are shown": "Uložit fotku s modely a měřeními, které jsou vidět", "Save the photo": "Uložit fotku",
    "Not everything is shown yet. Try it in a moment.": "Ještě není všechno vidět. Zkus to za chvilku.",
    "Quality of the photo": "Kvalita fotky", "Quality of the photo. Click for the details.": "Kvalita fotky. Klikni pro podrobnosti.",
    "Cube": "Kostka", "Sides of the cube in sight": "Viditelné strany kostky", "Size of the cube in the photo": "Velikost kostky na fotce", "Sharpness": "Ostrost",
    "Light": "Světlo", "Data from the camera": "Údaje z foťáku", "Reading of the cube": "Čitelnost kostky", "One metre beside the cube": "Metr vedle kostky",
    "good": "dobré", "poor": "slabší", "bad": "špatné", "{count} pixels": "{count} pixelů",
    "Good for measuring.": "Dobrá na měření.", "It can be used, but dimensions from it may be less exact.": "Použít jde, ale rozměry z ní můžou být méně přesné.",
    "Too bad for measuring. The agent does not measure in it, as it would spoil the results.": "Na měření je moc špatná. Agent v ní neměří, protože by zkazila výsledky.",
    "There is no cube in it, so it can only be used for looking, not for measuring.": "Není na ní kostka, takže se na ni dá jen dívat, měřit v ní nejde.",
    "Put the cube beside what you want to measure, so that its pattern can be seen.": "Polož kostku vedle toho, co chceš změřit, aby byl vidět její vzor.",
    "Take it from a corner of the cube and from above, so that two or three of its sides can be seen.": "Foť od rohu kostky a shora, aby byly vidět dvě nebo tři její strany.",
    "Come closer, or put the cube closer to the camera.": "Jdi blíž, nebo dej kostku blíž k foťáku.",
    "Hold still, tap the cube to focus on it, and send the original, not a reduced copy.": "Drž telefon v klidu, ťukni na kostku, aby se zaostřila, a pošli originál, ne zmenšenou kopii.",
    "Turn on more light, and mind reflections on the cube.": "Víc rozsviť a pozor na odlesky na kostce.",
    "Send the original file. Chat apps and editors remove the data that tell how wide the lens sees.": "Pošli původní soubor. Chaty a editory mažou údaje o tom, jak široko objektiv vidí.",
    "The pattern does not look as it should: nothing may cover it, and the photo must not be blurred or edited.": "Vzor nevypadá, jak má: nic ho nesmí zakrývat a fotka nesmí být rozmazaná ani upravená.",
    "Come closer to the cube, with more of its sides in sight.": "Jdi blíž ke kostce, ať je vidět víc jejích stran.",
    "Anywhere": "Kdekoli", "On surface": "Na ploše",
    "It is here": "Je to tady", "Not seen there": "Není tam vidět", "Photo {number}": "Fotka {number}",
    "One photo is not enough": "Jedna fotka nestačí",
    "Comparing the photos": "Porovnávám fotky",
    "The photos could not be compared": "Fotky se nepodařilo porovnat",
    "The cube stood elsewhere in this photo": "Na téhle fotce stála kostka jinde",
    "That cannot be the same place": "To nemůže být stejné místo", "In the other photo it has to be on the line.": "Na druhé fotce musí ležet na čáře.",
    "No other photo shows this place": "Na žádné jiné fotce to místo není", "One more photo from another side would help.": "Pomohla by další fotka z jiné strany.",
    "Looking for it in the other photos": "Hledám to na ostatních fotkách",
    "Click the same place here": "Klikni tady na stejné místo", "Click the same place in the other photo": "Klikni na stejné místo na druhé fotce", "It has to be on the line.": "Musí ležet na čáře.",
    "Should the other photo show another place, click the right one there.": "Kdyby bylo na druhé fotce označené jiné místo, klikni tam na to správné.",
    "Zoom in on the places, in both photos, for a more exact number.": "Pro přesnější číslo si ta místa na obou fotkách přibliž.",
    "Anything that two photos show can be measured.": "Změřit jde cokoli, co je vidět na dvou fotkách.",
    "The cube is hard to read in this photo, so take the numbers as rough.": "Kostka je na téhle fotce špatně čitelná, čísla ber jako hrubá.",
    "Mark": "Označit", "Mark a place to ask about (P)": "Označit místo, na které se chceš zeptat (P)", "Click what you want to ask about": "Klikni na to, na co se chceš zeptat",
    "The numbers go with your next message.": "Čísla půjdou s tvou další zprávou.", "Remove the marks": "Smazat značky", "Write": "Napsat",
    "Back to the chat, to write about the marks": "Zpátky do chatu, napsat o značkách",
    "Previous": "Předchozí", "Next": "Další", "This picture cannot be shown": "Tenhle obrázek nejde zobrazit",
    "Measure": "Měřit", "Cut": "Řez", "Sizes, distances and angles (M)": "Rozměry, vzdálenosti a úhly (M)", "See inside (C)": "Podívat se dovnitř (C)", "Reading the shapes": "Rozpoznávám tvary",
    "Point at an edge, a face or a round part": "Ukaž na hranu, plochu nebo kulatou část",
    "Click it, then another one for the distance between them": "Klikni na ni a pak na další, změří se vzdálenost mezi nimi",
    "Click something else for the distance": "Klikni na něco dalšího a změří se vzdálenost",
    "Point": "Bod", "Length": "Délka", "Diameter": "Průměr", "Radius": "Poloměr", "Area": "Plocha", "Distance": "Vzdálenost", "Angle": "Úhel",
    "Remove the measurements": "Smazat měření", "By a face": "Podle plochy",
    "Click a flat face to cut along it, or a round part to cut across it": "Klikni na rovnou plochu a řez povede podél ní, nebo na kulatou část a povede napříč",
    "Cut lengthwise or across": "Řezat podélně nebo napříč", "Show the other half": "Ukázat druhou půlku", "Position of the cut (mm)": "Poloha řezu (mm)",
    "Cut across {axis}": "Řez napříč osou {axis}",
    "View in 3D": "Zobrazit ve 3D", "Reset the view": "Vrátit pohled", "Open in another application": "Otevřít v jiné aplikaci",
    "Drag to turn · scroll to zoom · Shift and drag to move": "Tažením otáčíš · kolečkem přibližuješ · se Shiftem posouváš",
    "This model cannot be read": "Tenhle model se nedá přečíst", "This computer cannot show 3D models": "Tenhle počítač neumí zobrazit 3D modely",
    "Could not save: {error}": "Nepodařilo se uložit: {error}",
    "No application can open this file. Save a copy and open it yourself.": "Tenhle soubor tu nemá co otevřít. Ulož si kopii a otevři ji jinde.",
    "3D model for printing": "3D model pro tisk", "3D model for CAD": "3D model pro CAD", "SolidCraft design": "Návrh pro SolidCraft",
    "3D model": "3D model", "CAD drawing": "Výkres pro CAD", "Document": "Dokument", "Table": "Tabulka", "Notes": "Poznámky", "Data": "Data",
    "Picture": "Obrázek", "File": "Soubor",
    # what the agent is doing
    "Thinking": "Přemýšlím", "Getting started": "Začínám", "Reading how the cubes work": "Čtu si, jak fungují kostky", "Looking for cubes in the photos": "Hledám kostky na fotkách",
    "Finding exact points": "Hledám přesné body", "Measuring": "Měřím", "Calculating dimensions": "Počítám rozměry", "Finding the model in the photos": "Hledám místo modelu na fotkách", "Drawing a preview": "Kreslím náhled",
    "Building the 3D model": "Stavím 3D model", "Drawing the plan": "Kreslím plán", "Preparing the results": "Připravuji výsledky",
    "Looking at the photos": "Prohlížím si fotky", "Looking at details": "Prohlížím si detaily", "Working": "Pracuji", "Writing": "Píšu",
    "Stopping": "Zastavuji",
    # problems
    "The agent is not signed in. Open Setup from the menu to see how to sign in.":
        "Agent není přihlášený. Jak se přihlásit, ukáže Příprava v nabídce.",
    "The protective sandbox could not start. Open Setup from the menu to see what is missing.":
        "Nepodařilo se spustit ochranný sandbox. Co chybí, ukáže Příprava v nabídce.",
    "The usage limit of your account is reached. Try again after it resets.": "Vyčerpal se limit tvého účtu. Zkus to, až se obnoví.",
    "The agent was not found. Open Setup from the menu.": "Agent tu není nainstalovaný. Otevři v nabídce Přípravu.",
    # setup
    "Cubit works with Claude Code or Codex on this computer; choose in Preferences. This is what it needs.":
        "Cubit pracuje s aplikací Claude Code nebo Codex na tomhle počítači, vybereš si v Nastavení. Potřebuje k tomu:",
    "Agent": "Agent", "Does the work": "Dělá samotnou práci", "Signed in": "Přihlášení", "With your own account": "Tvým vlastním účtem",
    "Protective sandbox": "Ochranný sandbox", "Keeps the agent inside the project's folder": "Nepustí agenta mimo složku projektu",
    "Cubit's own, because this system does not allow the agent's": "Vlastní sandbox Cubitu, protože ten od agenta systém nepovolí",
    "Measuring tools": "Měřicí nástroje", "Reads the cubes, builds models and plans": "Čtou kostky, staví modely a kreslí plány",
    "Run this in a terminal": "Spusť tohle v terminálu", "Copy": "Kopírovat", "Check again": "Zkontrolovat znovu", "Install": "Nainstalovat", "How to fix": "Jak na to",
    "Creating the Python environment": "Vytvářím prostředí Pythonu", "Downloading the measuring tools": "Stahuji měřicí nástroje",
    "Preparing SolidCraft": "Připravuji SolidCraft",
    "Python cannot create environments on this computer": "Python na tomhle počítači neumí vytvořit prostředí",
    "Installation failed. Check the internet connection and try again.": "Instalace se nepovedla. Zkontroluj připojení k internetu a zkus to znovu.",
    # preferences
    "Model": "Model", "Default": "Výchozí", "Fable": "Fable", "Opus": "Opus", "Sonnet": "Sonnet", "Haiku": "Haiku",
    "Does the work in all projects, under the same limits": "Dělá práci ve všech projektech, se stejnými omezeními",
    "Leave a field empty for the usual model, profile and installation.": "Prázdné pole znamená běžný model, profil a instalaci.",
    "Profile folder, such as ~/.codex-personal": "Složka profilu, třeba ~/.codex-personal", "Path to the codex command": "Cesta k příkazu codex",
    "Default is the one set in Claude Code": "Výchozí je ten nastavený v Claude Code",
    "Profile folder, such as ~/.claude-personal": "Složka profilu, třeba ~/.claude-personal", "Path to the claude command": "Cesta k příkazu claude",
    "Leave the two paths empty to use your usual profile and installation.": "Když obě cesty necháš prázdné, použije se tvůj běžný profil a instalace.",
    "Measuring skill": "Měřicí skill",
    "Cubit always uses its own copy. Install the skill to let {agent} measure from photos outside Cubit too.":
        "Cubit používá vždy vlastní kopii. Když skill nainstaluješ, bude {agent} umět měřit z fotek i mimo Cubit.",
    "Skill in {agent}": "Skill pro {agent}", "Installed and up to date": "Nainstalovaný a aktuální", "Not installed": "Není nainstalovaný",
    "Installed, but not the version that belongs to this Cubit": "Nainstalovaný, ale v jiné verzi, než patří k tomuhle Cubitu",
    "Could not be checked": "Nepodařilo se ho zkontrolovat", "Update": "Aktualizovat", "Failed: {error}": "Nepovedlo se: {error}", "Try again": "Zkusit znovu",
    "Another version in your Claude account": "Jiná verze v tvém účtu Claude",
    "Claude Code gets it from your account and could use it instead. Remove it among the skills in Claude's settings.":
        "Claude Code ji dostává z tvého účtu a mohl by použít ji. Odeber ji mezi skilly v nastavení Claude.",
    "Cubes": "Kostky", "Appearance": "Vzhled", "Size": "Velikost", "{percent}%": "{percent} %",
    "Of the text and of everything else. Also Ctrl with the mouse wheel, or Ctrl with +, − and 0.": "Písma i všeho ostatního. Jde to i přes Ctrl a kolečko myši nebo přes Ctrl a +, − a 0.",
    "Measure each printed cube with a caliper. An error of 0.1 mm in the pattern makes about 7 mm over 5 metres.":
        "Každou vytištěnou kostku změř posuvkou. Chyba 0,1 mm na vzoru udělá na 5 metrech asi 7 mm.",
    "Edge of the cube (mm)": "Hrana kostky (mm)", "Width of the black pattern (mm)": "Šířka černého vzoru (mm)",
    "Click the first corner": "Klikni na první roh", "Now the next corner": "Teď na další roh",
    "The next corner, or the first one again to close it": "Na další roh, nebo znovu na první, tím se uzavře",
    "Click the corners one after another: the area they close in, and the length around it. Enter closes it too.":
        "Klikej na rohy jeden po druhém: vyjde plocha, kterou uzavřou, a její obvod. Uzavře ji i Enter.",
    "{area}, {length} around": "{area}, obvod {length}",
    "On a model the place is its corner or edge when one is close, or else the point on its face. It goes with the model.":
        "Na modelu je to jeho roh nebo hrana, když je některá blízko, jinak bod na jeho ploše. Posouvá se s modelem.",
    "Checking the photos": "Kontroluji fotky",
    "No photo shows the cube": "Na žádné fotce není kostka", "No photo is good enough to measure in": "Žádná fotka není dost dobrá na měření",
    "One photo to measure in": "Jedna fotka na měření", "Photos to measure in: {count}": "Fotky na měření: {count}",
    "It is enough for what lies in the plane of a side of the cube, like the floor it stands on. For heights, depths and models add a photo from another side, about a quarter of the way around.":
        "Stačí na to, co leží v rovině některé strany kostky, třeba na podlaze, na které kostka stojí. Pro výšky, hloubky a modely přidej fotku z jiné strany, asi o čtvrt kruhu dál.",
    "The photos do not show the same cube": "Na fotkách není stejná kostka",
    "A cube that stays where it is and is in every photo ties the photos together most reliably.": "Fotky nejspolehlivěji spojí kostka, která zůstává na místě a je na každé z nich.",
    "The photos are taken from almost the same place": "Fotky jsou pořízené skoro ze stejného místa",
    "Depths show only when the views differ. Take one more from the side, about a quarter of the way around what you measure.":
        "Hloubka je poznat, jen když se pohledy liší. Vyfoť ještě jednu z boku, asi o čtvrt kruhu kolem měřené věci.",
    "A wider turn around what you measure, up to a quarter circle, would make depths more exact.": "Hloubky by zpřesnilo obejít měřenou věc víc, až o čtvrt kruhu.",
    "They show the cube from different sides, so what two of them show can be measured anywhere.": "Ukazují kostku z různých stran, takže co je vidět na dvou z nich, jde měřit kdekoli.",
    "Photos with a red grade ({count}) are too bad to measure in. {tip}": "Fotky s červenou známkou ({count}) jsou na měření příliš špatné. {tip}",
    "Photos with an orange grade ({count}) may make the results less exact. {tip}": "Fotky s oranžovou známkou ({count}) můžou výsledky znepřesnit. {tip}",
    "Photos without the cube ({count}) are only for looking.": "Fotky bez kostky ({count}) jsou jen na prohlížení.",
    "Export": "Exportovat", "Export the project": "Export projektu", "Import project": "Importovat projekt", "Cubit projects (zip)": "Projekty Cubitu (zip)",
    "{name} is not a Cubit project": "{name} není projekt Cubitu", "“{name}” is imported": "Projekt „{name}“ je importovaný",
    "Photos: {count}": "Fotky: {count}", "Models: {count}": "Modely: {count}",
    # what a project holds, on the right
    "In the project": "V projektu", "Photos, models and measurements": "Fotky, modely a měření", "Hide or show this part": "Sbalit nebo rozbalit tuhle část",
    "No photos yet. Add some, or drop them into the window.": "Zatím tu nejsou žádné fotky. Přidej je, nebo je přetáhni do okna.",
    "What to do with this photo": "Co s touhle fotkou", "What to do with this model": "Co s tímhle modelem", "What to do with this measurement": "Co s tímhle měřením",
    "Show over the photos": "Ukázat přes fotky", "Show in the photos": "Ukázat na fotkách",
    "Click to view it in 3D": "Kliknutím se otevře ve 3D", "Click to choose it in the photo": "Kliknutím se vybere na fotce", "Click to cancel the choice": "Kliknutím se výběr zruší",
    "Cubit cannot show this kind of file. Its menu saves a copy or opens it in another application.": "Tenhle druh souboru Cubit ukázat neumí. V jeho nabídce jde uložit kopie nebo ho otevřít v jiné aplikaci.",
    "All its files ({formats}) will be deleted from this project for good.": "Všechny jeho soubory ({formats}) se z tohohle projektu nenávratně smažou.",
    "It will be deleted from this project for good.": "Z tohohle projektu se nenávratně smaže.",
    "What was measured in it goes with it: {count}.": "Smaže se s ní i to, co se na ní naměřilo: {count}.",
    "The photo it was measured in is gone": "Fotka, na které se měřilo, už v projektu není",
    "Line": "Čára", "Name of the measurement": "Název měření", "Copy as text": "Kopírovat jako text", "Write to the agent about it": "Napsat o něm agentovi",
    "What you measure in the photos will be listed here.": "Tady bude seznam toho, co na fotkách změříš.",
    "The measurement is copied": "Měření je zkopírované", "The measurements are removed": "Měření jsou odebraná", "“{name}” is removed": "Měření „{name}“ je odebrané",
    "Undo": "Vrátit zpět",
    "They can be measured in, with limits. The note under the photos says more.": "Měřit se na nich dá, ale s omezením. Víc říká poznámka pod fotkami.",
    "Not enough to measure in. The note under the photos says what is missing.": "Na měření to nestačí. Co chybí, říká poznámka pod fotkami.",
}

CZECH = _language() == "cs"


def _(text: str) -> str:
    return CS.get(text, text) if CZECH else text


def number(value: float, places: int = 2) -> str:
    text = f"{value:.{places}f}"
    if places:
        text = text.rstrip("0").rstrip(".")
    text = "0" if text == "-0" else text
    return text.replace(".", ",") if CZECH else text


def steps(count: int) -> str:
    if CZECH:
        return f"{count} " + ("krok" if count == 1 else "kroky" if count < 5 else "kroků")
    return f"{count} step" + ("" if count == 1 else "s")
