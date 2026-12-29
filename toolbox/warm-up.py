"""Builds a small solid once. Where SolidCraft is not installed, its package downloads the
program on first use, which the agent's sandbox, without a network, could not do."""
import os
import tempfile

import cv2, ezdxf, matplotlib, scipy, trimesh  # noqa: E401, F401  (fail now rather than in a chat)
import solidcraft as sc

folder = tempfile.mkdtemp()
os.chdir(folder)  # SolidCraft writes only where it was started
with sc.session() as d:
    d.cmd.solid.box(length=10, width=10, height=10)
    path = os.path.abspath("cube.stl")
    d.cmd.file.export_stl(path=path)
    assert os.path.getsize(path) > 0
print("SolidCraft works")
