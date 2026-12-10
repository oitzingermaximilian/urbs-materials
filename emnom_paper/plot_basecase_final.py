import ctypes
import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import (
    FuncFormatter,
    MaxNLocator,
    MultipleLocator,
    PercentFormatter,
    StrMethodFormatter,
)

from plot_base import (
    FILE_PATH,
    load_baseline_generation,
    load_capacity_data,
    plot_capacity_bar,
    plot_electricity_generation,
    plot_combined_capacity_and_generation,
)

# ==========================================
# Setup matplotlib style (Science / IEEE / Overleaf)
# ==========================================
try:
    import scienceplots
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

# Colors for Scrap and Recycling
UNUSED_SCRAP_COLOR = "#B0BEC5"
UTILIZED_SCRAP_COLOR = "#D6BA73"
TOTAL_SCRAP_LINE_COLOR = "#2C3E50"

# Colors for Material Demand and Sourcing
MATERIAL_COLORS = {
    "Imported": "#F5E0B7",
    "Mined": "#8BBF9F",
    "Recycled": "#D6BA73",
    "Demand": "red",
}

# Colors for Technology Supply Mix / Sourcing (from plot_tech_sourcing.py)
SUPPLY_MIX_COLORS = {
    "capacity_produced_flow": "#AA96DA",  # Soft Purple (Domestic prod.)
    "capacity_produced_stockout": "#FCBAD3",  # Soft Pink (Domestic stockpile)
    "Imported": "#FFFFD2",  # Pale Yellow (Imported)
}

SUPPLY_MIX_LABELS = {
    "capacity_produced_flow": "Domestic prod.",
    "capacity_produced_stockout": "Domestic stockpile",
    "Imported": "Imported",
}

TECH_STAGE_MAP = {
    "solarPV": ["Polysilicon", "Wafer", "Cell", "Module"],
    "windon": ["BladeOn", "TowerOn", "NacelleOn"],
    "windoff": ["BladeOff", "TowerOff", "NacelleOff"],
}

TECH_DISPLAY_NAMES = {
    "solarPV": "Solar PV",
    "windon": "Onshore wind",
    "windoff": "Offshore wind",
}

STAGE_LABELS = {
    "Polysilicon": "Polysilicon",
    "Wafer": "Wafer",
    "Cell": "Cell",
    "Module": "Module",
    "BladeOn": "Blade",
    "TowerOn": "Tower",
    "NacelleOn": "Nacelle",
    "BladeOff": "Blade",
    "TowerOff": "Tower",
    "NacelleOff": "Nacelle",
}

PROJECT_DIR = Path(__file__).resolve().parent
INPUT_FILE = PROJECT_DIR.parent / "Input_urbsextensionv1.xlsx"
OUTPUT_DIR = PROJECT_DIR / "plots" / "basecase_final"
MATERIALS_TO_PLOT = ["aluminum", "copper", "neodymium", "silicon"]
YEARS = np.arange(2025, 2051)

# Grouping by quantities / units:
# - kt: aluminum, silicon, nickel, manganese, copper (multiplier = 1.0)
# - kg: terbium, vanadium, gallium, niobium, boron (multiplier = 1e6)
# - t (tons): all remaining CRMA materials (multiplier = 1e3)
KT_MATERIALS = ["aluminum", "copper", "manganese", "nickel", "silicon"]
T_MATERIALS = ["cobalt", "dysprosium", "graphite", "lithium", "neodymium", "praseodymium", "titanium"]
KG_MATERIALS = ["boron", "gallium", "niobium", "terbium", "vanadium"]

MATERIAL_UNITS = {
    # kt materials
    "aluminum": ("kt", 1.0),
    "silicon": ("kt", 1.0),
    "nickel": ("kt", 1.0),
    "manganese": ("kt", 1.0),
    "copper": ("kt", 1.0),
    # kg materials
    "terbium": ("kg", 1_000_000.0),
    "vanadium": ("kg", 1_000_000.0),
    "gallium": ("kg", 1_000_000.0),
    "niobium": ("kg", 1_000_000.0),
    "boron": ("kg", 1_000_000.0),
    # The rest in tons
    "cobalt": ("t", 1_000.0),
    "dysprosium": ("t", 1_000.0),
    "graphite": ("t", 1_000.0),
    "lithium": ("t", 1_000.0),
    "neodymium": ("t", 1_000.0),
    "praseodymium": ("t", 1_000.0),
    "titanium": ("t", 1_000.0),
}

CRMA_MATERIALS = list(MATERIAL_UNITS.keys())
UNIT_ORDER = {"kt": 0, "t": 1, "kg": 2}


def read_excel_safe(path, **kwargs):
    """Read an Excel file safely, even if it is currently locked by Excel."""
    try:
        return pd.read_excel(path, **kwargs)
    except PermissionError:
        path = Path(path).resolve()
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            success = ctypes.windll.kernel32.CopyFileW(str(path), str(tmp_path), False)
            if not success:
                raise
            return pd.read_excel(tmp_path, **kwargs)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass


def safe_savefig(fig, out_path, **kwargs):
    """Save a figure safely on Windows / OneDrive by removing stale reparse points/placeholders."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        try:
            out_path.unlink()
        except Exception:
            pass
    fig.savefig(out_path, **kwargs)


def export_plot_dataframe(df, name, excel_writer=None):
    """Export plot-ready data as CSV and, optionally, to an Excel workbook."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT_DIR / f"Data_{name}.csv"
    try:
        df.to_csv(csv_path, index=False)
    except Exception as exc:
        print(f"[WARN] Could not write {csv_path.name}: {exc}")

    if excel_writer is not None:
        sheet_name = name[:31]
        df.to_excel(excel_writer, sheet_name=sheet_name, index=False)
    return csv_path


