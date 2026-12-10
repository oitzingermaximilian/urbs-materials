"""
Unified Technology Park CAPEX (MEUR/MW) & LCOE (EUR/MWh) Plotter (2025–2050)
===========================================================================
Plots continuous piecewise-linear cost trajectories across 2025–2050 for the
entire technology park:
  - Shaded min–max ranges (with median trajectory) across the 7 supply-chain sourcing
    options for Solar PV, Onshore wind, and Offshore wind (from Input_urbsextensionv1.xlsx).
  - Piecewise-linear trajectories connecting the milestone vintages (2024, 2030, 2040, 2050)
    for Hydro RoR, Hydro reservoir, Biomass, Nuclear, Gas CCGT, Hard coal, Lignite,
    Gas CCGT w/ CCUS, Hard coal w/ CCUS, Lignite w/ CCUS, and Oil
    (from Input/urbs_intertemporal_master_vintages.xlsx).

Generates two standalone single-panel figures (Advances in Applied Energy style):
  1. Fig_TechPark_CAPEX_MEUR_per_MW.pdf
  2. Fig_TechPark_LCOE_EUR_per_MWh.pdf
"""

import argparse
import ctypes
import os
import re
import shutil
import tempfile
from pathlib import Path

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MaxNLocator, MultipleLocator

# =====================================================================
# 1. CONFIGURATION & MATPLOTLIB STYLE
# =====================================================================
try:
    import scienceplots  # noqa: F401
    plt.style.use(["science", "ieee", "no-latex"])
except Exception:
    pass

plt.rcParams.update(
    {
        "text.usetex": False,
        "font.family": "serif",
        "font.serif": ["STIXGeneral", "Times New Roman", "DejaVu Serif"],
        "mathtext.fontset": "cm",
        "pgf.rcfonts": False,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }
)

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_MASTER_PATH = PROJECT_DIR / "Input" / "urbs_intertemporal_master_vintages.xlsx"
DEFAULT_EXT_PATH = PROJECT_DIR / "Input_urbsextensionv1.xlsx"
OUTPUT_DIR = PROJECT_DIR / "plots" / "tech_park_costs"

START_YEAR = 2025
END_YEAR = 2050
TARGET_YEARS = [2025, 2030, 2035, 2040, 2045, 2050]

# Clean 3-row legend layout (5 + 5 + 4 = 14 technologies)
# Aligns unabated thermal plants (Row 2) directly above their w/ CCUS counterparts (Row 3)
LEGEND_ROWS = [
    ["Solar PV", "Onshore wind", "Offshore wind", "Hydro RoR", "Hydro reservoir"],
    ["Biomass", "Nuclear", "Gas CCGT", "Hard coal", "Lignite"],
    [None, "Oil", "Gas CCGT w/ CCUS", "Hard coal w/ CCUS", "Lignite w/ CCUS"],
]

ALL_ORDERED_TECHS = [name for row in LEGEND_ROWS for name in row if name is not None]

VRE_TECH_KEYS = ["solarPV", "windon", "windoff"]
VRE_DISPLAY_NAMES = {
    "solarPV": "Solar PV",
    "windon": "Onshore wind",
    "windoff": "Offshore wind",
}

SOURCING_SCENARIOS = [
    "import",
    "domestic_opt1_0pct",
    "domestic_opt1_25pct_spec",
    "domestic_opt1_25pct_cross",
    "domestic_opt2_0pct",
    "domestic_opt2_25pct_spec",
    "domestic_opt2_25pct_cross",
]

TECH_STYLE_MAP = {
    # Row 1: VRE & Hydro
    "Solar PV":             {"color": "#E69F00", "ls": "-",  "marker": "^", "zorder": 6},
    "Onshore wind":         {"color": "#66C2A5", "ls": "-",  "marker": "s", "zorder": 6},
    "Offshore wind":        {"color": "#00876C", "ls": "-",  "marker": "o", "zorder": 6},
    "Hydro RoR":            {"color": "#56B4E9", "ls": "--", "marker": "d", "zorder": 3},
    "Hydro reservoir":      {"color": "#0072B2", "ls": "-",  "marker": "p", "zorder": 3},
    # Row 2: Bioenergy, Nuclear & Unabated Thermal
    "Biomass":              {"color": "#2E7D32", "ls": "-.", "marker": "<", "zorder": 3},
    "Nuclear":              {"color": "#8E44AD", "ls": "-",  "marker": "o", "zorder": 4},
    "Gas CCGT":             {"color": "#C0392B", "ls": "-",  "marker": "X", "zorder": 4},
    "Hard coal":            {"color": "#34495E", "ls": "-",  "marker": "D", "zorder": 3},
    "Lignite":              {"color": "#784212", "ls": "-",  "marker": "v", "zorder": 3},
    # Row 3: Peaker & CCUS
    "Oil":                  {"color": "#1C2833", "ls": ":",  "marker": ">", "zorder": 2},
    "Gas CCGT w/ CCUS":     {"color": "#E74C3C", "ls": "--", "marker": "P", "zorder": 4},
    "Hard coal w/ CCUS":    {"color": "#5D6D7E", "ls": "--", "marker": "D", "zorder": 3},
    "Lignite w/ CCUS":      {"color": "#AF601A", "ls": "--", "marker": "v", "zorder": 3},
}


