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
    "Drop the photos here": "Pusť fotky sem",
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
    "The model over the photo (Space)": "Model přes fotku (mezerník)", "Outline": "Obrys", "Only the edges of the model (O)": "Jen hrany modelu (O)", "Opacity": "Krytí",
    "Find its place": "Najít jeho místo", "The agent works it out from what it measured": "Agent ho zjistí z toho, co naměřil", "Loading the model": "Načítám model",
    "It is not known yet where this model stands in the photos.": "Zatím se neví, kde tenhle model na fotkách stojí.",
    "It is not known where the model stands in this photo.": "Neví se, kde model stojí na téhle fotce.",
    "Try the model in another photo": "Zkusit model na jiné fotce", "Try it here": "Zkusit ho tady",
    "Puts the model on the surface the cube stands on; then drag it": "Postaví model na plochu, na které stojí kostka; pak ho přetáhni",
    "Turn": "Otočení", "Lift": "Zvednutí", "How high above 0, the bottom of the marked cube (mm)": "Jak vysoko nad nulou, tedy spodkem označené kostky (mm)",
    "Click a cube to have 0 at its bottom.": "Kliknutím na kostku bude nula na jejím spodku.",
    "The cube with 0 is hard to read here, so the height may be off.": "Kostka s nulou je tu špatně čitelná, takže výška nemusí sedět.",
    "The label above another cube moves 0 to its bottom.": "Štítek nad jinou kostkou přesune nulu na její spodek.",
    "Take the model away": "Odebrat model", "Drag the model where it should stand.": "Přetáhni model tam, kde má stát.",
    "There is no cube in this photo, so the model cannot be shown in it.": "Na téhle fotce není kostka, takže na ní model nejde ukázat.",
    "Distances and heights on the photo (M)": "Vzdálenosti a výšky na fotce (M)", "Height": "Výška", "Looking for the cube": "Hledám kostku",
    "This photo could not be examined": "Tuhle fotku se nepovedlo prozkoumat", "There is no cube in this photo": "Na téhle fotce není kostka",
    "It is the cube that gives the scale.": "Měřítko dává právě kostka.", "Click where it stands": "Klikni, kde to stojí", "Now what is right above it": "Teď na to, co je přímo nad tím",
    "The height is measured straight up from the surface the cube stands on.": "Výška se měří svisle od plochy, na které stojí kostka.",
    "Click one end": "Klikni na jeden konec", "Now the other end": "Teď na druhý konec",
    "Both ends have to lie on the surface with the grid. For anything else choose Anywhere.": "Oba konce musí ležet na ploše s mřížkou. Na cokoli jiného zvol Kdekoli.",
    "Anywhere": "Kdekoli", "On surface": "Na ploše", "Between any places that two photos show": "Mezi libovolnými místy, která jsou vidět na dvou fotkách",
    "From this photo alone, on what the cube stands on": "Jen z téhle fotky, na tom, na čem kostka stojí",
    "From this photo alone, straight up from what the cube stands on": "Jen z téhle fotky, kolmo nahoru od toho, na čem kostka stojí",
    "It is here": "Je to tady", "Not seen there": "Není tam vidět", "Photo {number}": "Fotka {number}",
    "One photo is not enough": "Jedna fotka nestačí", "With a photo from another side, anything that both show can be measured.": "S fotkou z jiné strany půjde změřit cokoli, co je vidět na obou.",
    "Comparing the photos": "Porovnávám fotky", "To know where each was taken from. The first time it can take a minute or two.": "Aby bylo jasné, odkud byla která vyfocená. Poprvé to může trvat minutu nebo dvě.",
    "The photos could not be compared": "Fotky se nepodařilo porovnat",
    "The cube stood elsewhere in this photo": "Na téhle fotce stála kostka jinde", "Photos can be used together while the cube stays where it is.": "Fotky jdou použít společně, dokud kostka zůstává na místě.",
    "That cannot be the same place": "To nemůže být stejné místo", "In the other photo it has to be on the line.": "Na druhé fotce musí ležet na čáře.",
    "No other photo shows this place": "Na žádné jiné fotce to místo není", "One more photo from another side would help.": "Pomohla by další fotka z jiné strany.",
    "Looking for it in the other photos": "Hledám to na ostatních fotkách", "Is it the same place in the other photo?": "Je na druhé fotce stejné místo?",
    "If not, click the right one there. It has to be on the line.": "Pokud ne, klikni tam na to správné. Musí ležet na čáře.",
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
    "Cubes": "Kostky",
    "Measure each printed cube with a caliper. An error of 0.1 mm in the pattern makes about 7 mm over 5 metres.":
        "Každou vytištěnou kostku změř posuvkou. Chyba 0,1 mm na vzoru udělá na 5 metrech asi 7 mm.",
    "Edge of the cube (mm)": "Hrana kostky (mm)", "Width of the black pattern (mm)": "Šířka černého vzoru (mm)",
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