def build_material_demand_data(df, start_year, end_year, materials):
    """Build the exact material-demand values shown in the stack plots."""
    years = np.arange(start_year, end_year + 1)
    rows = []
    for material in materials:
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        material_df = (
            df[df["materials"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        for year in years:
            row = material_df.loc[year]
            imported = float(row["material_imported"]) * multiplier
            mined = float(row["material_mined"]) * multiplier
            recycled = float(row["material_recycled"]) * multiplier
            rows.append(
                {
                    "year": int(year),
                    "material": material,
                    "unit": unit,
                    "imported": imported,
                    "mined": mined,
                    "recycled": recycled,
                    "annual_demand": imported + mined + recycled,
                }
            )
    return pd.DataFrame(rows)


def build_scrap_available_data(df_scrap, df_minerals, df_fractions, materials, start_year, end_year):
    """Build the exact available-scrap and recycling values shown in scrap plots."""
    plot_data = calculate_material_scrap(
        df_scrap, df_minerals, df_fractions, materials,
        start_year=start_year, end_year=end_year
    )
    rows = []
    for _, row in plot_data.iterrows():
        material = row["material"]
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        rows.append(
            {
                "year": int(row["stf"]),
                "material": material,
                "unit": unit,
                "unused_scrap": float(row["unused_scrap"]) * multiplier,
                "utilized_recycled_material": float(row["material_recycled"]) * multiplier,
                "total_available_scrap": float(row["total_available"]) * multiplier,
            }
        )
    return pd.DataFrame(rows).sort_values(["year", "material"]).reset_index(drop=True)


def build_decommissioned_scrap_data(
    df_decom, df_minerals, df_fractions, df_scrap_factors,
    materials, start_year, end_year
):
    """Build the exact cumulative decommissioned-scrap values shown in the plot."""
    plot_data = calculate_decommissioned_material_scrap(
        df_decom, df_minerals, df_fractions, df_scrap_factors,
        materials, start_year=start_year, end_year=end_year
    )
    rows = []
    for _, row in plot_data.iterrows():
        material = row["material"]
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        rows.append(
            {
                "year": int(row["stf"]),
                "material": material,
                "unit": unit,
                "leftover_potential": float(row["leftover_potential"]) * multiplier,
                "utilized_recycled_material": float(row["material_recycled"]) * multiplier,
                "gross_decommissioned_material": float(row["total_decommissioned"]) * multiplier,
            }
        )
    return pd.DataFrame(rows).sort_values(["year", "material"]).reset_index(drop=True)


def build_supply_mix_period_data(df_supply, tech, stages, end_year=2050):
    """Build the exact period sums and percentages shown in supply-mix figures."""
    period_bins = [
        (2025, 2030, "2025-2030"),
        (2031, 2040, "2031-2040"),
        (2041, 2050, "2041-2050"),
    ]
    active_bins = [(lo, hi, lbl) for lo, hi, lbl in period_bins if hi <= end_year]
    period_labels = [lbl for _, _, lbl in active_bins]

    def map_period(year):
        for lo, hi, lbl in active_bins:
            if lo <= year <= hi:
                return lbl
        return None

    plot_data = df_supply[
        (df_supply["tech"] == tech)
        & (df_supply["stages"].isin(stages))
        & (df_supply["stf"] <= end_year)
    ].copy()
    plot_data["period"] = plot_data["stf"].apply(map_period)
    grouped = (
        plot_data.dropna(subset=["period"])
        .groupby(["stages", "period"], as_index=False)[
            ["Domestic Production", "Imported"]
        ]
        .sum()
    )
    rows = []
    for stage in stages:
        stage_data = (
            grouped[grouped["stages"] == stage]
            .set_index("period")
            .reindex(period_labels)
            .fillna(0)
        )
        for period in period_labels:
            domestic = float(stage_data.loc[period, "Domestic Production"])
            imported = float(stage_data.loc[period, "Imported"])
            total = domestic + imported
            rows.append(
                {
                    "technology": TECH_DISPLAY_NAMES.get(tech, tech),
                    "stage": STAGE_LABELS.get(stage, stage),
                    "period": period,
                    "domestic_production_gw": domestic,
                    "imported_gw": imported,
                    "total_gw": total,
                    "domestic_share_percent": (domestic / total * 100.0) if total else 0.0,
                    "imported_share_percent": (imported / total * 100.0) if total else 0.0,
                }
            )
    return pd.DataFrame(rows)


def sort_materials_by_unit(materials):
    """Sort materials by Unit (kt -> t -> kg), then alphabetically."""
    def sort_key(mat):
        unit, _ = MATERIAL_UNITS.get(mat, ("t", 1000.0))
        return (UNIT_ORDER.get(unit, 1), mat)
    return sorted(materials, key=sort_key)


def _find_column(columns, candidates, description):
    for candidate in candidates:
        if candidate in columns:
            return candidate
    raise ValueError(f"Could not find {description} column. Available: {sorted(columns)}")


def _normalise_key(value):
    return (
        str(value)
        .strip()
        .lower()
        .replace("eu27.", "")
        .replace("eu27", "")
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
    )


def _normalise_material(value):
    key = _normalise_key(value)
    return {"aluminium": "aluminum"}.get(key, key)


# =====================================================================
# 1. MATERIAL INTENSITIES & FRACTIONS
# =====================================================================
def load_material_fractions():
    """
    Load material mass fractions per technology: scrap_content / f_scrap.
    scrap_content is in [t/MW] and f_scrap is in [t/MW], so the fraction is dimensionless.
    """
    tech_df = read_excel_safe(INPUT_FILE, sheet_name="Technologies")
    tech_df.columns = tech_df.columns.astype(str).str.strip().str.lower()
    tech_col = _find_column(tech_df.columns, ["technologies", "tech"], "technology")
    scrap_col = _find_column(tech_df.columns, ["scrap", "f_scrap"], "f_scrap")

    tech_scrap = tech_df[[tech_col, scrap_col]].dropna().copy()
    tech_scrap["tech"] = tech_scrap[tech_col].map(_normalise_key)
    tech_scrap["f_scrap"] = pd.to_numeric(tech_scrap[scrap_col], errors="coerce").fillna(0)
    scrap_dict = tech_scrap[tech_scrap["f_scrap"] > 0].set_index("tech")["f_scrap"].to_dict()

    mat_df = read_excel_safe(INPUT_FILE, sheet_name="Material_Intensity")
    mat_df.columns = mat_df.columns.astype(str).str.strip().str.lower().str.replace(" ", "_")
    t_col = _find_column(mat_df.columns, ["tech", "technology"], "technology")
    m_col = _find_column(mat_df.columns, ["material", "materials", "mat"], "material")
    c_col = _find_column(mat_df.columns, ["scrap_content", "intensity", "content"], "scrap content")

    mat_df["tech"] = mat_df[t_col].map(_normalise_key)
    mat_df["material"] = mat_df[m_col].map(_normalise_material)
    mat_df["scrap_content"] = pd.to_numeric(mat_df[c_col], errors="coerce").fillna(0)

    grouped = mat_df.groupby(["tech", "material"], as_index=False)["scrap_content"].sum()
    grouped["f_scrap"] = grouped["tech"].map(scrap_dict).fillna(0)

    fallback_sum = grouped.groupby("tech")["scrap_content"].transform("sum")
    grouped["f_scrap"] = np.where(grouped["f_scrap"] > 0, grouped["f_scrap"], fallback_sum)

    grouped["fraction"] = np.where(
        grouped["f_scrap"] > 0,
        grouped["scrap_content"] / grouped["f_scrap"],
        0.0,
    )
    return grouped[["tech", "material", "fraction"]]


def load_scrap_factors():
    """Load total scrap intensity per technology in the model's scrap units."""
    tech_df = read_excel_safe(INPUT_FILE, sheet_name="Technologies")
    tech_df.columns = tech_df.columns.astype(str).str.strip().str.lower()
    tech_col = _find_column(tech_df.columns, ["technologies", "tech"], "technology")
    scrap_col = _find_column(tech_df.columns, ["scrap", "f_scrap"], "f_scrap")
    return (
        tech_df[[tech_col, scrap_col]]
        .dropna()
        .assign(
            tech=lambda frame: frame[tech_col].map(_normalise_key),
            f_scrap=lambda frame: pd.to_numeric(frame[scrap_col], errors="coerce"),
        )
        .query("f_scrap > 0")[["tech", "f_scrap"]]
        .drop_duplicates("tech")
    )


def load_material_intensities():
    """Backward-compatible alias for load_material_fractions."""
    return load_material_fractions()


def load_materials():
    materials = read_excel_safe(INPUT_FILE, sheet_name="Material_Intensity")
    materials.columns = (
        materials.columns.astype(str).str.strip().str.lower().str.replace(" ", "_")
    )
    material_column = _find_column(
        materials.columns, ["material", "materials", "name"], "material list"
    )
    return (
        materials[material_column]
        .dropna()
        .astype(str)
        .map(_normalise_material)
        .drop_duplicates()
        .tolist()
    )


# =====================================================================
# 2. MATERIAL DEMAND & SOURCING PLOTS
# =====================================================================
def load_basecase_minerals():
    df = read_excel_safe(FILE_PATH, sheet_name="minerals")
    df.columns = df.columns.str.lower()
    df["stf"] = pd.to_numeric(df["stf"].ffill(), errors="coerce")
    df["materials"] = df["materials"].astype(str).str.strip().str.lower()
    return df[df["stf"].between(2025, 2050)]


def plot_basecase_materials(
    df,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=18,
    tick_size=15,
    legend_size=18,
    title_size=20,
    figsize=(10.2, 8.5),
):
    """Plot 2x2 grid for selected materials (Aluminum, Copper, Neodymium, Silicon)."""
    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    fig, axes = plt.subplots(2, 2, figsize=figsize, sharex=False, squeeze=False)
    for axis, material in zip(axes.flat, MATERIALS_TO_PLOT):
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        material_df = (
            df[df["materials"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        imported = material_df["material_imported"].values * multiplier
        mined = material_df["material_mined"].values * multiplier
        recycled = material_df["material_recycled"].values * multiplier
        demand = imported + mined + recycled

        axis.stackplot(
            years,
            imported,
            mined,
            recycled,
            colors=[
                MATERIAL_COLORS["Imported"],
                MATERIAL_COLORS["Mined"],
                MATERIAL_COLORS["Recycled"],
            ],
            edgecolor="black",
            linewidth=0.4,
        )
        axis.plot(
            years,
            demand,
            color=MATERIAL_COLORS["Demand"],
            linewidth=1.6,
            label="Annual demand",
        )

        # Clean title without the unit, regular font weight
        axis.set_title(f"{material.capitalize()}", fontsize=title_size, pad=8)

        # Local labels for both axes on every subplot
        axis.set_ylabel(f"Material demand ({unit})", fontsize=label_size)

        axis.set_xlim(start_year, end_year)
        axis.set_xticks(xticks)
        axis.set_xticklabels([str(year) for year in xticks])
        axis.yaxis.set_major_locator(MaxNLocator(nbins=4))
        axis.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: "0" if value == 0 else f"{value:,.1f}")
        )
        axis.grid(axis="y", linestyle="--", alpha=0.35)
        axis.set_axisbelow(False)
        axis.xaxis.set_zorder(10)
        axis.yaxis.set_zorder(10)

        # Readable tick parameters without being bold
        axis.tick_params(axis="y", which="major", labelsize=tick_size, pad=5)
        axis.tick_params(
            axis="x",
            which="major",
            labelsize=tick_size,
            pad=8,
            labelbottom=True,
            colors="black",
        )

    handles = [
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=MATERIAL_COLORS["Imported"], edgecolor="black",
            label="Imported",
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=MATERIAL_COLORS["Mined"], edgecolor="black",
            label="Mined",
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=MATERIAL_COLORS["Recycled"], edgecolor="black",
            label="Recycled",
        ),
        plt.Line2D([], [], color=MATERIAL_COLORS["Demand"], lw=2.2, label="Annual demand")
    ]

    # Legend remains large and clean with no border
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=legend_size,
        handlelength=2.0,
        handleheight=1.2,
        columnspacing=1.8,
    )

    # Adjusted the layout rectangle to account for the legend at the bottom and lack of main title
    fig.tight_layout(rect=(0.08, 0.12, 0.98, 0.98), w_pad=1.0, h_pad=1.0)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_Materials_Selected{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


def plot_basecase_materials_unit_group(
    df,
    unit_label,
    materials_in_group,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=11,
    tick_size=9,
    legend_size=12,
    title_size=11,
):
    """Plot dedicated grid for materials sharing the same unit (kt, t, or kg) for demand and sourcing."""
    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    n_mats = len(materials_in_group)
    if n_mats <= 4:
        ncols = 2
        nrows = int(np.ceil(n_mats / ncols))
        figsize = (12, 4 * nrows)
    elif n_mats <= 6:
        ncols = 3
        nrows = int(np.ceil(n_mats / ncols))
        figsize = (14, 3.8 * nrows)
    else:
        ncols = 4
        nrows = int(np.ceil(n_mats / ncols))
        figsize = (16, 3.8 * nrows)

    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, squeeze=False)
    axes_flat = axes.flat

    for idx, material in enumerate(materials_in_group):
        ax = axes_flat[idx]
        unit, multiplier = MATERIAL_UNITS.get(material, (unit_label, 1.0))
        material_df = (
            df[df["materials"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        imported = material_df["material_imported"].values * multiplier
        mined = material_df["material_mined"].values * multiplier
        recycled = material_df["material_recycled"].values * multiplier
        demand = imported + mined + recycled

        ax.stackplot(
            years,
            imported,
            mined,
            recycled,
            colors=[
                MATERIAL_COLORS["Imported"],
                MATERIAL_COLORS["Mined"],
                MATERIAL_COLORS["Recycled"],
            ],
            edgecolor="black",
            linewidth=0.4,
        )
        ax.plot(
            years,
            demand,
            color=MATERIAL_COLORS["Demand"],
            linewidth=1.6,
            label="Annual demand",
        )
        ax.set_title(material.capitalize(), fontsize=title_size)
        ax.set_xlim(start_year, end_year)
        ax.set_xticks(xticks)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.1f}"))
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.set_axisbelow(True)
        ax.tick_params(axis="both", which="major", labelsize=tick_size)

    for ax in axes_flat[n_mats:]:
        ax.set_visible(False)

    handles = [
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=MATERIAL_COLORS["Imported"], edgecolor="black",
            label="Imported",
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=MATERIAL_COLORS["Mined"], edgecolor="black",
            label="Mined",
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=MATERIAL_COLORS["Recycled"], edgecolor="black",
            label="Recycled",
        ),
        plt.Line2D([], [], color=MATERIAL_COLORS["Demand"], lw=2, label="Annual demand")
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=True, fontsize=legend_size)
    fig.suptitle(f"Material demand and sourcing – {unit_label} materials ({start_year}–{end_year})", fontsize=title_size + 2)
    fig.supxlabel("Year", fontsize=label_size)
    fig.supylabel(f"Material quantity ({unit_label})", fontsize=label_size)
    fig.tight_layout(rect=(0.04, 0.08, 1, 0.95))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_Materials_{unit_label}{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


def plot_basecase_materials_all(
    df,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=16,
    tick_size=13.5,
    legend_size=16,
    title_size=17,
    figsize=(13.0, 16.0),
):
    """
    Plot all 17 CRMA materials alphabetically for demand and sourcing in a 6x3 grid.
    The 17 materials occupy slots 1 to 17, and the 18th slot hosts
    the dedicated shared legend card to keep the grid perfectly balanced.
    """
    sorted_materials = sorted(CRMA_MATERIALS)
    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    ncols = 3
    nrows = 6
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
    axes_flat = axes.flat

    for idx, material in enumerate(sorted_materials):
        ax = axes_flat[idx]
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        material_df = (
            df[df["materials"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        imported = material_df["material_imported"].values * multiplier
        mined = material_df["material_mined"].values * multiplier
        recycled = material_df["material_recycled"].values * multiplier
        demand = imported + mined + recycled

        ax.stackplot(
            years,
            imported,
            mined,
            recycled,
            colors=[
                MATERIAL_COLORS["Imported"],
                MATERIAL_COLORS["Mined"],
                MATERIAL_COLORS["Recycled"],
            ],
            edgecolor="black",
            linewidth=0.35,
            zorder=1,
        )
        ax.plot(
            years,
            demand,
            color=MATERIAL_COLORS["Demand"],
            linewidth=1.5,
            label="Annual demand",
            zorder=2,
        )

        ax.set_title(f"{material.capitalize()}", fontsize=title_size, loc="center", pad=7, fontweight="normal")
        ax.set_ylabel(f"Demand ({unit})", fontsize=label_size, labelpad=5)

        ax.set_xlim(start_year, end_year)
        ax.set_xticks(xticks)
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4, min_n_ticks=3))

        max_val = demand.max()
        if max_val >= 10:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda x, _: "0" if np.isclose(x, 0.0) else f"{x:,.0f}")
            )
        elif max_val >= 1:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda x, _: "0" if np.isclose(x, 0.0) else f"{x:,.1f}")
            )
        else:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda x, _: "0" if np.isclose(x, 0.0) else f"{x:,.2f}")
            )

        ax.grid(axis="y", linestyle="--", alpha=0.4, color="gray", zorder=0)
        ax.set_axisbelow(False)

        ax.tick_params(axis="y", which="major", direction="out", length=3.5, top=False, right=False, labelsize=tick_size, pad=4)
        ax.tick_params(axis="x", which="major", direction="out", length=3.5, top=False, right=False, labelsize=tick_size, pad=6)
        ax.tick_params(axis="both", which="minor", direction="in", length=2, top=True, right=True)
        ax.xaxis.set_minor_locator(MultipleLocator(1))

    axes_flat[17].set_visible(False)

    legend_handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=MATERIAL_COLORS["Imported"], edgecolor="black", linewidth=0.6, label="Imported"),
        plt.Rectangle((0, 0), 1, 1, facecolor=MATERIAL_COLORS["Mined"], edgecolor="black", linewidth=0.6, label="Mined"),
        plt.Rectangle((0, 0), 1, 1, facecolor=MATERIAL_COLORS["Recycled"], edgecolor="black", linewidth=0.6, label="Recycled"),
        plt.Line2D([], [], color=MATERIAL_COLORS["Demand"], lw=2.3, label="Annual demand"),
    ]

    plt.tight_layout(pad=1.4, h_pad=1.6, w_pad=1.5, rect=(0.0, 0.055, 1.0, 1.0))
    group_start = axes_flat[15].get_position().x0
    group_end = axes_flat[16].get_position().x1
    shift = 0.5 - (group_start + group_end) / 2
    for index in (15, 16):
        position = axes_flat[index].get_position()
        axes_flat[index].set_position(
            [position.x0 + shift, position.y0, position.width, position.height]
        )

    fig.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.005),
        ncol=4,
        frameon=False,
        fontsize=legend_size,
        handlelength=1.6,
        handleheight=1.1,
        columnspacing=1.2,
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = OUTPUT_DIR / f"Fig_Basecase_Materials_All_Materials{suffix}.pdf"
    out_png = OUTPUT_DIR / f"Fig_Basecase_Materials_All_Materials{suffix}.png"
    safe_savefig(fig, out_pdf, format="pdf", bbox_inches="tight")
    safe_savefig(fig, out_png, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] Material demand & sourcing (all 17 materials) gespeichert: {out_pdf}")


