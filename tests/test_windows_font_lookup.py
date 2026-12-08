import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows font registry')


def test_lookup_finds_current_user_font_without_replacing_it(tmp_path, monkeypatch):
    import winreg
    from template_system.adapters.font_lookup import windows_font
    user_root = tmp_path / 'user'
    font = user_root / 'Microsoft' / 'Windows' / 'Fonts' / 'custom.ttf'
    font.parent.mkdir(parents=True)
    font.write_bytes(b'font')
    monkeypatch.setenv('LOCALAPPDATA', str(user_root))

    class Key:
        def __init__(self, hive): self.hive = hive
        def __enter__(self): return self
        def __exit__(self, *args): pass
    def open_key(hive, path): return Key(hive)
    def enum_value(key, index):
        if key.hive == winreg.HKEY_CURRENT_USER and index == 0:
            return ('My Personal Font (TrueType)', 'custom.ttf', winreg.REG_SZ)
        raise OSError('end of values')
    monkeypatch.setattr(winreg, 'OpenKey', open_key)
    monkeypatch.setattr(winreg, 'EnumValue', enum_value)
    assert windows_font('My Personal Font') == (font, False)


def test_missing_user_registry_does_not_hide_machine_font(tmp_path, monkeypatch):
    import winreg
    from template_system.adapters.font_lookup import windows_font
    font = tmp_path / 'MachineFont.ttf'
    font.write_bytes(b'font')
    class Key:
        def __enter__(self): return self
        def __exit__(self, *args): pass
    def open_key(hive, path):
        if hive == winreg.HKEY_CURRENT_USER:
            raise FileNotFoundError('no per-user fonts')
        return Key()
    def enum_value(key, index):
        if index == 0:
            return ('Machine Font (TrueType)', str(font), winreg.REG_SZ)
        raise OSError('end of values')
    monkeypatch.setattr(winreg, 'OpenKey', open_key)
    monkeypatch.setattr(winreg, 'EnumValue', enum_value)
    assert windows_font('Machine Font') == (font, False)


def test_caption_reapply_can_use_an_installed_user_font(tmp_path, monkeypatch):
    import app
    from template_system.adapters import font_lookup
    font = tmp_path / 'Custom.ttf'
    font.write_bytes(b'font')
    monkeypatch.setattr(font_lookup, 'windows_font', lambda family: (font, False))
    assert app._template_caption_fonts_dir({}, tmp_path, 'Custom') == str(tmp_path)
