import re, sys
from email.utils import formatdate
from xml.sax.saxutils import escape, quoteattr


def appcast(version, build, url, signed, when=None):
    signature = re.search(r'sparkle:edSignature="([A-Za-z0-9+/]{86}==)"', signed)
    length = re.search(r'length="(\d+)"', signed)
    if not signature or not length or not build.isdigit():
        raise ValueError("the update isn't signed")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <title>Ardia</title>
    <item>
      <title>{escape(version)}</title>
      <pubDate>{formatdate(when)}</pubDate>
      <sparkle:version>{build}</sparkle:version>
      <sparkle:shortVersionString>{escape(version)}</sparkle:shortVersionString>
      <sparkle:minimumSystemVersion>14.0</sparkle:minimumSystemVersion>
      <enclosure url={quoteattr(url)} type="application/octet-stream" length="{length[1]}" sparkle:edSignature="{signature[1]}"/>
    </item>
  </channel>
</rss>
"""


if __name__ == "__main__":
    print(appcast(*sys.argv[1:4], sys.stdin.read()), end="")