# =====================================================================
# 3. AVAILABLE SCRAP & RECYCLING (UTILIZED SCRAP) PLOTS
# =====================================================================
def calculate_material_scrap(df_scrap, df_minerals, df_fractions, materials, start_year=2025, end_year=2050):
    """
    Calculate annual unused scrap stockpile and recycled material (utilized scrap) by material in kt.

    - unused_scrap: capacity_scrap_total [kt of equipment] * material_fraction [dimensionless]
    - material_recycled: pulled directly from sheet 'minerals' [kt]
    - total_available: unused_scrap + material_recycled [kt]
    """
    scrap = df_scrap.copy()
    scrap.columns = scrap.columns.astype(str).str.strip().str.lower()
    tech_column = _find_column(
        scrap.columns, ["tech", "technology"], "scrap technology"
    )
    quantity_column = _find_column(
        scrap.columns, ["capacity_scrap_total"], "total scrap capacity"
    )
    scrap["stf"] = pd.to_numeric(scrap["stf"].ffill(), errors="coerce")
    scrap["tech"] = scrap[tech_column].map(_normalise_key)
    scrap[quantity_column] = pd.to_numeric(
        scrap[quantity_column], errors="coerce"
    ).fillna(0)

    merged = scrap.merge(df_fractions, on="tech", how="inner")
    merged["unused_scrap"] = merged[quantity_column] * merged["fraction"]
    unused = (
        merged.groupby(["stf", "material"], as_index=False)["unused_scrap"]
        .sum()
    )

    minerals = df_minerals.copy()
    minerals.columns = minerals.columns.astype(str).str.strip().str.lower()
    material_column = _find_column(
        minerals.columns, ["materials", "material"], "mineral material"
    )
    minerals["stf"] = pd.to_numeric(
        minerals["stf"].ffill(), errors="coerce"
    )
    minerals["material"] = minerals[material_column].map(_normalise_material)
    minerals["material_recycled"] = pd.to_numeric(
        minerals["material_recycled"], errors="coerce"
    ).fillna(0)
    recycled = (
        minerals.groupby(["stf", "material"], as_index=False)["material_recycled"]
        .sum()
    )

    years = np.arange(start_year, end_year + 1)
    materials = [m for m in materials if m]
    index = pd.MultiIndex.from_product(
        [years, materials], names=["stf", "material"]
    )
    result = (
        unused.set_index(["stf", "material"])
        .join(recycled.set_index(["stf", "material"]), how="outer")
        .reindex(index)
        .fillna(0)
        .reset_index()
    )
    result["total_available"] = result["unused_scrap"] + result["material_recycled"]
    return result


def calculate_decommissioned_material_scrap(
    df_decom,
    df_minerals,
    df_fractions,
    df_scrap_factors,
    materials,
    start_year=2025,
    end_year=2050,
):
    """Calculate cumulative gross decommissioned material and leftover potential."""
    decom = df_decom.copy()
    decom.columns = decom.columns.astype(str).str.strip().str.lower()
    tech_column = _find_column(decom.columns, ["tech", "technology"], "decommissioned technology")
    quantity_column = _find_column(
        decom.columns, ["capacity_dec", "value"], "decommissioned capacity"
    )
    decom["stf"] = pd.to_numeric(decom["stf"].ffill(), errors="coerce")
    decom["tech"] = decom[tech_column].map(_normalise_key)
    decom["capacity_dec"] = pd.to_numeric(decom[quantity_column], errors="coerce").fillna(0)
    decom = decom.merge(df_scrap_factors, on="tech", how="inner")
    decom["scrap"] = decom["capacity_dec"] * decom["f_scrap"]
    decom = decom[decom["stf"] <= end_year]
    decom = decom.merge(df_fractions, on="tech", how="inner")
    decom["total_decommissioned"] = decom["scrap"] * decom["fraction"]
    gross = decom.groupby(["stf", "material"])["total_decommissioned"].sum().reset_index()
    gross = gross.sort_values(["material", "stf"])
    gross["total_decommissioned"] = gross.groupby("material")["total_decommissioned"].cumsum()

    minerals = df_minerals.copy()
    minerals.columns = minerals.columns.astype(str).str.strip().str.lower()
    material_column = _find_column(minerals.columns, ["materials", "material"], "mineral material")
    minerals["stf"] = pd.to_numeric(minerals["stf"].ffill(), errors="coerce")
    minerals["material"] = minerals[material_column].map(_normalise_material)
    minerals["material_recycled"] = pd.to_numeric(
        minerals["material_recycled"], errors="coerce"
    ).fillna(0)
    recycled = minerals[minerals["stf"] <= end_year].groupby(
        ["stf", "material"], as_index=False
    )["material_recycled"].sum()
    recycled["material_recycled"] = recycled.groupby("material")["material_recycled"].cumsum()

    years = np.arange(start_year, end_year + 1)
    index = pd.MultiIndex.from_product([years, materials], names=["stf", "material"])
    result = (
        gross.set_index(["stf", "material"])
        .join(recycled.set_index(["stf", "material"]), how="outer")
        .reindex(index)
        .fillna(0)
        .reset_index()
    )
    result["leftover_potential"] = (
        result["total_decommissioned"] - result["material_recycled"]
    ).clip(lower=0)
    return result


