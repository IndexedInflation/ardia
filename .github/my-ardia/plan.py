import json, os, pathlib, re, subprocess, sys, tempfile, time

UPSTREAM = "https://github.com/ardia-browser/ardia.git"
TAB_REORDER = "40fef9e19e5263a8334e69566cd8c4f9be4248a4"
SINGLE_TRIES = 6
RESUMES = 12
ONCE_A = 20 * 3600
MARK = 60
VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-nightly\.(\d+))?")


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", repo, *args], check=check, capture_output=True, text=True)


def newest(tags):
    found = [(match, tag) for tag in tags if (match := VERSION.fullmatch(tag))]

    def rank(item):
        major, minor, patch, nightly = item[0].groups()
        return int(major), int(minor), int(patch), float("inf") if nightly is None else int(nightly)

    return max(found, key=rank)[1] if found else None


def clashes(repo, mine, theirs):
    merged = git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", mine, theirs, check=False)
    if merged.returncode > 1:
        raise RuntimeError(merged.stderr)
    return merged.stdout.splitlines()[1:] if merged.returncode else []


def contains(repo, newer, older):
    return git(repo, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def known(repo, commit):
    return git(repo, "cat-file", "-e", f"{commit}^{{commit}}", check=False).returncode == 0


def choose(repo, mine, latest, published):
    published = published if published and known(repo, published) else None
    target = published if published and contains(repo, published, latest) else latest
    return target, clashes(repo, mine, target)


def changes(repo, mine, upstream):
    return git(repo, "rev-list", "--reverse", "--topo-order", "--no-merges", f"{upstream}..{mine}").stdout.split()


def touching(repo, commits, files):
    return [
        commit
        for commit in commits
        if set(files) & set(git(repo, "show", "--format=", "--name-only", commit).stdout.splitlines())
    ]


def attempt(failed, commits, clashing):
    order = [*clashing, *(commit for commit in reversed(commits) if commit not in clashing)]
    steps = [("mine", []), ("ardia" if clashing else "mine", [])]
    order = [commit for commit in order if commit != TAB_REORDER]
    commits = [commit for commit in commits if commit != TAB_REORDER]
    steps += [("mine", [commit]) for commit in order[:SINGLE_TRIES]]
    if len(commits) > 1:
        steps.append(("mine", commits))
    return steps[failed] if failed < len(steps) else None


def blend(merged, rule):
    result, part, held = [], None, {}
    for line in merged.splitlines(keepends=True):
        mark = line[:MARK] if line[:1] in b"<|=>" and line[:MARK] == line[:1] * MARK else None
        if mark is None:
            (result if part is None else held[part]).append(line)
        elif mark[:1] == b"<":
            part, held = "ardia", {"ardia": [], "before": [], "mine": []}
        elif mark[:1] == b"|":
            part = "before"
        elif mark[:1] == b"=":
            part = "mine"
        else:
            result += held[rule] if held["before"] else held["ardia"] + held["mine"]
            part = None
    return b"".join(result)


def settle(repo, rule):
    stages = {}
    for entry in git(repo, "ls-files", "-u", "-z").stdout.split("\0")[:-1]:
        about, path = entry.split("\t", 1)
        mode, blob, stage = about.split()
        stages.setdefault(path, {})[stage] = mode, blob
    if not stages:
        return False
    settled = {}
    with tempfile.TemporaryDirectory() as place:
        for path, sides in stages.items():
            if not {"2", "3"} <= sides.keys() or any(not mode.startswith("100") for mode, _ in sides.values()):
                return False
            names = []
            for stage in "213":
                names.append(os.path.join(place, stage))
                body = b""
                if stage in sides:
                    body = subprocess.run(["git", "-C", repo, "cat-file", "blob", sides[stage][1]], check=True, capture_output=True).stdout
                pathlib.Path(names[-1]).write_bytes(body)
            merged = subprocess.run(["git", "merge-file", "-p", "--zdiff3", f"--marker-size={MARK}", *names], capture_output=True)
            if not 0 <= merged.returncode <= 127:
                return False
            settled[path] = blend(merged.stdout, rule)
    for path, body in settled.items():
        pathlib.Path(repo, path).write_bytes(body)
        git(repo, "add", "--", path)
    return True


def combine(repo, mine, upstream, skipped, rule):
    who = ["-c", "user.name=My Ardia", "-c", "user.email=actions@users.noreply.github.com"]
    git(repo, "checkout", "-q", "--detach", mine)
    if not skipped:
        if git(repo, *who, "merge", "-q", "--no-edit", upstream, check=False).returncode == 0:
            return []
        git(repo, "merge", "--abort")
    commits = changes(repo, mine, upstream)
    git(repo, "checkout", "-q", "--detach", upstream)
    left = []
    for commit in commits:
        if commit in skipped:
            left.append(commit)
            continue
        picked = git(repo, *who, "cherry-pick", "--allow-empty", "--keep-redundant-commits", commit, check=False)
        if picked.returncode == 0:
            continue
        if settle(repo, rule):
            git(repo, *who, "commit", "-q", "--allow-empty", "--no-verify", "--no-edit")
        else:
            git(repo, "cherry-pick", "--abort")
            left.append(commit)
    return left


def synced(repo, mine, published):
    if not published.get("tree"):
        return False
    parents_and_tree = git(repo, "show", "-s", "--format=%P %T", mine).stdout.split()
    return parents_and_tree == [published["mine"], published["upstream"], published["tree"]]


def sync_release(repo, mine, published):
    tree, rule, upstream = published.get("tree"), published.get("rule"), published["upstream"]
    if published["mine"] != mine or not tree or rule not in ("mine", "ardia"):
        return False
    if not re.fullmatch("[0-9a-f]{40}", upstream) or contains(repo, mine, upstream):
        return False
    if not all(contains(repo, ref, upstream) for ref in ("refs/upstream/main", "refs/upstream/tag")):
        return False
    branch = "refs/heads/my-ardia"
    if git(repo, "ls-remote", "origin", branch).stdout.split() != [mine, branch]:
        return False
    with tempfile.TemporaryDirectory() as folder:
        checkout = os.path.join(folder, "release")
        git(repo, "worktree", "add", "-q", "--detach", checkout, mine)
        try:
            left = combine(checkout, mine, upstream, [], rule)
            if left or git(checkout, "rev-parse", "HEAD^{tree}").stdout.strip() != tree:
                raise RuntimeError("Recreated code differs from the published release")
            require_reorder(checkout, left)
            git(checkout, "diff", "--quiet", mine, "HEAD", "--", ".github/my-ardia", ".github/workflows/my-ardia.yml")
        finally:
            git(repo, "worktree", "remove", "--force", checkout)
    commit = git(repo, "-c", "user.name=My Ardia", "-c", "user.email=actions@users.noreply.github.com",
                 "commit-tree", tree, "-p", mine, "-p", upstream, "-m", f"Sync published Ardia update {upstream[:12]}").stdout.strip()
    git(repo, "push", "origin", f"{commit}:{branch}")
    print(f"Synced my-ardia to the published build at {upstream}")
    return True


def changed(mine, upstream, published):
    return published is None or (published["mine"], published["upstream"]) != (mine, upstream)


def rests(mine, published, published_at, now):
    return bool(published and published_at) and published["mine"] == mine and now - published_at < ONCE_A


def main():
    published = None
    if os.path.exists("source.json"):
        with open("source.json") as handle:
            published = json.load(handle)
    listed = git(".", "ls-remote", "--tags", "--refs", UPSTREAM).stdout.split()
    tag = newest(name.removeprefix("refs/tags/") for name in listed[1::2])
    if not tag:
        sys.exit("Ardia's own repository lists no releases")
    git(".", "fetch", "-q", "--no-tags", UPSTREAM, f"refs/tags/{tag}:refs/upstream/tag", "refs/heads/main:refs/upstream/main")
    latest = git(".", "merge-base", "refs/upstream/tag", "refs/upstream/main").stdout.strip()
    if published:
        git(".", "fetch", "-q", "--no-tags", UPSTREAM, published["upstream"], check=False)
    mine = git(".", "rev-parse", "HEAD").stdout.strip()
    if published and synced(".", mine, published):
        published["mine"] = mine
    elif published and sys.argv[1:] == ["--sync"]:
        try:
            if sync_release(".", mine, published):
                with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
                    handle.write("build=false\n")
                return
        except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
            print(f"Release sync failed ({type(error).__name__}), will retry on the next check")
    upstream, files = choose(".", mine, latest, published and published["upstream"])
    build = changed(mine, upstream, published) or os.environ.get("FORCE") == "true"
    if build and os.environ.get("FORCE") != "true" and rests(mine, published, published and int(published.get("at") or 0), time.time()):
        print("Ardia has something newer, but only one of its updates goes out a day")
        build = False
    hours = float(os.environ.get("WAIT_HOURS") or 0)
    if build and hours and os.environ.get("FORCE") != "true" and waits(when(tag, mine), time.time(), hours):
        print("::notice::Jake's Mac builds this first; GitHub steps in if it hasn't")
        build = False
    step = "mine", []
    if build:
        commits = changes(".", mine, upstream)
        step = attempt(failures(mine, upstream), commits, touching(".", commits, files))
        build = step is not None
    rule, skipped = step or ("mine", [])
    if files:
        print(f"::notice::{tag} and your own code changed the same places, keeping both where possible: {', '.join(files)}")
    print(f"newest {tag}, merging {upstream}, build {build}, leaving out {skipped}, same lines go to {rule}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
        handle.write(f"build={str(build).lower()}\nmine={mine}\nupstream={upstream}\nrule={rule}\nskipped={' '.join(skipped)}\n")


def waits(changed_at, now, hours):
    return now - max(changed_at) < hours * 3600


def when(tag, mine):
    published = subprocess.run(
        ["gh", "api", f"repos/ardia-browser/ardia/releases/tags/{tag}", "-q", ".published_at|fromdateiso8601"],
        capture_output=True, text=True,
    ).stdout.strip()
    committed = git(".", "show", "-s", "--format=%ct", mine).stdout.strip()
    return [int(moment) for moment in (published, committed) if moment.isdigit()]


def failures(mine, upstream):
    if folder := os.environ.get("MY_ARDIA_FAILED"):
        return len(list(pathlib.Path(folder).glob(f"{mine}-{upstream}-*")))
    reply = subprocess.run(
        ["gh", "api", f"repos/{os.environ['GH_REPO']}/actions/caches?key=failed-{mine}-{upstream}-", "-q", ".total_count"],
        check=True, capture_output=True, text=True,
    )
    return int(reply.stdout)


def stalled(run, jobs, mine, published_at):
    if run["conclusion"] != "failure" or run["head_sha"] != mine or run["run_attempt"] > RESUMES:
        return False
    if published_at and run["created_at"] <= published_at:
        return False
    ended = [job for job in jobs if job["conclusion"] not in ("success", "skipped")]
    built = any(job["name"] == "build" and job["conclusion"] == "success" for job in jobs)
    return built and bool(ended) and all(job["conclusion"] == "cancelled" and not job["runner_id"] for job in ended)


def api(path, *more):
    reply = subprocess.run(["gh", "api", f"repos/{os.environ['GH_REPO']}/{path}", *more], capture_output=True, text=True, check=True)
    return json.loads(reply.stdout or "null")


def resume():
    mine = git(".", "rev-parse", "HEAD").stdout.strip()
    try:
        published_at = api("releases/latest")["created_at"]
    except subprocess.CalledProcessError:
        published_at = None
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 2 * 86400))
    recent = api(f"actions/workflows/my-ardia.yml/runs?status=failure&per_page=5&created=%3E{since}")["workflow_runs"]
    for run in recent[:1]:
        if stalled(run, api(f"actions/runs/{run['id']}/jobs")["jobs"], mine, published_at):
            api(f"actions/runs/{run['id']}/rerun-failed-jobs", "-X", "POST")
            print(f"::notice::carrying on with run {run['id']}, which found no free Mac after building")
            with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
                handle.write("resumed=true\n")


