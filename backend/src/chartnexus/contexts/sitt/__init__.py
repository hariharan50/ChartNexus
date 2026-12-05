"""SITT — Super Intelligence Trade Terminal.

A single-user pre-market, live and review terminal for NIFTY and SENSEX
(ADR 0003). Engines in ``domain`` are pure functions so the same code scores
the live session and backfilled history. SITT reads market data only: it never
places, reads or tracks orders or positions
(``tests/architecture/test_sitt_no_orders.py``).

Like every context it imports no other context. Its one edge outward is
``api/dependencies.py -> infrastructure/sitt/build_sitt.py``.
"""
