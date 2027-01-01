from threading import Event
import json
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QImage
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

DATA = Path(__file__).resolve().parent / "data"


class ArgosModel:
    """Single-word inference from the Argos Translate package."""
    def __init__(self):
        import ctranslate2
        import sentencepiece
        self.tokenizer = sentencepiece.SentencePieceProcessor(
            model_proto=(DATA / "sentencepiece.model").read_bytes())
        self.model = ctranslate2.Translator(str(DATA / "model"), intra_threads=2)

    def translate(self, word):
        tokens = self.tokenizer.encode(word, out_type=str)
        result = self.model.translate_batch([tokens], beam_size=3, max_decoding_length=32)
        return self.tokenizer.decode(result[0].hypotheses[0]).strip()


class Dictionary:
    def __init__(self, translator=ArgosModel):
        self.words = json.loads((DATA / "words.json").read_text(encoding="utf8"))
        self.ipa = {}
        for line in (DATA / "ipa.txt").read_text(encoding="utf8").splitlines():
            key, _, value = line.partition("\t")
            self.ipa[key] = value.split(",")[0]
        self.translator = translator()

    @lru_cache(maxsize=2048)
    def lookup(self, word):
        meanings = self.words.get(word, [])
        first = self.translator.translate(word).rstrip(".")
        if re.search("[а-яё]", first, re.I):
            meanings = [first] + [m for m in meanings if m.lower() != first.lower()]
        return self.ipa.get(word, ""), meanings[:3]


def recognize(image, x, y):
    ocr = OcrEngine.try_create_from_language(Language("en-US"))
    if not ocr:
        raise RuntimeError("Нужен английский OCR")
    image = image.convertToFormat(QImage.Format_RGB32)
    writer = DataWriter()
    writer.write_bytes(bytes(image.constBits()))
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width(), image.height())
    done = Event()
    task = ocr.recognize_async(bitmap)
    task.completed = lambda *_: done.set()
    if not done.wait(5):
        task.cancel()
        raise TimeoutError("OCR")
    result = task.get_results()
    for line in result.lines:
        for item in line.words:
            r = item.bounding_rect
            if r.x <= x < r.x + r.width and r.y <= y < r.y + r.height:
                return re.sub(r"^[^a-zA-Z]+|[^a-zA-Z]+$", "", item.text)
    return ""


@lru_cache(maxsize=1)
def dictionary():
    return Dictionary()


def inspect_image(image, x, y):
    word = recognize(image, x, y)
    if not word:
        return "Наведите на слово", "", []
    ipa, meanings = dictionary().lookup(word.lower())
    return word, ipa, meanings or ["Нет перевода"]
