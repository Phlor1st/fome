"""Сверка расчёта с опубликованными измерениями.

Запуск из корня проекта:
    python validation/validate.py

Данные — из открытой базы refractiveindex.info (CC0), лежат в validation/data/
вместе со ссылками на статьи. Графики пишутся в validation/figures/,
числа — в validation/results.json.

1. Кварцевое стекло: формула Селмейера (Malitson 1965) — это модель Лоренца
   без затухания. Переводим её коэффициенты в параметры программы
   и сравниваем n(λ) с формулой Malitson и с независимым измерением Arosa 2020.
   Там же: T и R пластины 1 мм и отражение под углом (формулы Френеля в форме sin/tan).
2. Золото: модель Друде с параметрами из справочника (плотность и удельное
   сопротивление), без подгонки. Сравниваем n, k и R₁₂ с четырьмя измерениями.
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from calc.angular_spectrum import calculate_angular_spectrum
from calc.constants import ELECTRON_CHARGE, ELECTRON_MASS, N_AIR, SPEED_OF_LIGHT
from calc.parameters import BoundMode, FreeCarriers, Material
from calc.plasma_frequency import free_plasma_frequency
from calc.spectrum import calculate_spectrum

DATA = Path(__file__).resolve().parent / "data"
FIGURES = Path(__file__).resolve().parent / "figures"

plt.rcParams.update({
    "font.size": 10,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "figure.dpi": 100,
    "savefig.dpi": 200,
    "legend.fontsize": 9,
})


# ---------- чтение файлов refractiveindex.info ----------

def read_tabulated_nk(name):
    """Таблица «λ [мкм]  n  k» из yml-файла базы."""
    rows = []
    in_data = False
    for line in (DATA / name).read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("data: |"):
            in_data = True
            continue
        if in_data:
            parts = line.split()
            if len(parts) != 3:
                break
            rows.append([float(x) for x in parts])
    table = np.array(rows)
    return table[:, 0] * 1000.0, table[:, 1], table[:, 2]  # λ в нм


def read_sellmeier(name):
    """Коэффициенты «formula 1»: n² − 1 = Σ Bᵢλ²/(λ² − Cᵢ²), λ и Cᵢ в мкм."""
    text = (DATA / name).read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if "coefficients:" in l)
    values = [float(x) for x in line.split(":")[1].split()]
    pairs = list(zip(values[1::2], values[2::2]))  # (B, C)
    return values[0], pairs


def sellmeier_n(wavelength_nm, pairs):
    lam = wavelength_nm / 1000.0
    eps = 1.0 + sum(b * lam**2 / (lam**2 - c**2) for b, c in pairs)
    return np.sqrt(eps)


# ---------- перевод внешних параметров в параметры программы ----------

def concentration_for_strength(strength, wavelength_nm, mass_in_me=1.0):
    """N осциллятора Лоренца, при котором его вклад равен B·νᵢ²/(νᵢ² − ν²).

    В программе вклад моды (ε∞ сокращается) равен
    4πNe²/(m(2πc)²) / (νᵢ² − ν² − iνΓ), откуда N = B·νᵢ²·m(2πc)²/(4πe²).
    Константы — те же, что в программе.
    """
    nu = 1e7 / wavelength_nm
    mass = mass_in_me * ELECTRON_MASS
    return strength * nu**2 * mass * (2 * np.pi * SPEED_OF_LIGHT) ** 2 / (4 * np.pi * ELECTRON_CHARGE**2)


def silica_material():
    """Кварцевое стекло: три моды Лоренца без затухания (Malitson 1965)."""
    _, pairs = read_sellmeier("SiO2_Malitson.yml")
    modes = []
    for b, c in pairs:
        wavelength_nm = c * 1000.0
        modes.append(BoundMode(
            concentration_cm3=concentration_for_strength(b, wavelength_nm),
            mass_in_me=1.0,
            wavelength_nm=wavelength_nm,
            damping_cm1=0.0,
        ))
    return Material(eps_inf=1.0, free=FreeCarriers(concentration_cm3=0.0), bound_modes=modes)


# Справочные данные золота (SI)
GOLD_DENSITY_G_CM3 = 19.30
GOLD_MOLAR_MASS = 196.967
GOLD_RESISTIVITY_OHM_M = 2.214e-8  # CRC Handbook, 293 K
AVOGADRO = 6.02214076e23
E_SI = 1.602176634e-19
ME_SI = 9.1093837e-31
C_CM_S = 2.99792458e10


def gold_parameters():
    """N₀ — один свободный электрон на атом; Γ₀ = 1/(2πcτ), τ = m/(ρ n e²)."""
    concentration_cm3 = GOLD_DENSITY_G_CM3 * AVOGADRO / GOLD_MOLAR_MASS
    tau_s = ME_SI / (GOLD_RESISTIVITY_OHM_M * concentration_cm3 * 1e6 * E_SI**2)
    damping_cm1 = 1.0 / (2 * np.pi * C_CM_S * tau_s)
    return concentration_cm3, tau_s, damping_cm1


def gold_material():
    concentration, _, damping = gold_parameters()
    return Material(
        eps_inf=1.0,
        free=FreeCarriers(concentration_cm3=concentration, mass_in_me=1.0, damping_cm1=damping),
        bound_modes=[BoundMode(concentration_cm3=0.0)],
    )


def normal_reflectance(n, k):
    N = n + 1j * k
    return np.abs((N_AIR - N) / (N_AIR + N)) ** 2


# ---------- 1. кварцевое стекло ----------

def validate_silica(results):
    material = silica_material()
    wavelengths = np.linspace(210, 3710, 3501)  # диапазон формулы Malitson
    spectrum = calculate_spectrum(material, wavelengths, film_thickness_nm=1e6)
    n_malitson = sellmeier_n(wavelengths, read_sellmeier("SiO2_Malitson.yml")[1])
    in_arosa = (wavelengths >= 260) & (wavelengths <= 1700)
    n_arosa = sellmeier_n(wavelengths[in_arosa], read_sellmeier("SiO2_Arosa.yml")[1])

    n_rel = spectrum.n / N_AIR.real  # показатель относительно воздуха
    T_plate = 2 * n_rel / (n_rel**2 + 1) * 100  # без поглощения: T = (1−R)/(1+R) = 2n/(n²+1)
    lines = {
        "589.3": float(np.interp(589.3, wavelengths, spectrum.n)),
        "632.8": float(np.interp(632.8, wavelengths, spectrum.n)),
    }
    results["silica"] = {
        "modes": [
            {"N_cm3": m.concentration_cm3, "lambda_nm": m.wavelength_nm, "m_me": m.mass_in_me, "Gamma_cm1": m.damping_cm1}
            for m in material.bound_modes
        ],
        "max_abs_dn_vs_malitson": float(np.max(np.abs(spectrum.n - n_malitson))),
        "max_abs_dn_vs_arosa": float(np.max(np.abs(spectrum.n[in_arosa] - n_arosa))),
        "rms_dn_vs_arosa": float(np.sqrt(np.mean((spectrum.n[in_arosa] - n_arosa) ** 2))),
        "max_k": float(np.max(np.abs(spectrum.k))),
        "n_at": lines,
        "T_plate_589": float(np.interp(589.3, wavelengths, spectrum.film_T_percent)),
        "R_plate_589": float(np.interp(589.3, wavelengths, spectrum.film_R_percent)),
        "max_abs_dT_vs_analytic": float(np.max(np.abs(spectrum.film_T_percent - T_plate))),
        "max_abs_T_plus_R_minus_100": float(np.max(np.abs(spectrum.film_T_percent + spectrum.film_R_percent - 100))),
    }

    fig, (top, bottom) = plt.subplots(2, 1, figsize=(6.3, 5.2), sharex=True,
                                      gridspec_kw={"height_ratios": [2, 1]})
    top.plot(wavelengths, spectrum.n, lw=2.2, color="C0", label="программа (3 моды Лоренца, Γ = 0)")
    top.plot(wavelengths, n_malitson, "--", lw=1.2, color="k", label="Malitson 1965 (измерение, формула)")
    top.plot(wavelengths[in_arosa][::60], n_arosa[::60], "o", ms=4, mfc="none", color="C3",
             label="Arosa 2020 (независимое измерение)")
    top.set_ylabel("n")
    top.legend()
    top.set_title("Кварцевое стекло: показатель преломления")
    bottom.plot(wavelengths[in_arosa], (spectrum.n[in_arosa] - n_arosa) * 1e4, color="C3", label="n − n(Arosa)")
    bottom.axhline(0, color="k", lw=0.8)
    bottom.set_ylabel("Δn · 10⁴")
    bottom.set_xlabel("Длина волны λ, нм")
    dn_malitson = np.max(np.abs(spectrum.n - n_malitson))
    bottom.text(0.98, 0.1, f"|n − n(Malitson)| ≤ {dn_malitson:.0e} во всём диапазоне",
                transform=bottom.transAxes, ha="right", fontsize=9)
    bottom.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(FIGURES / "silica_n.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.3, 3.4))
    ax.plot(wavelengths, spectrum.film_T_percent, lw=2.2, color="C0", label="T программы")
    ax.plot(wavelengths[::150], T_plate[::150], "o", ms=4, mfc="none", color="k", label="T = 2n/(n²+1), n отн. воздуха")
    ax.plot(wavelengths, spectrum.film_R_percent, lw=2.2, color="C3", label="R программы")
    ax.plot(wavelengths, 100 - spectrum.film_T_percent, ":", color="k", lw=1.2, label="100 − T")
    ax.set_xlabel("Длина волны λ, нм")
    ax.set_ylabel("%")
    ax.set_title("Пластина кварцевого стекла, d = 1 мм")
    ax.legend(ncol=2, loc="center right")
    fig.tight_layout()
    fig.savefig(FIGURES / "silica_plate.png")
    plt.close(fig)

    # Падение под углом, λ = 632,8 нм: формулы Френеля в форме sin/tan
    angular = calculate_angular_spectrum(material, 632.8)
    n = angular.N.real / N_AIR.real
    theta = np.radians(angular.angle_deg[:-1])  # 90° исключаем: 0/0 в формуле tan
    theta_t = np.arcsin(np.sin(theta) / n)
    with np.errstate(invalid="ignore", divide="ignore"):
        rs = -np.sin(theta - theta_t) / np.sin(theta + theta_t)
        rp = np.tan(theta - theta_t) / np.tan(theta + theta_t)
        rs[0] = -(n - 1) / (n + 1)
        rp[0] = (n - 1) / (n + 1)
    brewster_program = float(angular.angle_deg[np.argmin(angular.R_tm)])
    brewster_theory = float(np.degrees(np.arctan(n)))
    results["silica"]["angular_632"] = {
        "n": float(angular.N.real),
        "brewster_program_deg": brewster_program,
        "brewster_theory_deg": brewster_theory,
        "max_abs_dR_te": float(np.max(np.abs(angular.R_te[:-1] - rs**2))),
        "max_abs_dR_tm": float(np.max(np.abs(angular.R_tm[:-1] - rp**2))),
        "R_te_45": float(np.interp(45, angular.angle_deg, angular.R_te)),
        "R_tm_45": float(np.interp(45, angular.angle_deg, angular.R_tm)),
    }

    fig, ax = plt.subplots(figsize=(6.3, 3.4))
    ax.plot(angular.angle_deg, angular.R_te, lw=2.2, color="C0", label="R TE программы")
    ax.plot(angular.angle_deg, angular.R_tm, lw=2.2, color="C3", label="R TM программы")
    step = slice(0, None, 45)
    ax.plot(np.degrees(theta)[step], (rs**2)[step], "o", ms=4, mfc="none", color="k",
            label="Френель: sin²(θ−θₜ)/sin²(θ+θₜ)")
    ax.plot(np.degrees(theta)[step], (rp**2)[step], "s", ms=4, mfc="none", color="k",
            label="Френель: tan²(θ−θₜ)/tan²(θ+θₜ)")
    ax.axvline(brewster_theory, color="gray", lw=1, ls="--")
    ax.text(brewster_theory - 1, 0.42, f"угол Брюстера\narctg n = {brewster_theory:.2f}°", ha="right", fontsize=9)
    ax.set_xlabel("Угол падения θ, °")
    ax.set_ylabel("R")
    ax.set_xlim(0, 90)
    ax.set_title("Кварцевое стекло, λ = 632,8 нм")
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(FIGURES / "silica_angle.png")
    plt.close(fig)


# ---------- 2. золото ----------

GOLD_DATASETS = [
    ("Au_Johnson.yml", "Johnson, Christy 1972", "o"),
    ("Au_Babar.yml", "Babar, Weaver 2015", "^"),
    ("Au_Olmon-ev.yml", "Olmon et al. 2012", "s"),
    ("Au_Ordal.yml", "Ordal et al. 1987", "D"),
]


def validate_gold(results):
    material = gold_material()
    concentration, tau, damping = gold_parameters()
    wavelengths = np.geomspace(190, 300_000, 4000)
    spectrum = calculate_spectrum(material, wavelengths, film_thickness_nm=100)

    gold = {
        "N0_cm3": concentration,
        "tau_s": tau,
        "Gamma0_cm1": damping,
        "Omega_p0_cm1": free_plasma_frequency(material),
        "datasets": {},
        "table": {},
    }
    table_points_nm = [1000, 2000, 5000, 10_000]
    for point in table_points_nm:
        gold["table"][str(point)] = {"программа": {
            "n": float(np.interp(point, wavelengths, spectrum.n)),
            "k": float(np.interp(point, wavelengths, spectrum.k)),
            "R": float(np.interp(point, wavelengths, spectrum.R12) * 100),
        }}

    fig, (ax_n, ax_k) = plt.subplots(1, 2, figsize=(6.6, 3.5))
    fig_r, (ax_r, ax_dr) = plt.subplots(2, 1, figsize=(6.3, 5.0), sharex=True,
                                        gridspec_kw={"height_ratios": [2, 1]})
    for ax, values, label in ((ax_n, spectrum.n, "n"), (ax_k, spectrum.k, "k")):
        ax.loglog(wavelengths / 1000, values, color="C0", lw=2.2, label="программа (Друде)")
        ax.set_xlabel("λ, мкм")
        ax.set_ylabel(label)
        ax.axvspan(0.19, 0.6, color="gold", alpha=0.15, lw=0)
    R_model = spectrum.R12 * 100
    ax_r.semilogx(wavelengths / 1000, R_model, color="C0", lw=2.2, label="программа (Друде)")
    ax_r.axvspan(0.19, 0.6, color="gold", alpha=0.15, lw=0)
    ax_dr.axvspan(0.19, 0.6, color="gold", alpha=0.15, lw=0)

    for file_name, label, marker in GOLD_DATASETS:
        lam, n_exp, k_exp = read_tabulated_nk(file_name)
        n_model = np.interp(lam, wavelengths, spectrum.n)
        k_model = np.interp(lam, wavelengths, spectrum.k)
        R_exp = normal_reflectance(n_exp, k_exp) * 100
        R_mod = np.interp(lam, wavelengths, R_model)
        ir = (lam >= 1000) & (lam <= 20_000)
        visible = (lam >= 400) & (lam <= 500)
        entry = {"range_um": [float(lam.min() / 1000), float(lam.max() / 1000)], "points": int(len(lam))}
        if ir.any():
            entry["ir_1_20um"] = {
                "points": int(ir.sum()),
                "median_rel_dk_percent": float(np.median(np.abs(k_model[ir] / k_exp[ir] - 1)) * 100),
                "median_rel_dn_percent": float(np.median(np.abs(n_model[ir] / n_exp[ir] - 1)) * 100),
                "max_abs_dR_pp": float(np.max(np.abs(R_mod[ir] - R_exp[ir]))),
                "mean_R_exp": float(np.mean(R_exp[ir])),
            }
        if visible.any():
            entry["visible_400_500nm_max_abs_dR_pp"] = float(np.max(np.abs(R_mod[visible] - R_exp[visible])))
        gold["datasets"][label] = entry
        for point in table_points_nm:
            if lam.min() <= point <= lam.max():
                n_point = float(np.exp(np.interp(np.log(point), np.log(lam), np.log(n_exp))))
                k_point = float(np.exp(np.interp(np.log(point), np.log(lam), np.log(k_exp))))
                gold["table"][str(point)][label] = {
                    "n": n_point, "k": k_point, "R": float(normal_reflectance(n_point, k_point) * 100),
                }

        style = dict(ls="none", marker=marker, ms=3.5, mfc="none", mew=0.8, label=label)
        ax_n.loglog(lam / 1000, n_exp, **style)
        ax_k.loglog(lam / 1000, k_exp, **style)
        ax_r.semilogx(lam / 1000, R_exp, **style)
        ax_dr.semilogx(lam / 1000, R_mod - R_exp, **style)

    ax_k.legend(loc="upper left", fontsize=8)
    arrow = dict(arrowstyle="->", color="0.3", lw=0.8)
    ax_n.annotate("межзонные переходы\n(нет в модели)", xy=(0.4, 0.03), xytext=(4, 0.006),
                  ha="center", fontsize=8, arrowprops=arrow)
    fig.suptitle("Золото: модель Друде (без подгонки) и измерения")
    fig.tight_layout()
    fig.savefig(FIGURES / "gold_nk.png")
    plt.close(fig)

    ax_r.set_ylabel("R₁₂, %")
    ax_r.set_title("Золото: отражение при нормальном падении")
    ax_r.legend(loc="lower right", fontsize=8)
    ax_r.annotate("межзонные переходы\n(нет в модели)", xy=(0.4, 45), xytext=(3, 65),
                  ha="center", fontsize=8, arrowprops=arrow)
    ax_dr.axhline(0, color="k", lw=0.8)
    ax_dr.set_ylabel("R(программа) − R(опыт),\nп.п.", fontsize=9)
    ax_dr.set_xlabel("λ, мкм")
    ax_dr.set_ylim(-3, 3)
    fig_r.tight_layout()
    fig_r.savefig(FIGURES / "gold_R.png")
    plt.close(fig_r)

    results["gold"] = gold


def main():
    FIGURES.mkdir(exist_ok=True)
    results = {}
    validate_silica(results)
    validate_gold(results)
    out = Path(__file__).resolve().parent / "results.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
