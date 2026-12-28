from __future__ import annotations

from typing import Iterable, List, Mapping

from .models import HistoricalPolicy, PolicyInput


def compare_with_history(
    policy: PolicyInput,
    summary: Mapping[str, Mapping[str, float]],
    historical_policies: Iterable[HistoricalPolicy],
) -> List[str]:
    """Compare proposed inputs and simulated means with each historical episode."""

    comparisons: List[str] = []

    for episode in historical_policies:
        inputs = ", ".join(
            f"{key} {100 * (getattr(policy, key) - getattr(episode.policy, key)):+.2f} pp"
            for key in ("tax_change", "subsidy_change", "transfer_change")
        )
        comparisons.append(f"'{episode.name}' inputs, proposed minus historical: {inputs}.")

        outcomes = ", ".join(
            f"{metric} {stats['mean']:.2%} vs {episode.outcomes[metric]:.2%}"
            for metric, stats in summary.items()
            if metric in episode.outcomes
        )
        comparisons.append(
            f"'{episode.name}' outcomes, simulated mean vs recorded: {outcomes}."
            if outcomes
            else f"'{episode.name}' has no recorded outcomes to compare."
        )

    return comparisons


def _context_diff(policy_meta: Mapping[str, str], hist_meta: Mapping[str, str]) -> List[str]:
    diffs = []
    for key in sorted(set(policy_meta) | set(hist_meta)):
        if policy_meta.get(key) != hist_meta.get(key):
            diffs.append(key)
    return diffs


def generate_context_warnings(
    policy: PolicyInput,
    historical_policies: Iterable[HistoricalPolicy],
    max_warnings: int = 3,
) -> List[str]:
    """Generate MEAL-style warnings about context transferability."""

    episodes = list(historical_policies)
    if not episodes:
        return ["No historical episodes supplied; context was not assessed."]

    warnings: List[str] = []

    for episode in episodes:
        diffs = _context_diff(policy.metadata, episode.metadata)
        if diffs:
            warnings.append(
                "Context differs from historical episode "
                f"'{episode.name}' on: {', '.join(diffs)}."
            )
        if len(warnings) >= max_warnings:
            break

    if not warnings:
        warnings.append("No material context differences detected in metadata.")

    return warnings