# =====================================================================
# 2. HELPERS & SAFE WORKBOOK LOADING
# =====================================================================
def annuity_factor(rate: float, lifetime: float) -> float:
    """Capital recovery factor: alpha = [r * (1 + r)^n] / [(1 + r)^n - 1]."""
    if rate == 0 or lifetime == 0:
        return 1.0 / max(lifetime, 1.0)
    rn = (1.0 + rate) ** lifetime
    return (rate * rn) / (rn - 1.0)


def safe_savefig(fig, out_path, **kwargs):
    """Save figures safely on Windows / OneDrive by removing stale reparse points."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        try:
            out_path.unlink()
        except OSError:
            pass
    fig.savefig(out_path, **kwargs)


def _resolve_path(path_candidate: Path, fallback_rel: str) -> Path:
    if path_candidate.exists():
        return path_candidate
    p_rel = Path(fallback_rel)
    if p_rel.exists():
        return p_rel
    p_parent = Path("..") / fallback_rel
    if p_parent.exists():
        return p_parent
    raise FileNotFoundError(f"Workbook not found: {path_candidate}")


def load_all_workbooks_safely(
    master_path: Path = DEFAULT_MASTER_PATH,
    ext_path: Path = DEFAULT_EXT_PATH,
) -> dict:
    """Load both master and extension Excel workbooks safely avoiding Windows file locks."""
    master_file = _resolve_path(Path(master_path), "Input/urbs_intertemporal_master_vintages.xlsx")
    ext_file = _resolve_path(Path(ext_path), "Input_urbsextensionv1.xlsx")

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp_m:
        tmp_master = tmp_m.name
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp_e:
        tmp_ext = tmp_e.name

    try:
        try:
            ctypes.windll.kernel32.CopyFileW(str(master_file.resolve()), tmp_master, False)
            ctypes.windll.kernel32.CopyFileW(str(ext_file.resolve()), tmp_ext, False)
        except Exception:
            shutil.copy2(master_file, tmp_master)
            shutil.copy2(ext_file, tmp_ext)

        with pd.ExcelFile(tmp_master) as xls_m:
            df_proc = pd.read_excel(xls_m, sheet_name="Process")
            df_pc = pd.read_excel(xls_m, sheet_name="Process-Commodity")
            df_comm = pd.read_excel(xls_m, sheet_name="Commodity")

        with pd.ExcelFile(tmp_ext) as xls_e:
            df_import_stage = pd.read_excel(xls_e, sheet_name="Import_Cost_Stage")
            df_cost_data = pd.read_excel(xls_e, sheet_name="Cost_Data")
            df_mat_int = pd.read_excel(xls_e, sheet_name="Material_Intensity")
            df_mining = pd.read_excel(xls_e, sheet_name="import_cost_mining")
            df_stage_specs = pd.read_excel(xls_e, sheet_name="Tech_Stage_Specs")
            df_tech = pd.read_excel(xls_e, sheet_name="Technologies")
            df_rec = (
                pd.read_excel(xls_e, sheet_name="Recycling_Costs")
                if "Recycling_Costs" in xls_e.sheet_names
                else pd.DataFrame()
            )
    finally:
        for p in (tmp_master, tmp_ext):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    for df in (
        df_proc,
        df_pc,
        df_comm,
        df_import_stage,
        df_cost_data,
        df_mat_int,
        df_mining,
        df_stage_specs,
        df_tech,
        df_rec,
    ):
        if not df.empty:
            df.columns = [str(c).strip() for c in df.columns]

    return {
        "master_path": str(master_file),
        "ext_path": str(ext_file),
        "process": df_proc,
        "process_commodity": df_pc,
        "commodity": df_comm,
        "import_stage": df_import_stage,
        "cost_data": df_cost_data,
        "mat_intensity": df_mat_int,
        "mining_import": df_mining,
        "stage_specs": df_stage_specs,
        "technologies": df_tech,
        "recycling_costs": df_rec,
    }


def classify_base_process(process_name: str) -> str | None:
    """Map raw URBS process names into unified Sentence case labels."""
    p = str(process_name).strip()
    pl = p.lower()

    if "battery" in pl or "batteries" in pl or "other_non-res" in pl or "other non-res" in pl:
        return None
    if "nuclear" in pl:
        if p.endswith(("_old", "_mid")):
            return None
        return "Nuclear"
    if "run-of-river" in pl or "ror" in pl:
        return "Hydro RoR"
    if "reservoir" in pl or "pumped" in pl:
        return "Hydro reservoir"
    if "biomass" in pl:
        return "Biomass"
    if "lignite" in pl:
        return "Lignite w/ CCUS" if ("ccus" in pl or "ccs" in pl) else "Lignite"
    if "coal" in pl:
        return "Hard coal w/ CCUS" if ("ccus" in pl or "ccs" in pl) else "Hard coal"
    if "gas" in pl:
        return "Gas CCGT w/ CCUS" if ("ccus" in pl or "ccs" in pl) else "Gas CCGT"
    if "oil" in pl:
        return "Oil"
    return None


def extract_vintage_year(process_name: str, fallback_year: int) -> int:
    """Extract 4-digit vintage year (e.g. 2024, 2030, 2040, 2050) from process name."""
    match = re.search(r"_(\d{4})(?:_|$)", str(process_name).strip())
    return int(match.group(1)) if match else fallback_year


# =====================================================================
# 3. EXACT VRE SOURCING CAPEX (MEUR/MW) & LCOE (EUR/MWh) CALCULATION
# =====================================================================
def compute_recycling_parameters(wb_data: dict) -> dict:
    """Compute recycling recovery cost factors from 'Recycling_Costs' and 'Material_Intensity'."""
    df_rec = wb_data["recycling_costs"]
    df_mat_int = wb_data["mat_intensity"]
    df_mining = wb_data["mining_import"]

    row_mining = df_mining.iloc[0]
    virgin_prices = {c.strip(): float(row_mining[c]) for c in df_mining.columns if c not in ["Stf", "Year"]}

    solar_mats = df_mat_int[df_mat_int["Technology"] == "solarPV"]
    solar_scrap_t = solar_mats["scrap_content"].sum()
    solar_rec_row = df_rec[df_rec["Technology"] == "solarPV"].iloc[0] if not df_rec.empty else {}
    solar_opex_var = float(solar_rec_row.get("opex_var", 670.0))
    solar_opex_fix = float(solar_rec_row.get("opex_fixed", 75.0))
    solar_cost_per_mw = solar_scrap_t * (solar_opex_var + solar_opex_fix)

    solar_recovered_val = sum(
        float(r["intensity"]) * float(r["rec_efficiency"]) * virgin_prices.get(str(r["Material"]).strip(), 0.0)
        for _, r in solar_mats.iterrows()
    )
    gamma_solar = solar_cost_per_mw / solar_recovered_val if solar_recovered_val > 0 else 0.136

    wind_rec_row = df_rec[df_rec["Technology"] == "windon"].iloc[0] if not df_rec.empty else {}
    wind_bulk_opex = float(wind_rec_row.get("opex_var_bulk", 122.5)) + float(wind_rec_row.get("opex_fixed_bulk", 122.5))
    wind_mag_opex = float(wind_rec_row.get("opex_var_magnet", 5776.0)) + float(wind_rec_row.get("opex_fixed_magnet", 450.0))

    return {
        "virgin_prices": virgin_prices,
        "gamma_solar": gamma_solar,
        "wind_bulk_opex": wind_bulk_opex,
        "wind_mag_opex": wind_mag_opex,
        "magnet_mats": ["dysprosium", "neodymium", "praseodymium", "terbium"],
    }


def compute_domestic_tech_totals(
    wb_data: dict,
    elec_price: float = 74.06,
    discount_rate: float = 0.03,
    recycling_quota: float = 0.0,
    cross_tech: bool = False,
) -> dict:
    """Compute domestic manufacturing cost totals per MW for solarPV, windon, and windoff."""
    df_cost_data = wb_data["cost_data"]
    df_mat_int = wb_data["mat_intensity"]
    df_stage_specs = wb_data["stage_specs"]

    rec_params = compute_recycling_parameters(wb_data)
    virgin_prices = rec_params["virgin_prices"]
    gamma_solar = rec_params["gamma_solar"]
    wind_bulk_opex = rec_params["wind_bulk_opex"]
    wind_mag_opex = rec_params["wind_mag_opex"]
    magnet_mats = rec_params["magnet_mats"]

    energy_needs = {
        (str(r["Technology"]).strip(), str(r["Stage"]).strip()): float(r.get("energy_needs", 0.0))
        for _, r in df_stage_specs.iterrows()
    }

    stage_mat_cost = {}
    for _, r in df_mat_int.iterrows():
        t = str(r["Technology"]).strip()
        s = str(r["Stage"]).strip()
        m = str(r["Material"]).strip()
        intensity = float(r.get("intensity", 0.0))
        p_vir = virgin_prices.get(m, 0.0)

        if t == "solarPV":
            p_rec = min(wind_bulk_opex, p_vir) if (cross_tech and m in ["aluminum", "copper"]) else p_vir * gamma_solar
        else:
            p_rec = min(wind_mag_opex, p_vir) if m in magnet_mats else min(wind_bulk_opex, p_vir)

        p_eff = (1.0 - recycling_quota) * p_vir + recycling_quota * p_rec
        stage_mat_cost[(t, s)] = stage_mat_cost.get((t, s), 0.0) + intensity * p_eff

    tech_totals = {
        t: {"mat": 0.0, "downstream": 0.0, "opex_var": 0.0, "elec": 0.0, "opex_fix": 0.0, "capex": 0.0}
        for t in ("solarPV", "windon", "windoff")
    }

    for _, r in df_cost_data.iterrows():
        t = str(r["Technology"]).strip()
        s = str(r["Stage"]).strip()
        if t not in tech_totals:
            continue

        tech_totals[t]["mat"] += stage_mat_cost.get((t, s), 0.0)
        tech_totals[t]["downstream"] += float(r.get("material_downstream_manufacturing", 0.0))
        tech_totals[t]["opex_var"] += float(r.get("opex_var_base", 0.0))
        tech_totals[t]["elec"] += energy_needs.get((t, s), 0.0) * elec_price
        tech_totals[t]["opex_fix"] += float(r.get("opex_fixed", 0.0))
        tech_totals[t]["capex"] += float(r.get("capex_base", 0.0))

    return tech_totals


def calculate_vre_sourcing_timeseries(wb_data: dict, discount_rate: float = 0.03) -> pd.DataFrame:
    """
    Construct the annual timeseries (2025–2050) for all 7 sourcing options from
    `Input_urbsextensionv1.xlsx`.
    """
    totals_0 = compute_domestic_tech_totals(wb_data, discount_rate=discount_rate, recycling_quota=0.0, cross_tech=False)
    totals_25_spec = compute_domestic_tech_totals(wb_data, discount_rate=discount_rate, recycling_quota=0.25, cross_tech=False)
    totals_25_cross = compute_domestic_tech_totals(wb_data, discount_rate=discount_rate, recycling_quota=0.25, cross_tech=True)

    df_import_stage = wb_data["import_stage"].copy()
    year_col = "Stf" if "Stf" in df_import_stage.columns else "Year"
    df_import_stage[year_col] = pd.to_numeric(df_import_stage[year_col].ffill(), errors="coerce").astype(int)
    df_import_stage = df_import_stage[(df_import_stage[year_col] >= 2024) & (df_import_stage[year_col] <= END_YEAR)].copy()

    df_import_stage = (
        df_import_stage.drop_duplicates(subset=[year_col])
        .set_index(year_col)
        .reindex(np.arange(2024, END_YEAR + 1))
    )
    for col in df_import_stage.columns:
        df_import_stage[col] = pd.to_numeric(df_import_stage[col], errors="coerce")
        if df_import_stage[col].notna().any():
            df_import_stage[col] = df_import_stage[col].interpolate(method="linear").bfill().ffill()
    df_import_stage = df_import_stage.reset_index().rename(columns={"index": year_col})

    df_tech = wb_data.get("technologies", pd.DataFrame())
    lt_dict = {"solarPV": 25.0, "windon": 20.0, "windoff": 20.0}
    if not df_tech.empty and "l" in df_tech.columns:
        for _, r in df_tech.iterrows():
            t_name = str(r.get("Technologies", "")).split(".")[-1]
            if t_name in lt_dict and pd.notna(r["l"]):
                lt_dict[t_name] = float(r["l"])

    tech_specs = {
        "solarPV": {"import_col": "solarPV_Module", "lifetime": lt_dict["solarPV"], "flh": 0.125 * 8760.0},
        "windon":  {"import_col": "windon_AssemblyOn", "lifetime": lt_dict["windon"], "flh": 0.300 * 8760.0},
        "windoff": {"import_col": "windoff_AssemblyOff", "lifetime": lt_dict["windoff"], "flh": 0.481 * 8760.0},
    }

    alpha_plant = annuity_factor(discount_rate, 25.0)
    records = []

    for _, row in df_import_stage.iterrows():
        yr = int(row[year_col])
        if yr < START_YEAR or yr > END_YEAR:
            continue
        rec = {"Year": yr}

        for t, cfg in tech_specs.items():
            alpha_tech = annuity_factor(discount_rate, cfg["lifetime"])
            flh = cfg["flh"]

            capex_bos = float(row.get(f"capex_{t}_bos", 0.0)) if pd.notna(row.get(f"capex_{t}_bos", 0.0)) else 0.0
            opexf_bos = float(row.get(f"opexf_{t}_bos", 0.0)) if pd.notna(row.get(f"opexf_{t}_bos", 0.0)) else 0.0
            opexv_bos = float(row.get(f"opexv_{t}_bos", 0.0)) if pd.notna(row.get(f"opexv_{t}_bos", 0.0)) else 0.0

            def _opt1_opt2(tot_dict):
                opt1 = tot_dict["mat"] + tot_dict["downstream"] + tot_dict["opex_var"] + tot_dict["elec"] + tot_dict["opex_fix"]
                opt2 = opt1 + tot_dict["capex"] * alpha_plant
                return opt1, opt2

            opt1_0, opt2_0 = _opt1_opt2(totals_0[t])
            opt1_25_spec, opt2_25_spec = _opt1_opt2(totals_25_spec[t])
            opt1_25_cross, opt2_25_cross = _opt1_opt2(totals_25_cross[t])

            plant_capex_options = {
                "import": float(row.get(cfg["import_col"], 0.0)) + capex_bos,
                "domestic_opt1_0pct": opt1_0 + capex_bos,
                "domestic_opt1_25pct_spec": opt1_25_spec + capex_bos,
                "domestic_opt1_25pct_cross": opt1_25_cross + capex_bos,
                "domestic_opt2_0pct": opt2_0 + capex_bos,
                "domestic_opt2_25pct_spec": opt2_25_spec + capex_bos,
                "domestic_opt2_25pct_cross": opt2_25_cross + capex_bos,
            }

            cap_vals = []
            lcoe_vals = []
            for scen_key, capex_eur_mw in plant_capex_options.items():
                lcoe_eur_mwh = (capex_eur_mw * alpha_tech + opexf_bos) / flh + opexv_bos
                cap_meur = capex_eur_mw / 1e6
                rec[f"{t}_{scen_key}_capex_meur_mw"] = cap_meur
                rec[f"{t}_{scen_key}_lcoe_eur_mwh"] = lcoe_eur_mwh
                cap_vals.append(cap_meur)
                lcoe_vals.append(lcoe_eur_mwh)

            rec[f"{t}_capex_min"] = float(np.min(cap_vals))
            rec[f"{t}_capex_med"] = float(np.median(cap_vals))
            rec[f"{t}_capex_max"] = float(np.max(cap_vals))

            rec[f"{t}_lcoe_min"] = float(np.min(lcoe_vals))
            rec[f"{t}_lcoe_med"] = float(np.median(lcoe_vals))
            rec[f"{t}_lcoe_max"] = float(np.max(lcoe_vals))

        records.append(rec)

    return pd.DataFrame(records).sort_values("Year").reset_index(drop=True)


# =====================================================================
# 4. BASE TECHNOLOGIES TIMESERIES (2025–2050, PIECEWISE-LINEAR)
# =====================================================================
def compute_base_technologies_timeseries(
    wb_data: dict,
    discount_rate: float = 0.03,
    thermal_flh: float = 5000.0,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Compute CAPEX (MEUR/MW) and LCOE (EUR/MWh) from `Input/urbs_intertemporal_master_vintages.xlsx`
    (sheet `Process`) and interpolate linearly between milestone years (2024 -> 2030 -> 2040 -> 2050).
    """
    df_proc = wb_data["process"].copy()
    df_pc = wb_data["process_commodity"].copy()
    df_comm = wb_data["commodity"].copy()

    df_proc["Year"] = pd.to_numeric(df_proc["Year"].ffill(), errors="coerce").astype(int)
    df_pc["Year"] = pd.to_numeric(df_pc["Year"].ffill(), errors="coerce").astype(int)
    df_comm["Year"] = pd.to_numeric(df_comm["Year"].ffill(), errors="coerce").astype(int)

    comm_prices = {
        (int(r["Year"]), str(r["Commodity"]).strip()): float(r["price"]) if pd.notna(r["price"]) else 0.0
        for _, r in df_comm.iterrows()
    }

    flh_map = {
        "Nuclear": 7446.0,
        "Hydro RoR": 2956.5,
        "Hydro reservoir": 2500.0,
        "Biomass": thermal_flh,
        "Hard coal": thermal_flh,
        "Hard coal w/ CCUS": thermal_flh,
        "Lignite": thermal_flh,
        "Lignite w/ CCUS": thermal_flh,
        "Gas CCGT": thermal_flh,
        "Gas CCGT w/ CCUS": thermal_flh,
        "Oil": 1500.0,
    }

    pc_procs = set(df_pc["Process"].unique())
    proc_years = sorted(df_proc["Year"].dropna().unique())
    milestone_rows = []

    for yr in proc_years:
        co2_price = comm_prices.get((yr, "CO2"), 0.0)
        sub_proc = df_proc[df_proc["Year"] == yr]

        yr_records = []
        for _, r in sub_proc.iterrows():
            p_name = str(r["Process"]).strip()
            vintage_yr = extract_vintage_year(p_name, fallback_year=yr)
            if vintage_yr > yr:
                continue

            clean_name = classify_base_process(p_name)
            if clean_name is None:
                continue

            inv_cost = float(r["inv-cost"]) if pd.notna(r["inv-cost"]) else 0.0
            fix_cost = float(r["fix-cost"]) if pd.notna(r["fix-cost"]) else 0.0
            var_cost = float(r["var-cost"]) if pd.notna(r["var-cost"]) else 0.0
            depr = float(r["depreciation"]) if pd.notna(r["depreciation"]) else 25.0

            flh = flh_map.get(clean_name, thermal_flh)
            alpha = annuity_factor(discount_rate, depr)

            proc_lookup = p_name if p_name in pc_procs else ("Nuclear_Plant_2024" if "Nuclear_Plant_2024" in p_name else None)
            fuel_mwh = 0.0
            co2_mwh = 0.0
            if proc_lookup:
                for _, pc_r in df_pc[(df_pc["Process"] == proc_lookup) & (df_pc["Year"] == yr)].iterrows():
                    com = str(pc_r["Commodity"]).strip()
                    direct = str(pc_r["Direction"]).strip()
                    ratio = float(pc_r["ratio"]) if pd.notna(pc_r["ratio"]) else 0.0
                    if direct == "In" and com != "Elec":
                        fuel_mwh += comm_prices.get((yr, com), 0.0) * ratio
                    elif direct == "Out" and com == "CO2":
                        co2_mwh += co2_price * ratio

            lcoe_total = (inv_cost * alpha) / flh + (fix_cost / flh) + var_cost + fuel_mwh + co2_mwh
            yr_records.append(
                {
                    "Year": yr,
                    "Process": p_name,
                    "Vintage_Year": vintage_yr,
                    "CleanName": clean_name,
                    "CAPEX_MEUR_MW": inv_cost / 1e6,
                    "LCOE_EUR_MWh": lcoe_total,
                }
            )

        df_yr = (
            pd.DataFrame(yr_records)
            .assign(has_capex=lambda d: d["CAPEX_MEUR_MW"] > 0)
            .sort_values(["CleanName", "has_capex", "Vintage_Year"], ascending=[True, False, False])
            .drop_duplicates(subset=["CleanName"], keep="first")
            .drop(columns=["has_capex"])
        )
        milestone_rows.append(df_yr)

    df_milestones = pd.concat(milestone_rows, ignore_index=True)

    # Piecewise-linear interpolation between milestone years (2024 -> 2030 -> 2040 -> 2050)
    all_years = np.arange(2024, END_YEAR + 1)
    interp_rows = []
    for tech in df_milestones["CleanName"].unique():
        sub = (
            df_milestones[df_milestones["CleanName"] == tech]
            .set_index("Year")
            .reindex(all_years)
        )
        sub["CleanName"] = tech
        sub["CAPEX_MEUR_MW"] = sub["CAPEX_MEUR_MW"].interpolate(method="linear").bfill().ffill()
        sub["LCOE_EUR_MWh"] = sub["LCOE_EUR_MWh"].interpolate(method="linear").bfill().ffill()
        sub = sub.reset_index().rename(columns={"index": "Year"})
        interp_rows.append(sub[sub["Year"].between(START_YEAR, END_YEAR)][["Year", "CleanName", "CAPEX_MEUR_MW", "LCOE_EUR_MWh"]])

    return pd.concat(interp_rows, ignore_index=True), df_milestones


