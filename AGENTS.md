# gh-release-kit

One reusable GitHub Actions workflow that tests, builds and packs a project, then makes a draft
release. Projects share this workflow, so a mistake here can break all of their releases.
Keep it small, predictable and easy to follow.

## Core Rules

- Never publish a release. The kit stops at a draft, and a person checks it and presses Publish.
- Never change a release that is already published. Stop with an error instead.
- Stop instead of guessing. If the project type or the files to release aren't clear, fail and say
  which setting to use.
- Every error says what to do next, in plain words.
- Prefer small fixes over rewrites. Don't refactor without a benefit to the projects that use it.
- `v1` is a promise. A project that works on `@v1` must keep working without edits.

## Layout

- `.github/workflows/release.yml`: the whole implementation. It only runs when a project calls it.
- `examples/release.yml`: the short file a project copies. It calls the workflow at `@v1`.
- `examples/CHANGELOG.md`: a starter changelog, in the format and style the release notes use.
- `README.md`: the guide for people using the kit.

## How the Workflow Works

The `build` job runs these steps in order:

1. **Changelog:** on a tag, copy that version's section from `CHANGELOG.md`. Tags with a dash, such as
   `v1.0.0-beta.1`, use `## [Unreleased]`. This is first so a missing changelog fails quickly.
2. **Detect:** find the type from files in `working-directory`. A `Makefile` only counts if nothing
   else matches, because many projects use one as a shortcut.
3. **Set up, test, build:** use the usual commands for the type, or the project's `test` and `build`.
4. **Pack:** collect the files and add `SHA256SUMS.txt`.
5. **Release notes:** on a tag, put the changelog section under `## What's new:`, then add the table of
   downloads. The table comes from the project's `.github/release-downloads.md`, or is made from the
   packed files.
6. **Upload:** pass the files and notes to the next job as one artifact.

The `draft` job runs only on a tag. It downloads that artifact, stops if the version is already
published, and makes the draft with `softprops/action-gh-release`.

A run without a tag is a practice run: all of `build`, and no release.

## Security

- `build` runs the project's code and dependencies, so it only gets `contents: read`.
- `draft` is the only job with `contents: write`. It must never check out or run project code.
- Pin every action to a full commit ID, with its version in a comment. Read the release notes before
  updating one.
- Pass inputs and tag names to scripts through `env`. Never put `${{ }}` inside a `run` block.
- Keep `persist-credentials: false` on checkout.

## Release Notes

- Keep the layout: the title `<name> <tag>`, `## What's new:`, then `### <name> Downloads` and its table.
- People write what's new. Don't add GitHub's generated list of changes.
- Every file name with `VERSION` in a project's own table must be in the release, or the run stops.
- Don't claim a system the workflow can't know. A `custom` build says "Not specified".

## Changing Detection or Defaults

- Add a project type only when a real project needs it. Until then, `build` and `files` cover it.
- A new type needs all of these: detection, the list of allowed types, tool setup if needed, test,
  build, pack, the downloads table, and a row in the README table.
- A new detection rule can make an existing project match two types and stop. Treat that as a
  breaking change.
- The project's own `type`, `test`, `build` and `files` settings always win over the defaults.
- Missing tests give a warning. Failing tests stop the run.

## Shell Scripts

- Steps run in bash on Linux, Windows and macOS. macOS has bash 3.2, so avoid newer features such as
  `mapfile` and `declare -A`.
- Quote paths. File names can contain spaces.
- Don't pipe into `grep -q`. With `pipefail` it can fail at random, so use `<<<` instead.

## Keep in Sync

When behaviour or a setting changes, update these together:

- the input's description in `.github/workflows/release.yml`
- the tables in `README.md`
- the commented settings in `examples/release.yml`

## Verification

There is no automated test suite in this repository yet. For every workflow change:

1. Run `actionlint .github/workflows/release.yml examples/release.yml`, with `shellcheck` installed so
   it checks the scripts too.
2. Push the change to a branch and point one project at it: `...release.yml@my-branch`.
3. Do a practice run there with **Run workflow**, then download and open the files.
4. If the notes, packing or `draft` job changed, also push a test tag such as `v0.0.1-beta.1` and check
   the draft.

Test the case you fixed and an ordinary project. Say which systems and project types you tested, and
don't claim the others work. Keep "Not yet tested" in `README.md` up to date.

## Commits and Releases

- Write short commit messages that describe the change. Don't add co-author or "generated with" lines
  to commits, pull requests or files.
- Projects get a change only when the `v1` tag moves. Move it only when a maintainer asks, after
  the checks above.
- If a change would break existing projects, use a new `v2` tag and leave `v1` where it is.

## Out of Scope

- Building for several systems in one release
- Signing apps
- Deploying websites, or publishing to npm, PyPI or an app store

Projects that need these keep their own release workflow.
