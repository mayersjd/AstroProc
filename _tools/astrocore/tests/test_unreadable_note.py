"""The warning that nothing was found also says which files couldn't be read (#1150)."""
from astrocore.lucky import captures


def test_no_unreadable_files_no_note():
    assert captures.unreadable_note({}) == ""
    assert captures.unreadable_note({"ignored": [{"file": "a.avi", "reason": "duplicate of a.ser"}]}) == ""


def test_the_first_reason_and_the_number():
    one = {"ignored": [{"file": "/data/astro/Jupiter/IMG_1.CR2", "reason": "unreadable: No module named 'rawpy'"}]}
    assert captures.unreadable_note(one) == ". one file could not be read: IMG_1.CR2: No module named 'rawpy'"
    two = {"ignored": one["ignored"] + [{"file": "b.avi", "reason": "duplicate of b.ser"},
                                        {"file": "IMG_2.CR2", "reason": "unreadable: x"}]}
    assert captures.unreadable_note(two) == ". 2 files could not be read; the first, IMG_1.CR2: No module named 'rawpy'"
