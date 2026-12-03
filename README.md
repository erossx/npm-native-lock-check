# npm-native-lock-check

Detect newly missing native optional dependencies in a pull request's `package-lock.json` before a platform-specific build fails.

This dependency-free Python CLI compares two npm lockfile v3 snapshots offline. It supports native optional packages declared by Rollup, esbuild, SWC, and Rolldown for an explicitly selected target. Missing native modules can interrupt an install or break a later build. [astria_ui #7](https://github.com/NASA-AMMOS/astria_ui/issues/7) · [ollama-js #316](https://github.com/ollama/ollama-js/issues/316)

```text
linux-x64-gnu: @rollup/rollup-linux-x64-gnu is newly missing
  Still declared by 'node_modules/rollup'
  Baseline entry 'node_modules/@rollup/rollup-linux-x64-gnu'
```

## Install

Python 3.9 or later is required. Download the executable and checksum manifest from the [v0.1.0 release](https://github.com/erossx/npm-native-lock-check/releases/tag/v0.1.0).

```sh
mkdir -p "$HOME/.local/bin"
work_dir=$(mktemp -d)
(
  set -e
  cd "$work_dir"
  curl --fail --location --output npm-native-lock-check \
    https://github.com/erossx/npm-native-lock-check/releases/download/v0.1.0/npm-native-lock-check
  curl --fail --location --output SHA256SUMS \
    https://github.com/erossx/npm-native-lock-check/releases/download/v0.1.0/SHA256SUMS
  shasum -a 256 -c SHA256SUMS && \
    install -m 755 npm-native-lock-check "$HOME/.local/bin/npm-native-lock-check"
)
```

Ensure `$HOME/.local/bin` is on your `PATH`. Remove the temporary download directory after successful verification and installation.

```sh
npm-native-lock-check --version
```

## Compare a pull request

Use commit IDs already available in a local checkout. Set `BASE_COMMIT` to the desired comparison baseline and `HEAD_COMMIT` to the pull request commit. A merge base is useful when the intent is to check only changes introduced by the pull request.

```sh
BASE_COMMIT=$(git merge-base origin/main HEAD) || exit 2
HEAD_COMMIT=$(git rev-parse HEAD) || exit 2
snapshot_dir=$(mktemp -d)
trap 'rm -rf "$snapshot_dir"' EXIT

git show "${BASE_COMMIT}:package-lock.json" > "$snapshot_dir/base.json" || exit 2
git show "${HEAD_COMMIT}:package-lock.json" > "$snapshot_dir/head.json" || exit 2
npm-native-lock-check "$snapshot_dir/base.json" "$snapshot_dir/head.json" \
  --target linux-x64-gnu
```

`git show` reads committed snapshots without checking out or running the pull request. The comparison itself reads the two files without installing packages, executing dependencies, accessing a registry, or changing either lockfile. For CI, obtain the tool from a trusted pinned release independently of the pull request checkout.

```sh
npm-native-lock-check BASE HEAD --target TARGET [--json]
```

Supported targets are `linux-x64-gnu`, `linux-x64-musl`, `linux-arm64-gnu`, `linux-arm64-musl`, `darwin-x64`, `darwin-arm64`, `win32-x64-msvc`, and `win32-arm64-msvc`. Run the command once per deployment target. `--json` produces machine-readable output.

| Exit code | Meaning |
| --- | --- |
| 0 | No newly missing supported native dependency |
| 1 | A newly missing supported native dependency was found |
| 2 | Invalid input or invocation |

## What a report means

A report identifies a supported parent package at the same installation path in both snapshots whose target-specific optional binding was reachable in the base snapshot and is newly missing in the head snapshot while still declared. The check follows visible Node-style package scopes, including reachable hoisted installations.

Bindings already absent in the base snapshot, removed parent packages, removed declarations, and bindings still reachable from the parent do not produce a regression report. A parent moved to another installation path is outside this same-path comparison.

A clean result covers entry presence for the supported packages and chosen target. Runtime compatibility, dependency versions, and package contents require separate checks.

## Update

Choose a newer official release and repeat the download and checksum verification with that release's version in both URLs. Check `--version` and run a representative comparison before replacing a working installation. Keep the previous verified executable if rollback is needed.

## Development

```sh
python3 -m unittest discover -s tests -v
bash scripts/verify-rollup.sh
```

The Rollup check generates a real lockfile with npm in a temporary directory and compares a copy with its Linux x64 binding removed.
