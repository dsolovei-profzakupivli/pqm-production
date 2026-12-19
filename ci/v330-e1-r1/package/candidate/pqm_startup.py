"""Inline startup and recovery for the PQM HTML document."""
import re
from functools import cache

import pqm_static

_CORE = re.compile(r'(<script\b[^>]*\bsrc="/[^"]+\.js\?sha256=[a-f0-9]{64}"[^>]*>|'
                   r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="/[^"]+\.css\?sha256=[a-f0-9]{64}"[^>]*>)')


@cache
def bootstrap():
    return (pqm_static.ROOT/"pqm-boot.html").read_text(encoding="utf-8")


def guard(raw):
    def mark(match):
        tag=match[0]
        return tag if "data-pqm-optional" in tag else tag[:-1]+" data-pqm-critical>"

    html = _CORE.sub(mark,raw.decode("utf-8"))
    html = html.replace("<html ",f'<html data-pqm-boot="loading" data-pqm-revision="{pqm_static.revision()}" ',1)
    html = html.replace("<head>","<head>"+bootstrap(),1)
    notice = ('<section id="pqmBootNotice" role="status"><h1>PQM</h1><p>Завантаження застосунку…</p>'
              '<button type="button" data-pqm-reload>Оновити сторінку</button>'
              '<noscript>Для роботи PQM увімкніть JavaScript.</noscript></section>')
    update = ('<aside id="pqmVersionNotice" role="status" hidden>'
              '<span>Доступна нова версія PQM.</span> <button type="button" data-pqm-reload>Оновити PQM</button></aside>')
    return html.replace("<body>","<body>"+notice+update,1).encode("utf-8")
