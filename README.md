# gh-release-kit

Four workflows that any project can use, together or on their own. They do everything they can without you, and
leave you the decisions: what to release, when, and whether the draft is good enough to publish.

- **Release:** choose a version, and it updates the version number and changelog, tags it, tests, builds and
  packs the project on the systems you choose, then makes a draft release. You check the draft and press Publish.
- **Check:** tests and builds the project whenever `main` changes or someone opens a pull request, so you
  find out about problems before release day.
- **Scan:** looks for security problems in the code, on the same changes and once a week.
- **Retry:** runs jobs again if GitHub had no machine for them. You never need to start it.

## The five steps

| Step | What it means | Who does it |
| --- | --- | --- |
| 1. Test | Check that the code works | gh-release-kit |
| 2. Build | Turn it into something people can run | gh-release-kit |
| 3. Tag | Mark this exact commit as a version | you choose the version, gh-release-kit does the rest |
| 4. Release | Attach the files and notes to the tag, as a draft | gh-release-kit |
| 5. Check | Download it, open it, then publish | you |

## Add it to a project

Run this inside the project, then commit and push the files it adds. It needs bash, so on Windows use Git Bash
or WSL:

```
curl -fsSL https://raw.githubusercontent.com/veloxity343/gh-release-kit/v1/setup.sh | bash
```

It adds all four workflows and a starter changelog, set up for the project's main branch. It never
overwrites, commits or pushes anything. If the project already has its own release or scan workflow, it leaves
that one out and says so. To choose the workflows, or the systems to release for, add them to the end:

```
... | bash -s -- check scan
... | bash -s -- --systems "linux, windows, macos"
```

You can run it from any branch. It asks GitHub which one is the main branch, and if it can't tell, it stops and
asks you to add `--branch` with the name.

Check and Scan start by themselves once the files are on the main branch, or in a pull request. To try
Release, open the **Actions** tab and choose **Release**, then **Run workflow**. This is a practice run: it
tests and builds, but makes no release, as long as you leave the version empty. The files are at the bottom of the run's page, in the download ending
in `-release`.

To do it by hand instead, copy the files you want from `examples/` into `.github/workflows/`. Release also needs
a `CHANGELOG.md` at the top of the project.

## Release a version

1. As you work, write what's new under `## [Unreleased]` in `CHANGELOG.md`.
2. When you want to release, open **Actions**, choose **Release**, then **Run workflow**, and type the version:
   - `patch` for fixes, such as 1.2.3 to 1.2.4
   - `minor` for new features, such as 1.2.3 to 1.3.0
   - `major` for changes that break things for people, such as 1.2.3 to 2.0.0
   - or an exact version, such as `1.0.0` or `1.0.0-beta.1`
3. When it finishes, open the draft in **Releases**, download it, check it works, and publish.

The kit does everything between those steps. It sets the project's own version number, moves your notes under
the new version, commits that to the main branch, tags it, tests, builds, and makes the draft. If there are no
notes, it uses your commit messages and warns you to improve them.

If a build fails, fix the problem, push, and run it again with the same exact version. A version can be made again
until it's published. After that, never change it: fix the problem and release the next one.

Versions with a dash, such as `1.0.0-beta.1`, become pre-releases and use the `## [Unreleased]` notes.

If the main branch is protected, the kit can't push to it, and shouldn't. It prepares a pull request instead, and
the run's page has a link to open it. Once it's reviewed and merged, the release carries on by itself.

You can also do it by hand: set the version, add its section to the changelog, commit, then push a tag such as
`v1.0.0`.

Making a version again updates its draft. Files from the earlier try are replaced or removed, but anything you
attached by hand stays.

GitHub doesn't allow spaces and most symbols in the names of release files, so `My App.exe` becomes
`My.App.exe`.

## Working with contributors

- **Protect the main branch**, so changes need a pull request and a review. Don't let GitHub Actions bypass that:
  the exception would cover every workflow, including one that a contributor adds.
- **Anyone with write access can prepare a release, and publish one.** GitHub has no separate permission for
  publishing, so give write access only to people you'd trust with that.
