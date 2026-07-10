"""Manifest entry shape + resolve/skip/fallback logic, with a stand-in DB session
so no real Postgres is needed. build_entries issues: (1) a files query, (2) a
to_regclass probe, and (3) a coords query only when locations exist. The fake
returns queued results in that order."""

import pytest

from app import config
from app.manifest import ManifestEntry, build_entries


def test_entry_instance_shape():
    e = ManifestEntry(file_id="f1", gcs_uri="gs://b/x.wav", lat=12.97, lon=77.59)
    assert e.to_instance() == {"gcs_uri": "gs://b/x.wav", "lat": 12.97, "lon": 77.59}


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class _FakeSession:
    """Returns queued results in call order."""

    def __init__(self, results):
        self._results = list(results)
        self._i = 0

    async def execute(self, _stmt):
        r = self._results[self._i]
        self._i += 1
        return r


@pytest.mark.asyncio
async def test_resolves_from_postgis_when_locations_present():
    db = _FakeSession(
        [
            _Result(rows=[("f1", "site-data/a/x.wav", "dep1")]),  # files
            _Result(scalar="public.locations"),  # to_regclass -> exists
            _Result(rows=[("dep1", 12.97, 77.59)]),  # coords
        ]
    )
    entries, skipped = await build_entries(db, ["f1"], "mrv-data-bucket")
    assert skipped == []
    assert entries[0].gcs_uri == "gs://mrv-data-bucket/site-data/a/x.wav"
    assert entries[0].lat == 12.97 and entries[0].lon == 77.59


@pytest.mark.asyncio
async def test_falls_back_to_default_when_no_locations_table():
    config.settings.default_lat = 1.5
    config.settings.default_lon = 2.5
    try:
        db = _FakeSession(
            [
                _Result(rows=[("f1", "site-data/a/x.wav", "dep1")]),  # files
                _Result(scalar=None),  # to_regclass -> no table
            ]
        )
        entries, skipped = await build_entries(db, ["f1"], "mrv-data-bucket")
        assert skipped == []
        assert entries[0].lat == 1.5 and entries[0].lon == 2.5
    finally:
        config.settings.default_lat = None
        config.settings.default_lon = None


@pytest.mark.asyncio
async def test_skips_when_no_location_and_no_default():
    db = _FakeSession(
        [
            _Result(rows=[("f1", "site-data/a/x.wav", "dep1")]),
            _Result(scalar=None),  # no locations table, default_lat/lon are None
        ]
    )
    entries, skipped = await build_entries(db, ["f1"], "mrv-data-bucket")
    assert entries == [] and skipped == ["f1"]


@pytest.mark.asyncio
async def test_empty_input():
    db = _FakeSession([])
    entries, skipped = await build_entries(db, [], "mrv-data-bucket")
    assert entries == [] and skipped == []
