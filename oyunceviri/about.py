"""Glossa'yı yapan kişi ve bağlantılar. Program içinde ve kurulumda gösterilir."""

DEVELOPER = "Mehmet"                  # görünen ad (soyadını eklemek istersen buraya yaz)
EMAIL = "lidnesdev@gmail.com"
INSTAGRAM = "mehmet__sndl"
GITHUB_USER = "Mehmetsndl"

APP_REPO = "Mehmetsndl/glossa"          # program ve güncellemeler (GitHub Releases)
LIBRARY_REPO = "Mehmetsndl/glossa-library"

INSTAGRAM_URL = f"https://instagram.com/{INSTAGRAM}"
GITHUB_URL = f"https://github.com/{GITHUB_USER}"
APP_URL = f"https://github.com/{APP_REPO}"
RELEASES_URL = f"{APP_URL}/releases"
ISSUES_URL = f"{APP_URL}/issues"
MAIL_URL = f"mailto:{EMAIL}?subject=Glossa"

# (simge adı, görünen metin, bağlantı)
LINKS = [
    ("instagram", f"@{INSTAGRAM}", INSTAGRAM_URL),
    ("github", f"github.com/{GITHUB_USER}", GITHUB_URL),
    ("mail", EMAIL, MAIL_URL),
]