def plot_material_scrap_selected(
    df_scrap,
    df_minerals,
    df_fractions,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=16,
    tick_size=13.5,
    legend_size=16,
    title_size=17,
    figsize=(13.0, 6.4),
):
    """
    Plot 5 selected materials for scrap stocks in a 2x3 (3-2) grid:
    Row 1: Aluminum, Copper, Neodymium
    Row 2: Praseodymium, Silicon (centered)
    """
    ordered_materials = [
        "aluminum",
        "copper",
        "neodymium",
        "praseodymium",
        "silicon",
    ]
    material_scrap = calculate_material_scrap(
        df_scrap,
        df_minerals,
        df_fractions,
        ordered_materials,
        start_year=start_year,
        end_year=end_year,
    )
    plot_data = material_scrap[material_scrap["stf"].between(start_year, end_year)]

    csv_data = plot_data.copy()
    csv_data["unit"] = csv_data["material"].map(
        lambda material: MATERIAL_UNITS.get(material, ("kt", 1.0))[0]
    )
    csv_data["multiplier"] = csv_data["material"].map(
        lambda material: MATERIAL_UNITS.get(material, ("kt", 1.0))[1]
    )
    for column in ["unused_scrap", "material_recycled", "total_available"]:
        csv_data[column] = csv_data[column] * csv_data["multiplier"]
    csv_data = (
        csv_data.rename(
            columns={
                "stf": "year",
                "unused_scrap": "unused",
                "material_recycled": "utilized",
                "total_available": "total",
            }
        )
        .sort_values(["year", "material"])
        [["year", "material", "unit", "unused", "utilized", "total"]]
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_name = f"Data_Basecase_Material_Scrap_Selected{suffix}.csv"
    try:
        csv_data.to_csv(OUTPUT_DIR / csv_name, index=False)
    except Exception as e:
        print(f"[WARN] Could not write {csv_name} (possibly open in Excel): {e}")

    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    remaining_color = "#5BC0BE"
    recovered_color = "#3A506B"

    nrows = 2
    ncols = 3
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
    axes_flat = axes.flat

    for idx, material in enumerate(ordered_materials):
        ax = axes_flat[idx]
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        mat_data = (
            plot_data[plot_data["material"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        unused = mat_data["unused_scrap"].values * multiplier
        utilized = mat_data["material_recycled"].values * multiplier
        total = mat_data["total_available"].values * multiplier

        ax.stackplot(
            years,
            unused,
            utilized,
            colors=[remaining_color, recovered_color],
            edgecolor="black",
            linewidth=0.35,
            zorder=1,
        )
        ax.plot(
            years,
            total,
            color=TOTAL_SCRAP_LINE_COLOR,
            linewidth=1.5,
            label="Available scrap pool",
            zorder=2,
        )

        ax.set_title(f"{material.capitalize()}", fontsize=title_size, loc="center", pad=7, fontweight="normal")
        ax.set_ylabel(f"Scrap ({unit})", fontsize=label_size, labelpad=5)

        ax.set_xlim(start_year, end_year)
        ax.set_xticks(xticks)
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4, min_n_ticks=3))

        max_val = total.max()
        if max_val >= 10:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda x, _: "0" if np.isclose(x, 0.0) else f"{x:,.0f}")
            )
        elif max_val >= 1:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda x, _: "0" if np.isclose(x, 0.0) else f"{x:,.1f}")
            )
        else:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda x, _: "0" if np.isclose(x, 0.0) else f"{x:,.2f}")
            )

        ax.grid(axis="y", linestyle="--", alpha=0.4, color="gray", zorder=0)
        ax.set_axisbelow(False)

        ax.tick_params(axis="y", which="major", direction="out", length=3.5, top=False, right=False, labelsize=tick_size, pad=4)
        ax.tick_params(axis="x", which="major", direction="out", length=3.5, top=False, right=False, labelsize=tick_size, pad=6)
        ax.tick_params(axis="both", which="minor", direction="in", length=2, top=True, right=True)
        ax.xaxis.set_minor_locator(MultipleLocator(1))

    # 6. Slot ausblenden
    axes_flat[5].set_visible(False)

    legend_handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=remaining_color, edgecolor="black", linewidth=0.6, label="Remaining scrap stock"),
        plt.Rectangle((0, 0), 1, 1, facecolor=recovered_color, edgecolor="black", linewidth=0.6, label="Recovered material"),
        plt.Line2D([], [], color=TOTAL_SCRAP_LINE_COLOR, lw=2.3, label="Available scrap pool"),
    ]

    plt.tight_layout(pad=1.4, h_pad=1.6, w_pad=1.5, rect=(0.0, 0.12, 1.0, 1.0))

    # Untere 2 Panels exakt mittig unter den oberen 3 Panels ausrichten
    top_center = (axes_flat[0].get_position().x0 + axes_flat[2].get_position().x1) / 2
    bottom_center = (axes_flat[3].get_position().x0 + axes_flat[4].get_position().x1) / 2
    shift = top_center - bottom_center
    for index in (3, 4):
        pos = axes_flat[index].get_position()
        axes_flat[index].set_position(
            [pos.x0 + shift, pos.y0, pos.width, pos.height]
        )

    fig.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.01),
        ncol=3,
        frameon=False,
        fontsize=legend_size,
        handlelength=1.6,
        handleheight=1.1,
        columnspacing=1.2,
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = OUTPUT_DIR / f"Fig_Basecase_Material_Scrap_Selected{suffix}.pdf"
    out_png = OUTPUT_DIR / f"Fig_Basecase_Material_Scrap_Selected{suffix}.png"
    safe_savefig(fig, out_pdf, format="pdf", bbox_inches="tight")
    safe_savefig(fig, out_png, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] Selected material scrap (3-2 layout) gespeichert: {out_pdf}")


