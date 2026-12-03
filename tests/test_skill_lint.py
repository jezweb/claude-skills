"""Regression tests for Agent Skills spec conformance (issue #99)."""

from __future__ import annotations

import pathlib
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL_LINT = REPO_ROOT / "bin" / "skill-lint"
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "skill-lint.yml"
PLUGINS_DIR = REPO_ROOT / "plugins"
SPEC_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _write_skill(root: pathlib.Path, dir_name: str, frontmatter_name: str) -> pathlib.Path:
    skill_dir = root / dir_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(
        f"---\n"
        f"name: {frontmatter_name}\n"
        f"description: Test skill for validation checks.\n"
        f"---\n\n"
        f"# {dir_name}\n\n"
        f"Minimal body content.\n",
        encoding="utf-8",
    )
    return skill_dir


class TestSkillLintNameEnforcement(unittest.TestCase):
    """bin/skill-lint must enforce Agent Skills spec name == directory rules."""

    def _run_lint(
        self, *args: str, cwd: pathlib.Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SKILL_LINT), *args],
            cwd=str(cwd or REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_matching_name_and_directory_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(pathlib.Path(tmp), "my-skill", "my-skill")
            result = self._run_lint(str(skill_dir))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("name matches directory", result.stdout)

    def test_mismatched_name_and_directory_fails_with_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(pathlib.Path(tmp), "my-skill", "goanna-my-skill")
            result = self._run_lint(str(skill_dir))
            self.assertNotEqual(
                result.returncode,
                0,
                f"Expected skill-lint to fail on name/dir mismatch.\n{result.stdout}",
            )
            self.assertRegex(result.stdout, r"ERROR:.*doesn't match directory")

    def test_dot_directory_path_resolves_real_directory_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = _write_skill(pathlib.Path(tmp), "my-skill", "my-skill")
            result = self._run_lint(".", cwd=skill_dir)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("name matches directory", result.stdout)

    def test_invalid_spec_name_formats_fail_with_error(self) -> None:
        invalid_names = [
            "My-Skill",
            "my--skill",
            "-my-skill",
            "my-skill-",
            "my_skill",
            "a" * 65,
        ]
        for invalid_name in invalid_names:
            with self.subTest(name=invalid_name):
                with tempfile.TemporaryDirectory() as tmp:
                    skill_dir = _write_skill(pathlib.Path(tmp), invalid_name, invalid_name)
                    result = self._run_lint(str(skill_dir))
                    self.assertNotEqual(
                        result.returncode,
                        0,
                        f"Expected skill-lint to reject invalid name {invalid_name!r}.\n{result.stdout}",
                    )
                    self.assertIn("ERROR:", result.stdout)


class TestRepoSkillsConformance(unittest.TestCase):
    """All active skills in plugins/ must conform to Agent Skills spec."""

    def test_all_plugin_skills_match_directory_and_spec_name_format(self) -> None:
        skill_files = sorted(PLUGINS_DIR.glob("*/skills/*/SKILL.md"))
        self.assertGreater(len(skill_files), 0, "Expected skills under plugins/*/skills/*")

        failures: list[str] = []
        for skill_md in skill_files:
            dir_name = skill_md.parent.name
            text = skill_md.read_text(encoding="utf-8")
            match = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
            if not match:
                failures.append(f"{skill_md}: missing YAML frontmatter")
                continue
            name_match = re.search(r"^name:[ \t]*(.+?)[ \t]*$", match.group(1), re.MULTILINE)
            if not name_match:
                failures.append(f"{skill_md}: missing name field")
                continue
            name = name_match.group(1).strip().strip("\"'")
            if name != dir_name:
                failures.append(f"{skill_md}: name {name!r} != directory {dir_name!r}")
            if len(name) > 64 or not SPEC_NAME_RE.match(name):
                failures.append(f"{skill_md}: invalid spec name {name!r}")

        self.assertEqual(failures, [], "\n".join(failures))

    def test_skills_ref_validate_when_installed(self) -> None:
        try:
            from skills_ref import validate
        except ImportError:
            self.skipTest("skills-ref is not installed in this Python environment")

        skill_dirs = sorted(p.parent for p in PLUGINS_DIR.glob("*/skills/*/SKILL.md"))
        self.assertGreater(len(skill_dirs), 0)

        failures: list[str] = []
        for skill_dir in skill_dirs:
            errors = validate(skill_dir)
            if errors:
                rel = skill_dir.relative_to(REPO_ROOT)
                failures.append(f"{rel}: {'; '.join(errors)}")

        self.assertEqual(failures, [], "\n".join(failures))


class TestWorkflowConfig(unittest.TestCase):
    """CI workflow must run recurring skills-ref validate checks."""

    def test_workflow_runs_official_skills_ref_validate(self) -> None:
        content = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("github.com/agentskills/agentskills.git#subdirectory=skills-ref", content)
        self.assertIn("skills-ref validate", content)
        self.assertIn("schedule:", content)


if __name__ == "__main__":
    unittest.main()
