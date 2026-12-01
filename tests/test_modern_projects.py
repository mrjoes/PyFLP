from __future__ import annotations

import pathlib
import struct
import warnings

import construct as c
import pytest

import pyflp
from pyflp._events import EventEnum, U32Event, UnknownDataEvent
from pyflp.arrangement import ArrangementID, ArrangementsID, PlaylistEvent, TrackID
from pyflp.channel import ChannelID, ChannelType, DisplayGroupID, Instrument
from pyflp.pattern import PatternID
from pyflp.plugin import PluginID, VST3State, VSTPlugin
from pyflp.project import FileFormat, ProjectID


def _framed(event_id: int, payload: bytes) -> bytes:
    return bytes((event_id,)) + c.VarInt.build(len(payload)) + payload


def _write_project(
    path: pathlib.Path,
    version: int | str,
    *events: bytes,
    channel_type: ChannelType = ChannelType.Sampler,
) -> bytes:
    if isinstance(version, int):
        version = f"{version}.0.0.1"
    channel = bytes((ChannelID.New, 1, 0, ChannelID.Type, channel_type))
    data = _framed(ProjectID.FLVersion, f"{version}\0".encode("ascii"))
    data += channel + b"".join(events)
    contents = (
        pyflp.FLP_HEADER.pack(b"FLhd", 6, FileFormat.Project, 1, 96)
        + b"FLdt"
        + len(data).to_bytes(4, "little")
        + data
    )
    path.write_bytes(contents)
    return contents


@pytest.mark.parametrize(
    "major,size,count", [(20, 32, 15), (21, 60, 8), (24, 80, 220), (25, 80, 220), (26, 88, 200)]
)
def test_playlist_record_layout(tmp_path: pathlib.Path, major: int, size: int, count: int):
    path = tmp_path / "playlist.flp"
    # 480 is divisible by both 32 and 60; 17600 is divisible by both 80 and 88.
    payload = b"".join(i.to_bytes(4, "little") + bytes([i]) * (size - 4) for i in range(count))
    original = _write_project(path, major, _framed(ArrangementID.Playlist, payload))

    project = pyflp.parse(path)
    playlist = project.events.first(ArrangementID.Playlist)
    assert isinstance(playlist, PlaylistEvent)
    assert [item["position"] for item in playlist] == list(range(count))
    pyflp.save(project, path)
    assert path.read_bytes() == original


@pytest.mark.parametrize("major", [24, 25, 26])
def test_event_ac_framing(tmp_path: pathlib.Path, major: int):
    path = tmp_path / "framing.flp"
    raw = bytes(range(130)) if major == 26 else b"\xff\x00\x01\x02"
    event = _framed(0xAC, raw) if major == 26 else b"\xac" + raw
    title = "After 0xAC\0".encode("utf-16-le")
    original = _write_project(path, major, event, _framed(ProjectID.Title, title))

    project = pyflp.parse(path)
    assert project.title == "After 0xAC"
    ac = project.events.first(EventEnum(0xAC))
    if major == 26:
        assert isinstance(ac, UnknownDataEvent)
        assert ac.value == raw
    else:
        assert isinstance(ac, U32Event)
        assert ac.value == int.from_bytes(raw, "little")
    assert ac.size == len(event)
    pyflp.save(project, path)
    assert path.read_bytes() == original


def test_tagged_event_ac_framing(tmp_path: pathlib.Path):
    path = tmp_path / "tagged.flp"
    tagged_word = b"\xac\x01\x01\x00"
    tagged_dword = b"\xac\x00\x01\x00\x00\x00"
    title = _framed(ProjectID.Title, "After tagged events\0".encode("utf-16-le"))
    record = bytearray(88)
    record[4:6] = (20480).to_bytes(2, "little")
    record[6:8] = b"\x01\x00"  # Channel 1.
    record[12:14] = (499).to_bytes(2, "little")
    original = _write_project(
        path,
        "26.1.7.5421",
        tagged_word,
        title,
        tagged_dword,
        bytes((ArrangementID.New, 0, 0)),
        _framed(ArrangementID.Playlist, bytes(record)),
        _framed(TrackID.Data, b"\x01\x00\x00\x00" + bytes(66)),
        bytes((ArrangementsID.Current, 0, 0)),
    )

    project = pyflp.parse(path)
    assert project.title == "After tagged events"
    tagged = list(project.events.get(EventEnum(0xAC)))
    assert [bytes(event) for event in tagged] == [tagged_word, tagged_dword]
    assert [event.size for event in tagged] == [4, 6]
    tracks = [track for arrangement in project.arrangements for track in arrangement.tracks]
    assert [len(track) for track in tracks] == [1]
    pyflp.save(project, path)
    assert path.read_bytes() == original


def test_track_height_round_trip(tmp_path: pathlib.Path):
    path = tmp_path / "track-height.flp"
    payload = bytes(13) + c.Float32l.build(0.9921875) + bytes(53)
    original = _write_project(
        path,
        26,
        bytes((ArrangementID.New, 0, 0)),
        _framed(TrackID.Data, payload),
        bytes((ArrangementsID.Current, 0, 0)),
    )

    project = pyflp.parse(path)
    track = next(next(iter(project.arrangements)).tracks)
    assert track.height == "99%"
    pyflp.save(project, path)
    assert path.read_bytes() == original

    track.height = "125%"
    pyflp.save(project, path)
    saved_track = next(next(iter(pyflp.parse(path).arrangements)).tracks)
    assert saved_track.height == "125%"