def plot_material_scrap_decommissioned(
    df_decom,
    df_minerals,
    df_fractions,
    df_scrap_factors,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=18,
    tick_size=15,
    legend_size=18,
    title_size=20,
    figsize=(13.5, 8.5),
):
    """Plot gross cumulative decommissioned material and its leftover potential."""
    sorted_materials = sorted(MATERIALS_TO_PLOT)[:4]
    data = calculate_decommissioned_material_scrap(
        df_decom,
        df_minerals,
        df_fractions,
        df_scrap_factors,
        sorted_materials,
        start_year=start_year,
        end_year=end_year,
    )
    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    # 2 rows x 3 cols: row 0 holds 3 panels, row 1 holds 1 panel (left-aligned)
    fig, axes = plt.subplots(2, 3, figsize=figsize, sharex=True, squeeze=False)
    plot_axes = [axes[0, 0], axes[0, 1], axes[0, 2], axes[1, 0]]
    for hidden_ax in (axes[1, 1], axes[1, 2]):
        hidden_ax.set_visible(False)

    remaining_color = "#5BC0BE"
    recovered_color = "#3A506B"

    for axis, material in zip(plot_axes, sorted_materials):
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        mat_data = (
            data[data["material"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        leftover = mat_data["leftover_potential"].values * multiplier
        recovered = mat_data["material_recycled"].values * multiplier
        total = mat_data["total_decommissioned"].values * multiplier

        axis.stackplot(
            years,
            leftover,
            recovered,
            colors=[remaining_color, recovered_color],
            labels=["Remaining scrap stock", "Recovered material"],
            edgecolor="black",
            linewidth=0.3,
        )
        axis.plot(
            years,
            total,
            color=TOTAL_SCRAP_LINE_COLOR,
            linewidth=1.2,
            label="Gross decommissioned material",
        )
        axis.set_title(material.capitalize(), fontsize=title_size, pad=8)
        axis.set_ylabel(f"Material ({unit})", fontsize=label_size)
        axis.set_xlim(start_year, end_year)
        axis.set_xticks(xticks)
        axis.tick_params(axis="x", which="both", labelbottom=True)
        axis.yaxis.set_major_locator(MaxNLocator(nbins=4))
        axis.yaxis.set_major_formatter(StrMethodFormatter("{x:,.1f}"))
        axis.grid(axis="y", linestyle="--", alpha=0.35)
        axis.set_axisbelow(True)
        axis.tick_params(axis="both", which="major", labelsize=tick_size)

    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=remaining_color, edgecolor="black", label="Remaining scrap stock"),
        plt.Rectangle((0, 0), 1, 1, facecolor=recovered_color, edgecolor="black", label="Recovered material"),
        plt.Line2D([], [], color=TOTAL_SCRAP_LINE_COLOR, lw=1.8, label="Gross decommissioned material"),
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=3,
        frameon=False,
        fontsize=legend_size,
        handlelength=2.0,
        handleheight=1.2,
        columnspacing=1.8,
    )
    fig.supxlabel("Year", fontsize=label_size)
    fig.tight_layout(rect=(0.02, 0.08, 0.98, 0.98))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_Material_Scrap_Decommissioned{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


def plot_material_scrap_unit_group(
    df_scrap,
    df_minerals,
    df_fractions,
    unit_label,
    materials_in_group,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=11,
    tick_size=9,
    legend_size=12,
    title_size=11,
):
    """Plot a dedicated grid for materials sharing the same unit (kt, t, or kg)."""
    material_scrap = calculate_material_scrap(
        df_scrap, df_minerals, df_fractions, materials_in_group, start_year=start_year, end_year=end_year
    )
    plot_data = material_scrap[material_scrap["stf"].between(start_year, end_year)]
    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    n_mats = len(materials_in_group)
    if n_mats <= 4:
        ncols = 2
        nrows = int(np.ceil(n_mats / ncols))
        figsize = (12, 4 * nrows)
    elif n_mats <= 6:
        ncols = 3
        nrows = int(np.ceil(n_mats / ncols))
        figsize = (14, 3.8 * nrows)
    else:
        ncols = 4
        nrows = int(np.ceil(n_mats / ncols))
        figsize = (16, 3.8 * nrows)

    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, squeeze=False)
    axes_flat = axes.flat

    for idx, material in enumerate(materials_in_group):
        ax = axes_flat[idx]
        unit, multiplier = MATERIAL_UNITS.get(material, (unit_label, 1.0))
        mat_data = (
            plot_data[plot_data["material"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        unused = mat_data["unused_scrap"].values * multiplier
        utilized = mat_data["material_recycled"].values * multiplier
        total = mat_data["total_available"].values * multiplier

        ax.stackplot(
            years,
            unused,
            utilized,
            colors=[UNUSED_SCRAP_COLOR, UTILIZED_SCRAP_COLOR],
            labels=["Remaining scrap stock", "Recovered material"],
            edgecolor="black",
            linewidth=0.3,
        )
        ax.plot(
            years,
            total,
            color=TOTAL_SCRAP_LINE_COLOR,
            linewidth=1.2,
            label="Available scrap pool",
        )
        ax.set_title(material.capitalize(), fontsize=title_size)
        ax.set_xlim(start_year, end_year)
        ax.set_xticks(xticks)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.1f}"))
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.set_axisbelow(True)
        ax.tick_params(axis="both", which="major", labelsize=tick_size)

    for ax in axes_flat[n_mats:]:
        ax.set_visible(False)

    handles = [
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=UNUSED_SCRAP_COLOR, edgecolor="black",
            label="Remaining scrap stock",
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=UTILIZED_SCRAP_COLOR, edgecolor="black",
            label="Recovered material",
        ),
        plt.Line2D([], [], color=TOTAL_SCRAP_LINE_COLOR, lw=1.5, label="Available scrap pool"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=True, fontsize=legend_size)
    fig.supxlabel("Year", fontsize=label_size)
    fig.supylabel(f"Material quantity ({unit_label})", fontsize=label_size)
    fig.tight_layout(rect=(0.04, 0.08, 1, 0.95))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_Material_Scrap_{unit_label}{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


def plot_material_scrap_all(
    df_scrap,
    df_minerals,
    df_fractions,
    materials,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=16,
    tick_size=13.5,
    legend_size=16,
    title_size=17,
    figsize=(13.0, 16.0),
):
    """
    Plot all 17 CRMA materials alphabetically for available scrap and recycling in a 6x3 grid.
    The 17 materials occupy slots 1 to 17, and the 18th slot hosts
    the dedicated shared legend card.
    """
    crma_mats = [m for m in materials if m in CRMA_MATERIALS]
    sorted_materials = sorted(crma_mats)

    material_scrap = calculate_material_scrap(
        df_scrap, df_minerals, df_fractions, sorted_materials, start_year=start_year, end_year=end_year
    )
    plot_data = material_scrap[material_scrap["stf"].between(start_year, end_year)]
    years = np.arange(start_year, end_year + 1)
    xticks = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]

    ncols = 3
    nrows = 6
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
    axes_flat = axes.flat
    for idx, material in enumerate(sorted_materials):
        ax = axes_flat[idx]
        unit, multiplier = MATERIAL_UNITS.get(material, ("kt", 1.0))
        mat_data = (
            plot_data[plot_data["material"] == material]
            .set_index("stf")
            .reindex(years)
            .fillna(0)
        )
        unused = mat_data["unused_scrap"].values * multiplier
        utilized = mat_data["material_recycled"].values * multiplier
        total = mat_data["total_available"].values * multiplier

        ax.stackplot(
            years,
            unused,
            utilized,
            colors=[UNUSED_SCRAP_COLOR, UTILIZED_SCRAP_COLOR],
            labels=["Remaining scrap stock", "Recovered material"],
            edgecolor="black",
            linewidth=0.35,
            zorder=1,
        )
        ax.plot(
            years,
            total,
            color=TOTAL_SCRAP_LINE_COLOR,
            linewidth=1.4,
            label="Available scrap pool",
            zorder=2,
        )
        ax.set_title(f"{material.capitalize()}", fontsize=title_size, loc="center", pad=7, fontweight="normal")
        ax.set_ylabel(f"Scrap ({unit})", fontsize=label_size, labelpad=5)
        ax.set_xlim(start_year, end_year)
        ax.set_xticks(xticks)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4))

        max_val = total.max()
        if max_val >= 10:
            ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        elif max_val >= 1:
            ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.1f}"))
        else:
            ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.2f}"))

        ax.grid(axis="y", linestyle="--", alpha=0.4, color="gray", zorder=0)
        ax.set_axisbelow(False)
        ax.tick_params(axis="y", which="major", direction="out", length=3.5, top=False, right=False, labelsize=tick_size, pad=4)
        ax.tick_params(axis="x", which="major", direction="out", length=3.5, top=False, right=False, labelsize=tick_size, pad=6)
        ax.tick_params(axis="both", which="minor", direction="in", length=2, top=True, right=True)
        ax.xaxis.set_minor_locator(MultipleLocator(1))

    axes_flat[17].set_visible(False)

    legend_handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=UNUSED_SCRAP_COLOR, edgecolor="black", linewidth=0.6, label="Remaining scrap stock"),
        plt.Rectangle((0, 0), 1, 1, facecolor=UTILIZED_SCRAP_COLOR, edgecolor="black", linewidth=0.6, label="Recovered material"),
        plt.Line2D([], [], color=TOTAL_SCRAP_LINE_COLOR, lw=2.3, label="Total available pool"),
    ]

    plt.tight_layout(pad=1.5, h_pad=1.8, w_pad=1.5, rect=(0.0, 0.075, 1.0, 1.0))
    group_start = axes_flat[15].get_position().x0
    group_end = axes_flat[16].get_position().x1
    shift = 0.5 - (group_start + group_end) / 2
    for index in (15, 16):
        position = axes_flat[index].get_position()
        axes_flat[index].set_position(
            [position.x0 + shift, position.y0, position.width, position.height]
        )

    fig.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.01),
        ncol=3,
        frameon=False,
        fontsize=legend_size,
        handlelength=1.8,
        handleheight=1.15,
        columnspacing=1.7,
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = OUTPUT_DIR / f"Fig_Basecase_Material_Scrap_All_Materials{suffix}.pdf"
    out_png = OUTPUT_DIR / f"Fig_Basecase_Material_Scrap_All_Materials{suffix}.png"
    safe_savefig(fig, out_pdf, format="pdf", bbox_inches="tight")
    safe_savefig(fig, out_png, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] Material scrap (all 17 materials) gespeichert: {out_pdf}")


def plot_material_scrap(df_scrap, df_minerals, df_fractions_or_intensity, materials=None, start_year=2025, end_year=2050, suffix=""):
    """
    Generate material scrap plots for selected key materials, unit groups (kt, t, kg), and all CRMA materials.
    """
    if not isinstance(df_fractions_or_intensity, pd.DataFrame) or "fraction" not in df_fractions_or_intensity.columns:
        df_fractions = load_material_fractions()
    else:
        df_fractions = df_fractions_or_intensity

    # 1. 2x2 Selected materials (Aluminum [kt], Copper [kt], Neodymium [t], Silicon [kt])
    plot_material_scrap_selected(df_scrap, df_minerals, df_fractions, start_year=start_year, end_year=end_year, suffix=suffix)

    # 2. Grouped plots by unit: kt, t, kg
    plot_material_scrap_unit_group(df_scrap, df_minerals, df_fractions, "kt", KT_MATERIALS, start_year=start_year, end_year=end_year, suffix=suffix)
    plot_material_scrap_unit_group(df_scrap, df_minerals, df_fractions, "t", T_MATERIALS, start_year=start_year, end_year=end_year, suffix=suffix)
    plot_material_scrap_unit_group(df_scrap, df_minerals, df_fractions, "kg", KG_MATERIALS, start_year=start_year, end_year=end_year, suffix=suffix)

    # 3. All CRMA materials matrix
    if materials is None:
        materials = load_materials()
    plot_material_scrap_all(df_scrap, df_minerals, df_fractions, materials, start_year=start_year, end_year=end_year, suffix=suffix)


