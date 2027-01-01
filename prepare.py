"""Build-time downloads only."""
import json
import re
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path

cache = Path("build")
target = Path("data")
cache.mkdir(exist_ok=True)
target.mkdir(exist_ok=True)
for name, url in {
    "en_ru.zip": "https://argos-net.com/v1/translate-en_ru-1_9.argosmodel",
    "dict.zip": "https://download.wikdict.com/dictionaries/stardict/wikdict-en-ru.zip",
    "ipa.txt": "https://raw.githubusercontent.com/open-dict-data/ipa-dict/master/data/en_US.txt",
    "IPA-LICENSE.txt": "https://raw.githubusercontent.com/open-dict-data/ipa-dict/master/LICENSE",
}.items():
    file = cache / name
    if not file.exists():
        tmp = file.with_suffix(".part")
        subprocess.run(["curl.exe", "-fsSL", "--retry", "2", url, "-o", tmp], check=True)
        tmp.replace(file)

with zipfile.ZipFile(cache / "en_ru.zip") as z:
    for name in ("README.md", "metadata.json", "sentencepiece.model", "model/model.bin",
                 "model/config.json", "model/shared_vocabulary.json"):
        dest = target / name
        dest.parent.mkdir(exist_ok=True)
        with z.open("translate-en_ru-1_9/" + name) as src, dest.open("wb") as out:
            shutil.copyfileobj(src, out)

shutil.copy(cache / "IPA-LICENSE.txt", target)
shutil.copy(cache / "ipa.txt", target)
with zipfile.ZipFile(cache / "dict.zip") as z:
    base = "wikdict-en-ru/stardict."
    (target / "WikDict.txt").write_bytes(z.read(base + "ifo"))
    index = z.read(base + "idx")
    entries = z.read(base + "dict")

words = {}
pos = 0
while pos < len(index):
    end = index.index(0, pos)
    word = index[pos:end].decode().lower()
    start, size = struct.unpack_from(">II", index, end + 1)
    pos = end + 9
    entry = entries[start:start + size].decode()
    for value in re.findall(r"<div>([^<>]*[а-яёА-ЯЁ][^<>]*)</div>", entry):
        value = value.replace("\u0301", "").strip()
        values = words.setdefault(word, [])
        if value not in values:
            values.append(value)

print(len(words), "dictionary entries")
(target / "words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf8")
