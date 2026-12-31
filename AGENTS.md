# gh-release-kit

Reusable GitHub Actions workflows that test, build, scan and release projects. Projects share them, so a mistake
here can break all of their checks and releases. Keep it small, predictable and easy to follow.

## Core Rules

- Do everything that doesn't need a person. Ask for one only when it takes their decision, such as which version
  to release, or their action, such as trying the draft.
- Never publish a release. The kit stops at a draft, and a person checks it and presses Publish.
- Never change a release that is already published. Stop with an error instead.
- Stop instead of guessing. If the project type or the files to release aren't clear, fail and say
  which setting to use.
- Every error says what to do next, in plain words.
- Prefer small fixes over rewrites. Don't refactor without a benefit to the projects that use it.
- `v1` is a promise. A project that works on `@v1` must keep working without edits.

## Layout

- `.github/workflows/check.yml`: detects, tests, builds and packs. Projects call it to check every change.
- `.github/workflows/release.yml`: calls `check.yml` with `for-release`, then makes the draft.
- `.github/workflows/prepare.yml`: sets the chosen version, updates the changelog, commits, tags, and starts the
  project's release workflow on the tag.
- `.github/workflows/retry.yml`: runs jobs again if GitHub had no machine for them.
- `.github/workflows/self-retry.yml`: does that for the kit's own samples.
- `.github/workflows/scan.yml`: finds the project's languages and scans each with CodeQL.
- `.github/workflows/self-release.yml`: releases the kit itself, and moves `v1` when a version is published.
- `.github/workflows/self-scan.yml`: scans the kit with `scan.yml`, which also tests it.
- `.github/workflows/test.yml`: lints the workflows and runs `tests/test_steps.py`, on every change.
- `.github/workflows/samples.yml`: builds the samples with the kit, only when `check.yml`, `release.yml`,
  the samples or this file changes.
- `tests/test_steps.py`: runs the workflow's scripts on made-up projects, without GitHub.
- `tests/test_draft.py`: makes a real draft release on GitHub, checks it, and deletes it.
- `tests/samples/`: one tiny real project of each type, which `samples.yml` builds.
- `.github/dependabot.yml`: suggests new versions of the pinned actions once a month.
- `setup.sh`: adds the files in `examples/` to a project. It must never overwrite, commit or
  push, or assume that the current branch is the main one. It leaves out a release or scan workflow if the
  project already has its own.
- `examples/*.yml`: the short files a project copies. They call the kit at `@v1`.
- `CHANGELOG.md`: what changed in each version of the kit.
- `examples/CHANGELOG.md`: a starter changelog, in the format and style the release notes use.
- `README.md`: the public guide for people using the kit. Notes for maintainers belong here, in `AGENTS.md`.

## How It Works

When someone chooses a version, `prepare.yml` pushes a commit and a tag, or a branch for a pull request if the
main branch is protected. After that pull request is merged, it runs again to push the tag. Either way, it then
starts the release workflow again on the tag, because GitHub doesn't do that for a tag that a workflow pushed.
It's a separate workflow because it needs more access than `release.yml`.

For a release, four jobs run in order. The first three are in `check.yml`:

1. **`plan`** checks everything it can before any build starts:
   - On a tag, it copies that version's section from `CHANGELOG.md`. Tags with a dash, such as
     `v1.0.0-beta.1`, use `## [Unreleased]`.
   - It finds the type from files in `working-directory`. A `Makefile` only counts if nothing else
     matches, because many projects use one as a shortcut.
   - It turns `systems` into the list of machines for `build`.
   - On a tag, it checks that the project's version number matches.
2. **`build`** runs once for each system. It tests, builds and packs, using the usual commands for the
   type or the project's own `test` and `build`. The tool version comes from `tool-version`, then the
   project's version file, then a recent one.
3. **`collect`** runs only if every build worked. It puts the files together, gives them names that GitHub
   won't change, adds `SHA256SUMS.txt`, and on a tag writes the notes. The downloads table comes from the
   project's `.github/release-downloads.md`, or is made from the files.
4. **`draft`**, in `release.yml`, runs only on a tag. It stops if the version is already published, then
   makes the draft with `softprops/action-gh-release`. If there's a draft already, it first removes the kit's
   own files that aren't in this version, and nothing that was added by hand.

A run without a tag is a practice run: `plan`, `build` and `collect`, with no notes and no release.

For a check, only `plan` and `build` run. They skip everything about tags, packing and artifacts, and use
quicker build commands. Anything only a release needs must depend on `for-release`.

## Security

- `build` runs the project's code and dependencies, so it only gets `contents: read`.
- `plan` and `collect` read the project's files but never run its code.
- `scan` can write findings to the Security tab, and nothing else. Findings never fail the run, but a scan that
  misses the project's code must say so.
- Every job needs `timeout-minutes`, so a stuck one can't use hours of someone's Actions minutes.
- In the workflows that projects call, only `draft` and `prepare` have `contents: write`. `draft` must never check
  out the project. `prepare` edits its files, but must never run its code.
