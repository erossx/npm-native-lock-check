"""Behavioral regressions for comparing native optional dependency lock entries."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "npm-native-lock-check"
ROLLUP_GNU = "@rollup/rollup-linux-x64-gnu"
ROLLUP_MUSL = "@rollup/rollup-linux-x64-musl"


def lock_with(parent="rollup", variants=(ROLLUP_GNU,), parent_path=None):
    parent_path = parent_path or "node_modules/" + parent
    packages = {
        "": {"name": "fixture", "version": "1.0.0"},
        parent_path: {
            "version": "1.0.0",
            "optionalDependencies": {name: "1.0.0" for name in variants},
        },
    }
    for variant in variants:
        packages["node_modules/" + variant] = {
            "version": "1.0.0", "optional": True
        }
    return {"name": "fixture", "lockfileVersion": 3, "packages": packages}


class CLITests(unittest.TestCase):
    def run_cli(self, base, head, target="linux-x64-gnu"):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ("base.json", "head.json")]
            for path, value in zip(paths, (base, head)):
                path.write_text(json.dumps(value), encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(CLI), str(paths[0]), str(paths[1]),
                 "--target", target, "--json"],
                capture_output=True, text=True, timeout=10,
            )

    def assert_report(self, base, head, regressions, target="linux-x64-gnu"):
        result = self.run_cli(base, head, target)
        self.assertEqual(result.returncode, 1 if regressions else 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["target"], target)
        actual = [
            {key: entry[key] for key in ("parent_path", "dependency", "baseline_path")}
            for entry in report["regressions"]
        ]
        self.assertEqual(actual, regressions)

    def test_unchanged_lock_is_clean(self):
        base = lock_with()
        self.assert_report(base, base, [])

    def test_rollup_missing_variant_is_reported(self):
        base = lock_with()
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/" + ROLLUP_GNU]
        self.assert_report(base, head, [{
            "parent_path": "node_modules/rollup", "dependency": ROLLUP_GNU,
            "baseline_path": "node_modules/" + ROLLUP_GNU,
        }])

    def test_preexisting_missing_variant_is_clean(self):
        base = lock_with()
        del base["packages"]["node_modules/" + ROLLUP_GNU]
        self.assert_report(base, copy.deepcopy(base), [])

    def test_removed_parent_is_clean(self):
        base = lock_with()
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/rollup"]
        del head["packages"]["node_modules/" + ROLLUP_GNU]
        self.assert_report(base, head, [])

    def test_removed_declaration_is_clean(self):
        base = lock_with()
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/rollup"]["optionalDependencies"][ROLLUP_GNU]
        del head["packages"]["node_modules/" + ROLLUP_GNU]
        self.assert_report(base, head, [])

    def test_hoisted_binding_can_move_inside_parent(self):
        base = lock_with()
        head = copy.deepcopy(base)
        head["packages"]["node_modules/rollup/node_modules/" + ROLLUP_GNU] = (
            head["packages"].pop("node_modules/" + ROLLUP_GNU)
        )
        self.assert_report(base, head, [])

    def test_sibling_binding_does_not_mask_loss(self):
        parent_path = "node_modules/tool/node_modules/rollup"
        base = lock_with(parent_path=parent_path)
        head = copy.deepcopy(base)
        head["packages"]["node_modules/other/node_modules/" + ROLLUP_GNU] = (
            head["packages"].pop("node_modules/" + ROLLUP_GNU)
        )
        self.assert_report(base, head, [{
            "parent_path": parent_path, "dependency": ROLLUP_GNU,
            "baseline_path": "node_modules/" + ROLLUP_GNU,
        }])

    def test_sibling_only_baseline_binding_is_already_missing(self):
        base = lock_with(parent_path="node_modules/tool/node_modules/rollup")
        base["packages"]["node_modules/other/node_modules/" + ROLLUP_GNU] = (
            base["packages"].pop("node_modules/" + ROLLUP_GNU)
        )
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/other/node_modules/" + ROLLUP_GNU]
        self.assert_report(base, head, [])

    def test_nested_parent_resolves_intermediate_ancestor(self):
        parent_path = "node_modules/tool/node_modules/rollup"
        binding_path = "node_modules/tool/node_modules/" + ROLLUP_GNU
        base = lock_with(parent_path=parent_path)
        base["packages"][binding_path] = base["packages"].pop("node_modules/" + ROLLUP_GNU)
        head = copy.deepcopy(base)
        del head["packages"][binding_path]
        self.assert_report(base, head, [{
            "parent_path": parent_path, "dependency": ROLLUP_GNU,
            "baseline_path": binding_path,
        }])

    def test_gnu_and_musl_variants_are_distinct(self):
        base = lock_with(variants=(ROLLUP_GNU, ROLLUP_MUSL))
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/" + ROLLUP_MUSL]
        self.assert_report(base, head, [], "linux-x64-gnu")
        self.assert_report(base, head, [{
            "parent_path": "node_modules/rollup", "dependency": ROLLUP_MUSL,
            "baseline_path": "node_modules/" + ROLLUP_MUSL,
        }], "linux-x64-musl")

    def test_esbuild_linux_variant_is_shared_by_gnu_and_musl(self):
        variant = "@esbuild/linux-x64"
        base = lock_with("esbuild", (variant,))
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/" + variant]
        for target in ("linux-x64-gnu", "linux-x64-musl"):
            with self.subTest(target=target):
                self.assert_report(base, head, [{
                    "parent_path": "node_modules/esbuild", "dependency": variant,
                    "baseline_path": "node_modules/" + variant,
                }], target)

    def test_other_supported_families_and_targets(self):
        fixtures = (
            ("@swc/core", "@swc/core-linux-arm64-gnu", "linux-arm64-gnu"),
            ("rolldown", "@rolldown/binding-darwin-arm64", "darwin-arm64"),
            ("rollup", "@rollup/rollup-darwin-x64", "darwin-x64"),
            ("@swc/core", "@swc/core-win32-x64-msvc", "win32-x64-msvc"),
            ("rolldown", "@rolldown/binding-win32-arm64-msvc", "win32-arm64-msvc"),
        )
        for parent, variant, target in fixtures:
            with self.subTest(parent=parent, target=target):
                base = lock_with(parent, (variant,))
                head = copy.deepcopy(base)
                del head["packages"]["node_modules/" + variant]
                self.assert_report(base, head, [{
                    "parent_path": "node_modules/" + parent,
                    "dependency": variant, "baseline_path": "node_modules/" + variant,
                }], target)

    def test_unrelated_optional_dependency_loss_is_clean(self):
        base = lock_with("other-package", ("other-native-linux-x64",))
        head = copy.deepcopy(base)
        del head["packages"]["node_modules/other-native-linux-x64"]
        self.assert_report(base, head, [])

    def test_structurally_invalid_inputs_exit_two(self):
        invalid = (
            [],
            {"lockfileVersion": 3, "packages": []},
            {"lockfileVersion": 3, "packages": {"": {}, "node_modules/rollup": []}},
        )
        for value in invalid:
            for side in ("base", "head"):
                with self.subTest(value=value, side=side):
                    result = self.run_cli(value if side == "base" else lock_with(),
                                          value if side == "head" else lock_with())
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_malformed_json_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            broken = Path(directory) / "broken.json"
            valid = Path(directory) / "valid.json"
            broken.write_text('{"packages":', encoding="utf-8")
            valid.write_text(json.dumps(lock_with()), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(CLI), str(broken), str(valid),
                 "--target", "linux-x64-gnu", "--json"],
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
