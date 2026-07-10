"""Characterization tests for the ported parser — the same behaviour the online
path relies on. If these change, the batch and online outputs have diverged."""

from app.parsing import parse_predictions


def test_no_clips_key_omits_high_value():
    pred = {"source": {"url": "gs://b/x.wav", "lat": "1", "long": "2"}, "status": True, "data": []}
    out = parse_predictions([pred], "gs://b/20260524_154500.wav")
    assert out["predictions"][0]["status"] is True
    assert "high_value_clip_audios" not in out


def test_lon_is_mapped_to_long():
    pred = {"source": {"url": "gs://b/x.wav", "lat": "1", "lon": "2"}, "status": True, "data": []}
    out = parse_predictions([pred], "gs://b/x.wav")
    assert out["predictions"][0]["source"]["long"] == "2"


def test_clip_enriched_from_matching_detection():
    pred = {
        "source": {"url": "gs://b/x.wav"},
        "status": True,
        "data": [
            {"sequence": 1, "confidence": 0.8, "common_name": "Plain Prinia", "scientific_name": "Prinia inornata"}
        ],
        "clips": [{"seq": 1, "filePath": "gs://b/clips/1.wav"}],
    }
    out = parse_predictions([pred], "gs://b/20260524_154500.wav")
    clip = out["high_value_clip_audios"][0]
    assert clip["common_name"] == "Plain Prinia"
    assert clip["confidence"] == 0.8
    assert clip["url"] == "gs://b/clips/1.wav"  # filePath -> url fallback
    assert clip["date"] == "24-05-2026" and clip["time"] == "15:45:00"


def test_clip_without_confidence_is_skipped():
    pred = {
        "source": {"url": "gs://b/x.wav"},
        "status": True,
        "data": [{"sequence": 1}],
        "clips": [{"seq": 1}],
    }
    out = parse_predictions([pred], "gs://b/x.wav")
    assert out.get("high_value_clip_audios", []) == []
