"""Reads the outcome of a decision from its text, by rules alone (no model, no network)."""

from .outcome import KINDS, READER_VERSION, RESULTS, Outcome, read_french, read_outcome

__all__ = ["KINDS", "READER_VERSION", "RESULTS", "Outcome", "read_french", "read_outcome"]
