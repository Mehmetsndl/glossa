"""Glossa - oyunlardaki altyazı ve menüleri Türkçeye çeviren araç.

Üç yöntem içerir:
  1. Oyun içi çeviri (hook)  - Unity oyunları, BepInEx + XUnity.AutoTranslator üzerinden
  2. Dosya yaması           - Unreal .locres ve json/csv/po/txt dil dosyaları
  3. Ekran çevirisi (OCR)    - her oyunda çalışır, oyuna dokunmaz
"""

__version__ = "0.3.0"   # artırıp main'e gönderince GitHub Actions yeni sürümü yayınlar
