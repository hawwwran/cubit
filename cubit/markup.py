"""The Markdown Claude writes, as blocks the chat can lay out. No GTK.

    ("text", pango)            paragraphs, headings and lists, one label
    ("code", plain)
    ("table", [[pango, ...]])  the first row is the header
"""

from __future__ import annotations

import html
import re
from typing import List, Tuple

_INLINE = re.compile(
    r"(?P<code>`+)(?P<code_text>.+?)(?P=code)"
    r"|\*\*(?P<bold>.+?)\*\*"
    r"|(?<![\w*])\*(?P<italic>[^\s*](?:[^*]*[^\s*])?)\*(?![\w*])"
    r"|(?<!\w)_(?P<under>[^\s_](?:[^_]*[^\s_])?)_(?!\w)"
    r"|\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)"
)


def inline(text: str) -> str:
    out, at = [], 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[at:m.start()], quote=False))
        at = m.end()
        if m["code"]:
            out.append(f"<tt>{html.escape(m['code_text'].strip(), quote=False)}</tt>")
        elif m["bold"]:
            out.append(f"<b>{inline(m['bold'])}</b>")
        elif m["italic"] or m["under"]:
            out.append(f"<i>{inline(m['italic'] or m['under'])}</i>")
        elif re.match(r"https?://", m["url"]):
            out.append(f'<a href="{html.escape(m["url"])}">{html.escape(m["label"], quote=False)}</a>')
        else:
            out.append(html.escape(m["label"], quote=False))
    return "".join(out) + html.escape(text[at:], quote=False)


def _cells(line: str) -> List[str]:
    return [inline(c.strip().replace("\\|", "|")) for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def parse(text: str) -> List[Tuple]:
    blocks: List[Tuple] = []
    lines, paragraph = text.splitlines(), []

    def flush():
        while paragraph and not paragraph[-1]:
            paragraph.pop()
        if paragraph:
            blocks.append(("text", "\n".join(paragraph)))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = re.match(r"\s*(```+|~~~+)", line)
        if fence:
            flush()
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence[1]):
                body.append(lines[i])
                i += 1
            blocks.append(("code", "\n".join(body)))
        elif "|" in line and i + 1 < len(lines) and re.fullmatch(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*", lines[i + 1]) and "-" in lines[i + 1]:
            flush()
            rows = [_cells(line)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            width = len(rows[0])
            blocks.append(("table", [(r + [""] * width)[:width] for r in rows]))
            continue
        elif not line.strip():
            if paragraph and paragraph[-1]:
                paragraph.append("")
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            flush()
        else:
            heading = re.match(r"(#{1,6})\s+(.*)", line)
            item = re.match(r"(\s*)([-*+]|\d+[.)])\s+(.*)", line)
            if heading:
                if paragraph and paragraph[-1]:
                    paragraph.append("")
                size = "large" if len(heading[1]) <= 2 else "medium"
                paragraph.append(f'<span size="{size}" weight="bold">{inline(heading[2].rstrip("# "))}</span>')
            elif item:
                mark = "•" if item[2] in "-*+" else item[2]
                paragraph.append("\u2003" * (1 + len(item[1].expandtabs(4)) // 2) + f"{mark} {inline(item[3])}")
            else:
                paragraph.append(inline(re.sub(r"^\s*>\s?", "", line).strip()))
        i += 1
    flush()
    return blocks
