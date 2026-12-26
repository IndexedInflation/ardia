import pathlib, sys, unittest
from xml.etree import ElementTree

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import appcast

SIGNED = f'sparkle:edSignature="{"A" * 86}==" length="123"'
NS = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"


class Feed(unittest.TestCase):
    def test_lists_the_signed_download(self):
        item = ElementTree.fromstring(appcast.appcast("0.2.54-nightly.2", "202612270101", "https://x/a.zip?a&b", SIGNED).encode()).find("channel/item")
        self.assertEqual(item.find(NS + "version").text, "202612270101")
        self.assertEqual(item.find(NS + "shortVersionString").text, "0.2.54-nightly.2")
        self.assertIsNone(item.find(NS + "channel"))
        self.assertEqual(item.find("enclosure").attrib["length"], "123")
        self.assertEqual(item.find("enclosure").attrib["url"], "https://x/a.zip?a&b")

    def test_refuses_an_unsigned_download(self):
        with self.assertRaises(ValueError):
            appcast.appcast("1", "2", "https://x", "")


if __name__ == "__main__":
    unittest.main()
