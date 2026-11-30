"""Сохранение и загрузка параметров среды в файл."""

import json

import pytest

from calc.parameters import MAX_BOUND_MODES, BoundMode, FreeCarriers, Material
from calc.params_io import load_parameters, save_parameters

NINE_MODES = Material(
    eps_inf=11.7,
    free=FreeCarriers(1.5e21, 0.26, 300.0),
    bound_modes=[
        BoundMode(1e22 * (i + 1), 1.0 + i, 150.0 + 100 * i, -500.0 + 200 * i)
        for i in range(9)
    ],
)


def test_round_trip_keeps_every_parameter(tmp_path):
    """Девять мод сохраняются и читаются без потерь."""
    path = tmp_path / 'germanium.json'
    save_parameters(path, NINE_MODES, 2500.0, (300.0, 1800.0, 4000))
    material, thickness, wavelength_range, name = load_parameters(path)
    assert material == NINE_MODES
    assert thickness == 2500.0
    assert wavelength_range == (300.0, 1800.0, 4000)
    assert name == 'germanium'


def test_file_is_readable_by_hand(tmp_path):
    """Файл — JSON с русскими буквами без экранирования."""
    path = tmp_path / 'кремний.json'
    save_parameters(path, NINE_MODES, 1e6)
    text = path.read_text(encoding='utf-8')
    assert '"name": "кремний"' in text
    assert json.loads(text)['modes'][8]['lambda_nm'] == 950.0


def test_missing_fields_take_defaults(tmp_path):
    """В рукописном файле можно указать только то, что нужно."""
    path = tmp_path / 'glass.json'
    path.write_text('{"eps_inf": 2.25}', encoding='utf-8')
    material, thickness, wavelength_range, _ = load_parameters(path)
    assert material.eps_inf == 2.25
    assert material.free.concentration_cm3 == 0.0
    assert len(material.bound_modes) == 1
    assert thickness == 1e6
    assert wavelength_range is None


@pytest.mark.parametrize('text, words', [
    ('не json', 'JSON'),
    ('{"eps_inf": "много"}', 'ожидается число'),
    ('{"free": {"N0_cm3": 1e30}}', 'N0'),
    ('{"modes": [{"lambda_nm": 50}]}', 'мода 1: λi'),
    ('{"modes": [{"mi_me": 0}]}', 'масса'),
    ('{"film_thickness_nm": 0}', 'Толщина'),
    ('{"wavelength_range_nm": {"start": 900, "stop": 400, "points": 500}}',
     'Начало'),
    ('{"format": "other"}', 'формат'),
])
def test_bad_files_give_clear_message(tmp_path, text, words):
    """Испорченный файл даёт понятную ошибку, а не падение программы."""
    path = tmp_path / 'bad.json'
    path.write_text(text, encoding='utf-8')
    with pytest.raises(ValueError, match=words):
        load_parameters(path)


def test_too_many_modes_rejected(tmp_path):
    """Больше MAX_BOUND_MODES мод программа показать не может."""
    path = tmp_path / 'many.json'
    modes = []
    for _ in range(MAX_BOUND_MODES + 1):
        modes.append({'Ni_cm3': 1e21})
    path.write_text(json.dumps({'modes': modes}), encoding='utf-8')
    with pytest.raises(ValueError, match='мод'):
        load_parameters(path)


def test_panels_restore_from_file(tmp_path):
    """Загрузка в главное окно доходит и до вкладки окна плёнки."""
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication

    from ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.open_film_window()
    panel = window.panel
    panel.set_model(NINE_MODES, 2500.0)
    panel.set_wavelength_range(300.0, 1800.0, 4000)

    path = tmp_path / 'session.json'
    save_parameters(
        path, panel.material(), panel.film_thickness_nm(),
        panel.wavelength_range(),
    )
    panel.set_model(Material(), 1e6)
    panel.set_wavelength_range(190.0, 2500.0, 2000)

    material, thickness, wavelength_range, _ = load_parameters(path)
    panel.set_model(material, thickness)
    panel.set_wavelength_range(*wavelength_range)

    assert panel.mode_count.value() == 9
    assert panel.material() == NINE_MODES
    assert panel.wavelength_range() == (300.0, 1800.0, 4000)
    local = window.film_window.local_panel
    assert local.material() == NINE_MODES
    window.film_window.close()
    window.close()
    assert app is not None
