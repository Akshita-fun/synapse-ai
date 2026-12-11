from dataclasses import dataclass
from pathlib import Path

from git_files import Revision, committed_env, env_name
from inventory import Inventory, Item, path_order


ONE_MIB = 1024 * 1024

README_NAMES = (
    "readme.md",
    "readme",
    "readme.rst",
    "readme.txt",
    "readme.adoc",
    "readme.markdown",
)

TEST_FOLDER_NAMES = {
    "test",
    "tests",
    "testing",
}

TEST_FILE_PATTERNS = (
    "test_*.py",
    "*_test.py",
    "*.test.js",
    "*.spec.js",
    "*.test.ts",
    "*.spec.ts",
    "*.test.jsx",
    "*.spec.jsx",
    "*.test.tsx",
    "*.spec.tsx",
    "*_test.go",
    "*_test.rs",
    "*Test.java",
    "*Tests.java",
)

TEST_CONFIG_NAMES = {
    "pytest.ini",
    "tox.ini",
    "jest.config.js",
    "jest.config.ts",
    "vitest.config.js",
    "vitest.config.ts",
    "karma.conf.js",
    "playwright.config.js",
    "playwright.config.ts",
    "cypress.config.js",
    "cypress.config.ts",
}

@dataclass(frozen=True)
class RootChecks:
    readme: Path | None
    license: Path | None
    gitignore: Path | None

    @property
    def count(self):
        return sum(
            path is not None
            for path in (self.readme, self.license, self.gitignore)
        )


@dataclass(frozen=True)
class SizeChecks:
    candidates: int
    largest: int
    on_disk: int
    regular_count: int
    empty: list[Item]
    over_limit: list[Item]


@dataclass(frozen=True)
class EnvChecks:
    revision: Revision
    on_disk_only: list[Path]
    committed_only: list[Path]
    both: list[Path]


@dataclass(frozen=True)
class TestChecks:
    found: bool
    test_files: list[Path]
    test_folders: list[Path]
    test_configs: list[Path]
    evidence: list[str]


@dataclass(frozen=True)
class PriorityFinding:
    priority: str
    title: str
    evidence: str
    recommendation: str


@dataclass(frozen=True)
class ReviewNote:
    summary: str
    next_action: str
    total_findings: int


@dataclass(frozen=True)
class Findings:
    inventory: Inventory
    root_checks: RootChecks
    size_checks: SizeChecks
    env_checks: EnvChecks
    test_checks: TestChecks
    priorities: list[PriorityFinding]
    review_note: ReviewNote


def root_docs(files):
    root_files = {
        item.relative.name: item.relative
        for item in files
        if item.at_root
    }

    casefolded = {}

    for name, relative in root_files.items():
        casefolded.setdefault(name.casefold(), relative)

    readme = None

    for name in README_NAMES:
        if name in casefolded:
            readme = casefolded[name]
            break

    license_path = (
        root_files.get("LICENSE")
        or root_files.get("LICENSE.md")
        or casefolded.get("license")
        or casefolded.get("license.md")
    )

    gitignore = casefolded.get(".gitignore")

    return RootChecks(readme, license_path, gitignore)


def size_notes(entries, files):
    largest = max(
        (item.length for item in entries if not item.directory),
        default=0,
    )

    oversized = [
        item for item in entries
        if not item.directory and item.length > ONE_MIB
    ]

    oversized.sort(
        key=lambda entry: (
            -entry.length,
            path_order(entry.relative),
        )
    )

    empty = [
        item for item in files
        if item.length == 0
    ]

    return SizeChecks(
        candidates=sum(not item.directory for item in entries),
        largest=largest,
        on_disk=sum(item.length for item in files),
        regular_count=len(files),
        empty=empty,
        over_limit=oversized,
    )


def env_notes(root, files):
    revision = committed_env(root)

    present = {
        item.relative
        for item in files
        if env_name(item.relative)
    }

    committed = set(revision.env_paths)

    return EnvChecks(
        revision,
        sorted(present - committed, key=path_order),
        sorted(committed - present, key=path_order),
        sorted(committed & present, key=path_order),
    )


def detect_tests(files, entries):
    test_files = []
    test_folders = []
    test_configs = []

    for item in entries:
        if item.directory:
            if item.relative.name.casefold() in TEST_FOLDER_NAMES:
                test_folders.append(item.relative)

    for item in files:
        name = item.relative.name

        if name.casefold() in TEST_CONFIG_NAMES:
            test_configs.append(item.relative)

        if any(
            item.relative.match(pattern)
            for pattern in TEST_FILE_PATTERNS
        ):
            test_files.append(item.relative)

    test_files.sort(key=path_order)
    test_folders.sort(key=path_order)
    test_configs.sort(key=path_order)

    evidence = []

    if test_files:
        evidence.append(
            f"Found {len(test_files)} possible test file(s)."
        )

    if test_folders:
        evidence.append(
            f"Found {len(test_folders)} test folder(s)."
        )

    if test_configs:
        evidence.append(
            f"Found {len(test_configs)} test configuration file(s)."
        )

    return TestChecks(
        found=bool(test_files or test_folders or test_configs),
        test_files=test_files,
        test_folders=test_folders,
        test_configs=test_configs,
        evidence=evidence,
    )


