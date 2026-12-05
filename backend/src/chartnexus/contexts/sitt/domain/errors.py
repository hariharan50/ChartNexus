"""SITT domain errors."""

from __future__ import annotations


class SourceUnavailableError(Exception):
    """A data source could not answer. Collectors catch it and fail soft."""
