"""Makes a real draft release on GitHub with the kit, checks it, then deletes it.

It pushes a temporary tag to this repo, holding only the kit's workflows and a small sample project. No branch
changes. The draft and the tag are deleted at the end, even if a check fails.

Needs git and gh, signed in to an account that can write to the repo. Run it from the top of the repo:
python tests/test_draft.py
"""
import json, pathlib, shutil, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
CALLER = """name: Draft test
on:
  push:
    tags: ["v*.*.*"]
jobs:
  release:
    permissions:
      contents: write
    uses: ./.github/workflows/release.yml
    with:
      systems: linux, windows
      build: npm run build && echo hi > "My App.txt" && echo hi > .hidden.txt
      files: |
        dist
        My App.txt
        .hidden.txt
"""


def run(*command, cwd=ROOT, check=True):
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if check and done.returncode:
        sys.exit(f"{' '.join(command)}\n{done.stdout}{done.stderr}")
    return done.stdout.strip()


def expect(what, actual, wanted):
    if actual != wanted:
        raise AssertionError(f"{what}: expected {wanted!r}, got {actual!r}")
    print(f"ok: {what}")


def wait_for_run(repo, tag):
    print("Waiting for GitHub to build it, usually a minute or two...")
    for _ in range(90):
        runs = json.loads(run("gh", "run", "list", "-R", repo, "--branch", tag, "--json", "url,status,conclusion"))
        if runs and runs[0]["status"] == "completed":
            print(runs[0]["url"])
            return runs[0]["conclusion"]
        time.sleep(5)
    raise AssertionError("the run took longer than 8 minutes")


def check(repo, tag, folder):
    expect("the run passed", wait_for_run(repo, tag), "success")
    release = json.loads(run("gh", "release", "view", tag, "-R", repo, "--json", "isDraft,isPrerelease,name,body,assets"))
    name = repo.split("/")[1]
    zips = [f"{name}-{tag}-linux-x64-dist.zip", f"{name}-{tag}-windows-x64-dist.zip"]
    expect("it's a draft", release["isDraft"], True)
    expect("it's a pre-release", release["isPrerelease"], True)
    expect("title", release["name"], f"{name} {tag}")
    expect("files", sorted(asset["name"] for asset in release["assets"]), sorted(["SHA256SUMS.txt", "My.App.txt", "hidden.txt", *zips]))
    expect("notes", release["body"].replace("\r\n", "\n").strip(), f"""## What's new:

- Write changes here as you make them

### {name} Downloads

Select the file that matches your operating system and hardware architecture:

| Operating System | Architecture / Distribution | Primary Download | Alternative Format |
| :--- | :--- | :--- | :--- |
| Windows | 64-bit Windows | {zips[1]} |  |
| Linux | 64-bit (x64) | {zips[0]} |  |
| Any | Any | My.App.txt |  |
| Any | Any | hidden.txt |  |""")
    run("gh", "release", "download", tag, "-R", repo, "-D", str(folder))
    run("sha256sum", "-c", "--quiet", "SHA256SUMS.txt", cwd=folder)
    print("ok: downloads match their checksums")


def main():
    repo = run("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    remote = run("git", "remote", "get-url", "origin")
    tag = f"v0.1.0-test.{int(time.time())}"
    top = pathlib.Path(tempfile.mkdtemp())
    project = top / "project"
    shutil.copytree(ROOT / "tests/samples/node", project)
    workflows = project / ".github/workflows"
    workflows.mkdir(parents=True)
    for file in ("check.yml", "release.yml"):
        shutil.copy(ROOT / ".github/workflows" / file, workflows)
    (workflows / "draft-test.yml").write_text(CALLER, encoding="utf-8")
    shutil.copy(ROOT / "examples/CHANGELOG.md", project)
    run("git", "init", "-q", cwd=project)
    run("git", "add", "-A", cwd=project)
    run("git", "commit", "-q", "-m", "Test the draft step", cwd=project)

    print(f"Pushing the temporary tag {tag} to {repo}")
    try:
        run("git", "push", "-q", remote, f"HEAD:refs/tags/{tag}", cwd=project)
        check(repo, tag, top / "downloads")
    finally:
        # The tag's name is new each time, so this only ever deletes what this test made.
        run("gh", "release", "delete", tag, "-R", repo, "--yes", check=False)
        run("git", "push", "-q", remote, "--delete", f"refs/tags/{tag}", check=False)
        left = run("git", "ls-remote", remote, f"refs/tags/{tag}")
        drafts = run("gh", "api", f"repos/{repo}/releases", "--jq", f'.[] | select(.tag_name == "{tag}") | .html_url')
        print(f"NOT DELETED, do it by hand: {left} {drafts}" if left or drafts else "Deleted the draft and the tag")
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except AssertionError as problem:
        sys.exit(f"FAILED: {problem}")
