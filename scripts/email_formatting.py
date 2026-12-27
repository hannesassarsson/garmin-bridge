"""Render a useful Markdown subset as responsive, email-client-friendly HTML."""
from __future__ import annotations

import html
import re
from typing import Iterable


def _inline(value: str) -> str:
    value = html.escape(value.strip(), quote=True)
    value = re.sub(r"`([^`]+)`", r'<code style="background:#173043;padding:2px 5px;border-radius:4px;color:#eaf7ff;">\1</code>', value)
    value = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", value)
    return value


def markdown_to_email_html(report: str, title: str, label: str = "COACH OS · RAPPORT") -> str:
    """Render headings, paragraphs, lists, and Markdown tables without exposing raw pipes."""
    lines = report.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    rendered: list[str] = []
    paragraph: list[str] = []
    in_list = False
    in_table = False

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            text = " ".join(part.strip() for part in paragraph)
            rendered.append('<p style="margin:0 0 14px;line-height:1.7;color:#d9e4ec;font-size:15px;">' + _inline(text) + "</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            rendered.append("</ul>")
            in_list = False

    def close_table() -> None:
        nonlocal in_table
        if in_table:
            rendered.append("</tbody></table>")
            in_table = False

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            flush_paragraph()
            close_list()
            close_table()
            i += 1
            continue

        # A table row is parsed as cells, not escaped into visible pipe characters.
        if line.startswith("|") and line.endswith("|") and line.count("|") >= 2:
            flush_paragraph()
            close_list()
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
                i += 1
                continue
            if not in_table:
                rendered.append('<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;margin:10px 0 18px;font-size:13px;">')
                rendered.append("<thead><tr>")
                for cell in cells:
                    rendered.append('<th align="left" style="padding:9px 8px;background:#153044;color:#8cecff;border:1px solid #29495b;font-weight:700;">' + _inline(cell) + "</th>")
                rendered.append("</tr></thead><tbody>")
                in_table = True
            else:
                rendered.append("<tr>")
                for cell in cells:
                    rendered.append('<td style="padding:8px;border:1px solid #29495b;color:#d9e4ec;vertical-align:top;">' + _inline(cell) + "</td>")
                rendered.append("</tr>")
            i += 1
            continue

        close_table()
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            styles = {
                1: "font-size:23px;line-height:1.3;color:#8cecff;margin:26px 0 12px;padding-bottom:8px;border-bottom:1px solid #29495b;",
                2: "font-size:18px;line-height:1.35;color:#8cecff;margin:22px 0 10px;",
                3: "font-size:16px;line-height:1.35;color:#f1f7fb;margin:18px 0 8px;",
            }
            rendered.append(f'<h{level} style="{styles[level]}">' + _inline(heading.group(2)) + f"</h{level}>")
            i += 1
            continue
        if re.fullmatch(r"[-*_]{3,}", line):
            flush_paragraph()
            close_list()
            rendered.append('<hr style="border:0;border-top:1px solid #29495b;margin:20px 0;">')
            i += 1
            continue
        if re.match(r"^[-*+]\s+", line):
            flush_paragraph()
            if not in_list:
                rendered.append('<ul style="padding-left:22px;margin:0 0 16px;color:#d9e4ec;">')
                in_list = True
            item = re.sub(r"^[-*+]\s+", "", line)
            rendered.append('<li style="padding:0 0 8px 3px;line-height:1.65;">' + _inline(item) + "</li>")
            i += 1
            continue
        if re.match(r"^\d+[.)]\s+", line):
            flush_paragraph()
            close_list()
            item = re.sub(r"^\d+[.)]\s+", "", line)
            rendered.append('<p style="margin:0 0 10px 4px;line-height:1.65;color:#d9e4ec;">' + _inline(item) + "</p>")
            i += 1
            continue

        close_list()
        paragraph.append(line)
        i += 1

    flush_paragraph()
    close_list()
    close_table()

    body = "".join(rendered)
    safe_title = html.escape(title)
    safe_label = html.escape(label)
    return f"""<!doctype html>
<html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#071018;font-family:Arial,Helvetica,sans-serif;color:#d9e4ec;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#071018;padding:18px 8px;"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:680px;background:#0b1722;border:1px solid #203c4d;"><tr><td style="padding:24px 20px;">
<div style="color:#8cecff;font-size:11px;letter-spacing:1.5px;margin-bottom:12px;">{safe_label}</div>
<h1 style="font-size:23px;line-height:1.3;color:#8cecff;margin:0 0 22px;">{safe_title}</h1>
{body}
<p style="margin:24px 0 0;padding-top:14px;border-top:1px solid #29495b;color:#8ba8b8;font-size:12px;">Coach OS · Träningsdata och rekommendationer baserade på tillgängliga uppgifter.</p>
</td></tr></table></td></tr></table></body></html>"""
