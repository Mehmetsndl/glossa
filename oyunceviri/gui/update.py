"""Güncelleme bildirimi, indirme ve kurulum; geliştirici bağlantıları."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__, about, updater
from . import theme
from .widgets import nav_icon

CHECK_EVERY_MS = 6 * 60 * 60 * 1000


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


# ------------------------------------------------------------------ geliştirici bağlantıları


class DevLinks(QWidget):
    """Yan menünün altındaki imza: ad + Instagram, GitHub, e-posta simgeleri."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(2, 8, 0, 0)
        v.setSpacing(6)
        t = QLabel(f"Geliştirici · <b>{about.DEVELOPER}</b>")
        t.setObjectName("small")
        v.addWidget(t)
        row = QHBoxLayout()
        row.setSpacing(4)
        for icon, text, url in about.LINKS:
            b = QPushButton()
            b.setObjectName("devLink")
            b.setIcon(nav_icon(icon, theme.TEXT_2 if hasattr(theme, "TEXT_2") else theme.MUTED, 18))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(34, 34)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(text)
            b.clicked.connect(lambda _=False, u=url: open_url(u))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)


class AboutCard(QFrame):
    """Ayarlar sayfasındaki 'Hakkında ve güncellemeler' kartı."""

    def __init__(self, main, updates: "UpdateManager"):
        super().__init__()
        self.main, self.updates = main, updates
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 20)
        v.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(16)
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(64, 64))
        top.addWidget(logo, 0, Qt.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(3)
        name = QLabel("Glossa")
        name.setObjectName("bigName")
        info.addWidget(name)
        sub = QLabel(f"Sürüm {__version__} · oyunları Türkçe oyna")
        sub.setObjectName("muted")
        info.addWidget(sub)
        by = QLabel(f"{about.DEVELOPER} tarafından yapıldı. Öneri, hata bildirimi ya da iş birliği için yaz.")
        by.setObjectName("small")
        by.setWordWrap(True)
        info.addWidget(by)
        top.addLayout(info, 1)
        v.addLayout(top)

        links = QHBoxLayout()
        links.setSpacing(8)
        for icon, text, url in about.LINKS:
            b = QPushButton("  " + text)
            b.setIcon(nav_icon(icon, theme.TEXT, 18))
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, u=url: open_url(u))
            links.addWidget(b)
        links.addStretch(1)
        v.addLayout(links)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"color:{theme.BORDER};")
        v.addWidget(line)

        up = QHBoxLayout()
        up.setSpacing(10)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        up.addWidget(self.status, 1)
        from PySide6.QtWidgets import QCheckBox
        self.auto = QCheckBox("Açılışta denetle")
        self.auto.setChecked(bool(main.cfg.get("guncelleme", {}).get("otomatik", True)))
        self.auto.toggled.connect(lambda on: main.save_value("guncelleme", "otomatik", bool(on)))
        up.addWidget(self.auto)
        self.check_btn = QPushButton("Güncellemeleri denetle")
        self.check_btn.clicked.connect(lambda: updates.check(manual=True))
        up.addWidget(self.check_btn)
        notes = QPushButton("Sürüm notları ↗")
        notes.setObjectName("link")
        notes.clicked.connect(lambda: open_url(about.RELEASES_URL))
        up.addWidget(notes)
        v.addLayout(up)

        if updater.can_self_install():
            imp = QHBoxLayout()
            lb = QLabel("Eski OyunCeviri klasörünü kullandıysan ayarlarını, çevirilerini ve paketlerini aktarabilirsin.")
            lb.setObjectName("small")
            lb.setWordWrap(True)
            imp.addWidget(lb, 1)
            imp.addWidget(_btn("Eski kurulumdan aktar", lambda: import_old_install(main)))
            v.addLayout(imp)

        updates.state_changed.connect(self.status.setText)
        self.status.setText(updates.state)