@pytest.mark.parametrize("iid", [0, 1])
def test_header_notes_do_not_belong_to_a_pattern(tmp_path: pathlib.Path, iid: int):
    path = tmp_path / "patterns.flp"
    _write_project(path, 26, _framed(PatternID.Notes, bytes(24)), bytes((PatternID.New, iid, 0)))

    patterns = pyflp.parse(path).patterns
    assert [pattern.iid for pattern in patterns[:]] == [iid]
    assert list(patterns[0].notes) == []


@pytest.mark.parametrize("index,name", [(None, None), (-1, None), (100, None), (0, "Named")])
def test_channel_group(tmp_path: pathlib.Path, index: int | None, name: str | None):
    path = tmp_path / "groups.flp"
    group = _framed(DisplayGroupID.Name, "Named\0".encode("utf-16-le"))
    if index is not None:
        group += bytes((ChannelID.GroupNum,)) + index.to_bytes(4, "little", signed=True)
    _write_project(path, 26, group)

    channels = pyflp.parse(path).channels
    assert channels[:][0].group.name == name


def test_undecodable_plugin_name_is_preserved(tmp_path: pathlib.Path, monkeypatch):
    path = tmp_path / "opaque.flp"
    raw_name = b"\xff"  # Not a valid UTF-16LE string.
    original = _write_project(
        path,
        26,
        _framed(PluginID.InternalName, "Fruity Balance\0".encode("utf-16-le")),
        _framed(PluginID.InternalName, raw_name),
        _framed(PluginID.Data, b"\x01\x02"),
    )

    def unexpected_lookup(name):
        pytest.fail(f"Unexpected plugin lookup for {name!r}")

    monkeypatch.setattr(pyflp, "get_event_by_internal_name", unexpected_lookup)
    project = pyflp.parse(path)
    assert [event.value for event in project.events.get(PluginID.InternalName)] == [
        "Fruity Balance",
        raw_name,
    ]
    assert isinstance(project.events.first(PluginID.Data), UnknownDataEvent)
    pyflp.save(project, path)
    assert path.read_bytes() == original


def _vst_record(record_id: int, data: bytes) -> bytes:
    return struct.pack("<IQ", record_id, len(data)) + data


def _write_vst_project(path: pathlib.Path, version: int, data: bytes) -> bytes:
    return _write_project(
        path,
        version,
        _framed(PluginID.InternalName, "Fruity Wrapper\0".encode("utf-16-le")),
        _framed(PluginID.Data, data),
        channel_type=ChannelType.Instrument,
    )


@pytest.mark.parametrize("controller", [b"editor state", b""])
def test_vst3_marker_12_round_trip(tmp_path: pathlib.Path, controller: bytes):
    path = tmp_path / "vst3.flp"
    state = struct.pack("<I", 1) + b"".join(
        _vst_record(record_id, data)
        for record_id, data in [(1, b"unknown"), (3, b"patch"), (999, b"opaque"), (4, controller)]
    )
    wrapper = (
        struct.pack("<I", 12)
        + _vst_record(52, bytes(range(16)))
        + _vst_record(999, b"unknown wrapper field")
        + _vst_record(53, state)
    )
    original = _write_vst_project(path, 26, wrapper)

    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        project = pyflp.parse(path)
    channel = next(iter(project.channels))
    assert isinstance(channel, Instrument)
    plugin = channel.plugin
    assert isinstance(plugin, VSTPlugin)
    assert plugin.state == state
    assert plugin.vst3_state == VST3State(b"patch", controller)
    pyflp.save(project, path)
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "records",
    [
        _vst_record(4, b"controller"),
        _vst_record(3, b"") + _vst_record(3, b"duplicate component"),
        _vst_record(3, b"patch") + _vst_record(4, b"") + _vst_record(4, b"duplicate"),
        _vst_record(3, b"patch") + _vst_record(4, b"truncated")[:-1],
        _vst_record(3, b"patch") + b"\x04",
    ],
)
def test_malformed_nested_vst3_state_remains_raw(tmp_path: pathlib.Path, records: bytes):
    path = tmp_path / "invalid-state.flp"
    state = struct.pack("<I", 1) + records
    wrapper = struct.pack("<I", 12) + _vst_record(52, bytes(16)) + _vst_record(53, state)
    original = _write_vst_project(path, 26, wrapper)
    project = pyflp.parse(path)
    channel = next(iter(project.channels))
    assert isinstance(channel, Instrument)
    plugin = channel.plugin
    assert isinstance(plugin, VSTPlugin)
    assert plugin.vst3_state is None
    assert plugin.state == state
    pyflp.save(project, path)
    assert path.read_bytes() == original


@pytest.mark.parametrize("version", [20, 26])
def test_truncated_vst_wrapper_remains_raw(tmp_path: pathlib.Path, version: int):
    path = tmp_path / "truncated-wrapper.flp"
    wrapper = struct.pack("<I", 12) + _vst_record(54, b"Test") + _vst_record(53, b"state")[:-1]
    original = _write_vst_project(path, version, wrapper)
    project = pyflp.parse(path)
    event = project.events.first(PluginID.Data)
    assert isinstance(event, UnknownDataEvent)
    assert event.value == wrapper
    pyflp.save(project, path)
    assert path.read_bytes() == original


def test_unknown_vst_marker_checks_all_four_bytes(tmp_path: pathlib.Path):
    path = tmp_path / "unknown-marker.flp"
    wrapper = struct.pack("<I", 0x10C) + _vst_record(54, b"Test")
    original = _write_vst_project(path, 26, wrapper)
    with pytest.warns(RuntimeWarning, match="Unknown marker 268"):
        project = pyflp.parse(path)
    pyflp.save(project, path)
    assert path.read_bytes() == original
