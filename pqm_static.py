"""Content-versioned URLs and cache policy for shipped public assets."""
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
NO_STORE = "no-store, no-cache, must-revalidate"
IMMUTABLE = "public, max-age=31536000, immutable"
TAG = re.compile(r"<(?:script|link|img)\b[^>]*>", re.I)
REFERENCE = re.compile(r'\b(src|href)="(/?[\w./-]+)(?:\?v=\d+)?"')


@cache
def versions():
    return json.loads((ROOT/"pqm-public-assets.json").read_text(encoding="utf-8"))


@cache
def revision():
    # Include HTML and the inline startup template in the release identity.
    parts = [json.dumps(versions(),sort_keys=True).encode(),(ROOT/"index.html").read_bytes()]
    boot = ROOT/"pqm-boot.html"
    if boot.is_file():
        parts.append(boot.read_bytes())
    return sha256(b"\0".join(parts)).hexdigest()


def url(path):
    return "/" + path + "?sha256=" + versions()[path]


def read_public(target):
    return target.read_bytes()


def cache_control(path, query, body):
    if not query.startswith("sha256="):
        return NO_STORE
    digest = versions().get(path)
    if digest and query == "sha256=" + digest and sha256(body).hexdigest() == digest:
        return IMMUTABLE
    return None


def version_html(raw):
    def version_tag(match):
        tag = match[0]
        source = REFERENCE.search(tag)
        if not source or (path:=source[2].lstrip("/")) not in versions():
            return tag
        return tag[:source.start()] + f'{source[1]}="{url(path)}"' + tag[source.end():]

    return TAG.sub(version_tag,raw.decode("utf-8")).encode("utf-8")
