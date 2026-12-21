"""Standalone Tier 2 Web Dashboard for VoyageGate.

Communicates exclusively over HTTP/HTTPS with Tier 1 (`voyage_gate` on Vertex AI
Agent Runtime via `AGENT_RUNTIME_ID`, or an ADK API server via `LOCAL_AGENT_URL`),
with zero Python imports from `voyage_gate`.
"""
