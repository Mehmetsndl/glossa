"""Topluluk mağazası: paylaşılan çeviri paketlerini keşfet, kur, yayınla."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit,
                               QVBoxLayout, QWidget)

from ..community.pack import Pack
from ..community.registry import Listing, Registry, RegistryError, from_config, repo_name
from ..config import profile_dir, recent_games, slugify
from . import theme
from .widgets import CoverCard, FlowLayout, Hero, Rail, stat_block


def _num(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _btn(text: str, name: str | None, slot) -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(slot)
    return b


def _same_game(item: Listing, name: str, appid: str) -> bool:
    if item.appid and appid and item.appid == appid:
        return True
    a = re.sub(r"[^a-z0-9]", "", item.game.lower())
    b = re.sub(r"[^a-z0-9]", "", name.lower())
    return bool(a) and a == b


class StorePage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.items: list[Listing] = []
        self.featured: list[Listing] = []
        self.feat_i = 0
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        from .app import scroll
        self.body = QWidget()
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(36, 24, 36, 30)
        self.lay.setSpacing(26)
        root.addWidget(scroll(self.body))

        top = QHBoxLayout()
        top.addWidget(_label("Topluluk", "pageTitle"))
        top.addSpacing(18)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Oyun ara")
        self.search.textChanged.connect(lambda _: self._render())
        top.addWidget(self.search)
        top.addStretch(1)
        top.addWidget(_btn("Paket içe aktar", None, lambda: main.import_pack_file(None)))
        top.addWidget(_btn("Yenile", None, self.reload))
        self.lay.addLayout(top)

        self.hero = Hero(380)
        hc = self.hero.content
        hc.addStretch(1)
        self.h_eyebrow = _label("", "heroEyebrow")
        self.h_title = _label("", "heroTitle")
        self.h_sub = _label("", "heroSub", True)
        self.h_sub.setMaximumWidth(560)
        hc.addWidget(self.h_eyebrow)
        hc.addWidget(self.h_title)
        hc.addWidget(self.h_sub)
        hc.addSpacing(10)
        hb = QHBoxLayout()
        self.h_main = _btn("Kur", "white", self._hero_install)
        self.h_more = _btn("Ayrıntılar", "glass", self._hero_details)
        hb.addWidget(self.h_main)
        hb.addWidget(self.h_more)
        hb.addStretch(1)
        hc.addLayout(hb)
        self.lay.addWidget(self.hero)
        self.rails = QVBoxLayout()
        self.rails.setSpacing(30)
        self.lay.addLayout(self.rails)
        self.lay.addStretch(1)
        self.timer = QTimer(self, interval=7000, timeout=self._next_feature)
        self.loaded = False

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.reload()
        self.timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    # ---------------------------------------------------------------- veri
    def reload(self) -> None:
        repo = repo_name(self.main.cfg)
        if not repo:
            self.items = []
            self._render()
            return
        try:
            reg = from_config(self.main.cfg)
        except RegistryError:
            return
        self.items = reg.cached_index()
        self._render()
        t = self.main.run(lambda task: reg.index())
        t.done.connect(self._loaded)
        t.failed.connect(lambda e: self.main.toast(f"Topluluk listesi alınamadı: {e}"))

    def _loaded(self, items) -> None:
        self.items = items
        self._render()

    # ---------------------------------------------------------------- görünüm
    def _clear_rails(self):
        from .app import clear_layout
        clear_layout(self.rails)

    def _card(self, it: Listing) -> CoverCard:
        badge = "ELLE DÜZELTİLMİŞ" if it.reviewed >= 50 else ""
        c = CoverCard(it.game, f"{_num(it.entries)} satır · {it.author or 'anonim'}", it.appid, badge, theme.GREEN)
        c.clicked.connect(lambda it=it: self.open(it))
        return c

    def _render(self) -> None:
        self._clear_rails()
        repo = repo_name(self.main.cfg)
        if not repo:
            self._onboarding()
            return
        q = self.search.text().strip().lower()
        if q:
            self.hero.hide()
            hits = [i for i in self.items if q in i.game.lower()]
            host = QWidget()
            flow = FlowLayout(host, 22)
            for it in hits:
                flow.addWidget(self._card(it))
            self.rails.addWidget(_label(f"“{self.search.text()}” için {len(hits)} paket", "railTitle"))
            self.rails.addWidget(host if hits else _label("Bu oyun için henüz paket yok. İlk paylaşan sen ol!", "muted"))
            return
        self.hero.show()
        if not self.items:
            self.featured = []
            self.hero.set_art("Topluluk", "")
            self.h_eyebrow.setText("TOPLULUK KÜTÜPHANESİ")
            self.h_title.setText("Henüz paket yok")
            self.h_sub.setText("Bir oyunu çevirdiysen Kütüphane'de oyun sayfasından “Toplulukta yayınla”ya bas. "
                               "Onaylanınca burada herkes görür.")
            self.h_main.hide()
            self.h_more.hide()
            return
        self.h_main.show()
        self.h_more.show()
        self.featured = sorted(self.items, key=lambda i: (i.reviewed, i.entries), reverse=True)[:5]
        self.feat_i = min(self.feat_i, len(self.featured) - 1)
        self._show_feature()

        mine = []
        from ..community.steam import find_appid
        lib = [(p.name, find_appid(p)) for p in recent_games()]
        for it in self.items:
            if any(_same_game(it, n, a) for n, a in lib):
                mine.append(it)
        if mine:
            self.rails.addWidget(Rail("Kütüphanendeki oyunlar için", [self._card(i) for i in mine]))
        newest = sorted(self.items, key=lambda i: i.created or "", reverse=True)[:20]
        self.rails.addWidget(Rail("Yeni eklenenler", [self._card(i) for i in newest]))
        big = sorted(self.items, key=lambda i: i.entries, reverse=True)[:20]
        self.rails.addWidget(Rail("En kapsamlı çeviriler", [self._card(i) for i in big]))
        rev = [i for i in self.items if i.reviewed > 0]
        if rev:
            self.rails.addWidget(Rail("Elle düzeltilmiş", [self._card(i) for i in
                                                            sorted(rev, key=lambda i: i.reviewed, reverse=True)[:20]],
                                      "insan eliyle kontrol edilmiş satırlar içerir"))

    def _onboarding(self) -> None:
        self.featured = []
        self.hero.show()
        self.hero.set_art("Topluluk kütüphanesi", "")
        self.h_eyebrow.setText("TOPLULUK")
        self.h_title.setText("Çevirileri birlikte biriktirelim")
        self.h_sub.setText("Bir oyunu bir kişi çevirsin, herkes kullansın. Topluluk kütüphanesini bağlamak için "
                           "Ayarlar > Topluluk bölümüne depo adını yaz. Arkadaşınla dosya olarak da paylaşabilirsin.")
        self.h_main.setText("Ayarlar'a git")
        self.h_main.show()
        self.h_more.hide()
        steps = QFrame()
        steps.setObjectName("card")
        v = QHBoxLayout(steps)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(40)
        for n, t, d in (("1", "Çevir", "Oyunu herhangi bir yöntemle çevir."),
                        ("2", "Paylaş", "Oyun sayfasında “Toplulukta yayınla” ya da dosya olarak dışa aktar."),
                        ("3", "Kur", "Başkaları paketi tek tıkla kurar; çeviri anında hazır, kota harcanmaz.")):
            w = QWidget()
            col = QVBoxLayout(w)
            col.setContentsMargins(0, 0, 0, 0)
            a = _label(n, "stat")
            a.setStyleSheet(f"color: {theme.ACCENT};")
            col.addWidget(a)
            col.addWidget(_label(t, "cardTitle"))
            col.addWidget(_label(d, "muted", True))
            v.addWidget(w, 1)
        self.rails.addWidget(steps)

    def _show_feature(self) -> None:
        if not self.featured:
            return
        it = self.featured[self.feat_i]
        self.hero.set_art(it.game, it.appid)
        self.hero.dots = (len(self.featured), self.feat_i)
        self.h_eyebrow.setText("ÖNE ÇIKAN ÇEVİRİ")
        self.h_title.setText(it.game)
        extra = f" · {_num(it.reviewed)} satır elle düzeltilmiş" if it.reviewed else ""
        self.h_sub.setText(f"{_num(it.entries)} satır Türkçe çeviri{extra}\n"
                           f"{it.author or 'anonim'} · {it.created or ''}" + (f" · {it.model}" if it.model else ""))
        self.h_main.setText("Kur")
        self.hero.update()

    def _next_feature(self) -> None:
        if len(self.featured) > 1 and not self.search.text():
            self.feat_i = (self.feat_i + 1) % len(self.featured)
            self._show_feature()

    def _hero_install(self) -> None:
        if not self.featured:
            self.main.go_settings()
            return
        self.install(self.featured[self.feat_i])

    def _hero_details(self) -> None:
        if self.featured:
            self.open(self.featured[self.feat_i])

    # ---------------------------------------------------------------- kurulum
    def open(self, it: Listing) -> None:
        dlg = PackDialog(self, it)
        if dlg.exec():
            self.install(it, dlg.target)

    def install(self, it: Listing, target: str | None = None) -> None:
        if target is None:
            target = guess_target(it)
            if target is None:
                dlg = PackDialog(self, it)
                if not dlg.exec():
                    return
                target = dlg.target
        reg: Registry = from_config(self.main.cfg)
        self.main.toast(f"{it.game} paketi indiriliyor…")
        t = self.main.run(lambda task: reg.download(it))
        t.done.connect(lambda pk: self._downloaded(pk, target))
        t.failed.connect(lambda e: self.main.error("Paket indirilemedi", e))

    def _downloaded(self, pk: Pack, target: str) -> None:
        self.main.install_pack(pk, target)


def guess_target(it: Listing) -> str | None:
    from ..community.steam import find_appid
    for p in recent_games():
        if _same_game(it, p.name, find_appid(p)):
            return p.name
    return None


class PackDialog(QDialog):
    def __init__(self, parent, it: Listing):
        super().__init__(parent)
        self.setWindowTitle(it.game)
        self.resize(720, 560)
        self.target = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 20)
        lay.setSpacing(16)
        hero = Hero(240, radius=0)
        hero.set_art(it.game, it.appid)
        hc = hero.content
        hc.addStretch(1)
        hc.addWidget(_label("TÜRKÇE ÇEVİRİ PAKETİ", "heroEyebrow"))
        hc.addWidget(_label(it.game, "heroTitle"))
        lay.addWidget(hero)
        body = QVBoxLayout()
        body.setContentsMargins(28, 0, 28, 0)
        body.setSpacing(14)
        stats = QHBoxLayout()
        stats.setSpacing(40)
        stats.addWidget(stat_block(_num(it.entries), "satır"))
        stats.addWidget(stat_block(_num(it.reviewed), "elle düzeltilmiş"))
        stats.addWidget(stat_block(it.author or "anonim", "paylaşan"))
        stats.addWidget(stat_block(it.created or "-", "tarih"))
        stats.addStretch(1)
        body.addLayout(stats)
        meta = []
        if it.model:
            meta.append(f"Çeviri: {it.model}")
        if it.engine and it.engine != "bilinmiyor":
            meta.append(f"Motor: {dict(unity='Unity', unreal='Unreal Engine').get(it.engine, it.engine)}")
        meta.append(f"Boyut: {max(1, it.size // 1024)} KB")
        body.addWidget(_label("  ·  ".join(meta), "muted"))
        if it.notes:
            body.addWidget(_label(it.notes, None, True))
        body.addWidget(_label("Hangi oyununa kurulsun?", "cardTitle"))
        self.combo = QComboBox()
        games = [p.name for p in recent_games()]
        guess = guess_target(it)
        for g in games:
            self.combo.addItem(g, g)
        self.combo.addItem(f"Yeni profil: {it.game}", it.game)
        if guess:
            self.combo.setCurrentIndex(games.index(guess))
        else:
            self.combo.setCurrentIndex(self.combo.count() - 1)
        body.addWidget(self.combo)
        body.addWidget(_label("Paket kurulunca bu oyunun ekran çevirisi, oyun içi çevirisi ve dosya yaması "
                              "önce bu çevirileri kullanır; sadece eksik satırlar yapay zekaya sorulur.", "small", True))
        body.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(_btn("Vazgeç", None, self.reject))
        row.addWidget(_btn("Kur", "primary", self._ok))
        body.addLayout(row)
        lay.addLayout(body)

    def _ok(self):
        self.target = self.combo.currentData()
        self.accept()


class PublishDialog(QDialog):
    def __init__(self, parent, pk: Pack, author: str):
        super().__init__(parent)
        self.setWindowTitle("Toplulukta yayınla")
        self.resize(560, 470)
        self.author, self.notes = author, ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.addWidget(_label(pk.game, "bigName"))
        stats = QHBoxLayout()
        stats.setSpacing(36)
        stats.addWidget(stat_block(_num(len(pk.entries)), "satır"))
        stats.addWidget(stat_block(_num(pk.reviewed), "elle düzeltilmiş"))
        stats.addWidget(stat_block(f"{max(1, len(pk.to_bytes()) // 1024)} KB", "paket"))
        stats.addStretch(1)
        lay.addLayout(stats)
        lay.addWidget(_label("Görünecek adın", "muted"))
        self.name = QLineEdit(author)
        self.name.setPlaceholderText("takma ad")
        lay.addWidget(self.name)
        lay.addWidget(_label("Not (isteğe bağlı)", "muted"))
        self.text = QTextEdit()
        self.text.setObjectName("notes")
        self.text.setPlaceholderText("Ör. Ana hikaye ve menüler tamam, yan görevlerde eksik olabilir. "
                                     "Oyun sürümü 1.2.")
        self.text.setFixedHeight(110)
        lay.addWidget(self.text)
        lay.addWidget(_label("Paket herkese açık bir GitHub deposuna çekme isteği olarak gönderilir. Pakette oyunun "
                             "orijinal metni yoktur; sadece parmak izi ve Türkçe çeviri bulunur.", "small", True))
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(_btn("Vazgeç", None, self.reject))
        row.addWidget(_btn("Yayınla", "primary", self._ok))
        lay.addLayout(row)

    def _ok(self):
        self.author = self.name.text().strip()[:40]
        self.notes = self.text.toPlainText().strip()[:600]
        self.accept()


__all__ = ["StorePage", "PackDialog", "PublishDialog", "slugify", "profile_dir"]
