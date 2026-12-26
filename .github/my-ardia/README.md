# My Ardia

This branch is Jake's own Ardia: Ardia's source plus his changes. Every push here, and every new Ardia
release including nightlies, is built, tested, signed, started once and published as this fork's latest
release. His installed app checks that release every hour, downloads it by itself and shows the round update
button on the new tab page.

- Put new changes on `my-ardia`. Nothing else needs doing.
- `plan.py` picks the newest Ardia release and merges it. If one of his commits changed the same
  lines, Ardia wins and that whole commit is left out. Keep each feature in its own commit.
- A build that fails any step is never published, so the installed app keeps working.
- `ardia-signing` (a GitHub environment) holds the signing keys. Never change `update-key.pub`: installed apps
  only accept updates signed with the matching key. Copies of the keys are in Jake's login Keychain, under
  "My Ardia signing".

No AI is involved. A combination that keeps failing is tried again without one of his changes at a time, and at
last without any, so Ardia still updates. The release notes name what was left out. Every new Ardia release and
every push starts again with all of his changes.
