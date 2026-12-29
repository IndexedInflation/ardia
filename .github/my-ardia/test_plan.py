import os, pathlib, subprocess, sys, tempfile, unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import plan
from unittest.mock import patch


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
        git(self.repo, "commit", "--allow-empty", "-qm", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def mine(self, *pairs):
        git(self.repo, "checkout", "-q", "mine")
        return self.commit(*pairs)

    def upstream(self, *pairs):
        git(self.repo, "checkout", "-q", "main")
        return self.commit(*pairs)

    def release(self, conflict=False):
        upstream = self.upstream("a", "released")
        git(self.repo, "update-ref", "refs/upstream/tag", upstream)
        git(self.repo, "update-ref", "refs/upstream/main", self.upstream("future", "unreleased"))
        mine = self.mine("a" if conflict else "custom", "personal")
        remote = tempfile.TemporaryDirectory()
        self.addCleanup(remote.cleanup)
        self.remote = remote.name
        git(self.remote, "init", "--bare", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", self.remote)
        git(self.repo, "push", "origin", "mine:my-ardia")
        self.assertEqual(plan.combine(self.repo, mine, upstream, [], "mine"), [])
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        git(self.repo, "checkout", "-q", "mine")
        return dict(mine=mine, upstream=upstream, tree=tree, rule="mine")

    def test_sync_publishes_exactly_the_tested_code_once(self):
        release = self.release()
        mine = release["mine"]
        with patch.object(plan, "require_reorder") as check:
            self.assertTrue(plan.sync_release(self.repo, mine, release))
            check.assert_called_once()
        tip = git(self.remote, "rev-parse", "my-ardia")
        self.assertTrue(plan.synced(self.repo, tip, release))
        self.assertFalse(plan.sync_release(self.repo, tip, release))
        self.assertFalse(plan.contains(self.repo, tip, "refs/upstream/main"))
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), mine)
        self.assertFalse(plan.synced(self.repo, self.mine("next", "change"), release))

    def test_sync_reproduces_tested_conflict_resolution(self):
        release = self.release(True)
        with patch.object(plan, "require_reorder"):
            self.assertTrue(plan.sync_release(self.repo, release["mine"], release))
        self.assertEqual(git(self.remote, "show", "my-ardia:a"), "personal")
        self.assertTrue(plan.synced(self.remote, "my-ardia", release))

    def test_sync_rejects_partial_unreleased_mismatched_and_stale_builds(self):
        release = self.release()
        mine = release["mine"]
        for edits in [dict(tree=""), dict(rule="other"), dict(upstream=git(self.repo, "rev-parse", "main"))]:
            self.assertFalse(plan.sync_release(self.repo, mine, dict(release, **edits)))
        with self.assertRaisesRegex(RuntimeError, "differs"):
            plan.sync_release(self.repo, mine, dict(release, tree="0" * 40))
        self.assertEqual(git(self.remote, "rev-parse", "my-ardia"), mine)
        newer = self.mine("next", "change")
        git(self.repo, "push", "origin", "mine:my-ardia")
        self.assertFalse(plan.sync_release(self.repo, mine, release))
        self.assertEqual(git(self.remote, "rev-parse", "my-ardia"), newer)

    def test_takes_the_newest_upstream_that_merges(self):
        new = self.upstream("b", "new")
        mine = self.mine("c", "mine")
        self.assertEqual(plan.choose(self.repo, mine, new, None), (new, []))

    def text(self, name):
        return pathlib.Path(self.repo, name).read_text()

    def test_on_the_same_line_his_stays_and_the_rest_of_ardias_update_comes_in(self):
        new = self.upstream("a", "one\nTHEIRS\nthree\n4\n5\n6\nTHEIR END\n", "b", "new")
        self.mine("a", "one\nMINE\nthree\n", "half", "h")
        mine = self.mine("c", "kept")
        self.assertEqual(plan.choose(self.repo, mine, new, None), (new, ["a"]))
        self.assertEqual(plan.combine(self.repo, mine, new, [], "mine"), [])
        self.assertTrue(self.text("a").startswith("one\nMINE\n"))
        self.assertNotIn("<<<<", self.text("a"))
        self.assertEqual((self.text("b"), self.text("half"), self.text("c")), ("new", "h", "kept"))

    def test_far_apart_edits_in_a_clashing_file_all_survive(self):
        middle = "".join(f"{n}\n" for n in range(20))
        git(self.repo, "checkout", "-q", "main")
        self.commit("long", "x\n" + middle + "y\n")
        git(self.repo, "branch", "-f", "mine", "main")
        new = self.upstream("long", "THEIRS\n" + middle + "THEIR END\n")
        mine = self.mine("long", "MINE\n" + middle.replace("10\n", "TEN\n") + "y\n")
        self.assertEqual(plan.combine(self.repo, mine, new, [], "mine"), [])
        self.assertEqual(self.text("long"), "MINE\n" + middle.replace("10\n", "TEN\n") + "THEIR END\n")
        self.assertEqual(plan.combine(self.repo, mine, new, [], "ardia"), [])
        self.assertEqual(self.text("long"), "THEIRS\n" + middle.replace("10\n", "TEN\n") + "THEIR END\n")

    def test_both_adding_lines_in_the_same_place_keeps_both(self):
        new = self.upstream("a", "one\ntheir new\ntwo\nthree\n")
        mine = self.mine("a", "one\nmy new\ntwo\nthree\n")
        for rule in ("mine", "ardia"):
            self.assertEqual(plan.combine(self.repo, mine, new, [], rule), [])
            self.assertEqual(self.text("a"), "one\ntheir new\nmy new\ntwo\nthree\n")

    def test_clashing_new_files_and_pictures_never_leave_markers(self):
        new = self.upstream("n", "same\ntheirs\n")
        mine = self.mine("n", "same\nmine\n")
        self.assertEqual(plan.combine(self.repo, mine, new, [], "mine"), [])
        self.assertEqual(self.text("n"), "same\ntheirs\nmine\n")
        pathlib.Path(self.repo, "p").write_bytes(b"\0theirs")
        git(self.repo, "checkout", "-q", "main")
        new = self.commit()
        git(self.repo, "checkout", "-q", "mine")
        pathlib.Path(self.repo, "p").write_bytes(b"\0mine")
        picture = self.commit()
        self.assertEqual(plan.combine(self.repo, picture, new, [], "mine"), [picture])
        self.assertEqual(pathlib.Path(self.repo, "p").read_bytes(), b"\0theirs")

    def test_leaving_one_change_out_keeps_the_others_and_ardias_update(self):
        new = self.upstream("b", "new")
        one = self.mine("c", "first")
        two = self.mine("d", "second")
        three = self.mine("e", "third")
        self.assertEqual(plan.changes(self.repo, three, new), [one, two, three])
        self.assertEqual(plan.combine(self.repo, three, new, [two], "mine"), [two])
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
        self.assertEqual(plan.combine(self.repo, mine, new, [], "mine"), [stuck])
        self.assertEqual(pathlib.Path(self.repo, "c").read_text(), "kept")
        self.assertFalse(pathlib.Path(self.repo, "a").exists())

    def test_everything_fits_so_nothing_is_left_out(self):
        new = self.upstream("a", "ONE\ntwo\nthree\n\n\n\nfour\n")
        mine = self.mine("c", "mine")
        self.assertEqual(plan.combine(self.repo, mine, new, [], "mine"), [])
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
    def test_no_retry_can_remove_tab_reordering(self):
        commits = ["x", plan.TAB_REORDER, "y"]
        for step in self.steps(12, commits, [plan.TAB_REORDER]):
            if step:
                self.assertNotIn(plan.TAB_REORDER, step[1])
        with self.assertRaisesRegex(RuntimeError, "dropped tab reordering"):
            plan.require_reorder(".", [plan.TAB_REORDER])

    def test_missing_app_feature_blocks_release(self):
        with tempfile.TemporaryDirectory() as repo:
            manifest = pathlib.Path(repo, "crates/ardia-app/Cargo.toml")
            manifest.parent.mkdir(parents=True)
            manifest.write_text("[features]\nbin = []\n")
            with self.assertRaisesRegex(RuntimeError, "Cargo.toml"):
                plan.require_reorder(repo, [])


    def steps(self, count, *rest):
        return [plan.attempt(failed, *rest) for failed in range(count)]

    def test_without_a_clash_everything_is_tried_twice_then_one_change_is_left_out_then_all(self):
        self.assertEqual(
            self.steps(7, ["x", "y", "z"], []),
            [("mine", []), ("mine", []), ("mine", ["z"]), ("mine", ["y"]), ("mine", ["x"]), ("mine", ["x", "y", "z"]), None],
        )

    def test_a_clash_tries_his_lines_then_ardias_lines_then_leaves_that_change_out(self):
        self.assertEqual(
            self.steps(7, ["x", "y", "z"], ["y"]),
            [("mine", []), ("ardia", []), ("mine", ["y"]), ("mine", ["z"]), ("mine", ["x"]), ("mine", ["x", "y", "z"]), None],
        )

    def test_many_changes_do_not_mean_endless_tries(self):
        many = [str(n) for n in range(50)]
        steps = self.steps(20, many, [])
        self.assertEqual(steps[8], ("mine", many))
        self.assertIsNone(steps[9])

    def test_nothing_of_his_to_leave_out(self):
        self.assertEqual(self.steps(3, [], []), [("mine", []), ("mine", []), None])


