#!/usr/bin/env python3
"""site-src/build.py: puts the landing page together (page.html + style.css + app.js + faq.json, and docker/allowlist.txt) into site/index.html.

One file with everything inline but the fonts and the pictures: no request stands between the page and its first paint. The FAQ is in one place
(faq.json) for the page and for the FAQPage data the search engines read; the allowlist on the page is the one the relay uses."""
import html, json, os, re
here = os.path.dirname(os.path.abspath(__file__))
read = lambda *p: open(os.path.join(here, *p), encoding="utf-8").read()
faq = json.loads(read("faq.json"))
code = lambda t: re.sub(r"\b(apt-get install|pip install|npm install|git clone|cargo|apt-get)\b", r"<code>\1</code>", html.escape(t, quote=False))
ld = {"@context": "https://schema.org", "@type": "FAQPage",
      "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}
hosts = [l.strip() for l in read("..", "docker", "allowlist.txt").splitlines() if l.strip() and not l.startswith("#")]
css = re.sub(r"\n\s*", "\n", re.sub(r"/\*.*?\*/", "", read("style.css"), flags=re.S)).strip()
out = read("page.html")
for name, (w, h) in json.loads(read("art", "sizes.json")).items():
    out = out.replace("{{SIZE " + name + "}}", f'width="{w}" height="{h}"')
for key, value in {
    "STYLE": css, "APP": read("app.js").strip(), "FAQ_LD": json.dumps(ld, ensure_ascii=False, indent=1),
    "FAQ": "\n".join(f"<details{' open' if i == 0 else ''}><summary>{html.escape(q)}</summary><p>{code(a)}</p></details>" for i, (q, a) in enumerate(faq)),
    "HOSTS": "".join(f"<li>{h}</li>" for h in hosts), "NHOSTS": str(len(hosts)),
}.items():
    out = out.replace("{{" + key + "}}", value)
assert "{{" not in out, "a placeholder was not filled"
open(os.path.join(here, "..", "site", "index.html"), "w", encoding="utf-8").write(out)
print("site/index.html:", len(out.encode()), "bytes,", len(faq), "questions,", len(hosts), "hosts")
