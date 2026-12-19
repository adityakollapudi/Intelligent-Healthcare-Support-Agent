"""In-process metrics in the Prometheus text exposition format (IHSA 2.0 Phase 6). No dependency.

Counters and histograms live in this process only: with several API processes or a separate worker each
has its own. Queue, document and audit figures are therefore read from the database at scrape time
(app.services.monitoring_service), which every process shares. Label values are route templates, enums and
tool names only, never user input."""

from __future__ import annotations

import math
import threading
from collections.abc import Iterable

_LOCK = threading.Lock()
DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(names: tuple[str, ...], values: tuple[str, ...], extra: str = "") -> str:
    parts = [f'{n}="{_escape(v)}"' for n, v in zip(names, values, strict=True)]
    if extra:
        parts.append(extra)
    return "{" + ",".join(parts) + "}" if parts else ""


def _fmt(value: float) -> str:
    if math.isinf(value):
        return "+Inf"
    return repr(float(value)) if not float(value).is_integer() else str(int(value))


class Counter:
    def __init__(self, name: str, help_text: str, labels: tuple[str, ...] = ()) -> None:
        self.name, self.help, self.label_names = name, help_text, labels
        self._values: dict[tuple[str, ...], float] = {}
        REGISTRY.append(self)

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        key = tuple(str(labels.get(n, "")) for n in self.label_names)
        with _LOCK:
            self._values[key] = self._values.get(key, 0.0) + amount

    def value(self, **labels: str) -> float:
        return self._values.get(tuple(str(labels.get(n, "")) for n in self.label_names), 0.0)

    def render(self) -> Iterable[str]:
        yield f"# HELP {self.name} {self.help}"
        yield f"# TYPE {self.name} counter"
        with _LOCK:
            items = sorted(self._values.items())
        for key, v in items:
            yield f"{self.name}{_labels(self.label_names, key)} {_fmt(v)}"


class Histogram:
    def __init__(self, name: str, help_text: str, labels: tuple[str, ...] = (),
                 buckets: tuple[float, ...] = DEFAULT_BUCKETS) -> None:
        self.name, self.help, self.label_names = name, help_text, labels
        self.buckets = tuple(sorted(buckets)) + (math.inf,)
        self._data: dict[tuple[str, ...], tuple[list[int], float, int]] = {}
        REGISTRY.append(self)

    def observe(self, value: float, **labels: str) -> None:
        key = tuple(str(labels.get(n, "")) for n in self.label_names)
        with _LOCK:
            counts, total, n = self._data.get(key, ([0] * len(self.buckets), 0.0, 0))
            for i, bound in enumerate(self.buckets):
                if value <= bound:
                    counts[i] += 1
            self._data[key] = (counts, total + value, n + 1)

    def snapshot(self, **labels: str) -> tuple[list[int], float, int]:
        key = tuple(str(labels.get(n, "")) for n in self.label_names)
        with _LOCK:
            counts, total, n = self._data.get(key, ([0] * len(self.buckets), 0.0, 0))
            return list(counts), total, n

    def keys(self) -> list[tuple[str, ...]]:
        with _LOCK:
            return list(self._data)

    def quantile(self, q: float, key: tuple[str, ...]) -> float | None:
        """Upper bucket bound containing quantile q (coarse, like Prometheus without interpolation)."""
        with _LOCK:
            data = self._data.get(key)
        if not data or data[2] == 0:
            return None
        counts, _, n = data
        for bound, c in zip(self.buckets, counts, strict=True):
            if c >= q * n:
                return bound
        return None

    def render(self) -> Iterable[str]:
        yield f"# HELP {self.name} {self.help}"
        yield f"# TYPE {self.name} histogram"
        with _LOCK:
            items = sorted((k, (list(c), t, n)) for k, (c, t, n) in self._data.items())
        for key, (counts, total, n) in items:
            for bound, c in zip(self.buckets, counts, strict=True):
                yield f"{self.name}_bucket{_labels(self.label_names, key, f'le=\"{_fmt(bound)}\"')} {c}"
            yield f"{self.name}_sum{_labels(self.label_names, key)} {_fmt(round(total, 6))}"
            yield f"{self.name}_count{_labels(self.label_names, key)} {n}"


def gauge_lines(name: str, help_text: str, samples: Iterable[tuple[dict[str, str], float]]) -> list[str]:
    lines = [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
    for labels, value in samples:
        names = tuple(labels)
        lines.append(f"{name}{_labels(names, tuple(labels[n] for n in names))} {_fmt(value)}")
    return lines


REGISTRY: list[Counter | Histogram] = []

HTTP_REQUESTS = Counter("ihsa_http_requests_total", "API requests by route template and status.",
                        ("method", "route", "status"))
HTTP_LATENCY = Histogram("ihsa_http_request_duration_seconds", "API request latency.", ("route",))
RAG_RETRIEVAL = Histogram("ihsa_rag_retrieval_seconds", "Retrieval time per question (rewrite, search, gate).")
RAG_GENERATION = Histogram("ihsa_rag_generation_seconds", "Answer generation time per question.")
CHAT_ANSWERS = Counter("ihsa_chat_answers_total", "Assistant answers by answer type and evidence status.",
                       ("answer_type", "evidence_status"))
ESCALATIONS = Counter("ihsa_escalations_total", "Answers that offered a hand-off to a person, by reason.", ("reason",))
TOOL_CALLS = Counter("ihsa_tool_executions_total", "Tool executions by tool and result.", ("tool", "result"))
ACCESS_DENIED = Counter("ihsa_access_denied_total", "Denied requests recorded in the audit log, by reason.",
                        ("reason",))
JOB_RUNS = Counter("ihsa_background_job_attempts_total", "Background job attempts by kind and outcome.",
                   ("kind", "outcome"))
JOB_DURATION = Histogram("ihsa_background_job_duration_seconds", "Background job attempt duration.", ("kind",))
UPLOAD_SCANS = Counter("ihsa_upload_scans_total", "Upload malware scans by result.", ("result",))


def render(extra_lines: Iterable[str] = ()) -> str:
    lines: list[str] = []
    for metric in REGISTRY:
        lines.extend(metric.render())
    lines.extend(extra_lines)
    return "\n".join(lines) + "\n"