- Assume every project has contributors. Never push past branch protection, or tell people to let GitHub Actions
  bypass it. `prepare` uses a pull request when the main branch refuses its push, and never forces a branch.
- After a merge, `prepare` only acts on a `release/v` branch from the same repo, merged into the main branch.
- `retry` can start jobs again, and nothing else. It must never retry a real failure.
- Pin every action to a full commit ID, with its version in a comment. Read the release notes before
  updating one.
- Pass inputs and tag names to scripts through `env`. Never put `${{ }}` inside a `run` block.
- Keep `persist-credentials: false` on checkout.

## Release Notes

- Keep the layout: the title `<name> <tag>`, `## What's new:`, then `### <name> Downloads` and its table.
- People write what's new. Don't add GitHub's generated list of changes. If they wrote nothing, `prepare` uses the
  commit messages and warns them.
- Every file name with `VERSION` in a project's own table must be in the release, or the run stops.
- Don't claim a system the workflow can't know. A `custom` build for one system says "Not specified".

## Changing Detection or Defaults

- Add a project type only when a real project needs it. Until then, `build` and `files` cover it.
- A new type needs all of these: detection, the list of allowed types, tool setup if needed, test,
  build, pack, the downloads table, the version check if it has a version file, a sample in
  `tests/samples/`, and a row in the README table.
- A new detection rule can make an existing project match two types and stop. Treat that as a
  breaking change.
- The project's own `type`, `test`, `build` and `files` settings always win over the defaults.
- Missing tests give a warning. Failing tests stop the run.

## Systems

- Projects choose their systems. The default stays `linux`: never build for more than was asked.
- The list is in four places: the `systems` description, `Choose the systems`, `SYSTEMS` in `collect`, and
  `setup.sh`. Update `MACHINES` in `tests/test_steps.py` too, so the new one is tested.
- Prefer GitHub's `-latest` machine names. The others have a version in them, so check now and then that
  GitHub still offers them.

## Shell Scripts

- Steps run in bash on Linux, Windows and macOS. macOS has bash 3.2, so avoid newer features such as
  `mapfile` and `declare -A`.
- Quote paths. File names can contain spaces.
- Don't pipe into `grep -q`. With `pipefail` it can fail at random, so use `<<<` instead.

## Keep in Sync

When behaviour or a setting changes, update these together:

- the setting in `check.yml` and in `release.yml`, which passes it on
- the tables in `README.md`
- the commented settings in `examples/release.yml` and `examples/check.yml`. `setup.sh` edits the
  `branches`, `with` and `systems` lines, so keep their layout.

## Verification

1. Run `python tests/test_steps.py`. It takes seconds and needs bash, curl, git and PyYAML.
2. Open a pull request, which starts the tests that fit the change. You can also start each one from the
   Actions tab.
   - **Test** always runs. It lints the workflows and `setup.sh`, and runs the same tests as step 1.
   - **Samples** builds every sample on real machines, if `check.yml`, `release.yml` or a sample changed.
   - **Self-scan** scans the kit, if any workflow or test changed.
3. If the notes, `collect` or `draft` changed, or `softprops/action-gh-release` was updated, run
   `python tests/test_draft.py`. The other tests can't cover this job. It needs `gh` and write access to
   the repo, because it pushes a temporary tag, which it deletes along with the draft.

4. Before releasing a version, try it in
   [gh-release-kit-test](https://github.com/veloxity343-labs/gh-release-kit-test), which uses the kit the way a
   project does. Point its workflows at the exact commit, then release there: once normally, and once with a
   version that's already published, which must stop. Its `main` is protected, so this tests the pull request too.

Add a test for every bug you fix and every setting you add. Say what you tested, and don't claim the
rest works. Keep "Not yet tested" in `README.md` up to date.

## Commits and Releases

- Write short commit messages that describe the change. Don't add co-author or "generated with" lines
  to commits, pull requests or files.
- Write what's new for projects under `## [Unreleased]` in `CHANGELOG.md`, in the same change.
- Projects get a change only when the `v1` tag moves. Publishing a version moves it, so only a maintainer publishes,
  after the checks above. Never move it by hand.
- If a change would break existing projects, release `v2.0.0`. That leaves `v1` where it is.
- To try a change in one project first, point it at a branch: `...release.yml@my-branch`.
- Whoever can publish here or move `v1` can change every project that uses it. Contributors work from forks, so
  that write access stays with the maintainers.

To release a version of the kit:

1. Open **Actions**, choose **Self-release**, then **Run workflow**, and type the version. It stops if the latest
   tests, sample builds or scan on `main` didn't pass.
2. `main` is protected, so open the pull request from the link on the run's page, and merge it.
3. Check the draft and publish it. This gives it to every project that uses `@v1`.

## Out of Scope

- Signing apps
- Deploying websites, or publishing to npm, PyPI or an app store

Projects that need these keep their own release workflow.