# =====================================================================
# 5. SINGLE-PANEL CONTINUOUS RANGE FIGURE & 3-ROW LEGEND (5 + 5 + 4)
# =====================================================================
def _build_three_row_legend(handle_map: dict):
    """
    Arrange legend entries into exact 3-row layout (5 + 5 + 4) using column-major
    ordering with invisible spacer patches so Matplotlib renders clean aligned columns.
    """
    ncol = max(len(row) for row in LEGEND_ROWS)
    spacer_patch = mpatches.Patch(facecolor="none", edgecolor="none", alpha=0.0)

    grid_handles = []
    grid_labels = []
    for row in LEGEND_ROWS:
        r_handles = []
        r_labels = []
        for item in row:
            if item is not None and item in handle_map:
                r_handles.append(handle_map[item])
                r_labels.append(item)
            else:
                r_handles.append(spacer_patch)
                r_labels.append("")
        grid_handles.append(r_handles)
        grid_labels.append(r_labels)

    col_major_handles = []
    col_major_labels = []
    for c in range(ncol):
        for r in range(len(LEGEND_ROWS)):
            col_major_handles.append(grid_handles[r][c])
            col_major_labels.append(grid_labels[r][c])

    return col_major_handles, col_major_labels, ncol


def plot_single_panel_continuous_range(
    df_base: pd.DataFrame,
    df_vre: pd.DataFrame,
    base_col: str,
    vre_prefix: str,
    ylabel: str,
    y_fmt: str,
    out_stem: str,
    output_dir: Path = OUTPUT_DIR,
    label_size: int = 14,
    tick_size: int = 12,
    legend_size: int = 10.5,
    figsize: tuple = (9.6, 5.6),
):
    """Render single-panel piecewise-linear + shaded VRE range plot (2025–2050)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=figsize)

    df_base = df_base[df_base["Year"].between(START_YEAR, END_YEAR)].copy()
    df_vre = df_vre[df_vre["Year"].between(START_YEAR, END_YEAR)].copy()

    handle_map = {}
    all_values = list(df_base[base_col].dropna().values)

    # 1. VRE Continuous Shaded Range + Median Trajectory
    years_vre = df_vre["Year"].values
    vre_marker_idx = [i for i, y in enumerate(years_vre) if y in TARGET_YEARS]

    for tech_key in VRE_TECH_KEYS:
        disp_name = VRE_DISPLAY_NAMES[tech_key]
        style = TECH_STYLE_MAP[disp_name]

        y_min = df_vre[f"{tech_key}_{vre_prefix}_min"].values
        y_med = df_vre[f"{tech_key}_{vre_prefix}_med"].values
        y_max = df_vre[f"{tech_key}_{vre_prefix}_max"].values
        all_values.extend(y_max)

        ax.fill_between(
            years_vre,
            y_min,
            y_max,
            color=style["color"],
            alpha=0.24,
            edgecolor=style["color"],
            linewidth=0.7,
            zorder=style["zorder"] - 1,
        )
        ax.plot(
            years_vre,
            y_med,
            color=style["color"],
            linestyle=style["ls"],
            linewidth=1.6,
            marker=style["marker"],
            markersize=4.8,
            markevery=vre_marker_idx,
            zorder=style["zorder"],
        )

        legend_patch = mpatches.Patch(
            facecolor=style["color"],
            edgecolor=style["color"],
            alpha=0.30,
            linewidth=0.8,
        )
        legend_line = Line2D(
            [], [],
            color=style["color"],
            linestyle=style["ls"],
            linewidth=1.5,
            marker=style["marker"],
            markersize=4.5,
        )
        handle_map[disp_name] = (legend_patch, legend_line)

    # 2. Base / Conventional & Hydro Piecewise-Linear Trajectories
    for tech in ALL_ORDERED_TECHS:
        if tech in VRE_DISPLAY_NAMES.values():
            continue
        sub = df_base[df_base["CleanName"] == tech].sort_values("Year")
        if sub.empty:
            continue
        style = TECH_STYLE_MAP[tech]
        yrs = sub["Year"].values
        m_idx = [i for i, y in enumerate(yrs) if y in TARGET_YEARS]

        line, = ax.plot(
            yrs,
            sub[base_col].values,
            color=style["color"],
            linestyle=style["ls"],
            linewidth=1.5,
            marker=style["marker"],
            markersize=4.5,
            markevery=m_idx if m_idx else None,
            zorder=style["zorder"],
        )
        handle_map[tech] = line

    ax.set_xlim(START_YEAR, END_YEAR)
    ax.set_xticks(TARGET_YEARS)
    ax.set_xticklabels([str(y) for y in TARGET_YEARS])
    ax.xaxis.set_minor_locator(MultipleLocator(1))

    ax.set_ylim(0, max(all_values) * 1.08)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda val, _: "" if np.isclose(val, 0.0) else y_fmt.format(val=val))
    )

    ax.set_ylabel(ylabel, fontsize=label_size, labelpad=6)
    ax.set_xlabel(None)

    ax.grid(axis="y", linestyle="--", alpha=0.35, color="gray", zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(
        axis="both",
        which="major",
        direction="in",
        length=4,
        top=True,
        right=True,
        labelsize=tick_size,
    )
    ax.tick_params(
        axis="both",
        which="minor",
        direction="in",
        length=2,
        top=True,
        right=True,
    )

    leg_handles, leg_labels, ncol = _build_three_row_legend(handle_map)

    fig.legend(
        leg_handles,
        leg_labels,
        loc="lower center",
        bbox_to_anchor=(0.5, -0.02),
        ncol=ncol,
        frameon=False,
        fontsize=legend_size,
        columnspacing=1.2,
        handletextpad=0.45,
        handlelength=1.6,
        labelspacing=0.45,
    )

    fig.tight_layout(rect=(0.0, 0.17, 1.0, 1.0))

    out_pdf = output_dir / f"{out_stem}.pdf"
    out_png = output_dir / f"{out_stem}.png"
    safe_savefig(fig, out_pdf, format="pdf", bbox_inches="tight")
    safe_savefig(fig, out_png, format="png", dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] Saved figure: {out_pdf}")


# =====================================================================
# 6. MAIN EXECUTION
# =====================================================================
def main():
    parser = argparse.ArgumentParser(description="Plot Technology Park CAPEX (MEUR/MW) and LCOE (EUR/MWh) ranges (2025–2050)")
    parser.add_argument("--rate", type=float, default=0.03, help="Discount rate (default: 0.03)")
    parser.add_argument("--flh", type=float, default=5000.0, help="Thermal full load hours (default: 5000)")
    args = parser.parse_args()

    wb_data = load_all_workbooks_safely()
    print(f"[INFO] Base technologies loaded from: {wb_data['master_path']} (Sheet: Process)")
    print(f"[INFO] VRE supply chains loaded from: {wb_data['ext_path']}")

    df_vre = calculate_vre_sourcing_timeseries(wb_data, discount_rate=args.rate)
    df_base, df_milestones = compute_base_technologies_timeseries(
        wb_data, discount_rate=args.rate, thermal_flh=args.flh
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUTPUT_DIR / "Data_TechPark_CAPEX_and_LCOE_Ranges.xlsx", engine="openpyxl") as writer:
        df_base.to_excel(writer, sheet_name="Base_Technologies_2025_2050", index=False)
        df_milestones.to_excel(writer, sheet_name="Base_Selected_Milestones", index=False)
        df_vre.to_excel(writer, sheet_name="VRE_Sourcing_Ranges_2025_2050", index=False)

    print("\n" + "=" * 96)
    print("  SELECTED BASE TECHNOLOGY MILESTONES (2024–2050)")
    print("=" * 96)
    print(
        df_milestones[["Year", "CleanName", "Process", "Vintage_Year", "CAPEX_MEUR_MW", "LCOE_EUR_MWh"]]
        .sort_values(["CleanName", "Year"])
        .to_string(index=False)
    )

    # 1. Single-panel Overnight / Effective CAPEX figure (MEUR/MW)
    plot_single_panel_continuous_range(
        df_base,
        df_vre,
        base_col="CAPEX_MEUR_MW",
        vre_prefix="capex",
        ylabel="Overnight CAPEX (MEUR/MW)",
        y_fmt="{val:.1f}",
        out_stem="Fig_TechPark_CAPEX_MEUR_per_MW",
    )

    # 2. Single-panel LCOE figure (EUR/MWh)
    plot_single_panel_continuous_range(
        df_base,
        df_vre,
        base_col="LCOE_EUR_MWh",
        vre_prefix="lcoe",
        ylabel="Levelized cost of electricity (EUR/MWh)",
        y_fmt="{val:.0f}",
        out_stem="Fig_TechPark_LCOE_EUR_per_MWh",
    )


if __name__ == "__main__":
    main()