# =====================================================================
# 4. SOURCING / SUPPLY MIX HELPER FUNCTION
# =====================================================================
def load_supply_mix_data(file_path):
    """Load and merge supply_mix, net_domestic_production, and net_domestic_stockout sheets."""

    def load_sheet(sheet_name, value_col_name):
        df = read_excel_safe(file_path, sheet_name=sheet_name)
        df.columns = df.columns.str.lower()
        df["stf"] = df["stf"].ffill()
        if "location" in df.columns:
            df["location"] = df["location"].ffill()
        df["tech"] = df["tech"].ffill()
        df["tech"] = df["tech"].astype(str).str.strip()
        df["stages"] = df["stages"].astype(str).str.strip()
        df["stf"] = pd.to_numeric(df["stf"], errors="coerce")
        keys = ["stf", "location", "tech", "stages"]
        val_col = [c for c in df.columns if c not in keys][0]
        df[val_col] = pd.to_numeric(df[val_col], errors="coerce").fillna(0)
        return df[["stf", "tech", "stages", val_col]].rename(columns={val_col: value_col_name})

    df_total = load_sheet("supply_mix", "Total")
    df_prod = load_sheet("net_domestic_production", "capacity_produced_flow")
    df_stock = load_sheet("net_domestic_stockout", "capacity_produced_stockout")

    merged = pd.merge(df_total, df_prod, on=["stf", "tech", "stages"], how="outer")
    merged = pd.merge(merged, df_stock, on=["stf", "tech", "stages"], how="outer").fillna(0)

    # Merge flow and stockout into a single Domestic Production variable
    merged["Domestic Production"] = merged["capacity_produced_flow"] + merged["capacity_produced_stockout"]

    # Calculate Imported as Total minus Domestic
    merged["Imported"] = (merged["Total"] - merged["Domestic Production"]).clip(lower=0)

    return merged


