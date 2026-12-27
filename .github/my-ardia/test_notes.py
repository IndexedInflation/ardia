import contextlib, io, json, os, pathlib, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import appcast, notes

BODY = """## New

- **Links can switch to an open tab.** Set it in Settings › Tabs. Peek still comes first. Thanks, [@someone](https://example.invalid/1).

## Faster

- **Pages open sooner.** `Cache` is read [once](https://example.invalid).

## Fixed

- **A crash is gone.**
- Small thing without a title.

## Not yet

- **Something broken.** Still.

## Install

- **Not a change.** No.
"""


class Reading(unittest.TestCase):
    def test_leaves_out_what_only_matters_on_other_computers(self):
        titles = [
            "Add an extension from a link on Windows and Linux.",
            "Windows and Linux: dropping a link no longer closes Ardia.",
            "Windows open sooner.",
            "Works on Windows and Mac.",
            "Closing windows is faster.",
        ]
        found, _ = notes.read("## New\n" + "\n".join(f"- **{title}**" for title in titles))
        self.assertEqual([change["title"] for change in found], titles[2:])
        found, _ = notes.read("## New\n- **Opens from any app on Linux.** Now on Mac too.")
        self.assertEqual(len(found), 1)

    def test_reads_my_commits_with_and_without_more_words(self):
        log = "Second title\x1f\x1e\nFirst title\x1fWhy it is there.\n\nMore detail.\n\x1e\n"
        self.assertEqual(notes.own(log), [("Second title.", ""), ("First title.", "Why it is there.")])
        self.assertEqual(notes.own("Title\x1f\nCo-Authored-By: A <a@b>\n\x1e"), [("Title.", "")])

    def test_reads_titles_and_plain_text_and_leaves_out_what_is_not_a_change(self):
        found, small = notes.read(BODY)
        self.assertEqual(
            found,
            [
                {"kind": "new", "title": "Links can switch to an open tab.", "text": "Set it in Settings › Tabs."},
                {"kind": "faster", "title": "Pages open sooner.", "text": "Cache is read once."},
                {"kind": "fixed", "title": "A crash is gone.", "text": ""},
            ],
        )
        self.assertEqual(small, 1)

    def test_an_unknown_heading_still_counts_as_a_change(self):
        self.assertEqual(notes.read("## Shiny\n- **X.** Y.")[0], [{"kind": "new", "title": "X.", "text": "Y."}])
        self.assertEqual(notes.read(""), ([], 0))
        self.assertEqual(notes.read(None), ([], 0))

    def test_descriptions_are_one_short_sentence(self):
        self.assertEqual(notes.short("One two three. Four five."), "One two three.")
        long = "A group lost its name and color when it moved, and with sharing switched on the tabs in it went blank until a restart."
        self.assertEqual(notes.short(long), "A group lost its name and color when it moved.")
        self.assertEqual(notes.short("word " * 200), "")
        self.assertEqual(notes.short("On Linux it stayed on disk. It is gone now."), "It is gone now.")
        self.assertEqual(notes.short(""), "")

    def test_a_list_is_never_cut_in_the_middle(self):
        self.assertEqual(notes.short("Drawing the address bar, reading plugins, saving the session and opening the settings waited for the disk"), "")

    def test_titles_drop_what_only_matters_on_other_computers(self):
        self.assertEqual(notes.trimmed("It stays behind, and opens anywhere on Windows and Linux."), "It stays behind.")
        self.assertEqual(notes.trimmed("It stays behind, and opens anywhere."), "It stays behind, and opens anywhere.")


