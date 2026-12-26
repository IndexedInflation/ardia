import re, sys
from email.utils import formatdate
from xml.sax.saxutils import escape, quoteattr


def proof(signed):
    signature = re.search(r'sparkle:edSignature="([A-Za-z0-9+/]{86}==)"', signed)
    length = re.search(r'length="(\d+)"', signed)
    if not signature or not length:
        raise ValueError("the update isn't signed")
    return f'type="application/octet-stream" length="{length[1]}" sparkle:edSignature="{signature[1]}"'


def appcast(version, build, url, signed, when=None, notes=None, deltas=""):
    if not build.isdigit():
        raise ValueError("the update has no build number")
    small = ""
    for line in deltas.splitlines():
        earlier, delta = line.split(" ", 1)
        if not earlier.isdigit():
            raise ValueError("a small update has no build number")
        where = f"{url.rsplit('/', 1)[0]}/{earlier}.delta"
        small += f'\n        <enclosure url={quoteattr(where)} sparkle:deltaFrom="{earlier}" {proof(delta)}/>'
    if small:
        small = f"\n      <sparkle:deltas>{small}\n      </sparkle:deltas>"
    described = f"\n      <description>{escape(notes)}</description>" if notes else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <title>Ardia</title>
    <item>
      <title>{escape(version)}</title>{described}
      <pubDate>{formatdate(when)}</pubDate>
      <sparkle:version>{build}</sparkle:version>
      <sparkle:shortVersionString>{escape(version)}</sparkle:shortVersionString>
      <sparkle:minimumSystemVersion>14.0</sparkle:minimumSystemVersion>
      <enclosure url={quoteattr(url)} {proof(signed)}/>{small}
    </item>
  </channel>
</rss>
"""


if __name__ == "__main__":
    notes = open(sys.argv[4]).read() if len(sys.argv) > 4 else None
    deltas = open(sys.argv[5]).read() if len(sys.argv) > 5 else ""
    print(appcast(*sys.argv[1:4], sys.stdin.read(), notes=notes, deltas=deltas), end="")
