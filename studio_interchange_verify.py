"""Local FCP7 XML round-trip comparison. Never opens referenced media."""
from collections import Counter
import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

MAX_BYTES = 8_000_000


def signature(xml):
    if not isinstance(xml, str) or len(xml.encode('utf-8')) > MAX_BYTES or '<!ENTITY' in xml.upper():
        raise ValueError('Invalid or oversized interchange XML')
    root = ET.fromstring(xml)
    sequences = root.findall('./sequence')
    if root.tag != 'xmeml' or len(sequences) != 1:
        raise ValueError('Expected one FCP7 sequence')
    seq = sequences[0]
    def rate(node):
        if node.findtext('rate/timebase') != '30' or node.findtext('rate/ntsc', '').upper() != 'FALSE':
            raise ValueError('Expected an exact 30 fps sequence and clip clock')
    rate(seq)
    total = int(seq.findtext('duration'))
    if not 1 <= total <= 2_592_000:
        raise ValueError('Invalid sequence duration')
    files = {}
    locations = {}
    for f in seq.findall('.//file'):
        ident, name = f.get('id'), f.findtext('name')
        url = f.findtext('pathurl')
        if url:
            name = unquote(urlsplit(url).path).replace('\\', '/').rsplit('/', 1)[-1]
        if ident and name:
            if ident in files and files[ident] != name:
                raise ValueError('Conflicting source file identities')
            files[ident] = name
            if url:
                locations.setdefault(name, set()).add(url)
    if any(len(v)>1 for v in locations.values()):
        raise ValueError('Ambiguous source basenames; uniquely name media before round-trip comparison')
    rows = []
    for kind in ('video', 'audio'):
        for track_index, track in enumerate(seq.findall('media/' + kind + '/track'), 1):
            for clip in track.findall('clipitem'):
                rate(clip)
                f = clip.find('file')
                if f is None or f.get('id') not in files:
                    raise ValueError('Unresolved source file identity')
                start, end, offset, out = (int(clip.findtext(k)) for k in ('start', 'end', 'in', 'out'))
                if not 0 <= start < end <= total or not 0 <= offset < out or end-start != out-offset:
                    raise ValueError('Invalid or retimed clip range')
                enabled = clip.findtext('enabled', 'TRUE').upper() == 'TRUE'
                track_enabled = track.findtext('enabled', 'TRUE').upper() == 'TRUE'
                source_track = int(clip.findtext('sourcetrack/trackindex', '1'))
                rows.append((kind, track_index, files[f.get('id')], start, end, offset, out, enabled, source_track, track_enabled))
                if len(rows) > 5000:
                    raise ValueError('Interchange clip budget exceeded')
    return total, Counter(rows)


def compare(expected, returned):
    a, before = signature(expected)
    b, after = signature(returned)
    return {'matches': a == b and before == after, 'expected_frames': a, 'returned_frames': b,
            'expected_clips': sum(before.values()), 'returned_clips': sum(after.values()),
            'missing': list((before-after).elements()), 'unexpected': list((after-before).elements()),
            'scope': '30 fps track order, source filenames, source track, clip/track enabled state and exact edit ranges; not source content identity, effects, color, audio mix or actual NLE import proof.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('original', type=Path)
    p.add_argument('returned', type=Path)
    a = p.parse_args()
    def read(path):
        if path.stat().st_size > MAX_BYTES:
            raise ValueError('Oversized interchange XML')
        return path.read_text(encoding='utf-8-sig')
    report = compare(read(a.original), read(a.returned))
    print(json.dumps(report, indent=2))
    return 0 if report['matches'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
