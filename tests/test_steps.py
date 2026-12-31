"""Runs the scripts inside the shared workflows on small made-up projects, without GitHub.

Needs bash, curl, git, Python 3.11 or later and PyYAML. Run it from the top of the repo:
python tests/test_steps.py
"""
import json, os, pathlib, subprocess, tempfile, unittest, zipfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOWS = {name: yaml.load((ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8"), yaml.BaseLoader)
             for name in ("check", "release")}
JOBS = {**WORKFLOWS["check"]["jobs"], "draft": WORKFLOWS["release"]["jobs"]["draft"]}
STEPS = {step["name"]: step["run"] for job in JOBS.values() for step in job["steps"] if "run" in step}
SCAN = yaml.load((ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8"), yaml.BaseLoader)
FIND_LANGUAGES = next(step["run"] for step in SCAN["jobs"]["plan"]["steps"] if "run" in step)
CHANGELOG = (ROOT / "examples/CHANGELOG.md").read_text(encoding="utf-8")
MACHINES = {"linux": ("Linux", "X64"), "linux-arm": ("Linux", "ARM64"), "windows": ("Windows", "X64"),
            "windows-arm": ("Windows", "ARM64"), "macos": ("macOS", "ARM64"), "macos-intel": ("macOS", "X64")}
PAGE = {"index.html": "hello"}
# A changelog section with wrapped lines, and how a release should show it.
WRAPPED = """**Big change.** One sentence that
goes on, and
  on.

**Also**
- An item that
  is wrapped
  - A smaller one
1. First
2. Second
A wanted break\\
stays
### Heading
Text
| a | b |
| - | - |

```
code stays
as it is
```
> quoted
[link]: https://example.com"""
JOINED = """**Big change.** One sentence that goes on, and on.

**Also**
- An item that is wrapped
  - A smaller one
1. First
2. Second A wanted break\\
stays
### Heading
Text
| a | b |
| - | - |

```
code stays
as it is
```
> quoted
[link]: https://example.com"""


# Stands in for GitHub's command-line tool, so no test touches GitHub.
FAKE_GH = r'''#!/usr/bin/env bash
case "$1 $2" in
  api*)
    case "$*" in
      *annotations*) job="${2%/annotations}"; name="WHY_${job##*/}"; echo "${!name}" ;;
      */jobs*) echo "$FAILED_JOBS" ;;
      *) echo "$VISIBILITY" ;;
    esac ;;
  "release view")
    if [ "$DRAFT" = none ]; then echo "release not found" >&2; exit 1; fi
    if [[ "$*" == *isDraft* ]]; then echo "$DRAFT"; else echo "$ATTACHED"; fi ;;
  "release download") echo "$EARLIER" > "${@: -1}" ;;
  "release delete-asset") echo "$4" >> deleted.txt ;;
  "auth setup-git") ;;
  "run list") echo "${LATEST_RUN:-success}" ;;
  "workflow run"|"run rerun"|"release create"|"release edit") echo "$*" >> "$CALLS" ;;
  *) echo "unexpected: gh $*" >&2; exit 1 ;;
esac
'''


def with_fake_gh():
    folder = pathlib.Path(tempfile.mkdtemp())
    (folder / "gh").write_text(FAKE_GH, encoding="utf-8")
    (folder / "gh").chmod(0o755)
    return {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}", "GITHUB_REPOSITORY": "someone/my-app"}


def bash(script, folder, env):
    done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script], cwd=folder, env=env,
                          capture_output=True, text=True)
    if done.returncode:
        raise Stopped(done.stdout + done.stderr)
    return done.stdout


class Stopped(Exception):
    pass


def check(project, **inputs):
    """Goes through check.yml the way a project's own check does. Returns what the steps printed."""
    return release(project, tag=None, for_release=False, **inputs)


def release(project, tag="v0.2.0", for_release=True, **inputs):
    """Goes through the plan, build and collect jobs. Returns the files' names, the notes and the folder."""
    top = pathlib.Path(tempfile.mkdtemp())
    repo, temp, collect = top / "repo", top / "temp", top / "collect"
    for folder in (repo, temp, collect):
        folder.mkdir()
    for file, text in {"CHANGELOG.md": CHANGELOG, **project}.items():
        path = repo / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)

    settings = {"type": "auto", "name": "", "test": "none", "build": "", "files": "", "systems": "linux", **inputs}
    outputs = top / "outputs"
    env = {**os.environ, **{key.upper(): value for key, value in settings.items()},
           "FOR_RELEASE": str(for_release).lower(), "GITHUB_REF_TYPE": "tag" if tag else "branch", "GITHUB_REF_NAME": tag or "main",
           "GITHUB_REPOSITORY": "someone/my-app", "GITHUB_OUTPUT": str(outputs),
           "GITHUB_STEP_SUMMARY": str(top / "summary"), "RUNNER_TEMP": str(temp)}

    printed = []

    def run(step, folder, **more):
        done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", STEPS[step]],
                              cwd=folder, env={**env, **more}, capture_output=True, text=True)
        if done.returncode:
            raise Stopped(f"{step}: {done.stdout}{done.stderr}")
        printed.append(done.stdout)

    if tag:
        run("Get the notes from CHANGELOG.md", repo)
    run("Detect the project type", repo)
    run("Choose the systems", repo)
    plan = dict(line.split("=", 1) for line in outputs.read_text().splitlines())
    env |= {"KIND": plan["type"], "SEVERAL": plan["several"]}
    if tag:
        run("Check the version matches the tag", repo)
        (temp / "kit").rename(collect / "plan")
    for system in (entry["system"] for entry in json.loads(plan["matrix"])["include"]):
        machine = dict(zip(("RUNNER_OS", "RUNNER_ARCH"), MACHINES[system]))
        folders = {"OUT": str(temp / f"out-{system}"), "DEST": str(collect / "builds" / system)}
        subprocess.run(["git", "clean", "-fdxq", "-e", "CHANGELOG.md"], cwd=repo, check=True)
        for step in ("Test", "Build", "Pack the files") if for_release else ("Test", "Build"):
            run(step, repo, SYSTEM=system, **machine, **folders)
    if not for_release:
        return "".join(printed)
    run("Collect the files and write the notes", collect)
    files = sorted(path.name for path in (collect / "release/files").iterdir())
    subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS.txt"], cwd=collect / "release/files", check=True)
    files.remove("SHA256SUMS.txt")
    notes = (collect / "release/notes.md").read_text(encoding="utf-8") if tag else None
    return files, notes, collect / "release/files"


