import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from geosurf.geometry import prototype_ore_labels as labels


FONT = ImageFont.load_default(size=24)
WELL = dict(number="4271", top=(510,30), bottom=(503,466))
RECT = (15, 20, 1070, 765)
FIELDS = ("14.35","22.85","8.50","0.012","0.1035")


def _stamp(text):
    canvas = Image.new("L", (max(12, int(FONT.getlength(text))+12),45), 255)
    ImageDraw.Draw(canvas).text((4,3), text, font=FONT, fill=0)
    return np.asarray(canvas)


def _signature(img):
    mask = (img < 170).astype("float32")
    data = cv2.findNonZero(mask)
    if data is None:
        return np.zeros((24,80),"float32")
    x,y,w,h = cv2.boundingRect(data)
    return cv2.resize(mask[y:y+h, x:x+w], (80,24), interpolation=cv2.INTER_AREA)


def _numeric_ocr(monkeypatch, texts):
    # Printed test glyphs replace the optional native OCR engine, preserving
    # actual component segmentation, decimal positions, and ID/field matching.
    templates = {s:_signature(_stamp(s)) for s in texts}
    def read(crop, *, grayscale=False):
        actual = _signature(crop)
        errors = [(np.mean(np.abs(actual-shape)),s) for s,shape in templates.items()]
        error, text = min(errors)
        return text if error <= .20 else None
    monkeypatch.setattr(labels, "_read_number", read)


def _sheet(header="4271", fields=FIELDS, *, foot="62.7", row_y=554):
    page = Image.new("RGB",(1100,800),"white")
    draw = ImageDraw.Draw(page)
    for y, text in [(478,foot),(524,header),(row_y,"-".join(fields))]:
        if text:
            draw.text((503,y),text,font=FONT,fill="black",anchor="mt")
    return np.asarray(page)


def test_separate_printed_record_preserves_decimal_precision(monkeypatch):
    _numeric_ocr(monkeypatch, {"4271", *FIELDS, "62.7"})
    records = labels.read_ore_labels(_sheet(),RECT,WELL)
    assert len(records) == 1
    rec = records[0]
    assert rec["raw_text"] == "4271\n14.35-22.85-8.50-0.012-0.1035"
    assert rec["thickness_consistent"] and rec["grade_percent"] == .012 and rec["product"] == .1035
    assert (rec["top_depth_m"],rec["bottom_depth_m"],rec["thickness_m"]) == (14.35,22.85,8.5)
    x,y,r,b = rec["rect"]
    assert x < WELL["bottom"][0] < r and 521 <= y <= 526 and 569 <= b <= 578


def test_wrong_or_missing_repeated_id_and_incomplete_record_are_rejected(monkeypatch):
    _numeric_ocr(monkeypatch, {"4271", "4272", "62.7", *FIELDS})
    for image in (_sheet("4272"), _sheet(""), _sheet(fields=FIELDS[:-1]), _sheet("",())):
        assert labels.read_ore_labels(image,RECT,WELL) == []
    # The full number and values exist on the sheet, but the values fall outside this panel.
    assert labels.read_ore_labels(_sheet(),(15,20,1070,552),WELL) == []


def test_discrepant_printed_thickness_is_retained_and_flagged(monkeypatch):
    fields = (*FIELDS[:2],"6.50",*FIELDS[3:])
    _numeric_ocr(monkeypatch, {"4271", *fields})
    result = labels.read_ore_labels(_sheet(fields=fields),RECT,WELL)
    assert result and result[0]["thickness_m"] == 6.5
    assert result[0]["thickness_consistent"] is False


def test_decimal_point_must_correspond_to_visible_position(monkeypatch):
    monkeypatch.setattr(labels,"_read_number",lambda *a, **k:"1.435")
    crop = _stamp("14.35")
    x,y,w,h = cv2.boundingRect((crop < 170).astype("uint8"))
    assert labels._visible_number(crop[y:y+h,x:x+w]) is None


def test_one_disputed_digit_requires_separate_visual_confirmation(monkeypatch):
    stamp = _stamp("4271")
    x,y,w,h = cv2.boundingRect((stamp < 170).astype("uint8"))
    crop = stamp[y:y+h, x:x+w]
    def recognize(part, *, grayscale=False):
        if part.shape[1] > w/2:
            return "4271" if grayscale else "4211"
        return "7"
    monkeypatch.setattr(labels, "_read_number", recognize)
    assert labels._visible_number(crop) is None
    assert labels._visible_number(crop,individual_digits=True) == "4271"


def test_multiple_explicitly_identified_records(monkeypatch):
    _numeric_ocr(monkeypatch, {"4271", *FIELDS, "62.7"})
    img = Image.fromarray(_sheet())
    draw = ImageDraw.Draw(img)
    draw.text((503,612),"4271",font=FONT,fill="black",anchor="mt")
    draw.text((503,642),"-".join(FIELDS),font=FONT,fill="black",anchor="mt")
    records = labels.read_ore_labels(np.asarray(img),RECT,WELL)
    assert len(records) == 2 and records[0]["rect"][3] < records[1]["rect"][1]
