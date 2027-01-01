from concurrent.futures import ThreadPoolExecutor

from PySide6.QtGui import QImage, QPainter, QFont
from PySide6.QtCore import Qt
from engine import inspect_image, dictionary


def check():
    image = QImage(640, 128, QImage.Format_RGB32)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.setFont(QFont("Arial", 32))
    painter.drawText(image.rect(), Qt.AlignCenter, "light")
    painter.end()
    with ThreadPoolExecutor(1) as pool:
        word, ipa, values = pool.submit(inspect_image, image, 320, 64).result()
        assert word.lower() == "light" and ipa and len(values) >= 2, (word, ipa, values)
        assert "свет" in values
        assert not pool.submit(inspect_image, image, 10, 10).result()[2]
        assert dictionary().lookup.cache_info().misses == 1
        dictionary().lookup("light")
        assert dictionary().lookup.cache_info().hits == 1


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    check()
    print("OK")
