# gh-release-kit

One release workflow for all my projects. Push a version tag and it tests, builds and packs the
project, then makes a draft release. I check the draft and press Publish.

## The five steps

| Step | What it means | Who does it |
| --- | --- | --- |
| 1. Test | Check that the code works | gh-release-kit |
| 2. Build | Turn it into something people can run | gh-release-kit |
| 3. Tag | Mark this exact commit as a version | me |
| 4. Release | Attach the files and notes to the tag, as a draft | gh-release-kit |
| 5. Check | Download it, open it, then publish | me |

## Add it to a project

1. Copy `examples/release.yml` to `.github/workflows/release.yml` in the project.
2. Copy `examples/CHANGELOG.md` to the top of the project and edit it.
3. Commit and push. In the **Actions** tab, choose **Release**, then **Run workflow**. This is a
   practice run: it does everything except make a release. The files are at the bottom of the run's page.

## Release a version

1. In `CHANGELOG.md`, add a section for the version, such as `## [1.0.0] - 2026-12-31`.
2. Commit and push, then push the tag:

   ```
   git tag v1.0.0
   git push origin v1.0.0
   ```

3. When the run finishes, open the draft in **Releases**, download it, check it works, and publish.

Tags with a dash, such as `v1.0.0-beta.1`, become pre-releases and use the `## [Unreleased]` notes.
Never change a published version. Fix the problem and release the next one.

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

## Settings

All optional, under `with:` in the project's `release.yml`.

| Setting | Use it when |
| --- | --- |
| `type` | Detection finds the wrong type, or two. `custom` means you set `build` and `files` |
| `test` | The test command is different. `none` skips tests |
| `build` | The build command is different |
| `files` | It can't find what to release. One path per line; folders are zipped |
| `tool-version` | The project needs a certain Node, Python, Go or .NET version |
| `runs-on` | The app must be built on `windows-latest` or `macos-latest` |
| `working-directory` | The project is in a subfolder |

## What it doesn't do

- Build for several systems in one release
- Sign apps
- Put websites online, or publish to npm, PyPI or an app store

## Changing gh-release-kit

Projects use `@v1`, so they only get a change when that tag moves:

```
git tag -f v1
git push -f origin v1
```

Try the change in one project first by pointing it at a branch: `...release.yml@my-branch`. If a change
would break existing projects, tag it `v2` instead.