class Versions(unittest.TestCase):
    tags = ["v0.2.52", "v0.2.53-nightly.1", "v0.2.53-nightly.2", "v0.2.53", "v0.2.54-nightly.1", "engine-1"]

    def test_every_version_between_the_last_update_and_this_one_counts(self):
        self.assertEqual(notes.between(self.tags, "v0.2.53-nightly.1", "v0.2.54-nightly.1"),
                         ["v0.2.54-nightly.1", "v0.2.53", "v0.2.53-nightly.2"])
        self.assertEqual(notes.between(self.tags, "v0.2.53", "v0.2.53"), [])
        self.assertEqual(notes.between(self.tags, None, "v0.2.53"), [])

    def test_a_final_release_does_not_repeat_nightlies_he_already_had(self):
        self.assertEqual(notes.already(self.tags, "v0.2.53-nightly.1", ["v0.2.53"]), ["v0.2.53-nightly.1"])
        self.assertEqual(notes.already(self.tags, "v0.2.53", ["v0.2.54-nightly.1"]), [])


class Building(unittest.TestCase):
    def build(self, before, **more):
        given = dict(build="2", version="0.2.54-nightly.1", at=5, tag="v0.2.54-nightly.1", releases=[BODY], had=[], mine=[("My thing", "Why.")], left=[])
        return notes.add(before, **{**given, **more})

    def test_his_changes_and_ardias_are_put_first_in_front_of_older_updates(self):
        before = {"tag": "v0.2.53", "builds": [{"build": "1", "changes": [{"kind": "yours", "title": "Old", "text": ""}], "more": 0}]}
        after = self.build(before, mine=[("My thing", "Why."), ("Old", ""), ("Clash.", "")], left=["Clash"])
        self.assertEqual([entry["build"] for entry in after["builds"]], ["2", "1"])
        first = after["builds"][0]
        self.assertEqual((first["version"], first["at"], first["more"]), ("0.2.54 Nightly 1", 5, 1))
        self.assertEqual([c["title"] for c in first["changes"]],
                         ["My thing", "Links can switch to an open tab.", "Pages open sooner.", "A crash is gone."])
        self.assertEqual(after["tag"], "v0.2.54-nightly.1")

    def test_the_same_change_is_listed_once(self):
        after = self.build(None, releases=[BODY, BODY], had=["## New\n- **Pages open sooner.** x"])
        self.assertEqual([c["title"] for c in after["builds"][0]["changes"]],
                         ["My thing", "Links can switch to an open tab.", "A crash is gone."])

    def test_a_change_told_again_with_more_words_is_listed_once(self):
        self.assertTrue(notes.same("Windows can stay behind others.", "Windows can stay behind others, and open anywhere."))
        self.assertFalse(notes.same("Pages open sooner.", "Pages open sooner, on slow computers."))
        self.assertFalse(notes.same("Open a tab from here.", "Open a tab from here twice."))

    def test_an_update_with_nothing_to_list_still_says_so(self):
        first = self.build(None, releases=[], mine=[])["builds"][0]
        self.assertEqual(first["changes"], [notes.QUIET])
        self.assertNotIn(notes.QUIET, self.build(None)["builds"][0]["changes"])

    def test_a_list_that_cannot_be_made_still_says_something(self):
        given = {"BUILD": "3", "VERSION": "0.2.54-nightly.1"}
        with tempfile.TemporaryDirectory() as place, mock.patch.dict(os.environ, given, clear=True):
            out = pathlib.Path(place, "changes.json")
            with contextlib.redirect_stdout(io.StringIO()):
                notes.main(str(out.with_name("none.json")), str(out))
            after = json.loads(out.read_text())
        self.assertEqual([(entry["build"], entry["changes"]) for entry in after["builds"]], [("3", [notes.UNLISTED])])

    def test_history_does_not_grow_forever(self):
        before = None
        for n in range(notes.KEPT + 5):
            before = self.build(before, build=str(n))
        self.assertEqual(len(before["builds"]), notes.KEPT)


class Feed(unittest.TestCase):
    def test_the_feed_carries_the_notes_unharmed(self):
        import xml.etree.ElementTree as tree
        given = {"builds": [{"build": "2", "changes": [{"title": "a ]]> <b> & c"}]}]}
        signed = 'sparkle:edSignature="' + "A" * 86 + '==" length="9"'
        item = tree.fromstring(appcast.appcast("1", "2", "https://x", signed, 0, json.dumps(given))).find("channel/item")
        self.assertEqual(json.loads(item.find("description").text), given)


if __name__ == "__main__":
    unittest.main()
