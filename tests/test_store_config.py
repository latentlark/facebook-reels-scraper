"""Store example must stay fast and cheap: captioned demo reels prefill on auto, 1024 MB default, Whisper gated by memory."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_prefill_is_captions_only_and_small():
    s = json.loads((ROOT / '.actor/input_schema.json').read_text())
    p = s['properties']
    assert p['transcriptMode']['prefill'] in ('native', 'auto')
    assert p['maxReelsPerPage']['prefill'] <= 20
    assert p['maxWhisperTranscripts']['default'] <= 50
    assert p['startUrls']['prefill']


def test_default_memory_right_sized():
    a = json.loads((ROOT / '.actor/actor.json').read_text())
    assert a['defaultMemoryMbytes'] == 1024


def test_whisper_memory_floor_documented():
    src = (ROOT / 'src/main.py').read_text()
    assert 'MIN_WHISPER_MB = 2048' in src
    readme = (ROOT / 'README.md').read_text()
    assert '4096 MB' in readme and 'skipped_memory' in readme and '\u2014' not in readme
