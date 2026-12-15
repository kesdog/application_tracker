"""Merge extended-record events without choosing winners by device clocks."""
from dataclasses import dataclass
from uuid import UUID

from app.sync.crypto import canonical

MAX_EVENTS = 10_000
MAX_PARENTS = 1_000


@dataclass
class ExtendedMerge:
    state: dict
    heads: list[str]
    reason: str | None
    variants: list[dict]
    ready: set[str]


def merge_extended(events):
    """Keep conflicting values for review; missing parents never get applied."""
    if not isinstance(events, list) or not events or len(events) > MAX_EVENTS:
        raise ValueError('Invalid extended sync event list')
    indexed = {}
    for event in events:
        if not isinstance(event, dict) or set(event) != {'event_id', 'entity_id', 'kind', 'parents', 'changes'}:
            raise ValueError('Invalid extended sync event')
        event_id, entity_id = str(UUID(event['event_id'])), str(UUID(event['entity_id']))
        parents, changes = event['parents'], event['changes']
        if (event_id != event['event_id'] or entity_id != event['entity_id'] or not isinstance(event['kind'], str)
                or not isinstance(parents, list) or len(parents) > MAX_PARENTS or not all(isinstance(parent, str) for parent in parents)
                or not isinstance(changes, dict) or not changes
                or not all(isinstance(field, str) and field for field in changes)):
            raise ValueError('Invalid extended sync event')
        if (len(set(parents)) != len(parents) or event_id in parents
                or any(str(UUID(parent)) != parent for parent in parents)):
            raise ValueError('Invalid extended sync parents')
        # Reject unserializable values and non-finite numbers before comparison.
        canonical(changes)
        if event_id in indexed and indexed[event_id] != event:
            raise ValueError('An extended event ID was reused')
        indexed[event_id] = event
    if len({(event['kind'], event['entity_id']) for event in indexed.values()}) != 1:
        raise ValueError('Extended events belong to different records')

    ancestors, pending = {}, set(indexed)
    while pending:
        ready = sorted(event_id for event_id in pending if set(indexed[event_id]['parents']) <= ancestors.keys())
        if not ready:
            break
        for event_id in ready:
            parents = set(indexed[event_id]['parents'])
            ancestors[event_id] = parents | set().union(*(ancestors[parent] for parent in parents))
            pending.remove(event_id)
    if not ancestors:
        return ExtendedMerge({}, [], 'missing_ancestors', [], set())

    consumed = set().union(*(set(indexed[event_id]['parents']) for event_id in ancestors))
    heads = sorted(set(ancestors) - consumed)
    fields = set().union(*(indexed[event_id]['changes'] for event_id in ancestors))

    def values(event_ids):
        state, conflict = {}, False
        for field in sorted(fields):
            writers = [event_id for event_id in event_ids if field in indexed[event_id]['changes']]
            maximal = [event_id for event_id in writers if not any(event_id in ancestors[other] for other in writers)]
            if maximal:
                candidates = [indexed[event_id]['changes'][field] for event_id in sorted(maximal)]
                state[field] = candidates[0]
                conflict |= any(value != candidates[0] for value in candidates[1:])
        return state, conflict

    state, conflicting = values(ancestors.keys())
    variants = [{'head': head, 'state': values(ancestors[head] | {head})[0]} for head in heads]
    # A delete concurrent with any different state always needs human review.
    deleted = [bool(variant['state'].get('deleted', False)) for variant in variants]
    reason = 'competing_values' if conflicting or (any(deleted) and not all(deleted)) else None
    if pending:
        reason = reason or 'missing_ancestors'
    return ExtendedMerge(state, heads, reason, variants, set(ancestors))
