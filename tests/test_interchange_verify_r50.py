import pytest
from studio_interchange_verify import compare

XML = '''<xmeml version="5"><sequence><duration>90</duration><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><media><video><track><clipitem><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><start>0</start><end>30</end><in>10</in><out>40</out><file id="f"><name>clip.mp4</name><pathurl>file://localhost/C:/media/clip.mp4</pathurl></file></clipitem><clipitem><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><start>30</start><end>60</end><in>40</in><out>70</out><file id="f"/></clipitem></track></video></media></sequence></xmeml>'''


def test_relink_and_ids_do_not_change_clock():
    report = compare(XML, XML.replace('C:/media/', 'D:/relinked/').replace('id="f"','id="another"'))
    assert report['matches'] and report['expected_clips'] == 2 and report['expected_frames'] == 90


def test_detect_source_and_edit_changes():
    for changed in (XML.replace('clip.mp4','other.mp4'), XML.replace('<in>40</in><out>70</out>', '<in>41</in><out>71</out>')):
        report = compare(XML, changed)
        assert not report['matches'] and report['missing'] and report['unexpected']


def test_reject_unverified_timing_and_entities():
    for invalid in (XML.replace('<timebase>30</timebase>', '<timebase>24</timebase>'), XML.replace('<out>70</out>', '<out>71</out>'), '<!ENTITY x "x">' + XML):
        with pytest.raises(ValueError):
            compare(XML, invalid)


def test_reject_ambiguous_relink_and_detect_disabled_track():
    ambiguous=XML.replace('<file id="f"/>','<file id="other"><name>clip.mp4</name><pathurl>file://localhost/D:/other/clip.mp4</pathurl></file>')
    with pytest.raises(ValueError,match='Ambiguous source'):
        compare(ambiguous,ambiguous)
    assert not compare(XML,XML.replace('<track>','<track><enabled>FALSE</enabled>'))['matches']
