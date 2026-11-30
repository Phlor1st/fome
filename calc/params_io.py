"""Сохранение и загрузка параметров среды в файл.

Файл — обычный JSON в UTF-8: его можно открыть Блокнотом и поправить
руками. Из таких файлов удобно собрать базу материалов (германий,
кремний и т. д.) и продолжать подгонку на следующий день.

Пример файла:

    {
      "format": "fome-parameters",
      "version": 1,
      "name": "germanium",
      "eps_inf": 1.0,
      "film_thickness_nm": 1000000.0,
      "free": {"N0_cm3": 0.0, "m0_me": 1.0, "gamma0_cm1": 100.0},
      "modes": [
        {"Ni_cm3": 1e22, "mi_me": 1.0, "lambda_nm": 200.0,
         "gamma_cm1": 1000.0}
      ],
      "wavelength_range_nm": {"start": 190.0, "stop": 2500.0,
                              "points": 2000}
    }

Пропущенные поля берутся по умолчанию, лишние поля не мешают.
"""

import json
from pathlib import Path

from calc.parameters import (
    DEFAULT_FILM_THICKNESS_NM,
    LIMITS,
    MAX_BOUND_MODES,
    BoundMode,
    FreeCarriers,
    Material,
)

FORMAT_NAME = 'fome-parameters'
FORMAT_VERSION = 1

# Пределы, которых нет в LIMITS: диапазон и число точек как в панели.
RANGE_LIMITS = {
    'start': (1.0, 1e6),
    'stop': (1.0, 1e6),
    'points': (100, 50_000),
}

# Поле файла: (ключ в LIMITS, что написать в сообщении об ошибке).
FREE_FIELDS = {
    'N0_cm3': ('free.concentration_cm3', 'N0'),
    'm0_me': ('free.mass_in_me', 'm0'),
    'gamma0_cm1': ('free.damping_cm1', 'Γ0'),
}
MODE_FIELDS = {
    'Ni_cm3': ('bound.concentration_cm3', 'Ni'),
    'mi_me': ('bound.mass_in_me', 'mi'),
    'lambda_nm': ('bound.wavelength_nm', 'λi'),
    'gamma_cm1': ('bound.damping_cm1', 'Γi'),
}


def get_parameters_dict(material, thickness_nm, wavelength_range=None,
                        name=''):
    """Собирает все параметры в словарь для записи в файл."""
    modes = []
    for mode in material.bound_modes:
        modes.append({
            'Ni_cm3': mode.concentration_cm3,
            'mi_me': mode.mass_in_me,
            'lambda_nm': mode.wavelength_nm,
            'gamma_cm1': mode.damping_cm1,
        })

    params = {
        'format': FORMAT_NAME,
        'version': FORMAT_VERSION,
        'name': name,
        'eps_inf': material.eps_inf,
        'film_thickness_nm': thickness_nm,
        'free': {
            'N0_cm3': material.free.concentration_cm3,
            'm0_me': material.free.mass_in_me,
            'gamma0_cm1': material.free.damping_cm1,
        },
        'modes': modes,
    }
    if wavelength_range is not None:
        start, stop, points = wavelength_range
        params['wavelength_range_nm'] = {
            'start': start,
            'stop': stop,
            'points': points,
        }
    return params


def save_parameters(path, material, thickness_nm, wavelength_range=None):
    """Записывает параметры в JSON-файл; имя материала — имя файла."""
    path = Path(path)
    params = get_parameters_dict(
        material, thickness_nm, wavelength_range, name=path.stem
    )
    text = json.dumps(params, ensure_ascii=False, indent=2)
    path.write_text(text + '\n', encoding='utf-8')


