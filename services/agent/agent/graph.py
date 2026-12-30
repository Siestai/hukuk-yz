"""The graph: a fixed sequence of six nodes; `clarify` may stop once more for a follow-up, and
`gap_read` may run once between `holding_map` and `draft` (task 39).
The code decides the order, the sources and the checks; the models make small typed decisions
inside the nodes. Postgres holds the state of a thread (the `agent` schema), so that the
clarification can wait for the user."""

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agent.nodes import Deps, State, after_gap_read, after_holding_map, make_nodes

GAP_READ = "gap_read"
ORDER = ["intake", "clarify", "plan", "retrieve", "holding_map", "draft"]


def build_graph(
    deps: Deps, checkpointer: BaseCheckpointSaver[Any]
) -> CompiledStateGraph[State, None, State, State]:
    builder = StateGraph(State)
    nodes = make_nodes(deps)
    for name in [*ORDER, GAP_READ]:
        builder.add_node(name, nodes[name])
    builder.add_edge(START, ORDER[0])
    for before, after in zip(ORDER, ORDER[1:], strict=False):
        if before not in ("clarify", "holding_map"):
            builder.add_edge(before, after)
    # A follow-up clarification (an answer opened a branch) stops at `clarify` once more.
    builder.add_conditional_edges(
        "clarify", lambda state: "clarify" if state.get("clarification") else "plan"
    )
    # Task 39: one extra read for the provision a row was left unknown for; the holding map then
    # runs once more over the sources together. The state's `gap_read` makes it once only.
    builder.add_conditional_edges("holding_map", after_holding_map, ["gap_read", "draft"])
    builder.add_conditional_edges(GAP_READ, after_gap_read, ["holding_map", "draft"])
    builder.add_edge(ORDER[-1], END)
    return builder.compile(checkpointer=checkpointer)