def _btn(text, slot, name=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.clicked.connect(slot)
    return b


# ------------------------------------------------------------------ bildirim şeridi ve pencere


class UpdateBanner(QFrame):
    """İçerik alanının üstünde beliren ince şerit: 'Glossa 0.3.1 hazır'."""

    def __init__(self, updates: "UpdateManager"):
        super().__init__()
        self.updates = updates
        self.setObjectName("updateBar")
        h = QHBoxLayout(self)
        h.setContentsMargins(20, 9, 14, 9)
        h.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(nav_icon("indir", "#ffffff", 18).pixmap(18, 18))
        h.addWidget(ic)
        self.text = QLabel("")
        self.text.setObjectName("updateText")
        h.addWidget(self.text, 1)
        h.addWidget(_btn("Yenilikler", lambda: updates.show_dialog(), "updateGhost"))
        self.go = _btn("Şimdi güncelle", lambda: updates.show_dialog(start=True), "updateGo")
        h.addWidget(self.go)
        close = _btn("✕", self.hide, "updateGhost")
        close.setToolTip("Sonra hatırlat")
        close.setFixedWidth(34)
        h.addWidget(close)
        self.hide()

    def show_release(self, rel: updater.Release) -> None:
        self.text.setText(f"<b>Glossa {rel.version}</b> hazır. Şu an {__version__} kullanıyorsun.")
        self.go.setText("Şimdi güncelle" if updater.can_self_install() else "İndir")
        self.show()


class UpdateDialog(QDialog):
    progress = Signal(int, int)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, parent, rel: updater.Release, manager: "UpdateManager"):
        super().__init__(parent)
        self.rel, self.manager = rel, manager
        self._cancel = False
        self._running = False
        self.setWindowTitle("Glossa güncellemesi")
        self.setMinimumSize(560, 440)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 22, 24, 20)
        v.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(48, 48))
        head.addWidget(logo)
        hv = QVBoxLayout()
        hv.setSpacing(2)
        t = QLabel(f"Glossa {rel.version}")
        t.setObjectName("bigName")
        hv.addWidget(t)
        size = f" · {rel.asset_size / 1048576:.0f} MB" if rel.asset_size else ""
        s = QLabel(f"Kurulu sürüm {__version__}{size}")
        s.setObjectName("muted")
        hv.addWidget(s)
        head.addLayout(hv, 1)
        v.addLayout(head)

        notes = QTextBrowser()
        notes.setObjectName("notes")
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(rel.notes or "Bu sürüm için not yazılmamış.")
        v.addWidget(notes, 1)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.hide()
        v.addWidget(self.bar)
        self.info = QLabel("")
        self.info.setObjectName("small")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        if updater.can_self_install():
            self.info.setText("Güncelleme indirilir, Glossa kısa süre kapanıp yeni sürümle yeniden açılır. "
                              "Ayarların ve çevirilerin korunur.")
        else:
            self.info.setText("Kaynak koddan çalıştırıyorsun; kurulum dosyası sürüm sayfasından indirilebilir.")

        row = QHBoxLayout()
        self.skip = _btn("Bu sürümü atla", self._skip_version, "link")
        row.addWidget(self.skip)
        row.addStretch(1)
        self.later = _btn("Sonra", self.reject)
        row.addWidget(self.later)
        self.go = _btn("Şimdi güncelle" if updater.can_self_install() else "Sürüm sayfasını aç", self._go, "primary")
        row.addWidget(self.go)
        v.addLayout(row)

        self.progress.connect(self._on_progress)
        self.finished_ok.connect(self._install)
        self.failed.connect(self._on_failed)

    def _skip_version(self):
        self.manager.main.save_value("guncelleme", "atla", self.rel.version)
        self.manager.main.cfg.setdefault("guncelleme", {})["atla"] = self.rel.version
        self.manager.banner.hide()
        self.reject()

    def _go(self):
        if not updater.can_self_install() or not self.rel.asset_url:
            open_url(self.rel.page)
            self.accept()
            return
        self._running = True
        self.go.setEnabled(False)
        self.skip.setEnabled(False)
        self.later.setText("Durdur")
        self.bar.show()
        self.info.setText("İndiriliyor…")

        def work():
            try:
                path = updater.download(self.rel, progress=lambda a, b: self.progress.emit(a, b),
                                        cancelled=lambda: self._cancel)
                self.finished_ok.emit(str(path))
            except updater.UpdateError as e:
                self.failed.emit(str(e))
            except Exception as e:  # noqa: BLE001
                self.failed.emit(f"{type(e).__name__}: {e}")

        threading.Thread(target=work, daemon=True).start()

    def _on_progress(self, got: int, total: int):
        if total:
            self.bar.setValue(int(got * 100 / total))
            self.info.setText(f"İndiriliyor… {got / 1048576:.1f} / {total / 1048576:.1f} MB")
        else:
            self.bar.setRange(0, 0)
            self.info.setText(f"İndiriliyor… {got / 1048576:.1f} MB")

    def _on_failed(self, msg: str):
        self._running = False
        self.bar.hide()
        self.go.setEnabled(True)
        self.skip.setEnabled(True)
        self.later.setText("Sonra")
        self.go.setText("Tekrar dene")
        self.info.setText(msg)

    def _install(self, path: str):
        self.info.setText("Kurulum başlatılıyor, Glossa yeniden açılacak…")
        self.bar.setValue(100)
        try:
            updater.launch_installer(Path(path))
        except Exception as e:  # noqa: BLE001
            self._on_failed(f"Kurulum başlatılamadı: {e}")
            return
        QTimer.singleShot(400, self.manager.quit_for_update)

    def reject(self):
        if self._running:
            self._cancel = True
            return
        super().reject()


