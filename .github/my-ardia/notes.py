import json, os, re, subprocess, sys, time

from plan import VERSION, git, newest

ARDIA = "ardia-browser/ardia"
KEPT = 60
LONGEST = 100
SHORTEST = 35
JOIN = re.compile(r"[;:](?= )|, (?=(?:so|and|but|because|which|even|now|instead) )| (?=(?:so|because|instead of|even when|while) )")
MOST = 40
SKIPPED = {"not yet", "install", "source", "known issues", "thanks", "contributors", "checksums"}
KINDS = {"new": "new", "added": "new", "faster": "faster", "performance": "faster", "fixed": "fixed", "fixes": "fixed", "smaller": "fixed"}
QUIET = {"kind": "fixed", "title": "Behind-the-scenes upkeep.", "text": "Nothing you'd notice changed."}
UNLISTED = {"kind": "fixed", "title": "The list for this update couldn't be made.", "text": ""}


def plain(text):
    text = re.sub(r"\s*Thanks,? (?:to )?\[?@.*$", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", text.replace("**", "").replace("`", "")).strip()


def short(text):
    sentences = [part for part in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“⌘])", text.strip()) if part]
    here = [part for part in sentences if not elsewhere(part, "")]
    if not here:
        return ""
    first = here[0]
    if len(first) <= LONGEST:
        return first
    ends = [match.start() for match in JOIN.finditer(first[:LONGEST])]
    ends = [end for end in ends if end >= SHORTEST]
    kept = first[: ends[-1]].rstrip() + "." if ends else ""
    return "" if elsewhere(kept, "") else kept


def trimmed(title):
    start, _, rest = title.partition(", and ")
    return start + "." if rest and elsewhere(rest, "") else title


def elsewhere(title, text):
    others = re.search(r"\b(Linux|Wayland|GNOME|KDE|X11|Hyprland|Omarchy)\b|(?<!^)\bWindows\b|^Windows:", title)
    return bool(others) and not re.search(r"\b(Mac|macOS)\b", f"{title} {text}")


def read(body):
    kind, found, small = "new", [], 0
    for line in (body or "").splitlines():
        if heading := re.match(r"#+ +(.*)", line):
            name = heading[1].strip().lower()
            kind = None if name in SKIPPED else KINDS.get(name, "new")
        elif kind and (item := re.match(r"[-*] +(.*)", line)):
            if titled := re.match(r"\*\*(.+?)\*\*\s*(.*)", item[1]):
                title, text = trimmed(plain(titled[1])), plain(titled[2])
                if not elsewhere(title, text):
                    found.append({"kind": kind, "title": title, "text": short(text)})
            else:
                small += 1
    return found, small


def same(one, other):
    short, long = sorted((title.rstrip(".").lower() for title in (one, other)), key=len)
    return short == long or (len(short.split()) >= 4 and re.match(re.escape(short) + r"[,;:.]", long) is not None)


def rank(tag):
    major, minor, patch, nightly = VERSION.fullmatch(tag).groups()
    return int(major), int(minor), int(patch), float("inf") if nightly is None else int(nightly)


def ours(tags):
    return sorted((tag for tag in tags if VERSION.fullmatch(tag)), key=rank, reverse=True)


def between(tags, before, now):
    if not before:
        return []
    return [tag for tag in ours(tags) if rank(before) < rank(tag) <= rank(now)]


def already(tags, before, new):
    finals = {rank(tag)[:3] for tag in new if rank(tag)[3] == float("inf")}
    return [tag for tag in ours(tags) if before and rank(tag) <= rank(before) and rank(tag)[:3] in finals]


def add(before, build, version, at, tag, releases, had, mine, left, nothing=QUIET):
    older = before["builds"] if before else []
    listed = {change["title"] for entry in older for change in entry["changes"] if change["kind"] == "yours"}
    changes = [
        {"kind": "yours", "title": title, "text": short(plain(text))}
        for title, text in mine
        if title not in listed and title.rstrip(".") not in left
    ]
    seen = {change["title"] for body in had for change in read(body)[0]}
    more = 0
    for body in releases:
        found, small = read(body)
        more += small
        for change in found:
            if not any(same(change["title"], title) for title in seen):
                seen.add(change["title"])
                changes.append(change)
    order = ["yours", "new", "faster", "fixed"]
    changes.sort(key=lambda change: order.index(change["kind"]))
    if not changes and not more:
        changes = [nothing]
    entry = {
        "build": build,
        "version": version.replace("-nightly.", " Nightly "),
        "at": at,
        "changes": changes[:MOST],
        "more": more + max(0, len(changes) - MOST),
    }
    return {"tag": tag, "builds": [entry, *older][:KEPT]}


def release(tag):
    reply = subprocess.run(["gh", "api", f"repos/{ARDIA}/releases/tags/{tag}", "-q", ".body"], capture_output=True, text=True)
    return reply.stdout if reply.returncode == 0 else ""


def own(log):
    parts = [part.strip("\n").partition("\x1f") for part in log.split("\x1e")]
    parts = [(title, _, re.sub(r"(?m)^[A-Z][A-Za-z-]+-[Bb]y: .*$", "", text)) for title, _, text in parts]
    return [(title.rstrip(".") + ".", text.strip().split("\n\n")[0]) for title, _, text in parts if title]


def main(earlier, out):
    before = None
    if os.path.exists(earlier):
        with open(earlier) as handle:
            before = json.load(handle)
    try:
        upstream, mine = os.environ["UPSTREAM"], os.environ["MINE"]
        url = f"https://github.com/{ARDIA}.git"
        git(".", "fetch", "-q", "--no-tags", url, upstream, "+refs/heads/main:refs/upstream/main")
        listed = git(".", "ls-remote", "--tags", "--refs", url).stdout.split()
        tags = [name.removeprefix("refs/tags/") for name in listed[1::2]]
        now = os.environ.get("TAG") or newest(tags)
        last = before and before.get("tag")
        new = between(tags, last, now)
        log = git(".", "log", "--no-merges", "--format=%s%x1f%b%x1e", mine, "--not", upstream, "refs/upstream/main", "--", ".", ":!.github").stdout
        after = add(
            before,
            build=os.environ["BUILD"],
            version=os.environ["VERSION"],
            at=int(time.time()),
            tag=now,
            releases=[release(tag) for tag in new],
            had=[release(tag) for tag in already(tags, last, new)],
            mine=own(log),
            left=json.loads(os.environ.get("LEFT") or "[]"),
        )
    except Exception as problem:
        print(f"::warning::the list of changes couldn't be made, so this update says it couldn't be listed: {problem!r}")
        after = add(
            before,
            build=os.environ["BUILD"],
            version=os.environ["VERSION"],
            at=int(time.time()),
            tag=before and before.get("tag"),
            releases=[],
            had=[],
            mine=[],
            left=[],
            nothing=UNLISTED,
        )
    with open(out, "w") as handle:
        json.dump(after, handle, ensure_ascii=False)
    print(json.dumps(after["builds"][:1], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
