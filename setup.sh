#!/usr/bin/env bash
# Adds the kit to the project you're in. It only adds files: it never overwrites, commits or pushes.
#
#   curl -fsSL https://raw.githubusercontent.com/veloxity343/gh-release-kit/v1/setup.sh | bash
#
# To choose what to add, or which systems to release for, put them after "bash -s --":
#
#   ... | bash -s -- check scan
#   ... | bash -s -- --systems "linux, windows, macos"
#
# It finds the project's main branch by itself, whichever branch you're on. If it can't, it asks for --branch.
set -euo pipefail

KIT="${KIT:-https://raw.githubusercontent.com/veloxity343/gh-release-kit/v1}"

stop() { echo "$1" >&2; exit 1; }

# Prints the project's main branch, or nothing if that isn't clear. The branch you're on doesn't count, unless
# it's the only one: it could be a feature branch, and then the workflows would never run on the real one.
main_branch() {
  local found
  # What GitHub says. No password prompts: if it can't connect, what git already knows has to do.
  found="$(GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh} -o BatchMode=yes -o ConnectTimeout=10" \
    git ls-remote --symref origin HEAD 2> /dev/null < /dev/null | sed -n 's|^ref: refs/heads/\(.*\)[[:space:]]HEAD$|\1|p')" || found=""
  if [ -n "$found" ]; then echo "$found"; return; fi
  if found="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD)"; then echo "${found#origin/}"; return; fi
  for found in main master; do
    if git show-ref --verify --quiet "refs/heads/$found" || git show-ref --verify --quiet "refs/remotes/origin/$found"; then
      echo "$found"; return
    fi
  done
  found="$(git for-each-ref --format='%(refname:short)' refs/heads)"
  if [ -z "$found" ]; then git symbolic-ref --quiet --short HEAD || true; return; fi # nothing committed yet
  if [ "$(wc -l <<< "$found")" -eq 1 ]; then echo "$found"; fi
}

# Everything is in a function, so a download that's cut short doesn't run half a script.
main() {
  local workflows="" systems="" branch="" current top name path text
  while [ $# -gt 0 ]; do
    case "$1" in
      check|scan|release) workflows="$workflows $1" ;;
      --systems)
        systems="${2:-}"
        if ! [[ "$systems" =~ ^[a-z,\ -]+$ ]]; then stop "Put the systems after --systems, such as --systems \"linux, windows\""; fi
        shift ;;
      --branch)
        branch="${2:-}"
        if [ -z "$branch" ]; then stop "Put the main branch's name after --branch, such as --branch main"; fi
        shift ;;
      *) stop "Unknown option '$1'. Use check, scan, release, --systems or --branch." ;;
    esac
    shift
  done
  workflows="${workflows:-check scan release}"
  if [ -n "$systems" ] && [[ " $workflows " != *" release "* ]]; then stop "--systems is for release, which you didn't choose."; fi

  top="$(git rev-parse --show-toplevel 2> /dev/null)" || stop "Run this inside a project that uses git. For a new one, run 'git init' first."
  cd "$top"
  branch="${branch:-$(main_branch)}"
  if [ -z "$branch" ]; then stop "Can't tell which branch is the main one. Add its name, such as --branch main"; fi
  if ! [[ "$branch" =~ ^[A-Za-z0-9._/-]+$ ]]; then stop "Can't use the branch name '$branch'."; fi

  mkdir -p .github/workflows
  for name in $workflows; do
    path=".github/workflows/$name.yml"
    if [ -e "$path" ]; then echo "Kept   $path, which was already there"; continue; fi
    text="$(curl -fsSL "$KIT/examples/$name.yml")" || stop "Couldn't download $name.yml. Check your connection and try again."
    text="$(grep -v '^# Copy to ' <<< "$text" | sed "s|branches: \[main\]|branches: [\"$branch\"]|")"
    if [ "$name" = release ] && [ -n "$systems" ]; then
      text="$(sed -e 's|^    # with:$|    with:|' -e "s|^    #   systems: .*|      systems: $systems|" <<< "$text")"
    fi
    printf '%s\n' "$text" > "$path"
    echo "Added  $path"
  done
  if [[ " $workflows " == *" release "* ]]; then
    if [ -e CHANGELOG.md ]; then
      echo "Kept   CHANGELOG.md, which was already there"
    else
      printf '# Changelog\n\n## [Unreleased]\n\n- First version\n' > CHANGELOG.md
      echo "Added  CHANGELOG.md"
    fi
  fi
  echo
  echo "Main branch: $branch"
  current="$(git symbolic-ref --quiet --short HEAD || echo "no branch")"
  if [ "$current" != "$branch" ]; then
    echo "You're on $current, so the files are only here until you merge them into $branch."
  fi
  echo "Look over the new files, then commit and push them. Results show in the Actions tab on GitHub."
}

main "$@"