- **Pull requests from forks can't release anything.** Their checks run with read-only access.
- **Whoever can publish this repo's releases or move its `v1` tag can change every project that uses it.** Give
  write access here only to people you'd trust with all of them, and protect this repo's main branch too.

## Choose the systems

It builds for Linux only, unless the project's `release.yml` or `check.yml` says otherwise:

```yaml
    with:
      systems: linux, windows, macos
```

| Name | Builds for |
| --- | --- |
| `linux` | Linux, 64-bit |
| `linux-arm` | Linux, 64-bit ARM |
| `windows` | Windows, 64-bit |
| `windows-arm` | Windows, 64-bit ARM |
| `macos` | Macs with Apple Silicon |
| `macos-intel` | Macs with Intel |

Each system tests and builds the project on its own machine, and everything goes into one release. If
any of them fails, there's no release. Each one takes its own share of your Actions minutes, so pick only
what you need.

If you set `files` to single files, give each system's file its own name. Your `build` command can use
`$SYSTEM`, which holds the name from the table. Folders are zipped and named for you.

Linux programs are built on GitHub's newest Ubuntu, so they may not start on much older systems.

GitHub sometimes runs out of Macs, and drops jobs that wait too long. If a run stops with "The job was not
acquired by Runner", Retry starts those jobs again, up to twice. The jobs that passed are kept. After that, open
the run in **Actions** and choose **Re-run failed jobs**.

## Check every change

The check uses the same detection, commands and settings as a release, but keeps no files. It's quicker: it
skips packing, and doesn't stop if a Node project has no build script. If detection can't tell what the
project is, setting `test` or `build` is enough.

It only reports: you get a green tick or a red cross, and can still push straight to `main`. To block changes
that fail, or require pull requests, turn on branch protection in the project's settings on GitHub.

`examples/check.yml` skips changes that only touch Markdown files. If you make the check required before
merging, remove its `paths-ignore` lines, or those pull requests will wait forever.

A newer push to a pull request cancels its older check, and the same goes for scans. On the main branch every check
finishes, so it's clear which change broke something.

To save time, check on Linux only and leave the other systems for releases, unless the code behaves
differently on each.

## Scan for security problems