def languages(files, chosen="auto", visibility="public", private="false"):
    """Returns the languages scan.yml would scan, each with its build mode, and what it printed."""
    repo = pathlib.Path(tempfile.mkdtemp())
    for file in files:
        (repo / file).parent.mkdir(parents=True, exist_ok=True)
        (repo / file).write_text("", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    (repo / "out").touch()
    printed = bash(FIND_LANGUAGES, repo, {
        **with_fake_gh(), "LANGUAGES": chosen, "PRIVATE": private, "VISIBILITY": visibility,
        "GITHUB_OUTPUT": str(repo / "out"), "GITHUB_STEP_SUMMARY": str(repo / "sum")})
    if not (repo / "out").read_text():
        return {}, printed
    matrix = json.loads((repo / "out").read_text().split("=", 1)[1])
    return {entry["language"]: entry["mode"] for entry in matrix["include"]}, printed


def tool(kind, files, setting="", folder="."):
    """Returns the version and the version file that the build job would use."""
    top = pathlib.Path(tempfile.mkdtemp())
    (top / folder).mkdir(exist_ok=True)
    for file, text in files.items():
        (top / file).write_text(text, encoding="utf-8")
    bash(STEPS["Choose the tool version"], top / folder, {
        **os.environ, "KIND": kind, "TOOL_VERSION": setting, "FOLDER": folder, "GITHUB_WORKSPACE": str(top),
        "GITHUB_OUTPUT": str(top / "out")})
    outputs = dict(line.split("=", 1) for line in (top / "out").read_text().splitlines())
    return outputs["version"], outputs["file"]


def draft(state, attached=(), earlier=(), now=()):
    """Runs the draft job's scripts. Returns the files they delete from the draft."""
    top = pathlib.Path(tempfile.mkdtemp())
    (top / "kit/files").mkdir(parents=True)
    for file in now:
        (top / "kit/files" / file).touch()
    env = {**with_fake_gh(), "GITHUB_REF_NAME": "v1.0.0", "GITHUB_OUTPUT": str(top / "out"), "DRAFT": state,
           "ATTACHED": "\n".join(attached), "EARLIER": "\n".join(f"{'0' * 64}  {file}" for file in earlier)}
    bash(STEPS["Stop if this version is already published"], top, env)
    if (top / "out").read_text() == "draft=true\n":
        bash(STEPS["Remove files left from an earlier try at this draft"], top, env)
    deleted = top / "deleted.txt"
    return deleted.read_text().split() if deleted.exists() else []


def script(workflow, job=None):
    jobs = yaml.load((ROOT / f".github/workflows/{workflow}.yml").read_text(encoding="utf-8"), yaml.BaseLoader)["jobs"]
    jobs = [jobs[job]] if job else jobs.values()
    return next(step["run"] for each in jobs for step in each["steps"] if "run" in step)


class Project:
    """A project on a pretend GitHub, for prepare.yml."""

    def __init__(self, files, tags=()):
        self.top = pathlib.Path(tempfile.mkdtemp())
        self.repo, self.github = self.top / "repo", self.top / "github"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.github], check=True)
        subprocess.run(["git", "clone", "-q", self.github, self.repo], check=True, capture_output=True)
        self.git("checkout", "-q", "-B", "main")
        self.commit("Start", files)
        for tag in tags:
            self.git("tag", tag)
        self.git("push", "-q", "origin", "main", "--tags")

    def git(self, *command, cwd=None):
        return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", *command], cwd=cwd or self.repo,
                              check=True, capture_output=True, text=True).stdout

    def commit(self, message, files):
        for file, text in files.items():
            (self.repo / file).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / file).write_text(text, encoding="utf-8", newline="")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def protect(self):
        hook = self.github / "hooks/update"
        hook.write_text('#!/bin/sh\n[ "$1" != refs/heads/main ]\n')
        hook.chmod(0o755)

    def refs(self):
        return self.git("for-each-ref", cwd=self.github)

    def prepare(self, version, state="false", branch="main", folder=".", merged=""):
        env = {**with_fake_gh(), "VERSION": version, "FOLDER": folder, "MAIN": "main", "GITHUB_REF_NAME": branch,
               "GITHUB_REF_TYPE": "branch", "WORKFLOW": "someone/my-app/.github/workflows/ship.yml@refs/heads/main",
               "MERGED": merged, "GITHUB_SERVER_URL": "https://github.com", "GITHUB_ACTOR": "someone", "GITHUB_ACTOR_ID": "1", "DRAFT": state, "CALLS": str(self.top / "calls"),
               "GITHUB_STEP_SUMMARY": str(self.top / "summary")}
        return bash(script("prepare"), self.repo, env)

    def at(self, tag, file):
        """What GitHub has in this file at this tag."""
        return self.git("show", f"{tag}:{file}", cwd=self.github)


def setup(*options, files=None, branch="main", also=(), remote=None):
    """Runs setup.sh with this copy of the kit. Returns the project's folder and what it printed.

    also: other branches to make, ending on the last one. remote: the main branch of a pretend GitHub.
    """
    repo = pathlib.Path(tempfile.mkdtemp())

    def git(*command, cwd=repo):
        subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", *command], cwd=cwd, check=True,
                       capture_output=True)

    git("init", "-q", "-b", branch)
    if also or remote:
        git("commit", "-q", "--allow-empty", "-m", "a")
    for name in also:
        git("checkout", "-q", "-b", name)
    if remote:
        github = tempfile.mkdtemp()
        git("init", "-q", "--bare", "-b", remote, cwd=github)
        git("remote", "add", "origin", github)
        git("push", "-q", "origin", f"HEAD:refs/heads/{remote}", "HEAD:refs/heads/main")
    for file, text in (files or {}).items():
        (repo / file).parent.mkdir(parents=True, exist_ok=True)
        (repo / file).write_text(text, encoding="utf-8")
    (repo / "sub").mkdir()
    done = subprocess.run(["bash", "-s", "--", *options], input=(ROOT / "setup.sh").read_text(encoding="utf-8"),
                          cwd=repo / "sub", env={**os.environ, "KIT": ROOT.as_uri()}, capture_output=True, text=True)
    if done.returncode:
        raise Stopped(done.stdout + done.stderr)
    return repo, done.stdout


