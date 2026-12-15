from uuid import uuid4

import pytest

from app.sync.extended_merge import merge_extended


def event(entity_id, changes, parents=()):
    return {'event_id': str(uuid4()), 'entity_id': entity_id, 'kind': 'note', 'parents': list(parents), 'changes': changes}


def test_disjoint_concurrent_changes_merge_without_losing_either():
    entity_id = str(uuid4())
    base = event(entity_id, {'content': 'Old', 'created_by': 'Original'})
    left = event(entity_id, {'content': 'New'}, [base['event_id']])
    right = event(entity_id, {'created_by': 'Updated'}, [base['event_id']])
    result = merge_extended([right, base, left])
    assert result.reason is None
    assert result.state == {'content': 'New', 'created_by': 'Updated'}
    assert set(result.heads) == {left['event_id'], right['event_id']}


def test_competing_edits_and_delete_require_review():
    entity_id = str(uuid4())
    base = event(entity_id, {'content': 'Old', 'deleted': False})
    left = event(entity_id, {'content': 'Left'}, [base['event_id']])
    right = event(entity_id, {'content': 'Right'}, [base['event_id']])
    assert merge_extended([base, left, right]).reason == 'competing_values'
    deleted = event(entity_id, {'deleted': True}, [base['event_id']])
    assert merge_extended([base, left, deleted]).reason == 'competing_values'


def test_missing_parent_is_not_ready_and_reused_ids_are_rejected():
    entity_id = str(uuid4())
    child = event(entity_id, {'content': 'Later'}, [str(uuid4())])
    result = merge_extended([child])
    assert result.reason == 'missing_ancestors' and not result.ready
    first = event(entity_id, {'content': 'First'})
    duplicate = {**first, 'changes': {'content': 'Different'}}
    with pytest.raises(ValueError, match='reused'):
        merge_extended([first, duplicate])
