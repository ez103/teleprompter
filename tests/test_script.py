import pytest
from docx import Document

from prompter.script import Script, load_text, spoken_words


@pytest.mark.parametrize(
    "word, spoken",
    [
        ("Hello,", "hello"),
        ("don\u2019t", "don't"),
        ("hands-free", "hands free"),
        ("20%", "twenty percent"),
        ("$1,500", "one thousand five hundred dollars"),
        ("3.5", "three point five"),
        ("2024", "twenty twenty four"),
        ("1999", "nineteen ninety nine"),
        ("2005", "two thousand five"),
        ("21st", "twenty first"),
        ("1990s", "nineteen ninety"),
        ("R&D", "r and d"),
        ("\u2014", ""),
    ],
)
def test_words_are_normalised_to_how_they_are_said(word, spoken):
    assert " ".join(spoken_words(word)) == spoken


def test_positions_map_between_spoken_and_displayed_words():
    script = Script.parse("Up 20% \u2014 wow\n\nEnd")
    assert script.paragraphs == [["Up", "20%", "\u2014", "wow"], ["End"]]
    assert script.spoken == ["up", "twenty", "percent", "wow", "end"]
    assert [script.displayed_index(i) for i in range(6)] == [0, 1, 1, 3, 4, 5]
    assert [script.spoken_index(i) for i in range(6)] == [0, 1, 3, 3, 4, 5]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_text_files_load_in_common_encodings(tmp_path, encoding):
    path = tmp_path / "script.txt"
    path.write_bytes("Caf\u00e9 time".encode(encoding))
    assert load_text(path) == "Caf\u00e9 time"


def test_docx_loads(tmp_path):
    document = Document()
    document.add_paragraph("First line.")
    document.add_paragraph("Second line.")
    document.save(str(tmp_path / "script.docx"))
    assert load_text(tmp_path / "script.docx") == "First line.\nSecond line."


def test_pdf_loads_with_wrapped_lines_joined(tmp_path, qt_app):
    text = b"BT /F 12 Tf 72 700 Td (This sentence wraps) Tj 0 -14 Td (onto a second line.) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>",
        b"<< /Length %d >> stream\n%s\nendstream" % (len(text), text),
    ]
    body = b"".join(b"%d 0 obj %s endobj\n" % (number, content) for number, content in enumerate(objects, 1))
    path = tmp_path / "script.pdf"
    path.write_bytes(b"%PDF-1.4\n" + body + b"trailer << /Root 1 0 R >>\n%%EOF")
    assert Script.parse(load_text(path)).paragraphs == ["This sentence wraps onto a second line.".split()]
