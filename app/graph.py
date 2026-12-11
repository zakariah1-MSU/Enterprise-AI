"""LangGraph RAG pipeline: input guardrail -> retrieve -> generate (or no evidence) -> output guardrail.

Flow:
    START -> guardrail -> retrieve_vdb -+-> generate -> validate -> END
                                        +-> no_evidence ----------> END
"""

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.aws import answer, embed
from app.config import get_settings
from app.guardrails import check_input, check_output
from app.observability import trace
from app.vector import search


class State(TypedDict, total=False):
    """Data passed between graph nodes. Each node returns the keys it updates."""

    question: str  # The user's current question
    principal: Any  # Who is asking (tenant, groups, subject), used for access control
    passages: list  # Retrieved Pinecone matches
    answer: str  # Final answer text
    sources: list  # Citation metadata shown to the user
    status: str  # 'answered' or 'no_evidence'
    history: list  # Prior conversation turns


@trace("guardrail")
def guardrail(s):
    """Run the input guardrail; raises an HTTP 400 if the question is blocked."""
    return {"question": check_input(s["question"])}


@trace("retrieve")
def retrieve_vdb(s):
    """Embed the question and fetch relevant passages the principal is allowed to read.

    For follow-up questions the previous user question is prepended, so short
    queries like "what about last year?" still retrieve the right context.
    """
    p = s["principal"]
    prior_questions = [m["content"] for m in s.get("history", []) if m["role"] == "user"]
    query = (prior_questions[-1] + "\nFollow-up: " + s["question"]) if prior_questions else s["question"]
    hits = search(p.tenant, embed(query), p.groups, p.subject)
    # Drop weak matches so the model is not given irrelevant evidence.
    hits = [h for h in hits if h["score"] >= get_settings().min_relevance_score]
    # Build numbered citations; numbering matches the [n] markers used in the prompt.
    sources = [
        {
            "index": i + 1,
            "document_id": h["metadata"].get("document_id", ""),
            "title": h["metadata"].get("title", ""),
            "page": h["metadata"].get("page", 1),
            "excerpt": h["metadata"].get("text", "")[:320],
        }
        for i, h in enumerate(hits)
    ]
    return {"passages": hits, "sources": sources}


def route(s):
    """Choose the next node: generate an answer if passages were found, otherwise no_evidence."""
    return "generate" if s["passages"] else "no_evidence"


@trace("no_evidence")
def no_evidence(s):
    """Return a fixed reply when no authorized document supports an answer (no LLM call)."""
    return {
        "answer": "I could not find supporting evidence in documents you are authorized to access.",
        "status": "no_evidence",
    }


@trace("generate")
def generate(s):
    """Format retrieved passages as numbered evidence and ask the LLM for a cited answer."""
    # Each passage becomes "[n] Title, page p: text" so the model can cite it as [n].
    evidence = "\n\n".join(
        f"[{i + 1}] {m.get('title', 'Document')}, page {m.get('page', 1)}: {m.get('text', '')}"
        for i, m in enumerate(h["metadata"] for h in s["passages"])
    )
    return {"answer": answer(s["question"], evidence, s.get("history", [])), "status": "answered"}


@trace("validate")
def validate(s):
    """Run the output guardrail, replacing the answer if it appears to leak secrets."""
    return {"answer": check_output(s["answer"])}


def make_graph():
    """Build and compile the RAG state graph."""
    g = StateGraph(State)
    # Register every node under its name.
    for name, fn in [
        ("guardrail", guardrail),
        ("retrieve_vdb", retrieve_vdb),
        ("no_evidence", no_evidence),
        ("generate", generate),
        ("validate", validate),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "guardrail")
    g.add_edge("guardrail", "retrieve_vdb")
    # Branch on whether retrieval found any evidence.
    g.add_conditional_edges("retrieve_vdb", route, {"generate": "generate", "no_evidence": "no_evidence"})
    g.add_edge("generate", "validate")
    g.add_edge("validate", END)
    g.add_edge("no_evidence", END)
    return g.compile()


# Compiled once at import time and reused for every request.
graph = make_graph()


@trace("chat")
def chat(principal, question, history=None):
    """Answer a question for ``principal`` by running the RAG graph.

    Returns a dict with ``answer``, ``sources`` (citations) and ``status``.
    """
    r = graph.invoke({"principal": principal, "question": question, "history": history or []})
    return {"answer": r["answer"], "sources": r.get("sources", []), "status": r.get("status", "answered")}