class Resuming(unittest.TestCase):
    run_ = {"conclusion": "failure", "head_sha": "m", "run_attempt": 1, "created_at": "2026-12-26T14:00:00Z"}

    def jobs(self, **ends):
        jobs = {"plan": "success", "build": "success", "check": "cancelled", "sign": "skipped", **ends}
        return [{"name": name, "conclusion": end, "runner_id": 0 if end in ("cancelled", "skipped") else 7} for name, end in jobs.items()]

    def test_a_finished_build_that_found_no_free_mac_is_carried_on_with(self):
        self.assertTrue(plan.stalled(self.run_, self.jobs(), "m", None))
        self.assertTrue(plan.stalled(self.run_, self.jobs(check="success", sign="cancelled"), "m", "2026-12-26T13:00:00Z"))

    def test_real_failures_old_code_and_already_published_runs_are_not(self):
        self.assertFalse(plan.stalled(self.run_, self.jobs(check="failure"), "m", None))
        self.assertFalse(plan.stalled(self.run_, self.jobs(build="cancelled"), "m", None))
        self.assertFalse(plan.stalled(self.run_, self.jobs(check="success"), "m", None))
        self.assertFalse(plan.stalled(self.run_, self.jobs(), "newer", None))
        self.assertFalse(plan.stalled(self.run_, self.jobs(), "m", "2026-12-26T15:00:00Z"))
        self.assertFalse(plan.stalled({**self.run_, "conclusion": "cancelled"}, self.jobs(), "m", None))
        self.assertFalse(plan.stalled({**self.run_, "run_attempt": plan.RESUMES + 1}, self.jobs(), "m", None))