def plot_supply_mix_tech_periods(
    df_supply,
    tech,
    stages,
    end_year=2050,
    suffix="",
    label_size=11,
    tick_size=9.5,
    legend_size=17,
    title_size=12,
    caption_size=15,
):
    """Plot a 2-row grid (Top: Absolute, Bottom: Relative 100%) for a single technology across its periods."""
    period_bins = [
        (2025, 2030, "2025-2030", "2025–2030"),
        (2031, 2040, "2031-2040", "2031–2040"),
        (2041, 2050, "2041-2050", "2041–2050"),
    ]
    active_bins = [(lo, hi, raw_k, disp_lbl) for lo, hi, raw_k, disp_lbl in period_bins if hi <= end_year]
    raw_period_keys = [raw_k for _, _, raw_k, _ in active_bins]
    period_labels = [disp_lbl for _, _, _, disp_lbl in active_bins]
    x_indices = np.arange(len(period_labels))
    bar_width = 0.60

    # 1. Helper function to map individual years to periods
    def map_year_to_period(y):
        for lo, hi, raw_k, _ in active_bins:
            if lo <= y <= hi:
                return raw_k
        return None

    # 2. Filter for tech, map years to periods, and sum
    df_plot = df_supply[
        (df_supply["tech"] == tech)
        & (df_supply["stages"].isin(stages))
        & (df_supply["stf"] <= end_year)
    ].copy()
    df_plot["period"] = df_plot["stf"].apply(map_year_to_period)

    # Drop years outside our scope, then group by stage and period, and sum
    df_grouped = (
        df_plot.dropna(subset=["period"])
        .groupby(["stages", "period"])[["Domestic Production", "Imported"]]
        .sum()
        .reset_index()
    )

    n_stages = len(stages)
    ncols = n_stages
    nrows = 2
    # Publication-ready compact width: 11.2 in for 4 cols (solarPV), 9.2 in for 3 cols (wind)
    figsize = (11.2, 7.0) if ncols == 4 else (9.2, 7.0)

    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, sharex=True, squeeze=False)

    for col_idx, stage in enumerate(stages):
        ax_abs = axes[0, col_idx]
        ax_rel = axes[1, col_idx]

        # Extract summed data for this stage and enforce period order
        df_stage = (
            df_grouped[df_grouped["stages"] == stage]
            .set_index("period")
            .reindex(raw_period_keys)
            .fillna(0)
        )

        dom = df_stage["Domestic Production"].values
        imp = df_stage["Imported"].values
        total = dom + imp

        # ==========================================
        # TOP ROW: Absolute Capacity (Summed)
        # ==========================================
        ax_abs.bar(
            x_indices, dom, width=bar_width,
            color=SUPPLY_MIX_COLORS.get("Domestic Production", "#AA96DA"),
            edgecolor="black", linewidth=0.4, zorder=2
        )
        ax_abs.bar(
            x_indices, imp, bottom=dom, width=bar_width,
            color=SUPPLY_MIX_COLORS.get("Imported", "#ff7f0e"),
            edgecolor="black", linewidth=0.4, zorder=2
        )

        stage_name = STAGE_LABELS.get(stage, stage)
        ax_abs.set_title(stage_name, fontsize=title_size, fontweight="normal", pad=4)

        if col_idx == 0:
            ax_abs.set_ylabel("Capacity (GW)", fontsize=label_size, labelpad=6)

        max_val = total.max()
        ax_abs.set_ylim(0, max(max_val * 1.15, 1.0))
        ax_abs.yaxis.set_major_locator(MaxNLocator(nbins=4))

        if max_val >= 10:
            ax_abs.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        else:
            ax_abs.yaxis.set_major_formatter(StrMethodFormatter("{x:,.1f}"))

        ax_abs.grid(axis="y", linestyle="--", alpha=0.35, color="gray", zorder=0)
        ax_abs.set_axisbelow(False)
        ax_abs.tick_params(axis="both", which="major", direction="out", length=2.5, top=False, right=False, labelsize=tick_size)
        ax_abs.tick_params(axis="both", which="minor", direction="in", length=2, top=True, right=True)

        # ==========================================
        # BOTTOM ROW: Relative Share (%)
        # ==========================================
        pct_dom = np.zeros(len(period_labels))
        pct_imp = np.zeros(len(period_labels))

        for j in range(len(total)):
            if total[j] > 0:
                pct_dom[j] = (dom[j] / total[j]) * 100.0
                pct_imp[j] = (imp[j] / total[j]) * 100.0

        ax_rel.bar(
            x_indices, pct_dom, width=bar_width,
            color=SUPPLY_MIX_COLORS.get("Domestic Production", "#AA96DA"),
            edgecolor="black", linewidth=0.4, zorder=2
        )
        ax_rel.bar(
            x_indices, pct_imp, bottom=pct_dom, width=bar_width,
            color=SUPPLY_MIX_COLORS.get("Imported", "#ff7f0e"),
            edgecolor="black", linewidth=0.4, zorder=2
        )

        # NZIA Benchmark line
        ax_rel.axhline(40, color="red", linestyle="--", linewidth=1.5, zorder=4)

        if col_idx == 0:
            ax_rel.set_ylabel("Share of additions", fontsize=label_size, labelpad=6)

        ax_rel.set_ylim(0, 100)
        ax_rel.yaxis.set_major_locator(MultipleLocator(25))
        ax_rel.yaxis.set_major_formatter(PercentFormatter())
        ax_rel.grid(axis="y", linestyle="--", alpha=0.35, color="gray", zorder=0)
        ax_rel.set_axisbelow(False)
        ax_rel.tick_params(axis="both", which="major", direction="out", length=2.5, top=False, right=False, labelsize=tick_size)
        ax_rel.tick_params(axis="both", which="minor", direction="in", length=2, top=True, right=True)

        # Bottom axis labels
        ax_rel.set_xticks(x_indices)
        ax_rel.set_xticklabels(
            period_labels,
            fontsize=tick_size,
            rotation=45,
            ha="right",
            rotation_mode="anchor",
        )

    fig.text(
        0.5,
        0.98,
        "(a) Absolute supplied capacity",
        ha="center",
        va="top",
        fontsize=caption_size,
        fontweight="normal",
    )
    fig.text(
        0.5,
        0.545,
        "(b) Relative supply mix",
        ha="center",
        va="top",
        fontsize=caption_size,
        fontweight="normal",
    )

    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS.get("Domestic Production", "#AA96DA"),
                      edgecolor="black", linewidth=0.4, label="Domestic production"),
        plt.Rectangle((0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS.get("Imported", "#ff7f0e"),
                      edgecolor="black", linewidth=0.4, label="Imported"),
        plt.Line2D([0], [0], color="red", linestyle="--", linewidth=1.8, label="NZIA benchmark (40%)")
    ]

    fig.legend(
        handles=handles,
        loc="lower center",
        bbox_to_anchor=(0.5, -0.01),
        ncol=3,
        frameon=False,
        fontsize=legend_size,
        handlelength=2.0,
        handleheight=1.2,
        columnspacing=1.8,
    )
    fig.subplots_adjust(
        left=0.08,
        right=0.995,
        bottom=0.18,
        top=0.91,
        hspace=0.45,
        wspace=0.25,
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name_pdf = f"Fig_Basecase_SupplyMix_Stacked_{tech}{suffix}.pdf"
    out_name_png = f"Fig_Basecase_SupplyMix_Stacked_{tech}{suffix}.png"
    safe_savefig(fig, OUTPUT_DIR / out_name_pdf, bbox_inches="tight")
    safe_savefig(fig, OUTPUT_DIR / out_name_png, bbox_inches="tight", dpi=300)
    plt.close(fig)


def plot_supply_mix_all_technologies(
    df_supply,
    start_year=2025,
    end_year=2050,
    suffix="",
    label_size=12,
    tick_size=9,
    legend_size=11,
    title_size=11,
):
    """Plot combined AbsoluteBars for all three core technologies (solarPV, windon, windoff) in a unified layout."""
    years_to_plot = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]
    bar_width = 2.5

    # 3 rows: solarPV (4 stages), windon (3 stages), windoff (3 stages) -> 3 rows, 4 columns
    nrows = 3
    ncols = 4
    fig, axes = plt.subplots(nrows, ncols, figsize=(16, 11), squeeze=False)

    techs = [("solarPV", TECH_STAGE_MAP["solarPV"]),
             ("windon", TECH_STAGE_MAP["windon"]),
             ("windoff", TECH_STAGE_MAP["windoff"])]

    for row_idx, (tech, stages) in enumerate(techs):
        tech_title = TECH_DISPLAY_NAMES.get(tech, tech)
        for col_idx in range(ncols):
            ax = axes[row_idx, col_idx]
            if col_idx < len(stages):
                stage = stages[col_idx]
                df_stage = (
                    df_supply[(df_supply["tech"] == tech) & (df_supply["stages"] == stage)]
                    .set_index("stf")
                    .reindex(years_to_plot)
                    .fillna(0)
                )
                prod = df_stage["capacity_produced_flow"].values
                stock = df_stage["capacity_produced_stockout"].values
                imp = df_stage["Imported"].values

                ax.bar(
                    years_to_plot, prod, width=bar_width,
                    color=SUPPLY_MIX_COLORS["capacity_produced_flow"],
                    edgecolor="black", linewidth=0.5, zorder=2,
                )
                ax.bar(
                    years_to_plot, stock, bottom=prod, width=bar_width,
                    color=SUPPLY_MIX_COLORS["capacity_produced_stockout"],
                    edgecolor="black", linewidth=0.5, zorder=2,
                )
                ax.bar(
                    years_to_plot, imp, bottom=prod + stock, width=bar_width,
                    color=SUPPLY_MIX_COLORS["Imported"],
                    edgecolor="black", linewidth=0.5, zorder=2,
                )
                stage_name = STAGE_LABELS.get(stage, stage)
                ax.set_title(f"{tech_title}: {stage_name}", fontsize=title_size)
                ax.set_xlim(start_year - 2.5, end_year + 2.5)
                ax.set_xticks(years_to_plot)
                ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
                ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.1f}"))
                ax.grid(axis="y", linestyle="--", alpha=0.35)
                ax.set_axisbelow(True)
                ax.tick_params(axis="both", which="major", labelsize=tick_size)
                if col_idx == 0:
                    ax.set_ylabel("Capacity (GW)", fontsize=label_size)
            else:
                ax.set_visible(False)

    handles = [
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["capacity_produced_flow"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["capacity_produced_flow"],
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["capacity_produced_stockout"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["capacity_produced_stockout"],
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["Imported"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["Imported"],
        ),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=True, fontsize=legend_size)
    fig.suptitle(f"Component sourcing mix (supply mix) across core technologies ({start_year}–{end_year})", fontsize=title_size + 3)
    fig.supxlabel("Year", fontsize=label_size)
    fig.tight_layout(rect=(0.03, 0.05, 1, 0.96))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_SupplyMix_AbsoluteBars_All{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


def plot_supply_mix_tech_100bars(
    df_supply,
    tech,
    stages,
    start_year=2025,
    end_year=2040,
    suffix="_2040",
    label_size=12,
    tick_size=10,
    legend_size=10,
    title_size=12,
):
    """Plot 100% stacked bars with 40% benchmark line for a single technology across its stages."""
    years_to_plot = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]
    bar_width = 2.5

    n_stages = len(stages)
    if n_stages == 4:
        ncols = 2
        nrows = 2
        figsize = (12, 8)
    else:
        ncols = 3
        nrows = 1
        figsize = (14, 4.5)

    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, squeeze=False)
    axes_flat = axes.flat

    tech_title = TECH_DISPLAY_NAMES.get(tech, tech)

    for idx, stage in enumerate(stages):
        ax = axes_flat[idx]
        df_stage = (
            df_supply[(df_supply["tech"] == tech) & (df_supply["stages"] == stage)]
            .set_index("stf")
            .reindex(years_to_plot)
            .fillna(0)
        )

        pct_prod = np.zeros(len(years_to_plot))
        pct_stock = np.zeros(len(years_to_plot))
        pct_imp = np.zeros(len(years_to_plot))

        for j, year in enumerate(years_to_plot):
            prod = df_stage.loc[year, "capacity_produced_flow"]
            stock = df_stage.loc[year, "capacity_produced_stockout"]
            imp = df_stage.loc[year, "Imported"]
            total = prod + stock + imp
            if total > 0:
                pct_prod[j] = (prod / total) * 100.0
                pct_stock[j] = (stock / total) * 100.0
                pct_imp[j] = (imp / total) * 100.0

        ax.bar(
            years_to_plot,
            pct_prod,
            width=bar_width,
            color=SUPPLY_MIX_COLORS["capacity_produced_flow"],
            edgecolor="black",
            linewidth=0.5,
            zorder=2,
            label=SUPPLY_MIX_LABELS["capacity_produced_flow"],
        )
        ax.bar(
            years_to_plot,
            pct_stock,
            bottom=pct_prod,
            width=bar_width,
            color=SUPPLY_MIX_COLORS["capacity_produced_stockout"],
            edgecolor="black",
            linewidth=0.5,
            zorder=2,
            label=SUPPLY_MIX_LABELS["capacity_produced_stockout"],
        )
        ax.bar(
            years_to_plot,
            pct_imp,
            bottom=pct_prod + pct_stock,
            width=bar_width,
            color=SUPPLY_MIX_COLORS["Imported"],
            edgecolor="black",
            linewidth=0.5,
            zorder=2,
            label=SUPPLY_MIX_LABELS["Imported"],
        )

        # 40% benchmark red dotted line
        ax.axhline(40, color="red", linestyle=":", linewidth=1.5, zorder=5, label="40% benchmark")

        stage_name = STAGE_LABELS.get(stage, stage)
        ax.set_title(stage_name, fontsize=title_size)
        ax.set_xlim(start_year - 2.5, end_year + 2.5)
        ax.set_xticks(years_to_plot)
        ax.set_ylim(0, 100)
        ax.yaxis.set_major_formatter(PercentFormatter())
        ax.yaxis.set_major_locator(MultipleLocator(20))
        ax.set_ylabel("Share (%)", fontsize=label_size)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.set_axisbelow(True)
        ax.tick_params(axis="both", which="major", labelsize=tick_size)

    handles = [
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["capacity_produced_flow"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["capacity_produced_flow"],
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["capacity_produced_stockout"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["capacity_produced_stockout"],
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["Imported"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["Imported"],
        ),
        plt.Line2D([0], [0], color="red", linestyle=":", linewidth=1.5, label="40% benchmark"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=True, fontsize=legend_size)
    fig.suptitle(f"{tech_title} supply mix sourcing shares (100% stacked, {start_year}–{end_year})", fontsize=title_size + 2)
    fig.supxlabel("Year", fontsize=label_size)
    fig.tight_layout(rect=(0.04, 0.08, 1, 0.95))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_SupplyMix_100Bars_{tech}{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


def plot_supply_mix_all_100bars(
    df_supply,
    start_year=2025,
    end_year=2040,
    suffix="_2040",
    label_size=12,
    tick_size=9,
    legend_size=11,
    title_size=11,
):
    """Plot combined 100% stacked bars with 40% benchmark line for all three core technologies."""
    years_to_plot = [y for y in [2025, 2030, 2035, 2040, 2045, 2050] if start_year <= y <= end_year]
    bar_width = 2.5

    nrows = 3
    ncols = 4
    fig, axes = plt.subplots(nrows, ncols, figsize=(16, 11), squeeze=False)

    techs = [
        ("solarPV", TECH_STAGE_MAP["solarPV"]),
        ("windon", TECH_STAGE_MAP["windon"]),
        ("windoff", TECH_STAGE_MAP["windoff"]),
    ]

    for row_idx, (tech, stages) in enumerate(techs):
        tech_title = TECH_DISPLAY_NAMES.get(tech, tech)
        for col_idx in range(ncols):
            ax = axes[row_idx, col_idx]
            if col_idx < len(stages):
                stage = stages[col_idx]
                df_stage = (
                    df_supply[(df_supply["tech"] == tech) & (df_supply["stages"] == stage)]
                    .set_index("stf")
                    .reindex(years_to_plot)
                    .fillna(0)
                )

                pct_prod = np.zeros(len(years_to_plot))
                pct_stock = np.zeros(len(years_to_plot))
                pct_imp = np.zeros(len(years_to_plot))

                for j, year in enumerate(years_to_plot):
                    prod = df_stage.loc[year, "capacity_produced_flow"]
                    stock = df_stage.loc[year, "capacity_produced_stockout"]
                    imp = df_stage.loc[year, "Imported"]
                    total = prod + stock + imp
                    if total > 0:
                        pct_prod[j] = (prod / total) * 100.0
                        pct_stock[j] = (stock / total) * 100.0
                        pct_imp[j] = (imp / total) * 100.0

                ax.bar(
                    years_to_plot, pct_prod, width=bar_width,
                    color=SUPPLY_MIX_COLORS["capacity_produced_flow"],
                    edgecolor="black", linewidth=0.5, zorder=2,
                )
                ax.bar(
                    years_to_plot, pct_stock, bottom=pct_prod, width=bar_width,
                    color=SUPPLY_MIX_COLORS["capacity_produced_stockout"],
                    edgecolor="black", linewidth=0.5, zorder=2,
                )
                ax.bar(
                    years_to_plot, pct_imp, bottom=pct_prod + pct_stock, width=bar_width,
                    color=SUPPLY_MIX_COLORS["Imported"],
                    edgecolor="black", linewidth=0.5, zorder=2,
                )

                # 40% benchmark line
                ax.axhline(40, color="red", linestyle=":", linewidth=1.5, zorder=5)

                stage_name = STAGE_LABELS.get(stage, stage)
                ax.set_title(f"{tech_title}: {stage_name}", fontsize=title_size)
                ax.set_xlim(start_year - 2.5, end_year + 2.5)
                ax.set_xticks(years_to_plot)
                ax.set_ylim(0, 100)
                ax.yaxis.set_major_formatter(PercentFormatter())
                ax.yaxis.set_major_locator(MultipleLocator(20))
                ax.grid(axis="y", linestyle="--", alpha=0.35)
                ax.set_axisbelow(True)
                ax.tick_params(axis="both", which="major", labelsize=tick_size)
                if col_idx == 0:
                    ax.set_ylabel("Share (%)", fontsize=label_size)
            else:
                ax.set_visible(False)

    handles = [
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["capacity_produced_flow"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["capacity_produced_flow"],
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["capacity_produced_stockout"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["capacity_produced_stockout"],
        ),
        plt.Rectangle(
            (0, 0), 1, 1, facecolor=SUPPLY_MIX_COLORS["Imported"], edgecolor="black",
            label=SUPPLY_MIX_LABELS["Imported"],
        ),
        plt.Line2D([0], [0], color="red", linestyle=":", linewidth=1.5, label="40% benchmark"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=True, fontsize=legend_size)
    fig.suptitle(f"Component sourcing mix shares (100% stacked) across core technologies ({start_year}–{end_year})", fontsize=title_size + 3)
    fig.supxlabel("Year", fontsize=label_size)
    fig.tight_layout(rect=(0.03, 0.05, 1, 0.96))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"Fig_Basecase_SupplyMix_100Bars_All{suffix}.pdf"
    safe_savefig(fig, OUTPUT_DIR / out_name, bbox_inches="tight")
    plt.close(fig)


# =====================================================================
# 5. MAIN EXECUTION PIPELINE
# =====================================================================
if __name__ == "__main__":
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    workbook_path = OUTPUT_DIR / "Data_Basecase_Final_Plot_Data.xlsx"
    excel_writer = pd.ExcelWriter(workbook_path, engine="openpyxl")

    # 1. Electricity Generation & Capacity
    generation = load_baseline_generation(FILE_PATH, start_year=2025, end_year=2050)
    generation_plot = (
        generation.pivot(index="stf", columns="tech", values="value_twh")
        .fillna(0)
        .reset_index()
        .rename(columns={"stf": "year"})
    )
    export_plot_dataframe(generation_plot, "Basecase_Electricity_Generation_TWh", excel_writer)
    plot_electricity_generation(
        generation,
        chart_type="area",
        ylabel="Electricity generated (TWh)",
        output_filename=str(OUTPUT_DIR / "Fig_Basecase_Electricity_Generation_Area.pdf"),
        label_size=18,
        tick_size=15,
        legend_size=14,
        figsize=(8.5, 5.2),
    )
    plot_electricity_generation(
        generation,
        chart_type="bar",
        ylabel="Electricity generated (TWh)",
        output_filename=str(OUTPUT_DIR / "Fig_Basecase_Electricity_Generation_Bar.pdf"),
        label_size=18,
        tick_size=15,
        legend_size=14,
        figsize=(8.5, 5.2),
    )
    capacity = load_capacity_data(
        FILE_PATH, start_year=2025, end_year=2050, df_gen=generation, active_only=True
    )
    capacity_plot = (
        capacity.pivot(index="stf", columns="tech", values="value")
        .fillna(0)
        .reset_index()
        .rename(columns={"stf": "year"})
    )
    export_plot_dataframe(capacity_plot, "Basecase_Active_Capacity_GW", excel_writer)
    plot_capacity_bar(
        capacity,
        ylabel="Active generation capacity (GW)",
        output_filename=str(OUTPUT_DIR / "Fig_Basecase_Capacity_Bar.pdf"),
        label_size=18,
        tick_size=15,
        legend_size=14,
        show_legend=False,
        figsize=(8.5, 5.2),
    )

    # 1b. Combined Capacity & Generation Subplot Figure (Labeled a) and b), stacked vertically to save space)
    plot_combined_capacity_and_generation(
        capacity,
        generation,
        only_active_cap=True,
        chart_type_cap="bar",
        chart_type_gen="area",
        ylabel_cap="Capacity (GW)",
        ylabel_gen="Electricity generated (TWh)",
        title_cap="(a) Installed generation capacity",
        title_gen="(b) Electricity generation mix",
        output_filename=str(OUTPUT_DIR / "Fig_Basecase_Capacity_and_Generation_Combined.pdf"),
        label_size=18,
        tick_size=15,
        legend_size=14,
        title_size=17,
        figsize=(8.5, 7.6),
    )

    # 2. Material Demand & Sourcing Plots
    minerals_data = load_basecase_minerals()
    for end_yr, sfx in [(2050, ""), (2040, "_2040")]:
        horizon = "2050" if end_yr == 2050 else "2040"
        selected_material_data = build_material_demand_data(
            minerals_data, 2025, end_yr, MATERIALS_TO_PLOT
        )
        export_plot_dataframe(
            selected_material_data,
            f"Basecase_Material_Demand_Selected_{horizon}",
            excel_writer,
        )
        all_material_data = build_material_demand_data(
            minerals_data, 2025, end_yr, CRMA_MATERIALS
        )
        export_plot_dataframe(
            all_material_data,
            f"Basecase_Material_Demand_All_{horizon}",
            excel_writer,
        )
        # Selected key materials (2x2 grid)
        plot_basecase_materials(
            minerals_data,
            start_year=2025,
            end_year=end_yr,
            suffix=sfx,
            label_size=18,
            tick_size=15,
            legend_size=18,
            title_size=20,
            figsize=(10.2, 8.5),
        )
        # All 17 materials (6x3 grid with unified legend)
        plot_basecase_materials_all(
            minerals_data,
            start_year=2025,
            end_year=end_yr,
            suffix=sfx,
            label_size=16,
            tick_size=13.5,
            legend_size=16,
            title_size=17,
            figsize=(13.0, 16.0),
        )

    # 3. Available Scrap & Recycling Plots
    scrap = read_excel_safe(FILE_PATH, sheet_name="scrap")
    decom = read_excel_safe(FILE_PATH, sheet_name="decom")
    minerals = read_excel_safe(FILE_PATH, sheet_name="minerals")
    df_fractions = load_material_fractions()
    df_scrap_factors = load_scrap_factors()
    for end_yr, sfx in [(2050, ""), (2040, "_2040")]:
        horizon = "2050" if end_yr == 2050 else "2040"
        scrap_selected = build_scrap_available_data(
            scrap, minerals, df_fractions, MATERIALS_TO_PLOT, 2025, end_yr
        )
        export_plot_dataframe(
            scrap_selected,
            f"Basecase_Material_Scrap_Selected_{horizon}",
            excel_writer,
        )
        scrap_all = build_scrap_available_data(
            scrap, minerals, df_fractions, CRMA_MATERIALS, 2025, end_yr
        )
        export_plot_dataframe(
            scrap_all,
            f"Basecase_Material_Scrap_All_{horizon}",
            excel_writer,
        )
        decommissioned = build_decommissioned_scrap_data(
            decom,
            minerals,
            df_fractions,
            df_scrap_factors,
            MATERIALS_TO_PLOT,
            2025,
            end_yr,
        )
        export_plot_dataframe(
            decommissioned,
            f"Basecase_Material_Scrap_Decommissioned_{horizon}",
            excel_writer,
        )
        # Selected key materials (3-2 grid)
        plot_material_scrap_selected(
            scrap,
            minerals,
            df_fractions,
            start_year=2025,
            end_year=end_yr,
            suffix=sfx,
            label_size=16,
            tick_size=13.5,
            legend_size=16,
            title_size=17,
            figsize=(13.0, 6.4),
        )
        plot_material_scrap_decommissioned(
            decom,
            minerals,
            df_fractions,
            df_scrap_factors,
            start_year=2025,
            end_year=end_yr,
            suffix=sfx,
            label_size=18,
            tick_size=15,
            legend_size=18,
            title_size=20,
            figsize=(10.2, 8.5),
        )
        # All 17 materials (6x3 grid with unified legend)
        plot_material_scrap_all(
            scrap,
            minerals,
            df_fractions,
            CRMA_MATERIALS,
            start_year=2025,
            end_year=end_yr,
            suffix=sfx,
            label_size=14,
            tick_size=12,
            legend_size=19,
            title_size=15,
            figsize=(13.0, 16.0),
        )

    # 4. Component Sourcing Mix / Supply Mix (2025-2030, 2031-2040, 2041-2050 + up to 2040)
    df_supply = load_supply_mix_data(FILE_PATH)
    for end_yr, sfx, sheet_sfx in [(2050, "", "_2050"), (2040, "_2040", "")]:
        for tech, stages in TECH_STAGE_MAP.items():
            supply_period_data = build_supply_mix_period_data(
                df_supply, tech, stages, end_year=end_yr
            )
            export_plot_dataframe(
                supply_period_data,
                f"Basecase_SupplyMix_{tech}{sheet_sfx}",
                excel_writer,
            )
            # AbsoluteBars (GW) & Relative Share (%)
            plot_supply_mix_tech_periods(
                df_supply,
                tech,
                stages,
                end_year=end_yr,
                suffix=sfx,
                label_size=16,
                tick_size=13,
                legend_size=17,
                title_size=13,
                caption_size=16,
            )

    # Combined Multi-Panel Figures (All Technologies until 2050 / 2040)
    # plot_supply_mix_all_technologies(df_supply, start_year=2025, end_year=2050, suffix="", label_size=12, tick_size=9, legend_size=11, title_size=11)
    # plot_supply_mix_all_100bars(df_supply, start_year=2025, end_year=2050, suffix="", label_size=12, tick_size=9, legend_size=11, title_size=11)
    # plot_supply_mix_all_technologies(df_supply, start_year=2025, end_year=2040, suffix="_2040", label_size=12, tick_size=9, legend_size=11, title_size=11)
    # plot_supply_mix_all_100bars(df_supply, start_year=2025, end_year=2040, suffix="_2040", label_size=12, tick_size=9, legend_size=11, title_size=11)

    excel_writer.close()
    print("All basecase final plots generated successfully in:", OUTPUT_DIR)
    print("Plot data workbook:", workbook_path)