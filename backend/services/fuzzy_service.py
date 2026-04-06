from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Any

from rapidfuzz import process, fuzz


@dataclass
class MatchResult:
    query: str
    matched_name: Optional[str]
    score: int
    is_auto: bool  # True = apply silently, no user action needed
    is_ambiguous: bool  # True = show user disambiguation UI
    is_new: bool  # True = no match; user must create in Tally first
    candidates: List[tuple] = field(default_factory=list)  # [(name, score), ...]


def match_name(
    query: str,
    choices: list[str],
    auto_threshold: int,
    show_threshold: int,
) -> MatchResult:
    results = process.extract(query, choices, scorer=fuzz.token_sort_ratio, limit=3)
    if not results:
        return MatchResult(query=query, matched_name=None, score=0, is_auto=False, is_ambiguous=False, is_new=True, candidates=[])

    top_name, top_score, _ = results[0]
    candidates = [(r[0], r[1]) for r in results]
    if top_score >= auto_threshold:
        return MatchResult(
            query=query,
            matched_name=top_name,
            score=int(top_score),
            is_auto=True,
            is_ambiguous=False,
            is_new=False,
            candidates=candidates,
        )
    if top_score >= show_threshold:
        return MatchResult(
            query=query,
            matched_name=top_name,
            score=int(top_score),
            is_auto=False,
            is_ambiguous=True,
            is_new=False,
            candidates=candidates,
        )
    return MatchResult(
        query=query,
        matched_name=None,
        score=int(top_score),
        is_auto=False,
        is_ambiguous=False,
        is_new=True,
        candidates=candidates,
    )


def match_result_to_dict(m: MatchResult) -> dict[str, Any]:
    return {
        "query": m.query,
        "matched_name": m.matched_name,
        "score": m.score,
        "is_auto": m.is_auto,
        "is_ambiguous": m.is_ambiguous,
        "is_new": m.is_new,
        "candidates": [[c[0], int(c[1])] for c in m.candidates],
    }


def resolve_bill(extracted: dict[str, Any], master: dict[str, Any], *, auto_threshold: int, show_threshold: int) -> dict[str, Any]:
    """
    Matches supplier and items against Tally master data.
    """
    supplier_match = match_name(
        query=str(extracted.get("supplier_name") or ""),
        choices=[l.get("name") for l in master.get("ledgers", []) if l.get("name")],
        auto_threshold=auto_threshold,
        show_threshold=show_threshold,
    )

    items: list[dict[str, Any]] = []
    resolved_any = False
    for it in extracted.get("items") or []:
        extracted_name = str(it.get("name") or "")
        item_match = match_name(
            query=extracted_name,
            choices=[s.get("name") for s in master.get("stock_items", []) if s.get("name")],
            auto_threshold=auto_threshold,
            show_threshold=show_threshold,
        )
        if item_match.is_ambiguous or item_match.is_new:
            resolved_any = True

        new_it = {"extracted_name": extracted_name, "match": match_result_to_dict(item_match)}
        # Preserve all extracted item fields for later editing/preview.
        new_it.update(it)
        items.append(new_it)

    needs_resolution = supplier_match.is_ambiguous or supplier_match.is_new or resolved_any

    return {
        "supplier": {"extracted": extracted.get("supplier_name"), "match": match_result_to_dict(supplier_match)},
        "items": items,
        "needs_resolution": needs_resolution,
    }

