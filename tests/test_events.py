from __future__ import annotations

import pytest

from pyflp._events import AsciiEvent, EventEnum, EventTree, U8Event, WORD
from pyflp.exceptions import EventIDOutOfRange, InvalidEventChunkSize
from pyflp.project import ProjectID


def test_event_enum_resolves_known_id():
    member = ProjectID.FLVersion
    assert EventEnum(member.value) is member
    assert EventEnum(member) is member


def test_event_enum_caches_unknown_id():
    member = EventEnum(0xAC)
    assert type(member) is EventEnum
    assert member.value == 0xAC
    assert EventEnum(0xAC) is member


@pytest.mark.parametrize("value", [-1, 256])
def test_event_enum_rejects_invalid_id(value):
    with pytest.raises(ValueError, match="not a valid EventEnum"):
        EventEnum(value)


def test_id_out_of_range():
    with pytest.raises(EventIDOutOfRange, match=str(tuple(range(0, WORD)))):
        U8Event(EventEnum(128), b"\x00")

    with pytest.raises(ValueError):
        AsciiEvent(EventEnum(0), b"1234-decode-me-baby")


def test_invalid_chunk_size():
    with pytest.raises(InvalidEventChunkSize, match="1"):
        U8Event(EventEnum(0), b"12")


def test_event_tree():
    root = EventTree()
    child = EventTree(root)
    assert child in root.children
    event = U8Event(EventEnum(0), b"\x01")
    child.append(event)
    assert root.first(EventEnum(0)) == event
    child.remove(EventEnum(0))
    assert not root
