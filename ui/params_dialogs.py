"""Диалоги «Сохранить параметры» и «Загрузить параметры».

Общие для главного окна и окна плёнки: оба работают с панелью
параметров главного окна, а окно плёнки получает изменения через
синхронизацию панелей.
"""

from PySide6.QtWidgets import QFileDialog, QMessageBox

from calc.params_io import load_parameters, save_parameters

FILE_FILTER = 'Параметры (*.json);;Все файлы (*)'


def save_parameters_dialog(parent, panel):
    """Спрашивает имя файла и сохраняет в него параметры панели."""
    path, _ = QFileDialog.getSaveFileName(
        parent, 'Сохранить параметры', 'material.json', FILE_FILTER
    )
    if not path:
        return None
    if not path.lower().endswith('.json'):
        path += '.json'
    try:
        save_parameters(
            path,
            panel.material(),
            panel.film_thickness_nm(),
            panel.wavelength_range(),
        )
    except OSError as error:
        QMessageBox.warning(parent, 'Сохранение параметров', str(error))
        return None
    return path


def load_parameters_dialog(parent, panel):
    """Спрашивает файл и подставляет параметры из него в панель."""
    path, _ = QFileDialog.getOpenFileName(
        parent, 'Загрузить параметры', '', FILE_FILTER
    )
    if not path:
        return None
    try:
        material, thickness, wavelength_range, name = load_parameters(path)
    except (OSError, ValueError) as error:
        QMessageBox.warning(
            parent, 'Загрузка параметров',
            f'Не удалось загрузить параметры:\n{error}',
        )
        return None
    panel.set_model(material, thickness)
    if wavelength_range is not None:
        panel.set_wavelength_range(*wavelength_range)
    return name
