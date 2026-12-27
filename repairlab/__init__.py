"""NyayaLens Repair Lab: failure -> mitigation -> controlled retest."""
from .mitigations import MITIGATIONS, apply_mitigation, preview_transformation

__all__ = ["MITIGATIONS", "apply_mitigation", "preview_transformation"]
