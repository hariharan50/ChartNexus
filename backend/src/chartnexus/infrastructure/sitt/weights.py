"""Index weights for SITT from the catalog's hand-maintained table.

The catalog has NIFTY 50 only. SENSEX's heavyweights are the same large caps,
so SENSEX uses the NIFTY 50 table as an approximation (recorded in DECISIONS):
the ordering holds; the percentages run lower than SENSEX's own.
"""

from __future__ import annotations

from chartnexus.infrastructure.catalog.index_weights import weights_for


class CatalogIndexWeights:
    """Implements ``sitt.IndexWeights``."""

    def weights(self, underlying: str) -> dict[str, float]:  # noqa: ARG002
        return {symbol: float(weight) for symbol, weight in weights_for("NIFTY50").items()}
