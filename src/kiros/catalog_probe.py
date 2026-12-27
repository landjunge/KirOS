"""Read-only RC101 diagnostic. Never supply this inventory to a task submission."""

from __future__ import annotations

from copy import deepcopy

from kiros import coordinator


def probe(inventory, path):
    """Diagnose stale unscoped inventory using the host's verified TollGate source."""
    result = deepcopy(inventory)
    for agent in result.get("agents", []):
        if not isinstance(agent, dict) or agent.get("kind") != "openrouter_api":
            continue
        catalog = agent.get("model_catalog")
        if not isinstance(catalog, dict) or catalog.get("status") != "stale":
            continue
        if catalog.get("selection_source") != "local_route_policy_fallback":
            continue
        try:
            # Optional RC101 adapter. Older hosts retain the original blocked state.
            from kirabridge.agent_manager.tollgate_catalog import _project_catalog
            from kirabridge.agent_manager.tollgate_gate import load_pinned_tollgate
            from kirabridge.discovery import _apply_tollgate_model_catalog

            config = coordinator.load_bridge_config(path)
            binding = config.agents[agent["id"]]
            if binding.openrouter_credential_routes is not None:
                continue
            ids = [row["id"] for row in agent["selectable_models"] if row.get("paid") is False]
            if not 1 <= len(ids) <= 20:
                continue
            load_pinned_tollgate(config.workflow_control)
            from tollgate.mcp_tools import mcp_call

            response = mcp_call(
                "keys_kiros_capabilities",
                {
                    "provider": "openrouter",
                    "need": ["text"],
                    "model_ids": ids,
                },
            )
            if response.get("ok") is not True:
                continue
            fresh = _project_catalog(response["result"], ids)
            if (
                fresh["status"] != "available"
                or fresh["sync"]["synced"] is not True
                or fresh["sync"]["stale_warning"] is not False
            ):
                continue
            candidate = deepcopy(agent)
            _apply_tollgate_model_catalog(candidate, fresh)
            candidate["selectable_models"] = [
                m
                for m in candidate["selectable_models"]
                if m["id"] in ids and coordinator._model_price(m) == ("0", "0")
            ]
            candidate["diagnostic_only"] = True
            agent.update(candidate)
        except Exception:
            # A missing pin, incompatible adapter or unavailable DB cannot grant access.
            continue
    return result
