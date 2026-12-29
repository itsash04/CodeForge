"""Tiny offline fallback for the small LangGraph API surface used by CodeForge tests.

The installed LangGraph implementation is used whenever available. This compatibility graph is
intentionally limited to single-process, deterministic node/edge execution and is not a replacement
for the full LangGraph package.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

START = "__start__"
END = "__end__"


class StateGraph:
    def __init__(self, _state_schema: Any) -> None:
        self.nodes: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
        self.edges: dict[str, str] = {}
        self.conditionals: dict[
            str, tuple[Callable[[dict[str, Any]], str], Mapping[str, str]]
        ] = {}

    def add_node(self, name: str, action: Callable) -> None:
        self.nodes[name] = action

    def add_edge(self, source: str, target: str) -> None:
        self.edges[source] = target

    def add_conditional_edges(self, source: str, condition: Callable, path_map: Mapping[str, str]) -> None:
        self.conditionals[source] = (condition, path_map)

    def compile(self) -> CompiledGraph:
        return CompiledGraph(self.nodes, self.edges, self.conditionals)


class CompiledGraph:
    def __init__(self, nodes: dict, edges: dict, conditionals: dict) -> None:
        self.nodes = nodes
        self.edges = edges
        self.conditionals = conditionals

    def invoke(self, initial_state: dict[str, Any]) -> dict[str, Any]:
        state = dict(initial_state)
        current = self.edges[START]
        visited = 0
        while current != END:
            visited += 1
            if visited > 128:
                raise RuntimeError("Workflow exceeded the offline graph safety limit.")
            update = self.nodes[current](state)
            if update:
                state.update(update)
            if current in self.conditionals:
                condition, path_map = self.conditionals[current]
                route = condition(state)
                current = path_map[route]
            else:
                current = self.edges[current]
        return state
