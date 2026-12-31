# Changelog

## [Unreleased]

## [1.0.1] - 2026-12-31

- Fixed: release notes broke in the middle of sentences if the changelog's lines were wrapped

## [1.0.0] - 2026-12-31

**Release with one button.** Choose a version, and the kit sets the version number, updates the changelog, tags it,
tests, builds and packs the project on the systems you choose, and makes a draft release. You check the draft and
publish it. If the main branch is protected, the kit goes through a pull request.

**Check every change.** The same tests and builds run on pull requests and on the main branch.

**Scan for security problems.** CodeQL looks through the code on every change and once a week.

**Set up with one command.** `setup.sh` adds everything to a project without overwriting anything.

**Also**
- Finds Node, Rust, Go, .NET, Python and Make projects by itself, and any other with `build` and `files`
- Runs jobs again if GitHub had no machine for them
