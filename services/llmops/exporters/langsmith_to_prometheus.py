from __future__ import annotations

"""Placeholder exporter for LangSmith aggregate metrics.

Production implementation should fetch run counts, failure counts, latency,
cost, and eval pass rates from LangSmith and expose them as Prometheus metrics.
"""


def main() -> None:
    print("# tripplanner_langsmith_runs_total 0")
    print("tripplanner_langsmith_runs_total 0")


if __name__ == "__main__":
    main()

