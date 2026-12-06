"""Controlled A/B publication on one synthetic PQM origin."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from threading import Lock
from urllib.parse import urlsplit

HOME=Path(__file__).resolve().parent
ROOT=Path.cwd().resolve()
assert ROOT==HOME/"trial"
DATA=Path(sys.argv[1]).resolve()
assert DATA.is_relative_to(HOME/"synthetic-data")
MARKER=DATA/"published-release"
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"validation"))
fixture=ROOT/"validation/edr_classification_browser_fixture.py"
source=fixture.read_text(encoding="utf-8").split("if __name__ == '__main__':",1)[0]
source=source.replace("with ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:",
    "with server.ExclusiveThreadingHTTPServer(('127.0.0.1', 0), overlay_handler(server)) as http:")


def overlay_handler(server):
    import pqm_static
    import pqm_startup
    assets=pqm_static.versions()
    latest=dict(assets)
    changed={}
    read_original=pqm_static.read_public
    versions_original=pqm_static.versions
    revision_original=pqm_static.revision
    original_html=pqm_static.version_html(read_original(ROOT/"index.html"))
    # A synthetic marker only changes file identity; the CSS layout and JPEG
    # pixels in the two releases are the same.
    for name in ("assets/winter/night.jpg","styles.css","app.js","pqm_winter.css","pqm_winter.js","pqm_decorations.js"):
        raw=read_original(ROOT/name)
        for asset,old in assets.items():
            if asset in changed:
                raw=raw.replace(old.encode(),latest[asset].encode())
        if name.endswith(".jpg"):
            raw+=b"\nPQM fixture release B"
        else:
            raw+=b"\n/* PQM fixture release B */\n"
        latest[name]=sha256(raw).hexdigest()
        changed[name]=raw
    rev_a=revision_original()
    rev_b=sha256(json.dumps(latest,sort_keys=True).encode()).hexdigest()
    events=[]
    lock=Lock()
    active=lambda: MARKER.read_text(encoding="ascii").strip() if MARKER.exists() else "A"
    pqm_static.versions=lambda: latest if active()=="B" else versions_original()
    pqm_static.revision=lambda: rev_b if active()=="B" else rev_a
    def version_read(target):
        path=target.relative_to(ROOT).as_posix()
        return changed[path] if active()=="B" and path in changed else read_original(target)
    pqm_static.read_public=version_read
    icon="/assets/pqm-q-favicon-prod-192.png"
    manifest={
        "id":"/pqm-version-lab","start_url":"/?view=workQueue","scope":"/",
        "name":"PQM V32.8 isolated install test","short_name":"PQM V32.8 Lab","display":"standalone",
        "icons":[{"src":icon,"sizes":"192x192","type":"image/png"}],
    }

    class Handler(server.Handler):
        def public_lab(self,body,content_type):
            self.send_response(200)
            self.send_header("Content-Type",content_type)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            request=urlsplit(self.path)
            path=request.path
            if path=="/.pqm-lab-manifest.webmanifest":
                return self.public_lab(json.dumps(manifest).encode(),"application/manifest+json")
            if path=="/.pqm-lab-events":
                with lock:
                    payload=json.dumps({"revision":active(),"events":events}).encode()
                return self.public_lab(payload,"application/json")
            if path=="/api/uo-work-queue" and "summary=" not in request.query and self.headers.get("X-PQM-Lab-Queue-502")=="1":
                return self.send_error(502,"Fixture operational API interruption")
            if path=="/" and self.headers.get("X-PQM-Lab-Stale-Document")=="1":
                html=pqm_startup.guard(original_html).replace(rev_b.encode(),rev_a.encode(),1)
                return self.public_lab(html,"text/html; charset=utf-8")
            if path in ("/","/index.html","/.pqm-static-revision") or request.query.startswith("sha256="):
                with lock:
                    events.append([active(),path,request.query if request.query.startswith("sha256=") else ""])
            return super().do_GET()

    original_guard=pqm_startup.guard
    def with_test_manifest(raw):
        return original_guard(raw).replace(b"</head>",
            b'<link rel="manifest" href="/.pqm-lab-manifest.webmanifest"></head>',1)
    pqm_startup.guard=with_test_manifest
    return Handler


exec(compile(source,str(fixture),"exec"),globals())
serve(DATA,"start-work-queue")
