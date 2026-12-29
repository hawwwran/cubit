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
    "Kitchen table": "Kuchyňský stůl", "Yesterday": "Včera", "Working…": "Pracuje…",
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
    "Claude is still working": "Claude ještě pracuje",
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
    "No cube": "Bez kostky",
    "No cube was found in this photo. It can only be used for looking, not for measuring.":
        "Na téhle fotce není vidět kostka. Poslouží jen k prohlédnutí, ne k měření.",
    "Stopped": "Zastaveno", "Done in {time}": "Hotovo za {time}", "Claude could not finish": "Claude práci nedokončil",
    # results
    "Save a copy": "Uložit kopii", "Open": "Otevřít", "Click to enlarge": "Kliknutím zvětšíš", "Saved as {name}": "Uloženo jako {name}",
    "Could not save: {error}": "Nepodařilo se uložit: {error}",
    "No application can open this file. Save a copy and open it yourself.": "Tenhle soubor tu nemá co otevřít. Ulož si kopii a otevři ji jinde.",
    "3D model for printing": "3D model pro tisk", "3D model for CAD": "3D model pro CAD", "SolidCraft design": "Návrh pro SolidCraft",
    "3D model": "3D model", "CAD drawing": "Výkres pro CAD", "Document": "Dokument", "Table": "Tabulka", "Notes": "Poznámky", "Data": "Data",
    "Picture": "Obrázek", "File": "Soubor",
    # what Claude is doing
    "Getting started": "Začínám", "Reading how the cubes work": "Čtu si, jak fungují kostky", "Looking for cubes in the photos": "Hledám kostky na fotkách",
    "Finding exact points": "Hledám přesné body", "Measuring": "Měřím", "Calculating dimensions": "Počítám rozměry", "Drawing a preview": "Kreslím náhled",
    "Building the 3D model": "Stavím 3D model", "Drawing the plan": "Kreslím plán", "Preparing the results": "Připravuji výsledky",
    "Looking at the photos": "Prohlížím si fotky", "Looking at details": "Prohlížím si detaily", "Working": "Pracuji", "Writing": "Píšu",
    "Stopping": "Zastavuji",
    # problems
    "Claude Code is not signed in. Open a terminal, run claude and sign in, then try again.":
        "Claude Code není přihlášený. Spusť v terminálu claude, přihlas se a zkus to znovu.",
    "Claude's protective sandbox could not start. Open Setup from the menu to see what is missing.":
        "Nepodařilo se spustit ochranný sandbox pro Claude. Co chybí, ukáže Příprava v nabídce.",
    "Your Claude usage limit is reached. Try again after it resets.": "Vyčerpal se limit tvého účtu Claude. Zkus to, až se obnoví.",
    "Claude Code was not found. Open Setup from the menu.": "Claude Code tu není nainstalovaný. Otevři v nabídce Přípravu.",
    # setup
    "Cubit works with Claude Code on this computer. This is what it needs.": "Cubit pracuje s aplikací Claude Code na tomhle počítači. Potřebuje k tomu:",
    "The agent that does the work": "Agent, který udělá práci", "Signed in to Claude": "Přihlášení do Claude", "With your own account": "Tvým vlastním účtem",
    "Protective sandbox": "Ochranný sandbox", "Keeps Claude inside the project's folder": "Nepustí Claude mimo složku projektu",
    "Measuring tools": "Měřicí nástroje", "Reads the cubes, builds models and plans": "Čtou kostky, staví modely a kreslí plány",
    "Run this in a terminal": "Spusť tohle v terminálu", "Copy": "Kopírovat", "Check again": "Zkontrolovat znovu", "Install": "Nainstalovat", "How to fix": "Jak na to",
    "Creating the Python environment": "Vytvářím prostředí Pythonu", "Downloading the measuring tools": "Stahuji měřicí nástroje",
    "Preparing SolidCraft": "Připravuji SolidCraft",
    "Python cannot create environments on this computer": "Python na tomhle počítači neumí vytvořit prostředí",
    "Installation failed. Check the internet connection and try again.": "Instalace se nepovedla. Zkontroluj připojení k internetu a zkus to znovu.",
    # preferences
    "Model": "Model", "Default": "Výchozí", "Fable": "Fable", "Opus": "Opus", "Sonnet": "Sonnet", "Haiku": "Haiku",
    "Default is the one set in Claude Code": "Výchozí je ten nastavený v Claude Code",
    "Profile folder, such as ~/.claude-personal": "Složka profilu, třeba ~/.claude-personal", "Path to the claude command": "Cesta k příkazu claude",
    "Leave the two paths empty to use your usual profile and installation.": "Když obě cesty necháš prázdné, použije se tvůj běžný profil a instalace.",
    "Cubes": "Kostky",
    "Measure each printed cube with a caliper. An error of 0.1 mm in the pattern makes about 7 mm over 5 metres.":
        "Každou vytištěnou kostku změř posuvkou. Chyba 0,1 mm na vzoru udělá na 5 metrech asi 7 mm.",
    "Edge of the cube (mm)": "Hrana kostky (mm)", "Width of the black pattern (mm)": "Šířka černého vzoru (mm)",
}

CZECH = _language() == "cs"


def _(text: str) -> str:
    return CS.get(text, text) if CZECH else text


def steps(count: int) -> str:
    if CZECH:
        return f"{count} " + ("krok" if count == 1 else "kroky" if count < 5 else "kroků")
    return f"{count} step" + ("" if count == 1 else "s")