def make(*files):
    """A build command that makes these files, different on each system."""
    return "mkdir o; cd o; for f in " + " ".join(f'"{file}"' for file in files) + '; do echo "$SYSTEM" > "$f"; done'


def rows(notes):
    lines = [line for line in notes.splitlines() if line.startswith("| ")]
    return [tuple(cell.strip() for cell in line.strip("|").split("|")) for line in lines[2:]]


class Tests(unittest.TestCase):
    def stops(self, message, *args, **inputs):
        with self.assertRaises(Stopped) as caught:
            release(*args, **inputs)
        self.assertIn(message, str(caught.exception))

    # Systems

    def test_builds_only_for_linux_by_default(self):
        for workflow in WORKFLOWS.values():
            self.assertEqual(workflow["on"]["workflow_call"]["inputs"]["systems"]["default"], "linux")

    def test_builds_only_for_the_chosen_systems(self):
        files, notes, _ = release(PAGE, build=make("a"), files="o", systems="Windows, macos-intel\nwindows")
        self.assertEqual(files, ["my-app-v0.2.0-macos-x64-o.zip", "my-app-v0.2.0-windows-x64-o.zip"])
        self.assertEqual(rows(notes), [("macOS", "Intel", files[0], ""), ("Windows", "64-bit Windows", files[1], "")])

    def test_every_system_has_a_machine_and_a_label(self):
        _, notes, _ = release(PAGE, build=make("a"), files="o", systems=",".join(MACHINES))
        self.assertEqual([row[:2] for row in rows(notes)], [
            ("macOS", "Apple Silicon (M1 and later)"), ("macOS", "Intel"),
            ("Windows", "64-bit ARM"), ("Windows", "64-bit Windows"),
            ("Linux", "64-bit ARM"), ("Linux", "64-bit (x64)")])

    def test_unknown_or_no_system_stops(self):
        self.stops("Unknown system 'ubuntu'", PAGE, build="true", files="index.html", systems="ubuntu")
        self.stops("'systems' is empty", PAGE, build="true", files="index.html", systems=" , ")

    def test_same_name_from_two_systems(self):
        both = "linux, windows"
        self.stops("linux and windows both made app", PAGE, build=make("app"), files="o/*", systems=both)
        files, notes, _ = release(PAGE, build="true", files="index.html", systems=both)
        self.assertEqual(rows(notes), [("Any", "Any", "index.html", "")])
        files, _, _ = release(PAGE, build=make("app-$SYSTEM"), files="o/*", systems=both)
        self.assertEqual(files, ["app-linux", "app-windows"])

    # Version check

    def test_version_must_match_the_tag(self):
        projects = {
            "node": ("package.json", '{"version": "%s"}'),
            "rust": ("Cargo.toml", '[package]\nname = "a"\nversion = "%s"\n'),
            "python": ("pyproject.toml", '[project]\nname = "a"\nversion = "%s"\n'),
            "dotnet": ("a.csproj", "<Project><PropertyGroup><Version>%s</Version></PropertyGroup></Project>"),
        }
        for kind, (file, text) in projects.items():
            with self.subTest(kind):
                options = {"build": make("a.txt"), "files": "o/*"}
                release({file: text % "0.2.0"}, **options)
                self.stops(f"{file} says 0.1.0", {file: text % "0.1.0"}, **options)
                release({file: text % "0.1.0"}, tag=None, **options)

    def test_version_check_for_test_versions(self):
        options = {"build": make("a.txt"), "files": "o/*", "tag": "v0.3.0-beta.1"}
        for version in ("0.3.0", "0.3.0-beta.1", "0.3.0b1"):
            release({"package.json": json.dumps({"version": version})}, **options)
        self.stops("says 0.2.0", {"package.json": '{"version": "0.2.0"}'}, **options)

    def test_version_in_a_rust_workspace(self):
        project = {"Cargo.toml": '[workspace]\nmembers = []\n[workspace.package]\nversion = "0.1.0"\n'}
        self.stops("Cargo.toml says 0.1.0", project, build="true", files="Cargo.toml")

    def test_no_version_number_is_fine(self):
        release({"package.json": "{}"}, build="true", files="package.json")

    # Detection

    def test_unclear_projects_stop(self):
        self.stops("Couldn't tell what kind", PAGE)
        two = {"package.json": "{}", "Cargo.toml": ""}
        self.stops("more than one kind of project (node rust)", two)
        self.assertEqual(release(two, build="true", files="package.json")[0], ["package.json"])

    def test_makefile_only_counts_on_its_own(self):
        project = {"package.json": "{}", "Makefile": "all:\n\tfalse\n"}
        self.stops("package.json has no build script", project)

    # Files and notes

    def test_missing_changelog_section_stops(self):
        self.stops("nothing under '## [9.0.0]'", PAGE, tag="v9.0.0", build="true", files="index.html")

    def test_missing_files_stop(self):
        self.stops("Nothing matches 'nope/*'", PAGE, build="true", files="nope/*")

    def test_failing_tests_stop(self):
        self.stops("Test:", PAGE, test="exit 1", build="true", files="index.html")

    def test_folders_are_zipped_with_their_contents(self):
        files, _, folder = release(PAGE, build=make("a b.txt"), files="o")
        self.assertEqual(files, ["my-app-v0.2.0-o.zip"])
        self.assertEqual(zipfile.ZipFile(folder / files[0]).namelist(), ["a b.txt"])

    def test_notes_layout(self):
        _, notes, _ = release(PAGE, build="true", files="index.html", name="My App")
        self.assertTrue(notes.startswith("## What's new:\n\n**The biggest change"))
        self.assertIn("\n\n### My App Downloads\n\nSelect the file", notes)
        self.assertNotIn("0.1.0", notes)
        self.assertEqual(rows(notes), [("Not specified", "Not specified", "index.html", "")])

    def test_wrapped_lines_are_joined(self):
        changelog = f"## [Unreleased]\n\n{WRAPPED}\n\n## [0.2.0]\n\n{WRAPPED}\n"
        _, notes, _ = release({**PAGE, "CHANGELOG.md": changelog}, build="true", files="index.html")
        self.assertTrue(notes.startswith(f"## What's new:\n\n{JOINED}\n\n### my-app Downloads"), notes)

    def test_installers(self):
        names = ["Q_x64-setup.exe", "Q_x64_en-US.msi", "Q_aarch64.dmg", "Q_amd64.deb", "Q.x86_64.rpm", "Q.AppImage"]
        _, notes, _ = release(PAGE, build=make(*names), files="o/*")
        self.assertEqual(set(rows(notes)), {
            ("macOS", "Apple Silicon (M1 and later)", "Q_aarch64.dmg", ""),
            ("Windows", "64-bit Windows", "Q_x64-setup.exe", "Q_x64_en-US.msi"),
            ("Linux", "Ubuntu / Debian / Mint", "Q_amd64.deb", ""),
            ("Linux", "Fedora / RHEL / SUSE", "Q.x86_64.rpm", ""),
            ("Linux", "All Distributions (Portable)", "Q.AppImage", "")})

    def test_python_packages_made_on_several_systems(self):
        build = 'for f in a-1-py3-none-any.whl a-1.tar.gz; do echo "$SYSTEM" > "$OUT/$f"; done'
        project = {"pyproject.toml": '[project]\nname = "a"\n'}
        _, notes, _ = release(project, build=build, systems="linux, windows")
        self.assertEqual(rows(notes), [("Any", "Any", "a-1-py3-none-any.whl", "a-1.tar.gz")])

    def test_own_downloads_table(self):
        table = "### Mine Downloads\n\n| Windows | 64-bit | app_VERSION.exe | |\n"
        project = {**PAGE, ".github/release-downloads.md": table}
        _, notes, _ = release(project, build=make("app_0.2.0.exe"), files="o/*")
        self.assertTrue(notes.endswith("### Mine Downloads\n\n| Windows | 64-bit | app_0.2.0.exe | |\n"))
        self.stops("doesn't have: app_0.2.0.exe", project, build=make("other.exe"), files="o/*")

    def test_practice_run_makes_no_notes(self):
        self.assertEqual(release(PAGE, tag=None, build="true", files="index.html")[:2], (["index.html"], None))

    def test_names_that_github_would_change(self):
        names = ["My App (1).exe", ".env.example", "lib-1.0+cpu.whl"]
        files, notes, _ = release(PAGE, build=make(*names), files="o/My*\no/.env.example\no/lib*")
        self.assertEqual(files, ["My.App.1.exe", "env.example", "lib-1.0+cpu.whl"])
        self.assertIn("| My.App.1.exe |", notes)
        self.stops("can't keep the name a.b", PAGE, build=make("a b", "a.b"), files="o/*")
        self.stops("can't keep the name ???", PAGE, build=make("???"), files="o/*")

    def test_hidden_files_are_uploaded(self):
        upload = next(step for step in JOBS["build"]["steps"] if "upload-artifact" in step.get("uses", ""))
        self.assertEqual(upload["with"]["include-hidden-files"], "true")

    # The draft

    def test_published_versions_are_never_changed(self):
        with self.assertRaises(Stopped) as caught:
            draft("false")
        self.assertIn("v1.0.0 is already published", str(caught.exception))
        self.assertEqual(draft("none", now=["a.zip"]), [])

    def test_only_the_kits_own_old_files_are_removed(self):
        sums = "SHA256SUMS.txt"
        self.assertEqual(draft("true", attached=["old.zip", "same.zip", "by-hand.pdf", sums],
                               earlier=["old.zip", "same.zip", "gone.zip"], now=["same.zip", "new.zip", sums]), ["old.zip"])
        self.assertEqual(draft("true", attached=["by-hand.pdf"], now=["new.zip", sums]), [])

    # Preparing a version

    def test_prepare_does_everything_up_to_the_release(self):
        project = Project({"package.json": '{\n  "name": "a",\n  "version": "1.0.0"\n}\n',
                           "package-lock.json": '{"name": "a", "version": "1.0.0", "lockfileVersion": 3, "packages": {"": {"name": "a", "version": "1.0.0"}}}',
                           "CHANGELOG.md": "# Changelog\n\n## [Unreleased]\n\n- New thing\n\n## [1.0.0] - 2026-01-01\n\n- Old thing\n"},
                          tags=["v1.0.0", "v0.9.0"])
        project.prepare("minor")
        self.assertEqual(json.loads(project.at("v1.1.0", "package.json"))["version"], "1.1.0")
        lock = json.loads(project.at("v1.1.0", "package-lock.json"))
        self.assertEqual((lock["version"], lock["packages"][""]["version"]), ("1.1.0", "1.1.0"))
        self.assertRegex(project.at("v1.1.0", "CHANGELOG.md"),
                         r"^# Changelog\n\n## \[Unreleased\]\n\n## \[1\.1\.0\] - \d{4}-\d\d-\d\d\n\n- New thing\n\n## \[1\.0\.0\] - 2026-01-01\n\n- Old thing\n$")
        self.assertEqual(project.git("rev-parse", "main", cwd=project.github), project.git("rev-parse", "v1.1.0", cwd=project.github))
        self.assertEqual(project.git("log", "-1", "--format=%s %an", "main", cwd=project.github).strip(), "Release v1.1.0 someone")
        self.assertEqual((project.top / "calls").read_text().strip(), "workflow run ship.yml --ref v1.1.0")
        # What it wrote passes the release's own checks.
        files = {file: project.at("v1.1.0", file) for file in ("package.json", "CHANGELOG.md")}
        self.assertIn("- New thing", release(files, tag="v1.1.0", build="true", files="package.json")[1])

    def test_prepare_chooses_the_next_number(self):
        for step, tags, tag in (("patch", ["v1.2.3", "v1.10.0"], "v1.10.1"), ("Major", ["v1.2.3"], "v2.0.0"),
                                ("minor", [], "v0.1.0"), ("v3.0.0", ["v1.2.3"], "v3.0.0")):
            project = Project({"CHANGELOG.md": "## [Unreleased]\n\n- a\n"}, tags)
            project.prepare(step)
            self.assertIn(tag, project.git("tag", cwd=project.github).split())

    def test_prepare_sets_the_version_in_every_language(self):
        lock = '[[package]]\nname = "a"\nversion = "0.1.0"\n\n[[package]]\nname = "b"\nversion = "0.1.0"\nsource = "registry"\n'
        project = Project({
            "Cargo.toml": '[dependencies.b]\nversion = "0.1.0"\n\n[package]\nname = "a"\nedition = "2024"\nversion = "0.1.0"\n', "Cargo.lock": lock,
            "pyproject.toml": '[project]\r\nname = "a"\r\nversion = "0.1.0"\r\n\r\n[tool.x]\r\nversion = "9"\r\n',
            "src/a.csproj": "<Project><PropertyGroup><VersionPrefix>0.1.0</VersionPrefix></PropertyGroup></Project>"})
        project.prepare("0.2.0-beta.1")
        tag = "v0.2.0-beta.1"
        self.assertEqual(project.at(tag, "Cargo.toml").count('version = "0.1.0"'), 1)
        self.assertTrue(project.at(tag, "Cargo.toml").endswith('version = "0.2.0-beta.1"\n'))
        self.assertEqual(project.at(tag, "Cargo.lock"), lock.replace("0.1.0", "0.2.0-beta.1", 1))
        self.assertIn('version = "0.2.0-beta.1"', project.at(tag, "pyproject.toml"))
        self.assertIn('version = "9"', project.at(tag, "pyproject.toml"))
        self.assertIn("<VersionPrefix>0.2.0<", project.at(tag, "src/a.csproj"))
        self.assertIn("## [Unreleased]\n\n- First version", project.at(tag, "CHANGELOG.md"))

    def test_prepare_in_a_rust_workspace(self):
        project = Project({"Cargo.toml": '[workspace]\nmembers = ["a"]\n\n[workspace.package]\nversion = "0.1.0"\n',
                           "a/Cargo.toml": '[package]\nname = "a"\nversion.workspace = true\n',
                           "Cargo.lock": '[[package]]\nname = "a"\nversion = "0.1.0"\n'})
        project.prepare("major")
        for file in ("Cargo.toml", "Cargo.lock"):
            self.assertIn('version = "1.0.0"', project.at("v1.0.0", file))

    def test_prepare_uses_commit_messages_if_the_changelog_is_empty(self):
        project = Project({"CHANGELOG.md": "# Changelog\n\n## [Unreleased]\n"}, tags=["v1.0.0"])
        self.assertRaises(Stopped, project.prepare, "patch")
        project.commit("Fix the crash", {"a": "1"})
        project.git("push", "-q", "origin", "main")
        self.assertIn("::warning::", project.prepare("patch"))
        self.assertIn("\n\n- Fix the crash\n", project.at("v1.0.1", "CHANGELOG.md"))
        self.assertNotIn("Start", project.at("v1.0.1", "CHANGELOG.md"))

    def test_prepare_can_make_an_unpublished_version_again(self):
        project = Project({"CHANGELOG.md": "## [Unreleased]\n\n- a\n"})
        project.prepare("1.0.0")
        project.commit("Fix the build", {"a": "1"})
        project.git("push", "-q", "origin", "main")
        with self.assertRaises(Stopped) as caught:
            project.prepare("patch", state="true")
        self.assertIn("v1.0.0 isn't published yet", str(caught.exception))
        project.prepare("1.0.0", state="none")
        self.assertEqual(project.at("v1.0.0", "a"), "1")
        self.assertEqual(project.at("v1.0.0", "CHANGELOG.md").count("## [1.0.0]"), 1)

    def test_prepare_stops_before_changing_anything(self):
        for version, options, message in (("1.0.0", {}, "already published"), ("0.9.0", {}, "isn't newer than v1.0.0"),
                                          ("banana", {}, "isn't a version"), ("patch", {"branch": "feature"}, "made from main")):
            project = Project({"CHANGELOG.md": "## [Unreleased]\n\n- a\n"}, tags=["v1.0.0"])
            before = project.git("for-each-ref", cwd=project.github)
            with self.assertRaises(Stopped) as caught:
                project.prepare(version, **options)
            self.assertIn(message, str(caught.exception))
            self.assertEqual(project.git("for-each-ref", cwd=project.github), before)

    def test_prepare_uses_a_pull_request_if_main_is_protected(self):
        project = Project({"CHANGELOG.md": "## [Unreleased]\n\n- a\n"}, tags=["v1.0.0"])
        project.protect()
        before = project.git("rev-parse", "main", cwd=project.github)
        printed = project.prepare("patch")
        self.assertIn("https://github.com/someone/my-app/compare/main...release/v1.0.1?expand=1", printed)
        self.assertEqual(project.git("rev-parse", "main", cwd=project.github), before)
        self.assertEqual(project.git("tag", cwd=project.github).split(), ["v1.0.0"])
        self.assertFalse((project.top / "calls").exists())
        self.assertIn("## [1.0.1]", project.at("release/v1.0.1", "CHANGELOG.md"))
        # Someone improves the notes on the branch. Pressing the button again mustn't undo that.
        project.commit("Better notes", {"CHANGELOG.md": "## [1.0.1]\n\n- better\n"})
        project.git("push", "-q", "origin", "HEAD:release/v1.0.1")
        improved = project.refs()
        project.git("reset", "-q", "--hard", before.strip())
        project.git("tag", "--delete", "v1.0.1")  # GitHub starts each run with a fresh copy
        with self.assertRaises(Stopped) as caught:
            project.prepare("patch")
        self.assertIn("Couldn't push release/v1.0.1", str(caught.exception))
        self.assertEqual(project.refs(), improved)
        # After the merge, it tags what was merged and starts the release.
        project.git("reset", "-q", "--hard", "origin/release/v1.0.1")
        project.prepare("", state="none", merged="release/v1.0.1")
        self.assertIn("- better", project.at("v1.0.1", "CHANGELOG.md"))
        self.assertEqual((project.top / "calls").read_text().strip(), "workflow run ship.yml --ref v1.0.1")

    def test_prepare_after_a_merge_refuses_bad_names_and_published_versions(self):
        project = Project({"CHANGELOG.md": "a"}, tags=["v1.0.0"])
        before = project.refs()
        for merged, message in (("release/v1", "isn't named after a version"), ("release/v1.0.0;id", "isn't named after a version"),
                                ("release/v1.0.0", "already published")):
            with self.assertRaises(Stopped) as caught:
                project.prepare("", merged=merged)
            self.assertIn(message, str(caught.exception))
            self.assertEqual(project.refs(), before)

    def test_prepare_stops_if_main_changes_meanwhile(self):
        project = Project({"CHANGELOG.md": "## [Unreleased]\n\n- a\n"})
        project.commit("Someone else's change", {"b": "1"})
        project.git("push", "-q", "origin", "main")
        project.git("reset", "-q", "--hard", "HEAD~1")
        before = project.refs()
        with self.assertRaises(Stopped) as caught:
            project.prepare("patch")
        self.assertIn("main changed while this was running", str(caught.exception))
        self.assertEqual(project.refs(), before)

    def test_prepare_ignores_forks_and_unmerged_pull_requests(self):
        job = yaml.safe_load((ROOT / ".github/workflows/prepare.yml").read_text(encoding="utf-8"))["jobs"]["prepare"]
        for needed in ("pull_request.merged", "startsWith(github.head_ref, 'release/v')", "head.repo.full_name == github.repository",
                       "base.ref == github.event.repository.default_branch"):
            self.assertIn(needed, job["if"])
        self.assertEqual(job["permissions"], {"contents": "write", "actions": "write"})

    # The kit's own releases

    def test_own_release_needs_main_to_have_passed(self):
        folder = pathlib.Path(tempfile.mkdtemp())
        bash(script("self-release", "ready"), folder, with_fake_gh())
        for result in ("failure", "still running", "missing"):
            with self.assertRaises(Stopped) as caught:
                bash(script("self-release", "ready"), folder, {**with_fake_gh(), "LATEST_RUN": result})
            self.assertIn(f"The latest test run on main is: {result}", str(caught.exception))

    def test_own_release_only_changes_the_changelog(self):
        job = yaml.safe_load((ROOT / ".github/workflows/self-release.yml").read_text(encoding="utf-8"))["jobs"]["prepare"]
        files = {str(path.relative_to(ROOT)): path.read_text(encoding="utf-8") for path in
                 [*(ROOT / "tests/samples").rglob("*"), *(ROOT / ".github").rglob("*.yml")] if path.is_file()}
        # Not the kit's real changelog, which already has the new version while that's being released.
        files["CHANGELOG.md"] = "# Changelog\n\n## [Unreleased]\n\n- a\n"
        project = Project(files)
        project.prepare("1.0.0", folder=job["with"]["working-directory"])
        self.assertEqual(project.git("diff", "--name-only", "HEAD~1").split(), ["CHANGELOG.md"])

    def test_own_draft(self):
        def draft_calls(tag, state):
            folder = pathlib.Path(tempfile.mkdtemp())
            (folder / "CHANGELOG.md").write_text(f"## [Unreleased]\n\n- next\n\n## [1.0.0] - 2026-12-31\n\n{WRAPPED}\n\n## [0.9.0]\n\n- old\n")
            bash(script("self-release", "draft"), folder, {
                **with_fake_gh(), "GITHUB_REF_NAME": tag, "RUNNER_TEMP": str(folder), "DRAFT": state,
                "CALLS": str(folder / "calls"), "GITHUB_STEP_SUMMARY": str(folder / "summary")})
            return (folder / "calls").read_text(), (folder / "notes.md").read_text().strip()

        calls, notes = draft_calls("v1.0.0", "none")
        self.assertIn("release create v1.0.0 --repo someone/my-app --draft --verify-tag", calls)
        self.assertNotIn("--prerelease", calls)
        self.assertEqual(notes, JOINED)
        calls, notes = draft_calls("v1.1.0-beta.1", "none")
        self.assertIn("--prerelease", calls)
        self.assertEqual(notes, "- next")
        self.assertIn("release edit v1.0.0", draft_calls("v1.0.0", "true")[0])
        for tag, state, message in (("v1.0.0", "false", "already published"), ("v3.0.0", "none", "nothing under '## [3.0.0]'")):
            with self.assertRaises(Stopped) as caught:
                draft_calls(tag, state)
            self.assertIn(message, str(caught.exception))

    def test_publishing_moves_the_major_tag_forwards_only(self):
        project = Project({"a": "1"}, tags=["v1", "v1.0.0"])
        project.commit("b", {"a": "2"})
        project.git("tag", "v1.1.0")
        project.commit("c", {"a": "3"})
        project.git("tag", "v2.0.0")
        project.git("push", "-q", "origin", "main", "--tags")
        project.git("checkout", "-q", "-b", "side", "v1.1.0")
        project.commit("d", {"a": "4"})
        project.git("tag", "v1.2.0")

        def publish(tag):
            project.git("checkout", "-q", tag)
            bash(script("self-release", "move"), project.repo, {**with_fake_gh(), "TAG": tag, "GITHUB_STEP_SUMMARY": str(project.top / "s")})
            project.git("fetch", "-q", "--tags", "--force")

        publish("v1.1.0")
        self.assertEqual(project.at("v1", "a"), "2")
        publish("v2.0.0")
        self.assertEqual((project.at("v1", "a"), project.at("v2", "a")), ("2", "3"))
        before = project.refs()
        for tag, message in (("v1.0.0", "already on a newer version"), ("v1.2.0", "isn't on main")):
            with self.assertRaises(Stopped) as caught:
                publish(tag)
            self.assertIn(message, str(caught.exception))
        self.assertEqual(project.refs(), before)

    # Retrying

    def test_retry_only_when_github_had_no_machine(self):
        dropped = "The job was not acquired by Runner of type hosted even after multiple attempts"
        for reasons, retried in (([dropped, dropped], True), ([dropped, "Process completed with exit code 1."], False), ([], False)):
            folder = pathlib.Path(tempfile.mkdtemp())
            bash(script("retry"), folder, {
                **with_fake_gh(), "RUN": "7", "CALLS": str(folder / "calls"), "GITHUB_STEP_SUMMARY": str(folder / "summary"),
                "FAILED_JOBS": "\n".join(str(n) for n in range(len(reasons))), **{f"WHY_{n}": why for n, why in enumerate(reasons)}})
            self.assertEqual((folder / "calls").exists(), retried)
            if retried:
                self.assertEqual((folder / "calls").read_text().strip(), "run rerun 7 --failed --repo someone/my-app")

    # Tool versions

    def test_tool_version_comes_from_the_setting_then_the_project(self):
        for kind, usual in (("node", "lts/*"), ("python", "3.x"), ("go", "stable"), ("dotnet", "10.0.x"), ("rust", "")):
            self.assertEqual(tool(kind, {}), (usual, ""))
        self.assertEqual(tool("node", {".nvmrc": "22"}), ("", "./.nvmrc"))
        self.assertEqual(tool("node", {".nvmrc": "22"}, "24"), ("24", ""))
        self.assertEqual(tool("python", {".python-version": "3.12"}, folder="app"), ("", "./.python-version"))
        self.assertEqual(tool("node", {".nvmrc": "20", "app/.nvmrc": "22"}, folder="app"), ("", "app/.nvmrc"))
        sdk = {"global.json": '{"sdk": {"version": "9.0.100"}}'}
        self.assertEqual(tool("dotnet", sdk), ("", "./global.json"))
        self.assertEqual(tool("dotnet", sdk, "10.0.x"), ("10.0.x", "./global.json"))
        self.assertEqual(tool("dotnet", {"global.json": '{"msbuild-sdks": {}}'}), ("10.0.x", ""))

    # Checks, without a release

    def test_check_runs_the_tests_and_the_build(self):
        printed = check(PAGE, test="echo tested on $SYSTEM", build="echo built on $SYSTEM", systems="linux, macos")
        for line in ("tested on linux", "built on linux", "tested on macos", "built on macos"):
            self.assertIn(line, printed)

    def test_check_stops_if_the_tests_or_the_build_fail(self):
        for inputs in ({"test": "exit 1"}, {"build": "exit 1"}):
            with self.assertRaises(Stopped):
                check(PAGE, **inputs)

    def test_check_needs_no_files_changelog_or_build(self):
        self.assertIn("nothing to build", check({"CHANGELOG.md": "", **PAGE}, test="true"))
        with self.assertRaises(Stopped) as caught:
            check(PAGE)
        self.assertIn("Set 'test' or 'build'", str(caught.exception))

    # Security scan

    def test_scan_finds_the_languages(self):
        files = [".github/workflows/a.yml", "src/a.c", "a b/a.cs", "a.go", "web/a.tsx", "a.py", "src/a.rs", "a.md"]
        self.assertEqual(languages(files)[0], {
            "actions": "none", "c-cpp": "none", "csharp": "none", "go": "autobuild",
            "javascript-typescript": "none", "python": "none", "rust": "none"})
        self.assertEqual(languages(["src/deep/a.py", "notes.txt"])[0], {"python": "none"})
        self.assertEqual(languages(["a.vue"])[0], {"javascript-typescript": "none"})

    def test_scan_only_the_chosen_languages(self):
        self.assertEqual(languages(["a.py", "a.go"], "Go, go")[0], {"go": "autobuild"})

    def test_scan_says_when_it_cant_read_the_code(self):
        workflow = ".github/workflows/a.yml"
        with self.assertRaises(Stopped) as caught:
            languages(["src/Main.java", "a.rb", workflow])
        self.assertIn("code is in Java, Ruby, which the kit can't scan", str(caught.exception))
        found, printed = languages(["a.py", "a.swift", workflow])
        self.assertEqual(set(found), {"actions", "python"})
        self.assertIn("::warning::The kit can't scan the Swift code", printed)
        self.assertEqual(languages(["a.java", workflow], "actions")[0], {"actions": "none"})
        self.assertEqual(languages([workflow])[0], {"actions": "none"})

    def test_scan_skips_private_repos_unless_asked(self):
        for visibility in ("private", "internal"):
            found, printed = languages(["a.py"], visibility=visibility)
            self.assertEqual(found, {})
            self.assertIn("::warning::Nothing was scanned", printed)
        self.assertEqual(languages(["a.py"], visibility="private", private="true")[0], {"python": "none"})
        self.assertEqual(SCAN["jobs"]["scan"]["if"], "needs.plan.outputs.matrix != ''")

    def test_scan_stops_if_the_languages_are_unclear(self):
        for files, chosen, message in ((["a.md"], "auto", "Found nothing"), (["a.py"], "cobol", "Unknown language 'cobol'"),
                                       (["a.py"], " ", "Found nothing")):
            with self.assertRaises(Stopped) as caught:
                languages(files, chosen)
            self.assertIn(message, str(caught.exception))

    # Setup

    def test_setup_adds_everything(self):
        repo, _ = setup()
        added = sorted(str(path.relative_to(repo)) for path in repo.rglob("*") if path.is_file() and ".git/" not in str(path))
        self.assertEqual(added, [f".github/workflows/{name}.yml" for name in ("check", "release", "retry", "scan")] + ["CHANGELOG.md"])
        for name in ("check", "release", "retry", "scan"):
            made = yaml.safe_load((repo / f".github/workflows/{name}.yml").read_text(encoding="utf-8"))
            self.assertEqual(made, yaml.safe_load((ROOT / f"examples/{name}.yml").read_text(encoding="utf-8")))
        changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
        release({**PAGE, "CHANGELOG.md": changelog}, tag="v0.1.0-beta.1", build="true", files="index.html")

    def test_setup_only_adds_what_was_chosen(self):
        repo, _ = setup("check")
        self.assertEqual([path.name for path in (repo / ".github/workflows").iterdir()], ["check.yml"])
        self.assertFalse((repo / "CHANGELOG.md").exists())

    def test_setup_never_overwrites(self):
        mine = {".github/workflows/check.yml": "mine\n", "CHANGELOG.md": "mine too\n"}
        repo, printed = setup(files=mine)
        for file, text in mine.items():
            self.assertEqual((repo / file).read_text(encoding="utf-8"), text)
            self.assertIn(f"Kept   {file}", printed)
        self.assertTrue((repo / ".github/workflows/scan.yml").exists())

    def test_setup_notices_workflows_that_do_the_same(self):
        mine = {".github/workflows/codeql.yml": "uses: github/codeql-action/init@v4\n",
                ".github/workflows/ship.yaml": "uses: softprops/action-gh-release@v3\n",
                ".github/workflows/docs.yml": "tags: latest\n"}
        repo, printed = setup(files=mine)
        self.assertEqual({path.name for path in (repo / ".github/workflows").iterdir()},
                         {"check.yml", "codeql.yml", "docs.yml", "retry.yml", "ship.yaml"})
        self.assertFalse((repo / "CHANGELOG.md").exists())
        self.assertIn("Left out scan, because .github/workflows/codeql.yml", printed)
        self.assertIn("Left out release, because .github/workflows/ship.yaml", printed)
        repo, printed = setup("scan", files=mine)
        self.assertTrue((repo / ".github/workflows/scan.yml").exists())
        self.assertIn("both could run", printed)

    def test_setup_knows_every_system(self):
        setup("--systems", ", ".join(MACHINES))

    def test_setup_uses_the_projects_branch_and_systems(self):
        repo, _ = setup("--systems", "linux, windows", branch="trunk/v2")
        made = {name: yaml.load((repo / f".github/workflows/{name}.yml").read_text(encoding="utf-8"), yaml.BaseLoader)
                for name in ("check", "release", "scan")}
        self.assertEqual(made["check"]["on"]["push"]["branches"], ["trunk/v2"])
        self.assertEqual(made["scan"]["on"]["push"]["branches"], ["trunk/v2"])
        self.assertEqual(made["release"]["on"]["pull_request"]["branches"], ["trunk/v2"])
        self.assertEqual(made["release"]["jobs"]["release"]["with"], {"systems": "linux, windows"})

    def test_setup_from_another_branch(self):
        def watched(**project):
            options = project.pop("options", ())
            repo, printed = setup("check", *options, **project)
            made = yaml.load((repo / ".github/workflows/check.yml").read_text(encoding="utf-8"), yaml.BaseLoader)
            return made["on"]["push"]["branches"], "You're on feature" in printed

        self.assertEqual(watched(also=["feature"]), (["main"], True))
        self.assertEqual(watched(branch="master", also=["feature"]), (["master"], True))
        # GitHub's answer wins, even over a local branch called main.
        self.assertEqual(watched(also=["feature"], remote="trunk"), (["trunk"], True))
        self.assertEqual(watched(branch="trunk", also=["feature"], options=["--branch", "trunk"]), (["trunk"], True))
        self.assertEqual(watched(branch="only", also=[], remote=None), (["only"], False))
        with self.assertRaises(Stopped) as caught:
            setup("check", branch="trunk", also=["feature"])
        self.assertIn("Can't tell which branch is the main one", str(caught.exception))

    def test_setup_stops_on_mistakes(self):
        for options, message in ((["chek"], "Unknown option 'chek'"), (["--systems"], "Put the systems after"),
                                 (["--systems", "linux, windwos"], "Unknown system 'windwos'"),
                                 (["--branch"], "Put the main branch's name"),
                                 (["check", "--systems", "linux"], "--systems is for release")):
            with self.assertRaises(Stopped) as caught:
                setup(*options)
            self.assertIn(message, str(caught.exception))

    # The workflow files

    def test_release_passes_every_setting_on(self):
        settings = {name: dict(workflow["on"]["workflow_call"]["inputs"]) for name, workflow in WORKFLOWS.items()}
        del settings["check"]["for-release"]
        self.assertEqual({name: value["default"] for name, value in settings["check"].items()},
                         {name: value["default"] for name, value in settings["release"].items()})
        passed = {name: "${{ inputs.%s }}" % name for name in settings["release"]}
        self.assertEqual(WORKFLOWS["release"]["jobs"]["build"]["with"], {"for-release": "true", **passed})

    def test_every_job_has_a_time_limit(self):
        files = [*(ROOT / ".github/workflows").glob("*.yml")]
        for file in files:
            for name, job in yaml.load(file.read_text(encoding="utf-8"), yaml.BaseLoader)["jobs"].items():
                if "uses" not in job:
                    self.assertIn("timeout-minutes", job, f"{file.name}: {name}")

    def test_newer_pushes_cancel_older_checks(self):
        for file in ("examples/check.yml", "examples/scan.yml", ".github/workflows/test.yml",
                     ".github/workflows/samples.yml", ".github/workflows/self-scan.yml"):
            settings = yaml.load((ROOT / file).read_text(encoding="utf-8"), yaml.BaseLoader)["concurrency"]
            # Runs on main each get a group of their own, so none of them are cancelled.
            self.assertEqual(settings, {"group": "${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}",
                                        "cancel-in-progress": "true"}, file)
        # A release must never be cancelled halfway.
        self.assertNotIn("concurrency", (ROOT / "examples/release.yml").read_text(encoding="utf-8"))

    def test_inputs_reach_scripts_only_through_env(self):
        others = {name: script(name) for name in ("scan", "prepare", "retry")}
        others |= {name: script("self-release", name) for name in ("ready", "draft", "move")}
        for name, text in {**STEPS, **others}.items():
            self.assertNotIn("${{", text, name)

    def test_only_the_draft_job_can_write(self):
        self.assertEqual({name for name, job in JOBS.items() if job.get("permissions")}, {"draft"})
        for workflow in WORKFLOWS.values():
            self.assertEqual(workflow["permissions"], {"contents": "read"})

    def test_the_scan_can_only_write_findings(self):
        self.assertEqual(SCAN["permissions"], {"contents": "read"})
        self.assertNotIn("permissions", SCAN["jobs"]["plan"])
        self.assertEqual(SCAN["jobs"]["scan"]["permissions"], {"contents": "read", "security-events": "write"})


if __name__ == "__main__":
    unittest.main()