class UpdateManager(QObject):
    found = Signal(object)
    state_changed = Signal(str)
    _result = Signal(object, str, bool)

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.release: updater.Release | None = None
        self.state = f"Glossa {__version__}"
        self.banner = UpdateBanner(self)
        self._checking = False
        self._result.connect(self._on_result)
        self.timer = QTimer(self, interval=CHECK_EVERY_MS, timeout=self.check)
        updater.cleanup_old()

    def start(self) -> None:
        if self.main.cfg.get("guncelleme", {}).get("otomatik", True):
            QTimer.singleShot(4000, self.check)
            self.timer.start()

    def _set_state(self, s: str) -> None:
        self.state = s
        self.state_changed.emit(s)

    def check(self, manual: bool = False) -> None:
        if self._checking:
            return
        self._checking = True
        self._set_state("Güncellemeler denetleniyor…")
        skip = "" if manual else str(self.main.cfg.get("guncelleme", {}).get("atla", ""))

        def work():
            try:
                rel = updater.check(skip=skip)
                self._result.emit(rel, "", manual)
            except updater.UpdateError as e:
                self._result.emit(None, str(e), manual)
            except Exception as e:  # noqa: BLE001
                self._result.emit(None, f"{type(e).__name__}: {e}", manual)

        threading.Thread(target=work, daemon=True).start()

    def _on_result(self, rel, err: str, manual: bool) -> None:
        self._checking = False
        if err:
            self._set_state(f"Güncelleme denetlenemedi. {err}")
            if manual:
                QMessageBox.information(self.main, "Güncelleme", err)
            return
        if rel is None:
            self._set_state(f"Glossa {__version__} · en güncel sürümü kullanıyorsun.")
            if manual:
                self.main.toast("En güncel sürümü kullanıyorsun.")
            return
        self.release = rel
        self._set_state(f"Yeni sürüm hazır: Glossa {rel.version}")
        self.banner.show_release(rel)
        self.found.emit(rel)
        if manual:
            self.show_dialog()

    def show_dialog(self, start: bool = False) -> None:
        if not self.release:
            return
        d = UpdateDialog(self.main, self.release, self)
        if start:
            QTimer.singleShot(0, d._go)
        d.exec()

    def quit_for_update(self) -> None:
        self.main._updating = True
        self.main.close()
        QApplication.quit()


# ------------------------------------------------------------------ eski klasörden taşıma


def import_old_install(main, folder: str | None = None) -> bool:
    """Zip sürümündeki OyunCeviri klasöründen ayarları, profilleri ve araçları kopyalar."""
    from ..config import APP_DIR, CONFIG_PATH
    if folder is None:
        guess = Path.home() / "Downloads" / "OyunCeviri"
        folder = QFileDialog.getExistingDirectory(main, "Eski OyunCeviri klasörünü seç",
                                                  str(guess if guess.is_dir() else Path.home()))
    if not folder:
        return False
    src = Path(folder)
    if not (src / "ayarlar.toml").is_file() and not (src / "profiller").is_dir():
        QMessageBox.warning(main, "Aktarılamadı",
                            "Bu klasörde ayarlar.toml ya da profiller klasörü yok. "
                            "İçinde baslat.bat olan OyunCeviri klasörünü seç.")
        return False
    if src.resolve() == APP_DIR.resolve():
        return False
    copied = []
    if (src / "ayarlar.toml").is_file():
        if CONFIG_PATH.exists():
            shutil.copy2(CONFIG_PATH, CONFIG_PATH.with_name("ayarlar.yedek.toml"))
        shutil.copy2(src / "ayarlar.toml", CONFIG_PATH)
        copied.append("ayarlar")
    for name in ("profiller", "araclar", "indirilenler"):
        if (src / name).is_dir():
            shutil.copytree(src / name, APP_DIR / name, dirs_exist_ok=True)
            copied.append(name)
    main.reload_config()
    for page in ("games", "store"):
        p = getattr(main, page, None)
        if p is not None and hasattr(p, "refresh"):
            try:
                p.refresh()
            except Exception:  # noqa: BLE001
                pass
    QMessageBox.information(main, "Aktarıldı",
                            "Aktarıldı: " + ", ".join(copied) + ".\nEski klasörü artık silebilirsin.")
    return True
