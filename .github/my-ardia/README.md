# My Ardia

This branch is Jake's own Ardia: Ardia's source plus his changes. Every push here, and every new Ardia
release including nightlies, is built, tested, signed, started once and published as this fork's latest
release. His installed app checks that release every hour, downloads it by itself and shows the round update
button on the new tab page.

- Ardia releases about twice a day; at most one of those goes out every 20 hours, with everything rolled together. A
  push to this branch goes out straight away.
- Put new changes on `my-ardia`. Nothing else needs doing.
- `plan.py` picks the newest Ardia release and merges it, keeping both sides. Where both added lines in one
  place, both stay. Where both rewrote the very same lines, his lines stay and the rest of Ardia's update comes
  in. If that fails to build or pass its tests, Ardia's lines are used in just those places, and only then is
  that one commit left out. Keep each feature in its own commit.
- A build that fails any step is never published, so the installed app keeps working.
- `ardia-signing` (a GitHub environment) holds the signing keys. Never change `update-key.pub`: installed apps
  only accept updates signed with the matching key. Copies of the keys are in Jake's login Keychain, under
  "My Ardia signing".

No AI is involved. A combination that fails is tried again straight away in the next way: without one of his changes at a time, and at
last without any, so Ardia still updates. The release notes name what was left out. Every new Ardia release and
every push starts again with all of his changes.

Jake's Mac does the building: `mac-setup.sh` installs `/Users/Shared/MyArdia` and a LaunchAgent that runs `mac.sh` every 15
minutes. It builds once nobody has touched the Mac for 10 minutes, or after 2 hours (`touch /Users/Shared/MyArdia/now` skips the wait). It keeps about 2-3 GB (source, engine and at most 1.5 GB of finished pieces, and the last two versions so Ardia only downloads what changed), deletes everything else after each
build, does the heavy work on the Mac's power-saving cores one piece at a time, needs 12 GB free to start and stops below 5 GB. `/Users/Shared/MyArdia/log.txt` says what it did. It publishes to
the same releases, so GitHub's own build only steps in when a change is 3 hours old and still not out.
That folder is outside his home folder so his user name never ends up in the published app; `mac.sh` refuses to publish
a build that contains it. The app itself is built exactly as GitHub builds it, which needs Xcode's Metal toolchain.

Every release holds the whole app and, for each of the last two versions, a `.delta` with only what changed. Ardia downloads
the `.delta` for the version it's on, and the whole app when there isn't one or it doesn't fit.
