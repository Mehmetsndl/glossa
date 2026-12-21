"""Glossa ana penceresi."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFontComboBox,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QRadioButton, QScrollArea, QSlider, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..detect import ENGINE_NAMES
from ..config import (APP_DIR, CONFIG_PATH, RES_DIR, ConfigError, forget_game, load_config, profile_dir, recent_games,
                      remember_game, set_config_value, slugify)
from . import theme
from .theme import AMBER, GREEN, MUTED, RED
from .store import PublishDialog
from .widgets import AddCard, CoverCard, FlowLayout, Hero, Toast, nav_icon, stat_block

# ------------------------------------------------------------------ yardımcılar


class Task(QObject):
    """Bir işi arka planda çalıştırır; sonucu ana iş parçacığına sinyalle döndürür."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)
    message = Signal(str)

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.cancelled = False

    def start(self) -> "Task":
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def _run(self):
        try:
            self.done.emit(self.fn(self, *self.args))
        except Exception as e:  # noqa: BLE001
            self.message.emit(traceback.format_exc())
            self.failed.emit(str(e) or type(e).__name__)


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def button(text: str, name: str | None = None, slot=None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def card(title: str | None = None, sub: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(8)
    if title:
        lay.addWidget(label(title, "cardTitle"))
    if sub:
        lay.addWidget(label(sub, "muted", wrap=True))
    return f, lay


def pill(text: str, color: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("pill")
    lb.setStyleSheet(f"color: {color};")
    return lb


def chip(title: str, value: str, color: str | None = None) -> QFrame:
    f = QFrame()
    f.setObjectName("chip")
    lay = QHBoxLayout(f)
    lay.setContentsMargins(12, 7, 12, 7)
    lay.setSpacing(7)
    t = label(title.lower(), "small")
    v = label(value)
    v.setStyleSheet(f"color: {color};" if color else "")
    lay.addWidget(t)
    lay.addWidget(v)
    return f


def open_path(p: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception:  # noqa: BLE001
        pass


def scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(widget)
    sa.setFrameShape(QFrame.NoFrame)
    return sa


def page_header(title: str, sub: str) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 6)
    lay.setSpacing(2)
    lay.addWidget(label(title, "pageTitle"))
    lay.addWidget(label(sub, "pageSub", wrap=True))
    return w


def clear_layout(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().deleteLater()
        elif it.layout():
            clear_layout(it.layout())


# ------------------------------------------------------------------ yöntem kartı

class MethodCard(QFrame):
    def __init__(self, number: str, title: str, desc: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)
        head = QHBoxLayout()
        num = label(number, "mono")
        head.addWidget(num)
        head.addWidget(label(title, "cardTitle"))
        head.addStretch(1)
        self.pill_holder = QHBoxLayout()
        head.addLayout(self.pill_holder)
        lay.addLayout(head)
        self.desc = label(desc, "muted", wrap=True)
        lay.addWidget(self.desc)
        self.status = label("", "small", wrap=True)
        self.status.hide()
        lay.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.hide()
        lay.addWidget(self.progress)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        lay.addLayout(self.buttons)
        self.main_btn: QPushButton | None = None

    def add_main(self, b: QPushButton) -> QPushButton:
        self.main_btn = b
        self.buttons.addWidget(b)
        return b

    def set_state(self, state: str, reason: str = "") -> None:
        clear_layout(self.pill_holder)
        self.setProperty("recommended", state == "recommended")
        self.setProperty("locked", state == "locked")
        self.style().unpolish(self)
        self.style().polish(self)
        if state == "recommended":
            self.pill_holder.addWidget(pill("önerilen", theme.ACCENT))
        elif state == "locked":
            self.pill_holder.addWidget(pill("kapalı", RED))
        else:
            self.pill_holder.addWidget(pill("kullanılabilir", MUTED))
        if self.main_btn is not None:
            self.main_btn.setObjectName("primary" if state == "recommended" else "")
            self.main_btn.style().unpolish(self.main_btn)
            self.main_btn.style().polish(self.main_btn)
        if reason and state == "locked":
            self.set_status(reason, RED)
        elif state != "locked" and self.status.property("persist") is not True:
            self.status.hide()

    def set_status(self, text: str, color: str | None = None, persist: bool = False) -> None:
        if getattr(self, "on_status", None):
            self.on_status(self, text, color)
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color};" if color else "")
        self.status.setProperty("persist", persist)
        self.status.setVisible(bool(text))


# ------------------------------------------------------------------ Oyunlar sayfası

class GamesPage(QWidget):
    """Kütüphane: kapak ızgarası. Bir oyuna tıklayınca afişli oyun sayfası açılır."""

    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        self.info = None
        self.current: Path | None = None
        self.stack = QStackedWidget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.stack)

        # --- kütüphane ızgarası
        grid_page = QWidget()
        g = QVBoxLayout(grid_page)
        g.setContentsMargins(36, 28, 36, 24)
        g.setSpacing(20)
        top = QHBoxLayout()
        top.addWidget(page_header("Kütüphane", "Oyunlarını ekle; her oyun için en uygun çeviri yöntemi seçilir."), 1)
        top.addWidget(button("Açık oyunlardan seç", None, self.pick_running), 0, Qt.AlignTop)
        top.addWidget(button("Paket içe aktar", None, self.import_pack_any), 0, Qt.AlignTop)
        g.addLayout(top)
        self.grid_host = QWidget()
        self.grid = FlowLayout(self.grid_host, spacing=22)
        g.addWidget(scroll(self.grid_host), 1)
        self.stack.addWidget(grid_page)

        # --- oyun sayfası
        self.detail = QWidget()
        self.stack.addWidget(scroll(self.detail))
        self._build_detail()
        self.refresh()

    # ---------------------------------------------------------------- ızgara
    def refresh(self, select: Path | None = None) -> None:
        from ..community.pack import installed
        from ..community.steam import find_appid
        from ..modes import file_patch
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for p in recent_games():
            prof = profile_dir(p.name)
            badge, color = "", theme.ACCENT
            if file_patch.is_applied(prof):
                badge, color = "TÜRKÇE", theme.GREEN
            elif installed(prof):
                badge, color = "PAKET", theme.ACCENT
            appid = find_appid(p)
            low = str(p).lower()
            store = ("Steam" if "steamapps" in low else "Epic Games" if "epic games" in low
                     else "GOG" if "gog" in low else "Xbox" if "xboxgames" in low else "Yerel klasör")
            sub = {"TÜRKÇE": "Türkçe yama uygulandı", "PAKET": "Topluluk paketi kurulu"}.get(badge, store)
            c = CoverCard(p.name, sub, appid, badge, color,
                          menu=lambda pos, p=p: self._card_menu(p, pos))
            c.clicked.connect(lambda p=p: self.open_game(p))
            self.grid.addWidget(c)
        add = AddCard("Oyun ekle")
        add.clicked.connect(self.add_game)
        self.grid.addWidget(add)
        if select:
            self.open_game(select)

    def add_game(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Oyunun kurulu olduğu klasörü seç")
        if d:
            remember_game(Path(d))
            self.refresh(Path(d))

    def pick_running(self) -> None:
        from ..procs import list_game_windows
        wins = list_game_windows()
        if not wins:
            QMessageBox.information(self, "Açık oyun bulunamadı",
                                    "Şu an açık bir oyun penceresi bulunamadı. Oyunu açıp tekrar dene "
                                    "ya da “Oyun ekle” ile klasörü elle seç.")
            return
        dlg = RunningGamesDialog(self, wins)
        if dlg.exec() and dlg.chosen:
            remember_game(dlg.chosen.folder)
            self.refresh(dlg.chosen.folder)

    def _card_menu(self, p: Path, pos) -> None:
        m = QMenu(self)
        m.addAction("Aç", lambda: self.open_game(p))
        m.addAction("Klasörü aç", lambda: open_path(p))
        m.addSeparator()
        m.addAction("Kütüphaneden kaldır", lambda: (forget_game(p), self.refresh()))
        m.exec(pos)

    def show_grid(self) -> None:
        self.stack.setCurrentIndex(0)
        self.refresh()

    def open_game(self, path: Path) -> None:
        self.current = Path(path)
        self.stack.setCurrentIndex(1)
        from ..community.steam import find_appid
        self.hero.set_art(self.current.name, find_appid(self.current))
        self.name.setText(self.current.name)
        self.path.setText(str(self.current))
        clear_layout(self.chips)
        self.chips.addWidget(label("İnceleniyor...", "heroSub"))
        for c in (self.hook, self.patch, self.ocr, self.share):
            c.setEnabled(False)
        from ..detect import detect
        t = self.main.run(lambda task, p: detect(p), self.current)
        t.done.connect(lambda info, p=self.current: self._show(info) if p == self.current else None)
        t.failed.connect(lambda e: self.main.error("Oyun incelenemedi", e))

    # ---------------------------------------------------------------- oyun sayfası
    def _build_detail(self) -> None:
        lay = QVBoxLayout(self.detail)
        lay.setContentsMargins(36, 22, 36, 30)
        lay.setSpacing(18)
        back = button("‹  Kütüphane", "back", self.show_grid)
        lay.addWidget(back, 0, Qt.AlignLeft)
        self.hero = Hero(300)
        hc = self.hero.content
        hc.addStretch(1)
        self.name = label("", "heroTitle")
        self.path = label("", "heroSub")
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        hc.addWidget(self.name)
        hc.addWidget(self.path)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        row = QHBoxLayout()
        row.addLayout(self.chips)
        row.addStretch(1)
        row.addWidget(button("Klasörü aç", "glass", lambda: self.current and open_path(self.current)))
        hc.addSpacing(6)
        hc.addLayout(row)
        lay.addWidget(self.hero)

        # --- tek düğme: Glossa yöntemi kendisi seçer
        self.action = QFrame()
        self.action.setObjectName("actionCard")
        al = QHBoxLayout(self.action)
        al.setContentsMargins(26, 22, 22, 22)
        al.setSpacing(20)
        av = QVBoxLayout()
        av.setSpacing(4)
        self.act_eyebrow = label("", "heroEyebrow")
        self.act_title = label("", "actionTitle")
        self.act_desc = label("", "muted", wrap=True)
        self.act_status = label("", "small", wrap=True)
        self.act_status.hide()
        for w in (self.act_eyebrow, self.act_title, self.act_desc, self.act_status):
            av.addWidget(w)
        al.addLayout(av, 1)
        self.act_btn = button("Türkçeleştir", "bigPrimary", self.do_recommended)
        self.act_btn.setMinimumWidth(200)
        bv = QVBoxLayout()
        bv.setSpacing(8)
        bv.addStretch(1)
        bv.addWidget(self.act_btn)
        self.act_launch = button("Oyunu başlat", None, self.launch_game,
                                 "İmzalı dosyalı oyunlar Türkçe paketi ancak bu şekilde başlatılınca yükler "
                                 "(-fileopenlog). Steam oyunlarında Steam üzerinden açılır.")
        self.act_launch.hide()
        bv.addWidget(self.act_launch)
        bv.addStretch(1)
        al.addLayout(bv)
        lay.addWidget(self.action)

        self.more_btn = button("Diğer yöntemler  ▾", "link", self._toggle_more)
        lay.addWidget(self.more_btn, 0, Qt.AlignLeft)
        self.more = QWidget()
        ml = QVBoxLayout(self.more)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(12)
        self.online = QCheckBox("Bu oyunu çevrimiçi / çok oyunculu oynuyorum")
        self.online.toggled.connect(self._online_changed)
        ml.addWidget(self.online)

        self.hook = MethodCard("1", "Oyun içi çeviri",
                               "Yazılar ekrana gelmeden önce Türkçeleşir: menüler dahil her şey, gecikme yok. "
                               "Unity oyunlarında çalışır.")
        self.btn_hook = button("Kur ve başlat", "primary", self.toggle_hook)
        self.btn_hook_remove = button("Kaldır", "danger", self.remove_hook)
        self.hook.add_main(self.btn_hook)
        self.hook.buttons.addWidget(self.btn_hook_remove)
        self.hook.buttons.addStretch(1)

        self.patch = MethodCard("2", "Dosya yaması",
                                "Oyunun İngilizce dil dosyaları toplu çevrilir. Çeviriyi oynamadan önce "
                                "Excel'de düzeltebilirsin. Unreal, RPG Maker, Bethesda, Source ve dil dosyası açık oyunlar.")
        self.btn_patch = button("Çevir ve uygula", "primary", self.run_patch)
        self.btn_table = button("Tabloyu aç", None, self.open_table)
        self.btn_restore = button("Geri al", "danger", self.restore_patch)
        self.btn_stop = button("Durdur", None, self.stop_translation,
                               "Çeviri güvenle durur; tekrar başlatınca kaldığı yerden devam eder.")
        self.btn_stop.hide()
        self._job = None
        self._prepared = False
        self.patch.add_main(self.btn_patch)
        for b in (self.btn_stop, self.btn_table, self.btn_restore):
            self.patch.buttons.addWidget(b)
        self.patch.buttons.addStretch(1)

        self.ocr = MethodCard("3", "Ekran çevirisi",
                              "Ekrandaki yazıyı okur, çeviriyi aynı yere, aynı düzende çizer. Her oyunda "
                              "çalışır, oyuna dokunmaz. Online oyunlarda güvenli tek yöntem.")
        self.ocr.add_main(button("Ekran çevirisini aç", "primary", self.open_ocr))
        self.btn_prep = button("Oyun dosyalarından hazırla", None, self.prepare_known,
                               "Oyunun dil dosyalarını sadece OKUR (değiştirmez) ve önceden çevirir.\n"
                               "Ekran çevirisi bu hazır çevirileri kullanır: daha hızlı, bedava ve oyunun\n"
                               "kendi metniyle birebir. Anti-cheat'li oyunlarda da güvenle kullanılabilir.")
        self.ocr.buttons.addWidget(self.btn_prep)
        self.ocr.buttons.addStretch(1)
        for c in (self.hook, self.patch, self.ocr):
            ml.addWidget(c)
            c.on_status = self._mirror_status
        self.more.hide()
        lay.addWidget(self.more)

        # --- paylaşım
        lay.addWidget(label("Topluluk", "railTitle"))
        self.share = QFrame()
        self.share.setObjectName("card")
        sl = QVBoxLayout(self.share)
        sl.setContentsMargins(22, 18, 22, 18)
        sl.setSpacing(12)
        self.share_stats = QHBoxLayout()
        self.share_stats.setSpacing(36)
        sl.addLayout(self.share_stats)
        sl.addWidget(label("Çevirini paket olarak paylaş; başkaları bu oyunu çevirmek için zaman ve kota harcamasın. "
                           "Pakette oyunun orijinal metni bulunmaz, sadece parmak izi ve Türkçesi.", "muted", True))
        b = QHBoxLayout()
        b.addWidget(button("Toplulukta yayınla", "primary", self.publish))
        b.addWidget(button("Dosya olarak dışa aktar", None, self.export_pack))
        b.addWidget(button("Paket içe aktar", None, self.import_pack))
        b.addStretch(1)
        sl.addLayout(b)
        self.installed_box = QVBoxLayout()
        self.installed_box.setSpacing(6)
        sl.addLayout(self.installed_box)
        lay.addWidget(self.share)
        lay.addStretch(1)

    # ---------------------------------------------------------------- tek düğme
    def _toggle_more(self) -> None:
        on = not self.more.isVisible()
        self.more.setVisible(on)
        self.more_btn.setText("Diğer yöntemler  ▴" if on else "Diğer yöntemler  ▾")

    def _rec(self) -> str:
        m = self.modes()
        return self.info.recommended_mode() if not self.online.isChecked() else (
            "ocr" if m["dosya"] else "dosya")

    def _rec_card(self):
        return {"hook": self.hook, "dosya": self.patch, "ocr": self.ocr}[self._rec()]

    def _mirror_status(self, card, text: str, color) -> None:
        if self.info is None or card is not self._rec_card():
            return
        self.act_status.setText(text)
        self.act_status.setStyleSheet(f"color: {color};" if color else "")
        self.act_status.setVisible(bool(text))

    def _update_action(self) -> None:
        from ..modes import file_patch
        info = self.info
        if info is None:
            return
        rec = self._rec()
        eng = ENGINE_NAMES[info.engine]
        eng_txt = f"Bu bir {eng} oyunu. " if info.engine != "bilinmiyor" else ""
        if rec == "hook":
            title = "Oyunun içinde Türkçe"
            desc = eng_txt + {
                "unity": "Menüler, diyaloglar ve bütün yazılar ekrana gelmeden Türkçeleşir.",
                "renpy": "Diyaloglar, seçenekler ve menüler oyunun içinde Türkçeleşir.",
                "unreal": "Arayüz yazıları oyunun içinde Türkçeleşir.",
            }.get(info.engine, "") + " Glossa açıkken oyunu normal şekilde başlat."
            running = self.main.hook_running_for(info.game_dir)
            btn = "Durdur" if running else "Türkçeleştir"
        elif rec == "dosya":
            title = "Bütün oyun bir kez çevrilir"
            desc = eng_txt + {
                "unreal": "Oyunun dil dosyaları toplu çevrilir; sonra her açılışta Türkçe gelir.",
                "rpgmaker": "Bütün diyaloglar, seçenekler, eşyalar ve menüler toplu çevrilir.",
                "bethesda": "Diyaloglar, görevler, kitaplar, eşyalar ve menüler toplu çevrilir. Türkçe dosyalar "
                            "Data\\Strings klasörüne ayrıca konur; oyunun kendi arşivlerine dokunulmaz.",
                "source": "Oyunun menü ve arayüz yazıları toplu çevrilir.",
            }.get(info.engine, "Oyunun dil dosyaları toplu çevrilir; sonra her açılışta Türkçe gelir.")
            if info.anticheat:
                desc += " Oyun kapalıyken yapılır."
            applied = file_patch.is_applied(profile_dir(info.name))
            btn = "Yeniden çevir" if applied else "Türkçeleştir"
            if self._job is not None:
                btn = "Durdur"
        elif info.readable:
            title = "Menüler birebir Türkçeleşir"
            why = ("Oyunun dosyaları imzalı; oyun değiştirilmiş dosyayı yüklemez. " if info.pak_signed else
                   "Oyunun içine dokunulamıyor. " if (info.anticheat or self.online.isChecked()) else "")
            desc = (eng_txt + why + "Glossa oyunun bütün yazılarını oyuna dokunmadan okuyup önceden çevirir; "
                    "ekran çevirisi menüleri ve yazıları bu tablodan anında ve birebir Türkçeleştirir.")
            btn = "Ekran çevirisini aç" if self._prepared else "Türkçeleştir"
            if self._job is not None:
                btn = "Durdur"
        else:
            title = "Ekrandaki yazılar Türkçeleşir"
            desc = (eng_txt + "Bu oyunun içinden çeviri yapılamıyor. Glossa ekrandaki yazıyı okuyup Türkçesini "
                    "aynı yere yazar; oyuna dokunmaz, her oyunda çalışır.")
            btn = "Ekran çevirisini aç"
        if self.online.isChecked():
            desc += " Çevrimiçi oyun: oyunun içine eklenti kurulmaz."
        self.act_launch.setVisible(rec == "dosya" and file_patch.needs_launch_flag(info, profile_dir(info.name)))
        if self.act_launch.isVisible():
            desc += " Bu oyunun dosyaları imzalı: Türkçe gelmezse oyunu “Oyunu başlat” ile aç."
        self.act_eyebrow.setText("GLOSSA BU OYUN İÇİN BUNU SEÇTİ")
        self.act_title.setText(title)
        self.act_desc.setText(desc)
        self.act_btn.setText(btn)
        busy = (rec == "hook" and not self.btn_hook.isEnabled()) or (
            rec in ("dosya", "ocr") and self._job is None and not (
                self.btn_patch.isEnabled() if rec == "dosya" else self.btn_prep.isEnabled() or self._prepared
                or not info.readable))
        self.act_btn.setEnabled(not busy)
        card = self._rec_card()
        if card.status.isVisible():
            self.act_status.setText(card.status.text())
            self.act_status.setStyleSheet(card.status.styleSheet())
            self.act_status.show()
        else:
            self.act_status.hide()

    def launch_game(self) -> None:
        from ..procs import launch_game
        try:
            launch_game(self.info, ["-fileopenlog"], self.main.log)
        except Exception as e:  # noqa: BLE001
            self.main.error("Oyun başlatılamadı", str(e))

    def do_recommended(self) -> None:
        rec = self._rec()
        if rec == "hook":
            self.toggle_hook()
        elif rec == "dosya":
            if self._job is not None:
                self.stop_translation()
            else:
                self.run_patch()
        elif self._job is not None:
            self.stop_translation()
        elif self.info.readable and not self._prepared:
            self.prepare_known(open_after=True)
        else:
            self.open_ocr()
        self._update_action()

    def _refresh_share(self) -> None:
        from ..community.pack import collect, installed
        prof = profile_dir(self.info.name)
        entries, reviewed = collect(prof)
        packs = installed(prof)
        clear_layout(self.share_stats)
        self.share_stats.addWidget(stat_block(f"{len(entries):,}".replace(",", "."), "çevrilmiş satır"))
        self.share_stats.addWidget(stat_block(str(reviewed), "elle düzeltilmiş"))
        self.share_stats.addWidget(stat_block(str(len(packs)), "kurulu topluluk paketi"))
        self.share_stats.addStretch(1)
        clear_layout(self.installed_box)
        for m in packs:
            row = QHBoxLayout()
            row.addWidget(label(f"{m.get('author') or 'anonim'}  ·  {m.get('entries', 0):,} satır  ·  {m.get('created', '')}"
                                .replace(",", "."), None), 1)
            row.addWidget(button("Kaldır", "danger", lambda _=False, pid=m.get("id"): self._remove_pack(pid)))
            self.installed_box.addLayout(row)

    def _remove_pack(self, pid: str) -> None:
        from ..community.pack import uninstall
        uninstall(profile_dir(self.info.name), pid)
        self._refresh_share()
        self.main.toast("Paket kaldırıldı")

    def _pack_meta(self) -> dict:
        from ..community.steam import find_appid
        c = self.main.cfg
        model = "DeepL" if c["ceviri"]["motor"] == "deepl" else c["openai"].get("model", "")
        return {"appid": find_appid(self.info.root), "engine": self.info.engine, "model": model,
                "author": c.get("topluluk", {}).get("takma_ad", "")}

    def export_pack(self) -> None:
        from ..community.pack import PackError, build
        try:
            pk = build(profile_dir(self.info.name), self.info.name, **self._pack_meta())
        except PackError as e:
            return self.main.error("Dışa aktarılamadı", str(e))
        f, _ = QFileDialog.getSaveFileName(self, "Paketi kaydet", str(Path.home() / f"{self.info.name}.glossa"),
                                           "Glossa paketi (*.glossa)")
        if f:
            out = pk.save(Path(f))
            self.main.toast(f"Paket kaydedildi · {len(pk.entries):,} satır".replace(",", "."))
            self.main.log(f"Paket kaydedildi: {out}")

    def import_pack(self) -> None:
        self.main.import_pack_file(self.info.name)
        self._refresh_share()

    def import_pack_any(self) -> None:
        self.main.import_pack_file(None)
        self.refresh()

    def publish(self) -> None:
        from ..community.pack import PackError, build
        c = self.main.cfg.get("topluluk", {})
        try:
            pk = build(profile_dir(self.info.name), self.info.name, **self._pack_meta())
        except PackError as e:
            return self.main.error("Yayınlanamadı", str(e))
        dlg = PublishDialog(self, pk, c.get("takma_ad", ""))
        if not dlg.exec():
            return
        pk.game, pk.appid = dlg.game, dlg.appid
        pk.author, pk.notes = dlg.author or "anonim", dlg.notes
        if dlg.author != c.get("takma_ad", ""):
            self.main.save_value("topluluk", "takma_ad", dlg.author)
            self.main.cfg.setdefault("topluluk", {})["takma_ad"] = dlg.author
        from ..community.registry import from_config
        self.main.toast("Paket gönderiliyor…")
        t = self.main.run(lambda task: from_config(self.main.cfg).publish_any(pk, task.message.emit), key="yayin")
        t.done.connect(self._published)
        t.failed.connect(lambda e: self.main.error("Yayınlanamadı", e))

    def _published(self, url: str) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Gönderildi")
        box.setText("Paketin topluluk kütüphanesine gönderildi.\n\nKütüphane sahibi onayladığında herkesin "
                    "Mağaza sayfasında görünecek.")
        open_btn = box.addButton("Gönderiyi aç", QMessageBox.ActionRole)
        box.addButton("Tamam", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            webbrowser.open(url)

    def _game_settings_path(self) -> Path:
        return profile_dir(self.info.name) / "oyun.json"

    def _online_changed(self, on: bool) -> None:
        if not self.info:
            return
        self._game_settings_path().write_text(json.dumps({"cevrimici": on}), encoding="utf-8")
        self._apply_modes()

    def _show(self, info) -> None:
        self.info = info
        clear_layout(self.chips)
        eng = ENGINE_NAMES[info.engine]
        if info.engine == "unity" and info.unity_backend:
            eng += f" · {info.unity_backend.upper()}"
        self.chips.addWidget(chip("Motor", eng))
        if info.arch:
            self.chips.addWidget(chip("Mimari", info.arch))
        if info.anticheat:
            self.chips.addWidget(chip("Anti-cheat", ", ".join(sorted(set(info.anticheat))), AMBER))
        else:
            self.chips.addWidget(chip("Anti-cheat", "yok", GREEN))
        if info.text_files:
            self.chips.addWidget(chip("Dil dosyası", str(len(info.text_files))))
        try:
            online = json.loads(self._game_settings_path().read_text(encoding="utf-8")).get("cevrimici", False)
        except (OSError, ValueError):
            online = False
        self.online.blockSignals(True)
        self.online.setChecked(bool(online))
        self.online.setEnabled(True)
        self.online.blockSignals(False)
        for c in (self.hook, self.patch, self.ocr, self.share):
            c.setEnabled(True)
        self._check_prepared()
        self._apply_modes()
        if info.anticheat and not self.modes()["dosya"] and self.patch.status.property("persist") is not True:
            self.patch.set_status("Yama oyun kapalıyken uygulanır. Oyun açılmazsa ya da dosya doğrulaması "
                                  "isterse “Geri al”a bas.", MUTED)
        self._refresh_share()

    def modes(self) -> dict[str, str]:
        m = self.info.available_modes()
        if self.online.isChecked():
            m["hook"] = m["hook"] or "Çevrimiçi oyunda oyun içi çeviri kapalı; dosya yamasını kullan"
        return m

    def _apply_modes(self) -> None:
        from ..modes import file_patch
        m = self.modes()
        rec = self._rec()
        for key, c in (("hook", self.hook), ("dosya", self.patch), ("ocr", self.ocr)):
            c.set_state("recommended" if key == rec else ("locked" if m[key] else "available"), m[key])
        hook_running = self.main.hook_running_for(self.info.game_dir)
        from ..modes import live
        installed = live.is_installed(self.info)
        self.hook.desc.setText(live.describe(self.info))
        self.btn_hook.setEnabled(not m["hook"] or hook_running)
        self.btn_hook.setText("Durdur" if hook_running else ("Başlat" if installed else "Kur ve başlat"))
        self.btn_hook_remove.setVisible(installed and not hook_running)
        if hook_running:
            self.hook.set_status("Çeviri sunucusu çalışıyor.", GREEN, persist=True)
        QTimer.singleShot(0, self._update_action)
        prof = profile_dir(self.info.name)
        self.btn_patch.setEnabled(not m["dosya"] and not self.main.busy("yama"))
        self.btn_table.setVisible((prof / file_patch.TABLE_NAME).exists())
        self.btn_restore.setVisible(file_patch.is_applied(prof))
        self.btn_prep.setEnabled(not self.main.busy("yama"))

    # ---------------------------------------------------------------- 1. hook
    def _hook_ready(self, info, changed: bool) -> None:
        from ..procs import running_in
        self.main.hook_restart = bool(changed and running_in(info.root))
        self.main.start_hook(info)
        self._apply_modes()
        if self.main.hook_restart:
            QMessageBox.information(self, "Oyunu bir kez yeniden başlat",
                                    "Oyun içi çeviri ayarları güncellendi. Oyun açık olduğu için yeni ayarlar "
                                    "oyunu kapatıp açınca devreye girecek.\n\nBundan sonra Glossa'yı oyun açıkken "
                                    "başlatıp durdurabilirsin; yeniden açman gerekmez.")

    def toggle_hook(self) -> None:
        if self.main.hook_running_for(self.info.game_dir):
            self.main.stop_hook()
            self._apply_modes()
            return
        info = self.info
        self.btn_hook.setEnabled(False)
        from ..modes import live
        self.hook.set_status("Hazırlanıyor..." if live.is_installed(info) else
                             "Kuruluyor... (gerekli araçlar indiriliyor)", AMBER, persist=True)
        t = self.main.run(lambda task: live.install(info, self.main.cfg, task.message.emit))
        t.done.connect(lambda changed: self._hook_ready(info, changed))
        t.failed.connect(lambda e: self._hook_failed(e))

    def _hook_failed(self, err: str) -> None:
        self.hook.set_status(f"Kurulamadı: {err}", RED, persist=True)
        self._apply_modes()
        m = self.modes()
        nxt = "dosya" if not m["dosya"] else "ocr"
        name = {"dosya": "Dosya yaması", "ocr": "Ekran çevirisi"}[nxt]
        if QMessageBox.question(self, "Oyun içi çeviri kurulamadı",
                                f"{err}\n\n{name} denensin mi?") == QMessageBox.Yes:
            self.run_patch() if nxt == "dosya" else self.open_ocr()

    def remove_hook(self) -> None:
        from ..modes import live
        if QMessageBox.question(self, "Kaldır", "Oyun içi çeviri dosyaları oyundan kaldırılsın mı?") != QMessageBox.Yes:
            return
        live.uninstall(self.info, self.main.log)
        self.hook.set_status("Kaldırıldı. Oyun orijinal haline döndü.", MUTED, persist=True)
        self._apply_modes()

    # ---------------------------------------------------------------- 2. dosya yaması
    def run_patch(self) -> None:
        from ..modes import file_patch
        info, cfg = self.info, self.main.cfg
        prof = profile_dir(info.name)
        self.btn_patch.setEnabled(False)
        self.patch.set_status("Dil dosyaları aranıyor...", AMBER, persist=True)

        def extract(task):
            file_patch.extract(info, cfg, prof, task.message.emit)
            rows = file_patch.read_table(prof / file_patch.TABLE_NAME)
            todo = [r for r in rows if not r.get("ceviri")]
            return len(rows), len(todo), sum(len(r["orijinal"]) for r in todo)

        t = self.main.run(extract, key="yama")
        t.done.connect(lambda r: self._patch_extracted(*r))
        t.failed.connect(lambda e: self._patch_failed(e))

    def _patch_extracted(self, total: int, todo: int, chars: int) -> None:
        from ..modes import file_patch
        if todo:
            nice = f"{chars:,}".replace(",", ".")
            if QMessageBox.question(self, "Çeviri", f"{total} satır bulundu. {todo} satır çevrilecek "
                                                     f"(yaklaşık {nice} karakter).\n\nBaşlansın mı?") != QMessageBox.Yes:
                self.patch.set_status(f"{total} satır bulundu. Tabloyu açıp düzenleyebilirsin.", MUTED, persist=True)
                self._apply_modes()
                return
            prof = profile_dir(self.info.name)
            self.patch.progress.setRange(0, todo)
            self.patch.progress.setValue(0)
            self.patch.progress.show()

            def work(task):
                tr = self.main.translator(self.info.name)
                try:
                    return file_patch.translate_table(tr, prof, task.message.emit,
                                                      workers=int(self.main.cfg["ceviri"].get("toplu_es_zamanli", 8)),
                                                      progress=lambda d, n: task.progress.emit(d, n),
                                                      cancel=lambda: task.cancelled)
                finally:
                    tr.close()

            t = self.main.run(work, key="yama")
            self._start_job(t)
            t.progress.connect(self._patch_progress)
            t.done.connect(lambda r: self._patch_translated(r))
            t.failed.connect(lambda e: self._patch_failed(e))
        else:
            self._patch_translated((0, 0))

    def _start_job(self, t) -> None:
        import time
        self._job = t
        self._job_start = time.time()
        self.btn_stop.setText("Durdur")
        self.btn_stop.setEnabled(True)
        self.btn_stop.show()
        t.done.connect(lambda _: self._end_job())
        t.failed.connect(lambda _: self._end_job())

    def _end_job(self) -> None:
        self._job = None
        self.btn_stop.hide()

    def stop_translation(self) -> None:
        if self._job:
            self._job.cancelled = True
            self.btn_stop.setEnabled(False)
            self.btn_stop.setText("Durduruluyor…")

    def _speed(self, d: int, n: int) -> str:
        import time
        el = max(1.0, time.time() - self._job_start)
        if d <= 0:
            return ""
        rate = d / el * 60
        left = (n - d) / (d / el)
        eta = f"{int(left // 3600)} sa {int(left % 3600 // 60)} dk" if left >= 3600 else f"{int(left // 60)} dk {int(left % 60)} sn"
        return f"  ·  {rate:,.0f} satır/dk  ·  kalan ~{eta}".replace(",", ".")

    def _patch_progress(self, d: int, n: int) -> None:
        self.patch.progress.setValue(d)
        self.patch.set_status(f"Çevriliyor: {d:,} / {n:,} satır".replace(",", ".") + self._speed(d, n), AMBER, persist=True)

    def _patch_translated(self, r) -> None:
        from ..modes import file_patch
        self.patch.progress.hide()
        ok, failed = r
        rows = file_patch.read_table(profile_dir(self.info.name) / file_patch.TABLE_NAME)
        left = sum(1 for x in rows if not x.get("ceviri"))
        if left and not failed:
            self.patch.set_status(f"Durduruldu. {left:,} satır kaldı; “Çevir ve uygula” ile kaldığı yerden devam eder."
                                  .replace(",", "."), MUTED, persist=True)
            self._apply_modes()
            return
        msg = "Çeviri hazır." + (f" {failed} satır çevrilemedi (tekrar çalıştırınca yeniden denenir)." if failed else "")
        res = QMessageBox.question(self, "Uygula", msg + "\n\nÇeviriler şimdi oyuna uygulansın mı?\n"
                                   "(Önce tabloyu düzenlemek istersen Hayır de, sonra tekrar Çevir ve uygula'ya bas.)")
        if res != QMessageBox.Yes:
            self.patch.set_status("Çeviri tablosu hazır, henüz uygulanmadı.", MUTED, persist=True)
            self._apply_modes()
            return
        info, cfg, prof = self.info, self.main.cfg, profile_dir(self.info.name)
        t = self.main.run(lambda task: file_patch.apply(info, cfg, prof, task.message.emit), key="yama")
        t.done.connect(lambda _: (self.patch.set_status("Yama uygulandı. Oyunu açıp dili İngilizce bırak.", GREEN, True),
                                  self._apply_modes()))
        t.failed.connect(lambda e: self._patch_failed(e))

    def _patch_failed(self, err: str) -> None:
        self.patch.progress.hide()
        self.patch.set_status(f"Yapılamadı: {err}", RED, persist=True)
        self._apply_modes()
        if QMessageBox.question(self, "Dosya yaması yapılamadı", f"{err}\n\nEkran çevirisi denensin mi?") == QMessageBox.Yes:
            self.open_ocr()

    def open_table(self) -> None:
        from ..modes import file_patch
        open_path(profile_dir(self.info.name) / file_patch.TABLE_NAME)

    def restore_patch(self) -> None:
        from ..modes import file_patch
        if QMessageBox.question(self, "Geri al", "Yama kaldırılıp oyun orijinal haline döndürülsün mü?") != QMessageBox.Yes:
            return
        file_patch.restore(self.info, profile_dir(self.info.name), self.main.log)
        self.patch.set_status("Yama kaldırıldı.", MUTED, persist=True)
        self._apply_modes()

    # ---------------------------------------------------------------- 3. OCR
    def _check_prepared(self) -> None:
        """Oyun dosyalarından hazırlanmış çeviri var mı (ekran çevirisi bunu kullanır)?"""
        from ..modes import file_patch
        self._prepared = False
        if self.info is None or not self.info.readable:
            return
        f = profile_dir(self.info.name) / file_patch.TABLE_NAME
        if f.exists():
            try:
                rows = file_patch.read_table(f)
                self._prepared = bool(rows) and sum(1 for r in rows if r.get("ceviri")) >= len(rows) * 0.9
            except Exception:  # noqa: BLE001
                pass

    def prepare_known(self, open_after: bool = False) -> None:
        """Dil dosyalarını sadece okuyarak çevirir; ekran çevirisi bu çevirileri kullanır."""
        self._open_after = open_after
        from ..modes import file_patch
        info, cfg = self.info, self.main.cfg
        if not (info.unreal_paks or info.text_files):
            eng = {"unity": "Unity", "unreal": "Unreal"}.get(info.engine, "bu")
            QMessageBox.information(
                self, "Okunabilir dil dosyası yok",
                f"Bu oyunun klasöründe program tarafından okunabilen bir dil dosyası bulunamadı ({eng} oyunu).\n\n"
                "Okunabilenler: şifresiz Unreal .pak dosyaları ve klasörde açıkça duran json / csv / po / txt "
                "dil dosyaları. Birçok büyük oyun yazılarını kendine özel ya da şifreli paketlerde tutar.\n\n"
                "Ekran çevirisi bu oyunda yine normal şekilde çalışır; ekran hafızası sayesinde aynı menüleri "
                "bir kez çevirmen yeter.")
            return
        prof = profile_dir(info.name)
        self.btn_prep.setEnabled(False)
        self.ocr.set_status("Oyun dosyaları okunuyor (oyuna hiçbir şey yazılmaz)...", AMBER, persist=True)

        def extract(task):
            file_patch.extract(info, cfg, prof, task.message.emit, read_only=True)
            rows = file_patch.read_table(prof / file_patch.TABLE_NAME)
            todo = [r for r in rows if not r.get("ceviri")]
            return len(rows), len(todo), sum(len(r["orijinal"]) for r in todo)

        t = self.main.run(extract, key="yama")
        t.done.connect(lambda r: self._prep_extracted(*r))
        t.failed.connect(lambda e: (self.ocr.set_status(f"Oyun dosyaları okunamadı: {e}", RED, persist=True),
                                    self._apply_modes()))

    def _prep_extracted(self, total: int, todo: int, chars: int) -> None:
        from ..modes import file_patch
        if todo:
            nice = f"{chars:,}".replace(",", ".")
            if QMessageBox.question(self, "Önceden çevir",
                                    f"Oyun dosyalarında {total} metin bulundu, {todo} tanesi çevrilecek "
                                    f"(yaklaşık {nice} karakter).\n\nOyunun dosyalarına hiçbir şey yazılmaz. "
                                    "Başlansın mı?") != QMessageBox.Yes:
                self._apply_modes()
                return
        prof = profile_dir(self.info.name)
        self.ocr.progress.setRange(0, max(1, todo))
        self.ocr.progress.setValue(0)
        self.ocr.progress.setVisible(bool(todo))
        name = self.info.name

        def work(task):
            if not todo:
                return (0, 0)
            tr = self.main.translator(name)
            try:
                return file_patch.translate_table(tr, prof, task.message.emit,
                                                  workers=int(self.main.cfg["ceviri"].get("toplu_es_zamanli", 8)),
                                                  progress=lambda d, n: task.progress.emit(d, n),
                                                  cancel=lambda: task.cancelled)
            finally:
                tr.close()

        t = self.main.run(work, key="yama")
        self._start_job(t)
        t.progress.connect(lambda d, n: (self.ocr.progress.setValue(d),
                                         self.ocr.set_status(f"Önceden çevriliyor: {d:,} / {n:,}".replace(",", ".")
                                                             + self._speed(d, n), AMBER, persist=True)))

        def finished(_):
            self.ocr.progress.hide()
            self.ocr.set_status(f"{total} metin hazır. Ekran çevirisi bunları kullanacak.", GREEN, persist=True)
            ctl = self.main.screen_page.ctl
            if ctl.profile_name == name:
                ctl.set_profile(name, prof)     # çalışıyorsa yeni çevirilerle yeniden başlar
            self._prepared = True
            self._apply_modes()
            if getattr(self, "_open_after", False):
                self._open_after = False
                self.open_ocr()

        t.done.connect(finished)
        t.failed.connect(lambda e: (self.ocr.progress.hide(),
                                    self.ocr.set_status(f"Yapılamadı: {e}", RED, persist=True), self._apply_modes()))

    def open_ocr(self) -> None:
        self.main.go_screen(self.info.name if self.info else "genel", start=True)


class RunningGamesDialog(QDialog):
    def __init__(self, parent, wins):
        super().__init__(parent)
        self.setWindowTitle("Açık oyunlar")
        self.resize(560, 380)
        self.chosen = None
        self.wins = wins
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.addWidget(label("Çevirmek istediğin oyunu seç. Oyun klasörü exe dosyasının yerinden bulunur.", "muted", True))
        self.list = QListWidget()
        self.list.setStyleSheet("QListWidget { border: 1px solid #26282c; }")
        for g in wins:
            it = QListWidgetItem()
            w = QWidget()
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            v = QVBoxLayout(w)
            v.setContentsMargins(12, 7, 12, 7)
            v.setSpacing(0)
            t = label(g.title + ("" if g.likely else "   ·  oyun olmayabilir"))
            t.setStyleSheet("background: transparent;" + ("" if g.likely else f"color: {MUTED};"))
            sub = label(str(g.folder), "small")
            sub.setStyleSheet("background: transparent;")
            v.addWidget(t)
            v.addWidget(sub)
            it.setSizeHint(w.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, w)
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _: self._ok())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Vazgeç", None, self.reject))
        row.addWidget(button("Seç", "primary", self._ok))
        lay.addLayout(row)

    def _ok(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.wins):
            self.chosen = self.wins[i]
            self.accept()


# ------------------------------------------------------------------ Ekran çevirisi sayfası

class RegionRow(QFrame):
    def __init__(self, page: "ScreenPage", region):
        super().__init__()
        from ..modes.ocr.layout import MODE_NAMES, MODES
        self.page, self.region = page, region
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.active = QCheckBox()
        self.active.setChecked(region.active)
        self.active.setToolTip("Bu bölgeyi çevir")
        self.active.toggled.connect(lambda v: page.ctl.update_region(region.id, active=v))
        self.name = QLineEdit(region.name)
        self.name.editingFinished.connect(lambda: page.ctl.update_region(region.id, name=self.name.text().strip() or "Bölge"))
        self.mode = QComboBox()
        for m in MODES:
            self.mode.addItem(MODE_NAMES[m], m)
        self.mode.setCurrentIndex(MODES.index(region.mode) if region.mode in MODES else 0)
        self.mode.setToolTip("Otomatik: devam eden cümleleri birleştirir, ayrı satırları (log gibi) ayrı tutar.\n"
                             "Satır satır: her satır ayrı çevrilir (olay kaydı, liste).\n"
                             "Tek paragraf: bölgedeki her şey tek cümle gibi çevrilir (altyazı).")
        self.mode.currentIndexChanged.connect(lambda i: page.ctl.update_region(region.id, mode=self.mode.itemData(i)))
        x0, y0, x1, y1 = region.rect
        size = label(f"{x1 - x0}×{y1 - y0}", "small")
        size.setFixedWidth(70)
        rm = button("Sil", "danger", lambda: page.ctl.remove_region(region.id))
        lay.addWidget(self.active)
        lay.addWidget(self.name, 2)
        lay.addWidget(self.mode, 1)
        lay.addWidget(size)
        lay.addWidget(rm)


class ScreenPage(QWidget):
    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        from .overlay import OcrController
        self.ctl = OcrController(main.cfg, main.translator, "genel", profile_dir("genel"))
        self.ctl.log.connect(main.log)
        self.ctl.status.connect(self._status)
        self.ctl.running_changed.connect(self._running)
        self.ctl.regions_changed.connect(self._regions)

        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(28, 22, 28, 20)
        root.setSpacing(16)
        root.addWidget(page_header("Ekran Çevirisi",
                                   "Ekrandaki yazıyı okur ve çeviriyi aynı yere, aynı hizada, aynı satır düzeninde çizer. "
                                   "Her oyunda çalışır; oyunun dosyalarına dokunmaz."))
        # --- başlat kartı
        f, c = card()
        row = QHBoxLayout()
        self.toggle = button("Başlat", "primary", self._toggle)
        self.toggle.setMinimumWidth(110)
        row.addWidget(self.toggle)
        col = QVBoxLayout()
        self.state = label("kapalı", "cardTitle")
        self.state_sub = label("Oyunu kenarlıksız pencere (borderless) modunda aç.", "muted")
        col.addWidget(self.state)
        col.addWidget(self.state_sub)
        row.addLayout(col, 1)
        prof_col = QVBoxLayout()
        prof_col.addWidget(label("Sözlük ve önbellek", "small"))
        self.profile = QComboBox()
        self.profile.setMinimumWidth(200)
        self.profile.currentIndexChanged.connect(self._profile_changed)
        prof_col.addWidget(self.profile)
        row.addLayout(prof_col)
        c.addLayout(row)
        root.addWidget(f)

        # --- bölgeler
        f, c = card("Bölgeler", "Altyazı, olay kaydı, görev listesi gibi sürekli değişen alanları ekle. "
                                "Her bölge kendi düzeninde çevrilir; log satırları ayrı ayrı yerinde kalır.")
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        c.addLayout(self.rows)
        btns = QHBoxLayout()
        btns.addWidget(button("Bölge ekle", None, self.ctl.add_region, "Kısayol: F8 (oyun açıkken de çalışır)"))
        btns.addWidget(button("Ekranı bir kez çevir", None, self.ctl.translate_screen,
                              "Menüler, envanter, ayarlar gibi sabit ekranlar için. Kısayol: F10"))
        btns.addStretch(1)
        c.addLayout(btns)
        root.addWidget(f)

        # --- görünüm
        f, c = card("Görünüm")
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(12)
        o = main.cfg["ocr"]
        g.addWidget(label("Stil", "muted"), 0, 0)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.style_group = QButtonGroup(self)
        for i, (key, text) in enumerate((("oyun", "Oyuna uyumlu"), ("kutu", "Koyu kutu"))):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setChecked(o.get("gorunum", "oyun") == key)
            b.setProperty("key", key)
            r = "8px" if i == 0 else "0"
            b.setStyleSheet(f"border-top-left-radius:{r};border-bottom-left-radius:{r};" if i == 0 else
                            "border-top-right-radius:8px;border-bottom-right-radius:8px;")
            self.style_group.addButton(b)
            seg.addWidget(b)
        seg.addStretch(1)
        self.style_group.buttonClicked.connect(lambda b: self._set("gorunum", b.property("key")))
        g.addLayout(seg, 0, 1)
        g.addWidget(label("Yazı tipi", "muted"), 1, 0)
        self.font = QFontComboBox()
        self.font.setCurrentFont(QFont(o.get("yazi_tipi", "Segoe UI")))
        self.font.currentFontChanged.connect(lambda f: self._set("yazi_tipi", f.family()))
        fl = QHBoxLayout()
        fl.addWidget(self.font, 1)
        self.bold = QCheckBox("Kalın")
        self.bold.setChecked(bool(o.get("kalin", False)))
        self.bold.toggled.connect(lambda v: self._set("kalin", v))
        fl.addWidget(self.bold)
        g.addLayout(fl, 1, 1)
        self.scale_lbl = label("", "muted")
        g.addWidget(self.scale_lbl, 2, 0)
        self.scale = QSlider(Qt.Horizontal)
        self.scale.setRange(70, 140)
        self.scale.setValue(int(float(o.get("olcek", 1.0)) * 100))
        self.scale.valueChanged.connect(self._scale_changed)
        g.addWidget(self.scale, 2, 1)
        self.op_lbl = label("", "muted")
        g.addWidget(self.op_lbl, 3, 0)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(50, 100)
        self.opacity.setValue(int(float(o.get("saydamlik", 1.0)) * 100))
        self.opacity.valueChanged.connect(self._opacity_changed)
        g.addWidget(self.opacity, 3, 1)
        g.addWidget(label("OCR motoru", "muted"), 4, 0)
        self.engine = QComboBox()
        for k, t in (("otomatik", "Otomatik (önce Windows OCR)"), ("windows", "Windows OCR (hızlı)"),
                     ("rapidocr", "RapidOCR (süslü fontlarda daha iyi)")):
            self.engine.addItem(t, k)
        self.engine.setCurrentIndex(max(0, self.engine.findData(o.get("motor", "otomatik"))))
        self.engine.currentIndexChanged.connect(lambda i: self._set("motor", self.engine.itemData(i)))
        g.addWidget(self.engine, 4, 1)
        g.setColumnStretch(1, 1)
        c.addLayout(g)
        self._scale_changed(self.scale.value(), save=False)
        self._opacity_changed(self.opacity.value(), save=False)
        root.addWidget(f)

        # --- kısayollar
        f, c = card("Kısayollar", "Oyun açıkken de çalışır.")
        from .overlay import hotkey_label
        names = {"panel": "Oyun içi menüyü aç / kapat", "bolge": "Bölge ekle", "ekran": "Ekranı bir kez çevir / gizle", "duraklat": "Duraklat / devam",
                 "durdur": "Ekran çevirisini kapat"}
        grid = QGridLayout()
        for i, (combo, cmd) in enumerate(self.ctl.hotkey_map().items()):
            k = label(hotkey_label(combo))
            k.setObjectName("mono")
            k.setStyleSheet(f"color:{theme.TEXT};border:1px solid {theme.BORDER};padding:2px 8px;")
            grid.addWidget(k, i // 2, (i % 2) * 2)
            grid.addWidget(label(names[cmd], "muted"), i // 2, (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        c.addLayout(grid)
        root.addWidget(f)
        root.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll(inner))
        self.refresh_profiles()
        self._regions()

    def refresh_profiles(self, select: str | None = None) -> None:
        cur = select or self.ctl.profile_name
        self.profile.blockSignals(True)
        self.profile.clear()
        self.profile.addItem("Genel", "genel")
        for p in recent_games():
            self.profile.addItem(p.name, p.name)
        idx = max(0, self.profile.findData(cur))
        self.profile.setCurrentIndex(idx)
        self.profile.blockSignals(False)
        if self.profile.currentData() != self.ctl.profile_name:
            self._profile_changed()

    def _profile_changed(self, *_):
        name = self.profile.currentData() or "genel"
        self.ctl.set_profile(name, profile_dir(name))

    def _set(self, key: str, value) -> None:
        self.main.cfg["ocr"][key] = value
        self.main.save_value("ocr", key, value)
        self.ctl.apply_style()

    def _scale_changed(self, v: int, save: bool = True) -> None:
        self.scale_lbl.setText(f"Yazı boyu  %{v}")
        if save:
            self._set("olcek", round(v / 100, 2))

    def _opacity_changed(self, v: int, save: bool = True) -> None:
        self.op_lbl.setText(f"Zemin  %{v}")
        if save:
            self._set("saydamlik", round(v / 100, 2))

    def _toggle(self):
        if self.ctl.running:
            self.ctl.stop()
        else:
            self.ctl.cfg = self.main.cfg
            self.ctl.ocfg = self.main.cfg["ocr"]
            try:
                self.ctl.start()
            except Exception as e:  # noqa: BLE001
                self.main.error("Ekran çevirisi başlatılamadı", str(e))

    def _running(self, on: bool) -> None:
        self.toggle.setText("Durdur" if on else "Başlat")
        self.toggle.setObjectName("danger" if on else "primary")
        self.toggle.style().unpolish(self.toggle)
        self.toggle.style().polish(self.toggle)
        self.state.setText("çalışıyor" if on else "kapalı")
        self.state.setStyleSheet(f"color: {GREEN};" if on else "")
        self.main.set_ocr_indicator(on)

    def _status(self, text: str) -> None:
        self.state_sub.setText(text)

    def _regions(self) -> None:
        clear_layout(self.rows)
        if not self.ctl.regions:
            self.rows.addWidget(label("Henüz bölge yok. “Bölge ekle”ye bas ya da oyundayken F8'e basıp alanı seç.", "muted", True))
            return
        for r in self.ctl.regions:
            self.rows.addWidget(RegionRow(self, r))


# ------------------------------------------------------------------ Ayarlar sayfası

PRESETS = [
    # ad, motor, base_url, anahtar sayfası, örnek model
    ("Google Gemini", "openai", "https://generativelanguage.googleapis.com/v1beta/openai/",
     "https://aistudio.google.com/apikey", "gemini-flash-latest"),
    ("OpenAI", "openai", "https://api.openai.com/v1/", "https://platform.openai.com/api-keys", ""),
    ("OpenRouter", "openai", "https://openrouter.ai/api/v1/", "https://openrouter.ai/keys", ""),
    ("Ollama (bilgisayarında, ücretsiz)", "openai", "http://localhost:11434/v1/", "https://ollama.com/download", "qwen3:8b"),
    ("DeepL", "deepl", "", "https://www.deepl.com/your-account/keys", ""),
    ("Özel (OpenAI uyumlu)", "openai", "", "", ""),
]
LANGS = [("en", "İngilizce"), ("ja", "Japonca"), ("zh", "Çince"), ("ko", "Korece"), ("de", "Almanca"),
         ("fr", "Fransızca"), ("es", "İspanyolca"), ("ru", "Rusça"), ("pl", "Lehçe"), ("it", "İtalyanca"),
         ("pt", "Portekizce")]


class SettingsPage(QWidget):
    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(28, 22, 28, 20)
        root.setSpacing(16)
        root.addWidget(page_header("Ayarlar", "Çeviriyi yapacak yapay zeka servisini ve çeviri tercihlerini seç."))

        f, c = card("Çeviri servisi")
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(12)
        g.addWidget(label("Servis", "muted"), 0, 0)
        self.service = QComboBox()
        for p in PRESETS:
            self.service.addItem(p[0])
        g.addWidget(self.service, 0, 1)
        g.addWidget(label("Adres", "muted"), 1, 0)
        self.base_url = QLineEdit()
        g.addWidget(self.base_url, 1, 1)
        g.addWidget(label("API anahtarı", "muted"), 2, 0)
        kl = QHBoxLayout()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("Anahtarını buraya yapıştır")
        kl.addWidget(self.key, 1)
        self.show_key = button("Göster", None, self._toggle_key)
        kl.addWidget(self.show_key)
        self.get_key = button("Anahtar al ↗", "link", self._open_key_page)
        kl.addWidget(self.get_key)
        g.addLayout(kl, 2, 1)
        g.addWidget(label("Model", "muted"), 3, 0)
        ml = QHBoxLayout()
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        ml.addWidget(self.model, 1)
        self.fetch = button("Modelleri getir", None, self._fetch_models)
        ml.addWidget(self.fetch)
        g.addLayout(ml, 3, 1)
        g.setColumnStretch(1, 1)
        c.addLayout(g)
        row = QHBoxLayout()
        row.addWidget(button("Kaydet ve test et", "primary", self.save_and_test))
        self.result = label("", "muted", wrap=True)
        row.addWidget(self.result, 1)
        c.addLayout(row)
        root.addWidget(f)

        f, c = card("Çeviri tercihleri")
        g = QGridLayout()
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(12)
        g.addWidget(label("Oyunun dili", "muted"), 0, 0)
        self.lang = QComboBox()
        for code, name in LANGS:
            self.lang.addItem(name, code)
        self.lang.currentIndexChanged.connect(lambda i: self._pref("ceviri", "kaynak_dil", self.lang.itemData(i)))
        g.addWidget(self.lang, 0, 1)
        g.addWidget(label("Oyuncuya hitap", "muted"), 1, 0)
        hl = QHBoxLayout()
        self.sen = QRadioButton("Sen  (Devam etmek için tuşa bas)")
        self.siz = QRadioButton("Siz  (Devam etmek için tuşa basın)")
        self.sen.toggled.connect(lambda v: v and self._pref("ceviri", "hitap", "sen"))
        self.siz.toggled.connect(lambda v: v and self._pref("ceviri", "hitap", "siz"))
        hl.addWidget(self.sen)
        hl.addWidget(self.siz)
        hl.addStretch(1)
        g.addLayout(hl, 1, 1)
        g.addWidget(label("Toplu çeviri", "muted"), 3, 0)
        sp = QHBoxLayout()
        self.workers = QSpinBox()
        self.workers.setRange(1, 32)
        self.workers.setSuffix("  istek aynı anda")
        self.batch = QSpinBox()
        self.batch.setRange(20, 400)
        self.batch.setSingleStep(20)
        self.batch.setSuffix("  satır / istek")
        sp.addWidget(self.workers)
        sp.addWidget(self.batch)
        sp.addStretch(1)
        g.addLayout(sp, 3, 1)
        self.workers.valueChanged.connect(lambda v: self._pref("ceviri", "toplu_es_zamanli", int(v)))
        self.batch.valueChanged.connect(lambda v: self._pref("ceviri", "toplu_paket_boyutu", int(v)))
        tip = label("Dosya yaması ve önceden çeviri için. Büyük değerler daha hızlıdır; ücretsiz kotada "
                    "“limit (429)” hatası alırsan aynı anda istek sayısını düşür.", "small", wrap=True)
        g.addWidget(tip, 4, 1)
        self.translit = QCheckBox("Oyunun fontunda ğ, ş, ı yoksa harfleri dönüştür (ğ→g, ş→s, ı→i) — sadece dosya yaması")
        self.translit.toggled.connect(lambda v: self._pref("yama", "turkce_harf_yoksa", "donustur" if v else "koru"))
        g.addWidget(self.translit, 5, 0, 1, 2)
        g.setColumnStretch(1, 1)
        c.addLayout(g)
        root.addWidget(f)

        from .update import AboutCard
        root.addWidget(AboutCard(main, main.updates))

        f, c = card("Dosyalar")
        c.addWidget(label(f"Ayarların ve çevirilerin burada: {APP_DIR}", "small", wrap=True))
        row = QHBoxLayout()
        row.addWidget(button("Veri klasörünü aç", None, lambda: open_path(APP_DIR)))
        row.addWidget(button("Ayar dosyasını aç", None, lambda: open_path(CONFIG_PATH)))
        row.addWidget(button("Kullanım kılavuzu", None, lambda: open_path(RES_DIR / "README.md")))
        row.addStretch(1)
        c.addLayout(row)
        root.addWidget(f)
        root.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll(inner))
        self.load()
        self.service.currentIndexChanged.connect(self._service_changed)

    def load(self) -> None:
        cfg = self.main.cfg
        motor = cfg["ceviri"]["motor"]
        idx = len(PRESETS) - 1
        if motor == "deepl":
            idx = 4
        else:
            url = cfg["openai"].get("base_url", "").rstrip("/")
            for i, p in enumerate(PRESETS):
                if p[1] == "openai" and p[2] and p[2].rstrip("/") == url:
                    idx = i
        self._loading = True
        self.service.setCurrentIndex(idx)
        self.base_url.setText(cfg["openai"].get("base_url", ""))
        self.key.setText(cfg["deepl" if motor == "deepl" else "openai"].get("api_key", ""))
        self.model.clear()
        self.model.setEditText(cfg["openai"].get("model", ""))
        self.lang.setCurrentIndex(max(0, self.lang.findData(cfg["ceviri"].get("kaynak_dil", "en"))))
        (self.siz if cfg["ceviri"].get("hitap") == "siz" else self.sen).setChecked(True)
        self.translit.setChecked(cfg["yama"].get("turkce_harf_yoksa") == "donustur")
        self.workers.setValue(int(cfg["ceviri"].get("toplu_es_zamanli", 8)))
        self.batch.setValue(int(cfg["ceviri"].get("toplu_paket_boyutu", 120)))
        self._loading = False
        self._service_changed(idx, fill=False)

    def _service_changed(self, i: int, fill: bool = True) -> None:
        name, motor, url, keyurl, model = PRESETS[i]
        custom = name.startswith("Özel")
        self.base_url.setEnabled(custom or "Ollama" in name)
        self.base_url.setVisible(motor == "openai")
        self.model.setEnabled(motor == "openai")
        self.fetch.setEnabled(motor == "openai")
        self.get_key.setVisible(bool(keyurl))
        self.get_key.setText("Ollama'yı indir ↗" if "Ollama" in name else "Anahtar al ↗")
        if fill and not getattr(self, "_loading", False):
            if url:
                self.base_url.setText(url)
            if model:
                self.model.setEditText(model)
            if "Ollama" in name and not self.key.text():
                self.key.setText("ollama")

    def _toggle_key(self):
        pw = self.key.echoMode() == QLineEdit.Password
        self.key.setEchoMode(QLineEdit.Normal if pw else QLineEdit.Password)
        self.show_key.setText("Gizle" if pw else "Göster")

    def _open_key_page(self):
        url = PRESETS[self.service.currentIndex()][3]
        if url:
            webbrowser.open(url)

    def _gather(self) -> dict:
        name, motor, *_ = PRESETS[self.service.currentIndex()]
        return {"motor": motor, "base_url": self.base_url.text().strip(), "api_key": self.key.text().strip(),
                "model": self.model.currentText().strip()}

    def save(self) -> None:
        v = self._gather()
        m = self.main
        m.save_value("ceviri", "motor", v["motor"])
        if v["motor"] == "deepl":
            m.save_value("deepl", "api_key", v["api_key"])
        else:
            m.save_value("openai", "base_url", v["base_url"])
            m.save_value("openai", "api_key", v["api_key"])
            m.save_value("openai", "model", v["model"])
        m.reload_config()

    def save_and_test(self) -> None:
        self.save()
        self.result.setText("Test ediliyor...")
        self.result.setStyleSheet(f"color: {AMBER};")
        from ..__main__ import _try_engine
        cfg = self.main.cfg
        t = self.main.run(lambda task: _try_engine(cfg))
        t.done.connect(lambda out: self._tested(True, f"Çalışıyor  ·  New Game → {out[0]}  ·  Press {{0}} to continue → {out[1]}"))
        t.failed.connect(lambda e: self._test_failed(e))

    def _tested(self, ok: bool, text: str) -> None:
        self.result.setText(text)
        self.result.setStyleSheet(f"color: {GREEN if ok else RED};")
        self.main.update_engine_indicator(ok)

    def _test_failed(self, err: str) -> None:
        from ..translate.backends import suggested_model
        self._tested(False, err)
        sug = suggested_model(err)
        if "kullanılamıyor" in err and sug:
            if QMessageBox.question(self, "Model kullanılamıyor",
                                    f"Bu model artık kullanılamıyor. Servis '{sug}' modelini öneriyor.\n\nBu modele geçilsin mi?") == QMessageBox.Yes:
                self.model.setEditText(sug)
                self.save_and_test()
        elif "kullanılamıyor" in err:
            self._fetch_models()

    def _fetch_models(self) -> None:
        self.save()
        from ..translate import list_models
        cfg = self.main.cfg
        self.fetch.setEnabled(False)
        self.fetch.setText("Getiriliyor...")
        t = self.main.run(lambda task: list_models(cfg))
        t.done.connect(self._models)
        t.failed.connect(lambda e: self._models([]))

    def _models(self, models: list[str]) -> None:
        import re
        self.fetch.setEnabled(True)
        self.fetch.setText("Modelleri getir")
        if not models:
            self.result.setText("Model listesi alınamadı (anahtarı ve adresi kontrol et).")
            self.result.setStyleSheet(f"color: {RED};")
            return
        cur = self.model.currentText()
        good = [m for m in models if re.search(r"flash|mini|lite|haiku|small|qwen|llama|gemma|mistral", m, re.I)
                and not re.search(r"image|tts|audio|embed|vision|live|native|realtime|transcribe", m, re.I)]
        self.model.clear()
        self.model.addItems(good + [m for m in models if m not in good])
        self.model.setEditText(cur)
        self.model.showPopup()

    def _pref(self, section: str, key: str, value) -> None:
        if getattr(self, "_loading", False):
            return
        self.main.save_value(section, key, value)
        self.main.reload_config()


# ------------------------------------------------------------------ Kayıt sayfası

class LogPage(QWidget):
    def __init__(self, main: "MainWindow"):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 20)
        root.setSpacing(14)
        top = QHBoxLayout()
        top.addWidget(page_header("Kayıt", "Programın yaptığı her şey ve hatalar burada görünür."), 1)
        top.addWidget(button("Temizle", None, lambda: self.text.clear()), 0, Qt.AlignTop)
        root.addLayout(top)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(5000)
        root.addWidget(self.text, 1)

    def append(self, msg: str) -> None:
        self.text.appendPlainText(msg.rstrip())


# ------------------------------------------------------------------ ana pencere

class MainWindow(QMainWindow):
    log_signal = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Glossa")
        self.setWindowIcon(theme.app_icon())
        self.resize(1320, 860)
        self.setMinimumSize(1040, 680)
        self._tasks: set[Task] = set()
        self._busy: set[str] = set()
        self.hook_stop: threading.Event | None = None
        self.hook_dir: Path | None = None
        self.hook_state: dict = {}
        self.hook_restart = False
        self.log_signal.connect(self._log)
        self.cfg = self._load_cfg()

        root = QWidget()
        root.setObjectName("root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(212)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 20, 14, 16)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(40, 40))
        brand.addWidget(logo)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        bt.addWidget(label("Glossa", "appTitle"))
        bt.addWidget(label(f"sürüm {__version__}", "appSub"))
        brand.addLayout(bt)
        brand.addStretch(1)
        sl.addLayout(brand)
        sl.addSpacing(24)
        self.stack = QStackedWidget()
        from .update import UpdateManager
        self._updating = False
        self.updates = UpdateManager(self)
        self.nav_group = QButtonGroup(self)
        self.log_page = LogPage(self)
        from .store import StorePage
        self.store = StorePage(self)
        self.games = GamesPage(self)
        self.screen_page = ScreenPage(self)
        self.settings = SettingsPage(self)
        pages = (("Mağaza", "magaza", self.store), ("Kütüphane", "kutuphane", self.games),
                 ("Ekran Çevirisi", "ekran", self.screen_page), ("Ayarlar", "ayarlar", self.settings),
                 ("Kayıt", "kayit", self.log_page))
        for i, (text, icon, page) in enumerate(pages):
            b = QPushButton("  " + text)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setIcon(nav_icon(icon, theme.TEXT_2))
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            self.nav_group.addButton(b, i)
            sl.addWidget(b)
            self.stack.addWidget(page)
            if i == 1:
                sl.addSpacing(14)
        start = 0
        self.stack.setCurrentIndex(start)
        self.nav_group.button(start).setChecked(True)
        self.stack.currentChanged.connect(lambda i: self.nav_group.button(i).setChecked(True))
        sl.addStretch(1)
        self.ocr_ind = label("", "small", wrap=True)
        sl.addWidget(self.ocr_ind)
        self.engine_ind = label("", "small", wrap=True)
        sl.addWidget(self.engine_ind)
        from .update import DevLinks
        sl.addWidget(DevLinks())
        h.addWidget(side)
        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self.updates.banner)
        cv.addWidget(self.stack, 1)
        h.addWidget(content, 1)
        self.setCentralWidget(root)
        self._toast = Toast(root)
        self.update_engine_indicator(None)
        self.set_ocr_indicator(False)
        from .widgets import ArtStore
        self._art_refresh = QTimer(self, singleShot=True, interval=400, timeout=self._covers_found)
        ArtStore.get().resolved.connect(self._art_refresh.start)
        self.timer = QTimer(self, interval=1000, timeout=self._tick)
        self.timer.start()
        self.updates.start()
        if self._offer_import():
            pass
        elif not self._has_key():
            QTimer.singleShot(300, self._first_run)

    # ---------------------------------------------------------------- yapılandırma
    def _covers_found(self) -> None:
        """Epic/GOG oyunlarının kapakları adından bulununca kütüphaneyi ve mağazayı yeniler."""
        if self.games.stack.currentIndex() == 0:
            self.games.refresh()
        elif self.games.current is not None:
            from ..community.steam import find_appid
            self.games.hero.set_art(self.games.current.name, find_appid(self.games.current))

    def _load_cfg(self) -> dict:
        from ..__main__ import ensure_config
        ensure_config()
        try:
            return load_config(log=self.log)
        except ConfigError as e:
            QMessageBox.warning(self, "Ayar dosyası", str(e))
            from ..config import DEFAULTS
            import copy
            return copy.deepcopy(DEFAULTS)

    def reload_config(self) -> None:
        self.cfg = self._load_cfg()
        self.screen_page.ctl.cfg = self.cfg
        self.screen_page.ctl.ocfg = self.cfg["ocr"]
        self.update_engine_indicator(None)

    def save_value(self, section: str, key: str, value) -> None:
        try:
            set_config_value(section, key, value)
        except OSError as e:
            self.error("Ayar kaydedilemedi", str(e))

    def _has_key(self) -> bool:
        c = self.cfg
        m = c["ceviri"]["motor"]
        return m == "test" or bool(c.get(m, {}).get("api_key")) or "localhost" in c["openai"].get("base_url", "")

    def _offer_import(self) -> bool:
        """Kurulu sürüm ilk kez açılıyorsa ve eski zip klasörü bulunursa ayarları aktarmayı önerir."""
        from ..config import FROZEN
        if not FROZEN or self._has_key() or self.cfg.get("guncelleme", {}).get("eski_soruldu"):
            return False
        old = Path.home() / "Downloads" / "OyunCeviri"
        if not (old / "ayarlar.toml").is_file():
            return False

        def ask():
            from .update import import_old_install
            self.save_value("guncelleme", "eski_soruldu", True)
            if QMessageBox.question(self, "Eski ayarlar bulundu",
                                    f"{old} klasöründe Glossa'nın eski sürümü var.\n\n"
                                    "API anahtarını, çevirilerini ve topluluk paketlerini yeni sürüme aktarayım mı?"
                                    ) == QMessageBox.Yes:
                import_old_install(self, str(old))
            if not self._has_key():
                self._first_run()
        QTimer.singleShot(500, ask)
        return True

    def _first_run(self) -> None:
        self.stack.setCurrentWidget(self.settings)
        QMessageBox.information(self, "Hoş geldin",
                                "Çeviri için bir yapay zeka anahtarı gerekiyor.\n\n"
                                "Google Gemini ücretsiz kullanım hakkı veriyor: “Anahtar al” bağlantısına tıkla, "
                                "Create API key de, anahtarı kopyalayıp buraya yapıştır ve “Kaydet ve test et”e bas.")

    def translator(self, game_name: str):
        from ..translate import Translator
        return Translator(self.cfg, profile_dir(game_name))

    # ---------------------------------------------------------------- görevler
    def run(self, fn, *args, key: str | None = None) -> Task:
        t = Task(fn, *args)
        self._tasks.add(t)
        if key:
            self._busy.add(key)
        t.message.connect(self.log)
        t.done.connect(lambda _: self._task_end(t, key))
        t.failed.connect(lambda _: self._task_end(t, key))
        return t.start()

    def _task_end(self, t: Task, key: str | None) -> None:
        self._tasks.discard(t)
        if key:
            self._busy.discard(key)

    def busy(self, key: str) -> bool:
        return key in self._busy

    # ---------------------------------------------------------------- kayıt
    def log(self, msg: str) -> None:
        self.log_signal.emit(str(msg))

    def _log(self, msg: str) -> None:
        page = getattr(self, "log_page", None)
        if page is None:
            self._early_log = getattr(self, "_early_log", []) + [msg]
            return
        for m in getattr(self, "_early_log", []):
            page.append(m)
        self._early_log = []
        page.append(msg)

    def error(self, title: str, msg: str) -> None:
        self.log(f"[HATA] {title}: {msg}")
        QMessageBox.warning(self, title, msg)

    # ---------------------------------------------------------------- hook sunucusu
    def start_hook(self, info) -> None:
        from ..modes import live
        from ..modes.server import run_server
        watch = live.watch_dir(info)
        self.stop_hook()
        self.hook_stop = threading.Event()
        self.hook_dir = info.game_dir
        self.hook_state = {}
        tr = self.translator(info.name)
        port = int(self.cfg["sunucu"]["port"])
        stop, state = self.hook_stop, self.hook_state

        def serve(task):
            try:
                run_server(tr, port, task.message.emit, stop, state=state, watch_dir=watch)
            finally:
                tr.close()

        t = self.run(serve)
        t.failed.connect(lambda e: (self.error("Çeviri sunucusu", e), self.stop_hook()))
        self.log("Oyun içi çeviri hazır. Oyunu normal şekilde başlat.")

    def stop_hook(self) -> None:
        if self.hook_stop:
            self.hook_stop.set()
        self.hook_stop = None
        self.hook_dir = None

    def hook_running_for(self, game_dir: Path) -> bool:
        return self.hook_stop is not None and self.hook_dir == game_dir

    def _tick(self) -> None:
        if self.games.info is not None and self.games.stack.currentIndex() == 1:
            self.games._update_action()
        if self.hook_stop and self.games.info and self.hook_running_for(self.games.info.game_dir):
            n = self.hook_state.get("istek", 0)
            err = self.hook_state.get("hata", 0)
            if n:
                self.hook_restart = False
                txt = (f"Çeviri sunucusu çalışıyor · {self.hook_state.get('metin', n)} metin, {n} istek"
                       + (f" · {err} hata" if err else ""))
            elif getattr(self, "hook_restart", False):
                txt = "Ayarlar güncellendi: yeni ayarların devreye girmesi için oyunu bir kez kapatıp aç."
            else:
                txt = ("Çeviri sunucusu çalışıyor. Oyun açıksa yazılar birkaç saniye içinde Türkçeleşir; "
                       "kapalıysa şimdi başlatabilirsin.")
            self.games.hook.set_status(txt, AMBER if getattr(self, "hook_restart", False) and not n else GREEN,
                                       persist=True)

    # ---------------------------------------------------------------- göstergeler
    def update_engine_indicator(self, ok) -> None:
        c = self.cfg
        motor = c["ceviri"]["motor"]
        name = "DeepL" if motor == "deepl" else ("Deneme modu" if motor == "test" else c["openai"].get("model", "?"))
        dot = {True: GREEN, False: RED, None: MUTED}[ok]
        self.engine_ind.setText(f"<span style='color:{dot}'>■</span> {name}")

    def set_ocr_indicator(self, on: bool) -> None:
        self.ocr_ind.setText(f"<span style='color:{GREEN}'>■</span> ekran çevirisi açık · F7 menü" if on else "")
        self.ocr_ind.setVisible(on)

    def toast(self, text: str) -> None:
        self._toast.show_text(text)

    def go_settings(self) -> None:
        self.stack.setCurrentWidget(self.settings)

    def import_pack_file(self, target: str | None) -> None:
        """.glossa paketini içe aktarır. target None ise oyunu kullanıcıya sorar/tahmin eder."""
        from ..community.pack import Pack, PackError
        f, _ = QFileDialog.getOpenFileName(self, "Çeviri paketi seç", str(Path.home()), "Glossa paketi (*.glossa *.ocpaket)")
        if not f:
            return
        try:
            pk = Pack.from_bytes(Path(f).read_bytes())
        except (OSError, PackError) as e:
            return self.error("Paket açılamadı", str(e))
        if target is None:
            from ..community.registry import Listing
            from .store import PackDialog
            it = Listing(pk.id, pk.game, "", len(pk.entries), pk.appid, pk.author, pk.notes, pk.created,
                         pk.model, pk.reviewed, pk.engine, len(Path(f).read_bytes()))
            dlg = PackDialog(self, it)
            if not dlg.exec():
                return
            target = dlg.target
        self.install_pack(pk, target)

    def install_pack(self, pk, target: str) -> None:
        from ..community.pack import install
        install(pk, profile_dir(target))
        self.log(f"Paket kuruldu: {pk.game} ({len(pk.entries)} satır) -> {target}")
        self.toast(f"{pk.game} · {len(pk.entries):,} satır kuruldu".replace(",", "."))
        self.games.refresh()
        if self.games.info and self.games.info.name == target:
            self.games._refresh_share()
        ctl = self.screen_page.ctl
        if ctl.running and ctl.profile_name == target:
            ctl.set_profile(target, profile_dir(target))

    def go_screen(self, game: str, start: bool = False) -> None:
        self.screen_page.refresh_profiles(game)
        self.stack.setCurrentIndex(1)
        if start and not self.screen_page.ctl.running:
            self.screen_page._toggle()

    def showEvent(self, e):
        super().showEvent(e)
        theme.dark_title_bar(self)

    def closeEvent(self, e):
        self.screen_page.ctl.stop()
        self.stop_hook()
        for t in list(self._tasks):
            t.cancelled = True
        super().closeEvent(e)


def _hide_console() -> None:
    """baslat.bat ile açıldıysa arkadaki siyah pencereyi gizle (hata olursa zaten görünür kalır)."""
    if sys.platform != "win32" or not os.environ.get("OYUNCEVIRI_BAT"):
        return
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:  # noqa: BLE001
        pass


def run_gui() -> int:
    if sys.platform == "win32":
        try:   # görev çubuğunda kendi simgemiz görünsün
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Glossa.App")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.QSS)
    app.setWindowIcon(theme.app_icon())
    app.setQuitOnLastWindowClosed(True)
    w = MainWindow()

    def excepthook(t, v, tb):
        detail = "".join(traceback.format_exception(t, v, tb))
        try:
            (APP_DIR / "hata_kaydi.txt").write_text(detail, encoding="utf-8")
        except OSError:
            pass
        w.log(detail)
        QMessageBox.critical(w, "Beklenmeyen hata", f"{t.__name__}: {v}\n\nAyrıntılar Kayıt sayfasında ve hata_kaydi.txt dosyasında.")

    sys.excepthook = excepthook
    w.show()
    _hide_console()
    app.exec()
    return 0


__all__ = ["run_gui", "MainWindow", "slugify"]
