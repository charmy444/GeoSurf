import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pytest

from geosurf.geometry import prototype_report_hint as hint


FONT = ImageFont.load_default(size=30)
PHRASE = "Useful symbols see appendix"


def _line(words, n):
    page = Image.new("L",(650,76),255)
    draw = ImageDraw.Draw(page)
    draw.text((8,13),words,font=FONT,fill=0)
    x = round(8 + FONT.getlength(words) + 10)
    if n:
        draw.text((x,13),n,font=FONT,fill=0)
    return np.asarray(page), (4,8,x-5,57), (x-4,8,x+65,57)


def _template_digits(monkeypatch):
    known = {}
    for value in ("48","73","7"):
        page,_,(x,y,r,b) = _line(PHRASE,value)
        known[value] = hint._signature(hint._trim((page[y:b,x:r]<175).astype("uint8")),60,24)
    def read(crop, *, grayscale=False):
        actual = hint._signature(hint._trim((crop<175).astype("uint8")),60,24)
        scores = sorted((float((signature*actual).sum()), n) for n,signature in known.items())
        return scores[-1][1] if scores[-1][0] > .93 else None
    monkeypatch.setattr(hint,"_read_number",read)


def test_reference_phrase_and_separately_read_new_numbers(monkeypatch):
    _template_digits(monkeypatch)
    reference, phrase_rect, number_rect = _line(PHRASE, "48")
    page = np.full((390,1250),255,np.uint8)
    for x,y,k,n in [(160,70,1.42,"73"),(40,235,.90,"7")]:
        line = _line(PHRASE,n)[0]
        scaled = cv.resize(line,None,fx=k,fy=k,interpolation=cv.INTER_LINEAR)
        h,w = scaled.shape
        page[y:y+h,x:x+w] = scaled
    proposals = hint.find_appendix_hints(reference,page,phrase_rect,number_rect)
    assert [r["suggested_appendix"] for r in proposals] == [73,7]
    for (x,y), row in zip([(160,70),(40,235)], proposals):
        assert row["status"] == "needs_review"
        l,t,r,b = row["phrase_rect"]
        nl,nt,nr,nb = row["number_rect"]
        assert x <= l < r < nl < nr and y <= t < b and min(nb,b) > max(nt,t)
        assert len(row["word_scores"]) == 4


def test_incomplete_phrase_and_missing_or_illegible_number(monkeypatch):
    _template_digits(monkeypatch)
    reference, phrase_rect, number_rect = _line(PHRASE,"48")
    for words, number in [("Useful symbols see drawing","48"),(PHRASE,None),("Appendix","48"),(PHRASE,"???")]:
        page = _line(words,number)[0]
        assert hint.find_appendix_hints(reference,page,phrase_rect,number_rect) == []


def test_reference_number_cannot_be_part_of_selected_phrase():
    reference, phrase_rect, number_rect = _line(PHRASE,"48")
    wrong = (phrase_rect[0],phrase_rect[1],number_rect[2],phrase_rect[3])
    with pytest.raises(ValueError):
        hint.find_appendix_hints(reference,reference,wrong,number_rect)