The scan uses [CodeQL](https://codeql.github.com), GitHub's own scanner. It finds the languages in the project
by itself: C and C++, C#, Go, JavaScript and TypeScript, Python, Rust, and GitHub workflows. To choose them,
set `languages`. If the project has code in a common language it can't scan, such as Java or Swift, it warns you,
or stops if that's all there is.

Findings go to the project's **Security** tab, under **Code scanning**, and show on pull requests. They don't
fail the run. Look at each one and either fix it or dismiss it with a reason. No findings doesn't prove the
code is safe.

- It's free for public repos. Private ones need GitHub's paid Code Security, so it skips them with a warning. If
  you have it, set `private: true`.
- GitHub pauses the weekly scan of a public repo after 60 days without activity. To start it again, open the
  workflow in the **Actions** tab.
- It can't run alongside CodeQL's **default setup** in the project's settings. Use one or the other.

## Version check

If the project has a version number of its own, it must match the tag, or the run stops before building.
It looks in `package.json`, `Cargo.toml`, `pyproject.toml`, or `<Version>` in a .NET project. For a test
version such as `v1.0.0-beta.1`, only `1.0.0` has to match. Projects without a version number aren't
checked.

## Release notes

Every release has the same layout. The title is the project's name and the version, and the notes are:

```markdown
## What's new:

(the version's section of CHANGELOG.md)

### my-app Downloads

Select the file that matches your operating system and hardware architecture:

| Operating System | Architecture / Distribution | Primary Download | Alternative Format |
| :--- | :--- | :--- | :--- |
| Linux | 64-bit (x64) | my-app-v1.0.0-linux-x64.zip | |
```

In the changelog, start with the biggest changes, each with a short bold headline and a sentence or
two. Put smaller ones in a list under **Also**, and finish with anything people must do to update. For
a small release, a plain list is enough. `examples/CHANGELOG.md` shows both.

The table is made from the files in the release. It's a best guess, so check it in the draft. To write
your own, add `.github/release-downloads.md` to the project, starting from its `###` heading, with
`VERSION` where the version number goes:

```markdown
| Windows | 64-bit Windows | my-app_VERSION_x64-setup.exe | my-app_VERSION_x64_en-US.msi |
```

If a file name with `VERSION` in your table isn't in the release, the run stops and says which.

## What it detects

| Type | Found by | Tests | Builds | Releases |
| --- | --- | --- | --- | --- |
| `node` | `package.json` | `npm test` | `npm run build` | `dist`, `build` or `out`, zipped |
| `rust` | `Cargo.toml` | `cargo test` | `cargo build --release` | the programs, zipped |
| `go` | `go.mod` | `go test` | `go build` | the programs, zipped |
| `dotnet` | `.sln`, `.slnx` or `.csproj` | `dotnet test` | `dotnet publish` | the app, zipped |
| `python` | `pyproject.toml` | `pytest` | `python -m build` | the wheel and source package |
| `make` | `Makefile`, if nothing else matches | `make test` | `make` | the programs, zipped |

It only looks in one folder: the top of the repo, or `working-directory`. If it finds two types, or
none, it stops and says what to set. If a project has no tests, it warns and carries on.

A .NET app only runs on computers that have .NET installed. To include .NET in the download, which makes it
much bigger, add this to a `<PropertyGroup>` in the app's `.csproj`:

```xml
<PublishSelfContained>true</PublishSelfContained>
```

## Settings

All optional, under `with:` in the project's `release.yml` or `check.yml`. `name` and `files` only matter for
releases. The scan only has `languages` and `private`.

| Setting | Use it when |
| --- | --- |
| `type` | Detection finds the wrong type, or two. `custom` means you set `build` and `files` |
| `name` | The release should use a different name from the repo's |
| `test` | The test command is different. `none` skips tests |
| `build` | The build command is different |
| `files` | It can't find what to release. One path per line; folders are zipped |
| `tool-version` | The project needs a certain Node, Python, Go or .NET version, and has no `.nvmrc`, `.node-version`, `.python-version` or `global.json` that says so |
| `systems` | You want more than Linux, or something else (see [Choose the systems](#choose-the-systems)) |
| `working-directory` | The project is in a subfolder |
| `timeout` | The tests and build need more than 60 minutes on one system |

## Not yet tested

- Using the kit from another repo. So far it has only run inside this one
- On GitHub itself: preparing a version, releasing the kit itself, retrying dropped jobs, stopping when the version is already published, removing files from an earlier draft, skipping
  private repos, and using a project's own version file. The scripts for these are tested without GitHub
- `windows-arm`
- `make` projects on Windows, where GitHub's machines don't have `make`

Everything else is built on GitHub by the Samples workflow whenever `check.yml` or `release.yml`
changes. It checks that the sample projects build and get packed, but doesn't start the finished programs. The
draft step has its own test, `tests/test_draft.py`, which is run by hand.

## What it doesn't do

- Sign apps
- Put websites online, or publish to npm, PyPI or an app store

## Versions of gh-release-kit

Each version has a release that says what changed. Projects use `@v1`, which moves to the newest `1.x` version when
it's published. To stay on one version, put its full number in the project's workflow files instead, such as
`check.yml@v1.0.0`.

To release a version of the kit:

1. As you work, write what's new under `## [Unreleased]` in `CHANGELOG.md`.
2. Open **Actions**, choose **Self-release**, then **Run workflow**, and type the version. It stops if the latest
   tests, sample builds or scan on `main` didn't pass.
3. Check the draft and publish it. **This gives it to every project that uses `@v1`.**

To try a change in one project first, point it at a branch: `...release.yml@my-branch`. A change that would break
existing projects needs a new major version. Publishing `v2.0.0` makes `v2` and leaves `v1` where it is.

## Licence

[MIT](LICENSE)
