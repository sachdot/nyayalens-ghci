"""Automated failure discovery: bounded, exploratory metamorphic testing.

Findings are stored in dedicated tables and never enter official benchmarks.
"""

ENGINE_VERSION = "discovery-v1"
DISCLAIMER = (
    "Exploratory finding. Cases were chosen adaptively because earlier cases failed, "
    "so failure rates are not prevalence estimates and must not be cited as benchmark results."
)
