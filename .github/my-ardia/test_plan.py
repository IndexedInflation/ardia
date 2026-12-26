import pathlib, subprocess, sys, tempfile, unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import plan


def git(repo, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    return subprocess.run(["git", "-C", repo, *who, *args], check=True, capture_output=True, text=True).stdout.strip()


class Tags(unittest.TestCase):
    def test_newest_counts_numbers_and_ranks_the_final_above_its_nightlies(self):
        self.assertEqual(plan.newest(["v0.2.9", "v0.2.10-nightly.9", "v0.2.10-nightly.10"]), "v0.2.10-nightly.10")
        self.assertEqual(plan.newest(["v0.2.10-nightly.10", "v0.2.10"]), "v0.2.10")

    def test_other_products_are_ignored(self):
        self.assertIsNone(plan.newest(["engine-9", "android-v9.9.9", "v1", "windows-alpha", "v1.2.3-beta"]))


class Choice(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.repo = self.dir.name
        git(self.repo, "init", "-qb", "main")
        self.commit("version.env", "ARDIA_VERSION=1", "a", "one\ntwo\nthree\n")
        git(self.repo, "branch", "mine")

    def commit(self, *pairs):
        for name, text in zip(pairs[::2], pairs[1::2]):
            pathlib.Path(self.repo, name).write_text(text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def mine(self, *pairs):
        git(self.repo, "checkout", "-q", "mine")
        return self.commit(*pairs)

    def upstream(self, *pairs):
        git(self.repo, "checkout", "-q", "main")
        return self.commit(*pairs)

    def test_takes_the_newest_upstream_that_merges(self):
        new = self.upstream("b", "new")
        mine = self.mine("c", "mine")
        self.assertEqual(plan.choose(self.repo, mine, new, None), (new, []))

    def test_when_the_same_line_changed_ardias_version_wins_and_his_other_changes_stay(self):
        new = self.upstream("a", "one\nTHEIRS\nthree\n", "b", "new")
        clash = self.mine("a", "one\nMINE\nthree\n", "half", "no half changes")
        mine = self.mine("c", "kept")
        self.assertEqual(plan.choose(self.repo, mine, new, None), (new, ["a"]))
        self.assertEqual(plan.combine(self.repo, mine, new, []), [clash])
        self.assertEqual(pathlib.Path(self.repo, "a").read_text(), "one\nTHEIRS\nthree\n")
        self.assertEqual(pathlib.Path(self.repo, "c").read_text(), "kept")
        self.assertFalse(pathlib.Path(self.repo, "half").exists())

    def test_leaving_one_change_out_keeps_the_others_and_ardias_update(self):
        new = self.upstream("b", "new")
        one = self.mine("c", "first")
        two = self.mine("d", "second")
        three = self.mine("e", "third")
        self.assertEqual(plan.changes(self.repo, three, new), [one, two, three])
        self.assertEqual(plan.combine(self.repo, three, new, [two]), [two])
        there = {path.name for path in pathlib.Path(self.repo).iterdir()} - {".git"}
        self.assertEqual(there, {"version.env", "a", "b", "c", "e"})

    def test_a_change_no_rule_can_fit_is_left_out_by_itself(self):
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "rm", "-q", "a")
        git(self.repo, "commit", "-qm", "gone")
        new = git(self.repo, "rev-parse", "HEAD")
        stuck = self.mine("a", "one\nMINE\nthree\n")
        mine = self.mine("c", "kept")
        self.assertEqual(plan.choose(self.repo, mine, new, None), (new, ["a"]))
        self.assertEqual(plan.combine(self.repo, mine, new, []), [stuck])
        self.assertEqual(pathlib.Path(self.repo, "c").read_text(), "kept")
        self.assertFalse(pathlib.Path(self.repo, "a").exists())

    def test_everything_fits_so_nothing_is_left_out(self):
        new = self.upstream("a", "ONE\ntwo\nthree\n\n\n\nfour\n")
        mine = self.mine("c", "mine")
        self.assertEqual(plan.combine(self.repo, mine, new, []), [])
        self.assertEqual(pathlib.Path(self.repo, "c").read_text(), "mine")
        self.assertTrue(pathlib.Path(self.repo, "a").read_text().startswith("ONE"))

    def test_a_published_commit_that_no_longer_exists_is_ignored(self):
        new = self.upstream("b", "new")
        mine = self.mine("c", "mine")
        self.assertEqual(plan.choose(self.repo, mine, new, "0" * 40), (new, []))

    def test_an_older_tag_does_not_replace_a_newer_release(self):
        old = self.upstream("b", "old")
        out = self.upstream("b", "new")
        mine = self.mine("c", "mine")
        self.assertEqual(plan.choose(self.repo, mine, old, out), (out, []))


class Retries(unittest.TestCase):
    def test_tries_everything_three_times_then_leaves_one_change_out_then_all(self):
        steps = [plan.leave_out(failed, ["x", "y", "z"], ["y"]) for failed in range(8)]
        self.assertEqual(steps, [[], [], [], ["y"], ["z"], ["x"], ["x", "y", "z"], None])

    def test_many_changes_do_not_mean_endless_tries(self):
        many = [str(n) for n in range(50)]
        steps = [plan.leave_out(failed, many, []) for failed in range(20)]
        self.assertEqual(steps[9], many)
        self.assertIsNone(steps[10])

    def test_nothing_of_his_to_leave_out(self):
        self.assertEqual(plan.leave_out(2, [], []), [])
        self.assertIsNone(plan.leave_out(3, [], []))


class Needed(unittest.TestCase):
    def test_builds_only_when_something_changed(self):
        out = {"mine": "m", "upstream": "u"}
        self.assertFalse(plan.changed("m", "u", out))
        self.assertTrue(plan.changed("m2", "u", out))
        self.assertTrue(plan.changed("m", "u2", out))
        self.assertTrue(plan.changed("m", "u", None))


if __name__ == "__main__":
    unittest.main()
