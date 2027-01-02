"""Select coverage jobs before tox installs the project dependencies."""

import sys


def collect_coverage(job: str, version: str, suffix: str) -> bool:
    # Core never publishes coverage. Specialised dependency jobs exercise
    # additional paths. Python 3.14+ can use sys.monitoring for branch coverage.
    return job == "validate" and (
        bool(suffix) or tuple(map(int, version.split("."))) >= (3, 14)
    )


if __name__ == "__main__":
    job, version, suffix = sys.argv[1:]
    print(f"enabled={str(collect_coverage(job, version, suffix)).lower()}")
