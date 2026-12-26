import json, os, re, subprocess, sys

UPSTREAM = "https://github.com/ardia-browser/ardia.git"
FULL_TRIES = 3
SINGLE_TRIES = 6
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


def leave_out(failed, commits, first):
    if failed < FULL_TRIES:
        return []
    if not commits:
        return None
    order = [*first, *(commit for commit in reversed(commits) if commit not in first)]
    steps = [[commit] for commit in order[:SINGLE_TRIES]]
    if len(commits) > 1:
        steps.append(commits)
    step = failed - FULL_TRIES
    return steps[step] if step < len(steps) else None


def combine(repo, mine, upstream, skipped):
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
        if picked.returncode:
            git(repo, "cherry-pick", "--abort")
            left.append(commit)
    return left


def changed(mine, upstream, published):
    return published is None or (published["mine"], published["upstream"]) != (mine, upstream)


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
    upstream, files = choose(".", mine, latest, published and published["upstream"])
    build = changed(mine, upstream, published) or os.environ.get("FORCE") == "true"
    skipped = []
    if build:
        commits = changes(".", mine, upstream)
        skipped = leave_out(failures(mine, upstream), commits, touching(".", commits, files))
        build = skipped is not None
    if files:
        print(f"::notice::{tag} changed the same lines as your own code, so Ardia wins: {', '.join(files)}")
    print(f"newest {tag}, merging {upstream}, build {build}, leaving out {skipped}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
        handle.write(f"build={str(build).lower()}\nmine={mine}\nupstream={upstream}\nskipped={' '.join(skipped or [])}\n")


def failures(mine, upstream):
    reply = subprocess.run(
        ["gh", "api", f"repos/{os.environ['GH_REPO']}/actions/caches?key=failed-{mine}-{upstream}-", "-q", ".total_count"],
        check=True, capture_output=True, text=True,
    )
    return int(reply.stdout)


def join():
    mine, upstream, skipped = sys.argv[2:5]
    if not known(".", upstream):
        git(".", "fetch", "-q", "--no-tags", UPSTREAM, upstream)
    left = combine(".", mine, upstream, skipped.split())
    names = [git(".", "show", "-s", "--format=%s", commit).stdout.strip() for commit in left]
    print("left out:", names or "nothing")
    with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
        handle.write(f"left={json.dumps(names)}\n")


if __name__ == "__main__":
    join() if sys.argv[1:2] == ["join"] else main()
