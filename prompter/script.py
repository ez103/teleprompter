"""Load scripts and break them into displayed words and the words a speaker will say."""

import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from num2words import num2words

FILE_FILTER = "Scripts (*.txt *.md *.docx *.pdf)"
WORDS_PER_MINUTE = 150

_SPOKEN_SYMBOLS = {"%": " percent ", "&": " and ", "+": " plus ", "@": " at ", "=": " equals "}
_MONEY = re.compile(r"\$([\d,]*\.?\d+)")
_NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)(st|nd|rd|th|s)?(?![a-z])", re.I)


@dataclass(frozen=True)
class Script:
    """A script as shown (`paragraphs`) and as spoken (`spoken`).

    One displayed word can be several spoken ones ("20%" is "twenty percent"), so
    `owners[i]` gives the index of the displayed word that `spoken[i]` came from.
    """

    paragraphs: list[list[str]]
    spoken: list[str]
    owners: list[int]

    @classmethod
    def parse(cls, text: str) -> "Script":
        paragraphs = [line.split() for line in text.splitlines() if line.strip()]
        spoken, owners = [], []
        for index, word in enumerate(word for line in paragraphs for word in line):
            for key in spoken_words(word):
                spoken.append(key)
                owners.append(index)
        return cls(paragraphs, spoken, owners)

    @cached_property
    def word_count(self) -> int:
        return sum(map(len, self.paragraphs))

    @property
    def estimated_seconds(self) -> float:
        return len(self.spoken) / WORDS_PER_MINUTE * 60

    def displayed_index(self, position: int) -> int:
        """Index of the displayed word at a spoken position (word_count when finished)."""
        return self.owners[position] if position < len(self.owners) else self.word_count

    def spoken_index(self, displayed: int) -> int:
        """First spoken position at or after a displayed word."""
        return next((i for i, owner in enumerate(self.owners) if owner >= displayed), len(self.owners))


def load_text(path: str | Path) -> str:
    path = Path(path)
    match path.suffix.lower():
        case ".docx":
            from docx import Document

            return "\n".join(p.text for p in Document(str(path)).paragraphs)
        case ".pdf":
            return _load_pdf(path)
        case _:
            data = path.read_bytes()
            try:
                return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
            except UnicodeDecodeError:
                return data.decode("cp1252", errors="replace")


def _load_pdf(path: Path) -> str:
    from PySide6.QtPdf import QPdfDocument

    pdf = QPdfDocument()
    if pdf.load(str(path)) != QPdfDocument.Error.None_:
        raise ValueError("This PDF could not be opened. It may be damaged or password protected.")
    text = "\n".join(pdf.getAllText(page).text() for page in range(pdf.pageCount()))
    if not text.strip():
        raise ValueError("This PDF has no selectable text. It may be a scan.")
    # PDF lines are layout, not paragraphs: join those that don't end a sentence.
    return re.sub(r"(?<![.!?:\n])\r?\n(?=\S)", " ", text)


def spoken_words(word: str) -> list[str]:
    """Normalise a displayed word to the lowercase words someone would say."""
    text = word.lower().replace("\u2019", "'")
    text = _MONEY.sub(lambda m: f"{m[1]} dollars", text)
    text = _NUMBER.sub(_number_to_words, text)
    for symbol, name in _SPOKEN_SYMBOLS.items():
        text = text.replace(symbol, name)
    return [w for w in (part.strip("'") for part in re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)) if w]


def _number_to_words(match: re.Match) -> str:
    digits, suffix = match[1].replace(",", ""), match[2]
    value = float(digits) if "." in digits else int(digits)
    looks_like_year = re.fullmatch(r"\d{4}", match[1]) is not None
    if suffix and suffix != "s" and isinstance(value, int):
        words = num2words(value, to="ordinal")
    elif looks_like_year and 1100 <= value < 2000:
        words = num2words(value, to="year")
    elif looks_like_year and 2010 <= value < 2100:
        words = f"twenty {num2words(value - 2000)}"
    else:
        words = num2words(value)
    return f" {words.replace(' and ', ' ')} "
