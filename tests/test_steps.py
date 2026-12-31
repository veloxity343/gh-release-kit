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


def languages(files, chosen="auto"):
    """Returns the languages scan.yml would scan, each with its build mode."""
    repo = pathlib.Path(tempfile.mkdtemp())
    for file in files:
        (repo / file).parent.mkdir(parents=True, exist_ok=True)
        (repo / file).write_text("", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    env = {**os.environ, "LANGUAGES": chosen, "GITHUB_OUTPUT": str(repo / "out"), "GITHUB_STEP_SUMMARY": str(repo / "sum")}
    done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", FIND_LANGUAGES],
                          cwd=repo, env=env, capture_output=True, text=True)
    if done.returncode:
        raise Stopped(done.stdout + done.stderr)
    matrix = json.loads((repo / "out").read_text().split("=", 1)[1])
    return {entry["language"]: entry["mode"] for entry in matrix["include"]}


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
        self.assertEqual(languages(files), {
            "actions": "none", "c-cpp": "none", "csharp": "none", "go": "autobuild",
            "javascript-typescript": "none", "python": "none", "rust": "none"})
        self.assertEqual(languages(["src/deep/a.py", "notes.txt"]), {"python": "none"})

    def test_scan_only_the_chosen_languages(self):
        self.assertEqual(languages(["a.py", "a.go"], "Go, go"), {"go": "autobuild"})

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
        self.assertEqual(added, [f".github/workflows/{name}.yml" for name in ("check", "release", "scan")] + ["CHANGELOG.md"])
        for name in ("check", "release", "scan"):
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

    def test_setup_uses_the_projects_branch_and_systems(self):
        repo, _ = setup("--systems", "linux, windows", branch="trunk/v2")
        made = {name: yaml.load((repo / f".github/workflows/{name}.yml").read_text(encoding="utf-8"), yaml.BaseLoader)
                for name in ("check", "release", "scan")}
        self.assertEqual(made["check"]["on"]["push"]["branches"], ["trunk/v2"])
        self.assertEqual(made["scan"]["on"]["push"]["branches"], ["trunk/v2"])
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

    def test_inputs_reach_scripts_only_through_env(self):
        for name, script in {**STEPS, "Choose the languages": FIND_LANGUAGES}.items():
            self.assertNotIn("${{", script, name)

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
