"""Phase 12 expanded scientific benchmark for NyayaLens.

This package is read-only with respect to the frozen dataset and the original
53-request pilot. It adds a deterministic development benchmark, a resumable
six-condition runner, statistical analysis, export helpers and a confirmation
protocol. No module starts Ollama or downloads a model.
"""

__all__ = ["dataset", "design", "runner", "stats", "analysis", "export"]