def require_reorder(repo, left):
    if TAB_REORDER in left:
        raise RuntimeError("Update dropped tab reordering")
    manifest = pathlib.Path(repo, "crates/ardia-app/Cargo.toml").read_text()
    if not re.search(r'^bin\s*=\s*\[[^\]]*"ardia-state/reorder-only"', manifest, re.M):
        raise RuntimeError("Tab reordering is missing from the app binary in Cargo.toml")
    required = {
        "crates/ardia-state/src/groups.rs": ['REORDER_ONLY: bool = cfg!(feature = "reorder-only")'],
        "crates/ardia-state/src/actions/mod.rs": ["groups::REORDER_ONLY"],
        "crates/ardia-ui/src/sidebar/tab_strip.rs": [".shifted(offset)"],
        "crates/ardia-ui/src/sidebar/strip_drag.rs": ["ordinary_drag_only_reorders_even_after_a_long_pause"],
        "crates/ardia-ui/src/tests/tab_hold.rs": ["reorder_only_moves_sidebar_tabs_without_a_group_preview"],
        "crates/ardia-ui/src/tests/strip_groups.rs": ["pausing_over_another_tab_reorders_without_grouping"],
        "crates/ardia-ui/src/tests/command_routes.rs": [
            "reorder_only_moves_option_shift_click_beside_the_active_tab",
            "reorder_only_moves_selected_tabs_together_and_keeps_them_independent",
        ],
    }
    for name, markers in required.items():
        source = pathlib.Path(repo, name).read_text()
        if any(marker not in source for marker in markers):
            raise RuntimeError(f"Update lost tab reordering in {name}")


def join():
    mine, upstream, skipped, rule = sys.argv[2:6]
    if not known(".", upstream):
        git(".", "fetch", "-q", "--no-tags", UPSTREAM, upstream)
    left = combine(".", mine, upstream, skipped.split(), rule)
    require_reorder(".", left)
    names = [git(".", "show", "-s", "--format=%s", commit).stdout.strip() for commit in left]
    print("left out:", names or "nothing")
    with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
        tree = "" if left else git(".", "rev-parse", "HEAD^{tree}").stdout.strip()
        handle.write(f"left={json.dumps(names)}\ntree={tree}\n")


if __name__ == "__main__":
    {"join": join, "resume": resume}.get("".join(sys.argv[1:2]), main)()