def build_priorities(root_checks, size_checks, env_checks,
                     test_checks, inventory):

    findings = []

    def add(priority, title, evidence, recommendation):
        findings.append(
            PriorityFinding(
                priority,
                title,
                evidence,
                recommendation,
            )
        )

    # Environment-file findings

    if env_checks.both:
        add(
            "CRITICAL",
            "Environment files are committed to Git",
            f"Found {len(env_checks.both)} .env file(s) in both "
            "the current folder and Git HEAD.",
            "Ask the project owner to check whether these files "
            "contain secrets. If credentials were committed, "
            "rotate them and remove them from repository history.",
        )

    if env_checks.on_disk_only:
        add(
            "MEDIUM",
            "Untracked environment files detected",
            f"Found {len(env_checks.on_disk_only)} .env file(s) "
            "on disk but not in Git HEAD.",
            "Check whether these files contain local configuration "
            "or credentials and ensure they are properly ignored.",
        )

    if env_checks.committed_only:
        add(
            "MEDIUM",
            "Committed environment files are missing locally",
            f"Found {len(env_checks.committed_only)} .env path(s) "
            "in Git HEAD but not in the scanned folder.",
            "Ask the project owner whether these configuration "
            "files are expected to be available locally.",
        )

    # Documentation findings

    if root_checks.readme is None:
        add(
            "HIGH",
            "Root README is missing",
            "No recognized README file was found in the project root.",
            "Ask the project owner for setup instructions, "
            "dependencies and steps to run the project.",
        )

    if root_checks.license is None:
        add(
            "MEDIUM",
            "License file is missing",
            "No recognized LICENSE file was found in the root.",
            "Ask the project owner which license applies to the project.",
        )

    if root_checks.gitignore is None:
        add(
            "MEDIUM",
            "Git ignore file is missing",
            "No root .gitignore file was found.",
            "Check whether generated files, local configuration "
            "and development artifacts should be excluded from Git.",
        )

    # Test discovery findings

    if not test_checks.found:
        add(
            "HIGH",
            "No recognizable tests detected",
            "No recognized test files, test folders or supported "
            "test configuration files were found.",
            "Ask the project owner where the tests are located "
            "and how they are executed. This check does not prove "
            "that the project has no tests.",
        )
    else:
        add(
            "LOW",
            "Possible test structure detected",
            " ".join(test_checks.evidence),
            "Review the discovered test files and run the test "
            "suite to verify that the tests actually work.",
        )

    # File-size findings

    if size_checks.over_limit:
        add(
            "MEDIUM",
            "Large files require review",
            f"Found {len(size_checks.over_limit)} file(s) larger "
            "than 1 MiB.",
            "Check whether large files are required source assets, "
            "generated output or unnecessary repository content.",
        )

    if size_checks.empty:
        add(
            "LOW",
            "Empty files detected",
            f"Found {len(size_checks.empty)} empty file(s).",
            "Check whether these files are intentional placeholders "
            "or incomplete project files.",
        )

    # Incomplete scan findings

    if inventory.problems:
        add(
            "HIGH",
            "Repository scan was incomplete",
            f"Could not fully inspect {len(inventory.problems)} "
            "location(s).",
            "Check the reported paths and permissions, then "
            "run the scan again. Findings may be incomplete.",
        )

    if inventory.skipped_links:
        add(
            "LOW",
            "Symbolic links were skipped",
            f"Skipped {len(inventory.skipped_links)} symbolic link(s).",
            "Review linked content separately if it is important "
            "to the project.",
        )

    priority_order = {
        "CRITICAL": 0,
        "HIGH": 1,
        "MEDIUM": 2,
        "LOW": 3,
    }

    findings.sort(
        key=lambda finding: (
            priority_order[finding.priority],
            finding.title.casefold(),
        )
    )

    return findings


def build_review_note(priorities, inventory):
    if priorities:
        first = priorities[0]

        next_action = (
            f"{first.title}: {first.recommendation}"
        )
    else:
        next_action = (
            "No review findings were generated. "
            "Continue with manual source-code review."
        )

    if inventory.problems:
        status = "The repository scan was incomplete."
    else:
        status = "The repository scan completed."

    summary = (
        f"{status} "
        f"{len(priorities)} review finding(s) were generated."
    )

    return ReviewNote(
        summary=summary,
        next_action=next_action,
        total_findings=len(priorities),
    )


def review(inventory):
    files = inventory.files

    root_checks = root_docs(files)

    size_checks = size_notes(
        inventory.entries,
        files,
    )

    env_checks = env_notes(
        inventory.root,
        files,
    )

    test_checks = detect_tests(
        files,
        inventory.entries,
    )

    priorities = build_priorities(
        root_checks,
        size_checks,
        env_checks,
        test_checks,
        inventory,
    )

    review_note = build_review_note(
        priorities,
        inventory,
    )

    return Findings(
        inventory=inventory,
        root_checks=root_checks,
        size_checks=size_checks,
        env_checks=env_checks,
        test_checks=test_checks,
        priorities=priorities,
        review_note=review_note,
    )