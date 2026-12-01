"""Tutorial exercise: a PostgreSQL checkpointer that uses the agent database.

Chat, stop the program (exit or Ctrl+C), start it again: thread 1 continues.
"""
import operator
import os
from typing import Annotated, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

DATABASE_URL = os.environ["AGENT_DATABASE_URL"]


class State(TypedDict):
    messages: Annotated[list, operator.add]   # the conversation. New messages are appended


def agent(state: State):
    said = [m["content"][0]["text"] for m in state["messages"] if m["role"] == "user"]
    reply = f"You sent {len(said)} messages in this conversation: {said}"
    return {"messages": [{"role": "assistant", "content": [{"text": reply}]}]}


builder = StateGraph(State)
builder.add_node(agent)
builder.add_edge(START, "agent")
builder.add_edge("agent", END)

with PostgresSaver.from_conn_string(DATABASE_URL) as checkpointer:
    checkpointer.setup()  # creates the checkpoint tables once; safe on every start
    graph = builder.compile(checkpointer=checkpointer)

    config = {"configurable": {"thread_id": "1"}}
    while (text := input("grower> ")) != "exit":
        result = graph.invoke({"messages": [{"role": "user", "content": [{"text": text}]}]}, config)
        print("agent>", result["messages"][-1]["content"][0]["text"])