class OnceADay(unittest.TestCase):
    out = {"mine": "m", "upstream": "u"}

    def test_ardias_updates_wait_a_day_but_his_own_changes_do_not(self):
        self.assertTrue(plan.rests("m", self.out, 1000, 1000 + 3600))
        self.assertFalse(plan.rests("m", self.out, 1000, 1000 + plan.ONCE_A))
        self.assertFalse(plan.rests("new", self.out, 1000, 1000 + 3600))

    def test_nothing_out_yet_or_an_unknown_time_never_waits(self):
        self.assertFalse(plan.rests("m", None, None, 5))
        self.assertFalse(plan.rests("m", self.out, 0, 5))


class TakingTurns(unittest.TestCase):
    def test_github_waits_for_the_mac_after_the_newest_change(self):
        self.assertTrue(plan.waits([0, 7200], 7200 + 3600, 3))
        self.assertFalse(plan.waits([0, 7200], 7200 + 3 * 3600, 3))

    def test_the_mac_counts_its_own_failed_tries(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("m-u-1", "m-u-2", "m-other-3"):
                pathlib.Path(folder, name).touch()
            os.environ["MY_ARDIA_FAILED"] = folder
            try:
                self.assertEqual((plan.failures("m", "u"), plan.failures("x", "u")), (2, 0))
            finally:
                del os.environ["MY_ARDIA_FAILED"]


class Needed(unittest.TestCase):
    def test_builds_only_when_something_changed(self):
        out = {"mine": "m", "upstream": "u"}
        self.assertFalse(plan.changed("m", "u", out))
        self.assertTrue(plan.changed("m2", "u", out))
        self.assertTrue(plan.changed("m", "u2", out))
        self.assertTrue(plan.changed("m", "u", None))


if __name__ == "__main__":
    unittest.main()
