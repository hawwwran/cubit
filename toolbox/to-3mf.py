#!/usr/bin/env python3
"""to-3mf.py MODEL.step|.stp|.stl|.obj|.glb|.sc OUT.3mf: the same model as a 3MF, which the app can show.
Prints "::large" when it has too many triangles for that. STL and OBJ name no unit; they are taken as millimetres."""
import os
import sys
import zipfile

import solidcraft as sc

MOST = 1_000_000

source, out = map(os.path.abspath, sys.argv[1:3])
os.chdir(os.path.commonpath([os.path.dirname(source), os.path.dirname(out)]))  # SolidCraft reads and writes only below where it was started
part = os.path.join(os.path.dirname(out), f".{os.getpid()}.3mf")  # hidden, so that nobody takes it for finished
try:
    with sc.session() as d:
        if source.lower().endswith((".step", ".stp")):
            d.cmd.file.insert_step(path=source, link=False)
        elif source.lower().endswith(".sc"):
            # A design may name other files to read; only those beside it are.
            d.cmd.doc.open(path=source, read_only=True, linked_bodies="folder")
        else:
            d.cmd.file.insert_mesh(path=source)
        d.cmd.file.export_3mf(path=part)
    with zipfile.ZipFile(part) as package:
        triangles = sum(line.count(b"<triangle ") for name in package.namelist() if name.endswith(".model") for line in package.open(name))
    if triangles > MOST:
        print("::large")
        sys.exit(1)
    os.replace(part, out)
finally:
    if os.path.exists(part):
        os.remove(part)
