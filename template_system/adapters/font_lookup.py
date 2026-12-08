"""Find Windows fonts for drawtext without relying on fontconfig."""
import os
from pathlib import Path


def windows_font(family: str) -> tuple[Path | None, bool]:
    if os.name != "nt":
        return None, False
    import winreg

    bundled_dir = Path(__file__).resolve().parents[2] / "fonts"
    bundled_names = {"anton": "Anton-Regular.ttf", "anton regular": "Anton-Regular.ttf",
                     "montserrat": "Montserrat-ExtraBold.ttf",
                     "montserrat extrabold": "Montserrat-ExtraBold.ttf",
                     "noto serif bold": "NotoSerif-Bold.ttf"}
    bundled = bundled_names.get(family.strip().casefold())
    if bundled and (bundled_dir / bundled).is_file():
        return bundled_dir / bundled, False
    user_fonts = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Microsoft" / "Windows" / "Fonts"
    machine_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for hive, fonts_dir in ((winreg.HKEY_CURRENT_USER, user_fonts), (winreg.HKEY_LOCAL_MACHINE, machine_fonts)):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                index = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    display = name.rsplit(" (", 1)[0].strip()
                    if display.casefold() != family.strip().casefold() or not isinstance(value, str):
                        continue
                    candidate = Path(value)
                    if not candidate.is_absolute():
                        candidate = fonts_dir / candidate
                    if candidate.is_file():
                        return candidate, False
        except OSError:
            continue
    fallback = bundled_dir / "Montserrat-ExtraBold.ttf"
    return (fallback, True) if fallback.is_file() else (None, True)