def check_number(value, limits, label):
    """Проверяет, что value — число в пределах limits, и возвращает его.

    Сообщение об ошибке пишется по-русски: файл могли править руками.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label}: ожидается число, а не {value!r}')
    low, high = limits
    if low is not None and value < low:
        raise ValueError(f'{label} = {value:g} меньше допустимого {low:g}')
    if high is not None and value > high:
        raise ValueError(f'{label} = {value:g} больше допустимого {high:g}')
    if label.endswith(('m0', 'mi')) and value <= 0:
        raise ValueError(f'{label} = {value:g}: масса должна быть больше 0')
    return float(value)


def read_fields(section, fields, defaults, prefix):
    """Читает поля одного раздела файла с проверкой пределов."""
    if not isinstance(section, dict):
        raise ValueError(f'{prefix}: ожидается набор полей {{...}}')
    values = {}
    for key, (limits_key, label) in fields.items():
        if key in section:
            values[key] = check_number(
                section[key], LIMITS[limits_key], prefix + label
            )
        else:
            values[key] = defaults[key]
    return values


def get_material(params):
    """Собирает Material из словаря, прочитанного из файла."""
    eps_inf = check_number(
        params.get('eps_inf', 1.0), LIMITS['eps_inf'], 'ε∞'
    )
    if eps_inf <= 0:
        raise ValueError('ε∞ должна быть больше 0')

    free_defaults = {'N0_cm3': 0.0, 'm0_me': 1.0, 'gamma0_cm1': 100.0}
    free = read_fields(
        params.get('free', {}), FREE_FIELDS, free_defaults, ''
    )

    raw_modes = params.get('modes', [])
    if not isinstance(raw_modes, list):
        raise ValueError('modes: ожидается список мод [...]')
    if len(raw_modes) > MAX_BOUND_MODES:
        raise ValueError(
            f'В файле {len(raw_modes)} мод, а программа поддерживает '
            f'не больше {MAX_BOUND_MODES}'
        )
    mode_defaults = {
        'Ni_cm3': 0.0, 'mi_me': 1.0, 'lambda_nm': 200.0, 'gamma_cm1': 1000.0,
    }
    modes = []
    for index, raw in enumerate(raw_modes, start=1):
        values = read_fields(
            raw, MODE_FIELDS, mode_defaults, f'мода {index}: '
        )
        modes.append(BoundMode(
            concentration_cm3=values['Ni_cm3'],
            mass_in_me=values['mi_me'],
            wavelength_nm=values['lambda_nm'],
            damping_cm1=values['gamma_cm1'],
        ))
    if not modes:
        # В панели всегда есть хотя бы одна мода.
        modes.append(BoundMode())

    return Material(
        eps_inf=eps_inf,
        free=FreeCarriers(
            concentration_cm3=free['N0_cm3'],
            mass_in_me=free['m0_me'],
            damping_cm1=free['gamma0_cm1'],
        ),
        bound_modes=modes,
    )


def get_wavelength_range(params):
    """Возвращает (start, stop, points) или None, если его нет."""
    section = params.get('wavelength_range_nm')
    if section is None:
        return None
    if not isinstance(section, dict):
        raise ValueError('wavelength_range_nm: ожидается набор полей {...}')
    values = {}
    for key, limits in RANGE_LIMITS.items():
        if key not in section:
            raise ValueError(f'wavelength_range_nm: нет поля {key}')
        values[key] = check_number(section[key], limits, key)
    if values['start'] >= values['stop']:
        raise ValueError('Начало диапазона должно быть меньше конца')
    if values['points'] != int(values['points']):
        raise ValueError('Число точек должно быть целым')
    return values['start'], values['stop'], int(values['points'])


def load_parameters(path):
    """Читает файл параметров.

    Возвращает (material, thickness_nm, wavelength_range, name);
    wavelength_range равен None, если в файле его нет.
    """
    try:
        params = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as error:
        raise ValueError(
            f'Файл не похож на файл параметров (ошибка JSON в строке '
            f'{error.lineno}: {error.msg})'
        ) from error
    if not isinstance(params, dict):
        raise ValueError('Файл не похож на файл параметров')
    if params.get('format', FORMAT_NAME) != FORMAT_NAME:
        raise ValueError(f'Неизвестный формат файла: {params["format"]!r}')

    material = get_material(params)
    thickness = check_number(
        params.get('film_thickness_nm', DEFAULT_FILM_THICKNESS_NM),
        LIMITS['film_thickness_nm'],
        'Толщина плёнки d',
    )
    wavelength_range = get_wavelength_range(params)
    name = str(params.get('name', Path(path).stem))
    return material, thickness, wavelength_range, name
