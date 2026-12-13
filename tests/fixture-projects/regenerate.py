"""Rebuild the XML fixtures in tests/fixtures from the sample projects next to this file.

Each sample project runs the same handful of cases (plain, parametrized, repeated,
skipped, failing, retried, nested) through one report producer. The reports are
copied into tests/fixtures/<producer>/ with host names and local paths scrubbed.

Usage:
    python tests/fixture-projects/regenerate.py [producer ...]

Producers: pytest, gradle-junit5, maven-junit5, gradle-testng, jest.
Needs on PATH (or in the env vars named): pytest with pytest-rerunfailures,
gradle ($GRADLE), mvn ($MVN), a JDK 17+ ($JAVA_HOME), and npm ($NPM).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / "fixtures"


def scrub(text: str, project: Path) -> str:
    # Surefire copies every JVM system property into the report: user name, paths, and so on.
    text = re.sub(r"<properties>.*?</properties>", "<properties/>", text, flags=re.DOTALL)
    text = re.sub(r'hostname="[^"]*"', 'hostname="localhost"', text)
    # Timestamps carry the local time zone; pin them.
    text = re.sub(r'timestamp="[^"]*"', 'timestamp="2026-01-01T00:00:00"', text)
    text = text.replace(str(project) + os.sep, "")
    text = text.replace(str(project), ".")
    text = text.replace(str(Path.home()), "~")
    return text


def copy_reports(sources: list[Path], dest: Path, project: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for source in sources:
        target = dest / source.name
        target.write_text(scrub(source.read_text(encoding="utf-8"), project), encoding="utf-8")
        print(f"  wrote {target.relative_to(HERE.parent.parent)}")


def run(cmd: list[str], cwd: Path) -> None:
    print(f"$ {' '.join(cmd)}  (in {cwd.name})")
    # The samples contain failing tests on purpose, so a non-zero exit is expected.
    subprocess.run(cmd, cwd=cwd, check=False)


def pytest_fixtures() -> None:
    project = HERE / "pytest"
    out = project / "build"
    out.mkdir(exist_ok=True)
    base = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    run(base + [f"--junitxml={out / 'junit.xml'}"], project)
    run(base + ["-o", "junit_family=xunit1", f"--junitxml={out / 'junit-xunit1.xml'}"], project)
    copy_reports([out / "junit.xml", out / "junit-xunit1.xml"], FIXTURES / "pytest", project)
    shutil.rmtree(out)


def gradle_fixtures(name: str) -> None:
    project = HERE / name
    run([os.environ.get("GRADLE", "gradle"), "--offline", "--no-daemon", "-q", "clean", "test"], project)
    results = project / "build" / "test-results" / "test"
    copy_reports(sorted(results.glob("TEST-*.xml")), FIXTURES / name, project)
    if name == "gradle-testng":
        native = project / "build" / "reports" / "tests" / "test" / "junitreports"
        copy_reports(sorted(native.glob("TEST-*.xml")), FIXTURES / "testng-junitreports", project)
    shutil.rmtree(project / "build")
    shutil.rmtree(project / ".gradle", ignore_errors=True)


def maven_fixtures() -> None:
    project = HERE / "maven-junit5"
    run([os.environ.get("MVN", "mvn"), "-o", "-q", "test"], project)
    results = project / "target" / "surefire-reports"
    copy_reports(sorted(results.glob("TEST-*.xml")), FIXTURES / "surefire-junit5", project)
    shutil.rmtree(project / "target")


def jest_fixtures() -> None:
    project = HERE / "jest"
    npm = shutil.which(os.environ.get("NPM", "npm")) or "npm"
    if not (project / "node_modules").is_dir():
        run([npm, "install", "--no-audit", "--no-fund"], project)
    run([npm, "test"], project)
    copy_reports([project / "build" / "junit.xml"], FIXTURES / "jest-junit", project)
    shutil.rmtree(project / "build")


PRODUCERS = {
    "pytest": pytest_fixtures,
    "gradle-junit5": lambda: gradle_fixtures("gradle-junit5"),
    "gradle-testng": lambda: gradle_fixtures("gradle-testng"),
    "maven-junit5": maven_fixtures,
    "jest": jest_fixtures,
}


def main(argv: list[str]) -> int:
    names = argv or list(PRODUCERS)
    unknown = [n for n in names if n not in PRODUCERS]
    if unknown:
        print(f"unknown producer(s): {', '.join(unknown)}; choose from {', '.join(PRODUCERS)}")
        return 2
    for name in names:
        PRODUCERS[name]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
