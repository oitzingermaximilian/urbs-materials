"""
Publication-Ready Single-Panel Plots for Technology Park CAPEX (MEUR/MW) & LCOE (EUR/MWh)
========================================================================================
Directly uses `load_workbooks_safely` and `compute_portfolio_lcoe` from `portfolio_lcoe.py`
to guarantee 100% identical numbers to the reference LCOE analysis.

Generates:
  1. Fig_TechPark_CAPEX_MEUR_per_MW.pdf  (Overnight CAPEX in MEUR/MW)
  2. Fig_TechPark_LCOE_EUR_per_MWh.pdf   (LCOE in EUR/MWh at r = 3%)
"""

import ctypes
import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator, MultipleLocator

from portfolio_lcoe import compute_portfolio_lcoe, load_workbooks_safely

# =====================================================================
# 1. MATPLOTLIB STYLE SETUP (Advances in Applied Energy / IEEE)
# =====================================================================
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

PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "plots" / "tech_park_costs"

# Unified Sentence case naming ('w/ CCUS', 'Nuclear', merged 'Gas CCGT')
NAME_MAP = {
    "Solar PV (Utility) (Import)": "Solar PV",
    "Wind Onshore (Import)": "Onshore wind",
    "Wind Offshore (Import)": "Offshore wind",
    "Nuclear_Plant_2030": "Nuclear",
    "Nuclear_Plant_2040": "Nuclear",
    "Nuclear_Plant_2050": "Nuclear",
    "Nuclear_Plant_2024_new": "Nuclear",
    "Gas_Plant_(CCGT)_2024": "Gas CCGT",
    "Gas_Plant_(CCGT)_2030": "Gas CCGT",
    "Gas_Plant_(CCGT)_2040": "Gas CCGT",
    "Gas_Plant_(CCGT)_2050": "Gas CCGT",
    "Gas_Plant_(CCGT)_CCUS_2024": "Gas CCGT w/ CCUS",
    "Gas_Plant_(CCGT)_CCUS_2030": "Gas CCGT w/ CCUS",
    "Gas_Plant_(CCGT)_CCUS_2040": "Gas CCGT w/ CCUS",
    "Gas_Plant_(CCGT)_CCUS_2050": "Gas CCGT w/ CCUS",
    "Coal_Plant_CCUS_2024": "Hard coal w/ CCUS",
    "Coal_Plant_CCUS_2030": "Hard coal w/ CCUS",
    "Coal_Plant_CCUS_2040": "Hard coal w/ CCUS",
    "Coal_Plant_CCUS_2050": "Hard coal w/ CCUS",
    "Lignite_Plant_CCUS_2024": "Lignite w/ CCUS",
    "Lignite_Plant_CCUS_2030": "Lignite w/ CCUS",
    "Lignite_Plant_CCUS_2040": "Lignite w/ CCUS",
    "Lignite_Plant_CCUS_2050": "Lignite w/ CCUS",
    "Biomass_Plant_2024": "Biomass",
    "Biomass_Plant_2030": "Biomass",
    "Biomass_Plant_2040": "Biomass",
    "Biomass_Plant_2050": "Biomass",
    "Oil_Plant_2024": "Oil",
    "Oil_Plant_2030": "Oil",
    "Oil_Plant_2040": "Oil",
    "Oil_Plant_2050": "Oil",
}

# Greenfield / new-build technology park (excludes existing sunk hydro/nuclear tranches)
NEW_BUILD_ORDER = [
    "Nuclear",
    "Hard coal w/ CCUS",
    "Lignite w/ CCUS",
    "Gas CCGT w/ CCUS",
    "Gas CCGT",
    "Biomass",
    "Oil",
    "Offshore wind",
    "Onshore wind",
    "Solar PV",
]

TECH_STYLE_MAP = {
    "Nuclear":              {"color": "#8E44AD", "ls": "-",  "marker": "o", "zorder": 4},
    "Hard coal w/ CCUS":    {"color": "#4A235A", "ls": "-.", "marker": "D", "zorder": 3},
    "Lignite w/ CCUS":      {"color": "#784212", "ls": ":",  "marker": "v", "zorder": 3},
    "Gas CCGT w/ CCUS":     {"color": "#922B21", "ls": "--", "marker": "P", "zorder": 4},
    "Gas CCGT":             {"color": "#C0392B", "ls": "-",  "marker": "X", "zorder": 4},
    "Biomass":              {"color": "#7F8C8D", "ls": "-.", "marker": "<", "zorder": 3},
    "Oil":                  {"color": "#2C3E50", "ls": ":",  "marker": ">", "zorder": 2},
    "Offshore wind":        {"color": "#00876C", "ls": "-",  "marker": "o", "zorder": 6},
    "Onshore wind":         {"color": "#66C2A5", "ls": "-",  "marker": "s", "zorder": 6},
    "Solar PV":             {"color": "#E69F00", "ls": "-",  "marker": "^", "zorder": 6},
}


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


def prepare_clean_portfolio_df(discount_rate: float = 0.03, thermal_flh: float = 5000.0) -> pd.DataFrame:
    """Compute exact LCOE & CAPEX via `portfolio_lcoe.py` and apply clean technology labels."""
    data = load_workbooks_safely()
    years = [2024, 2030, 2040, 2050]
    df_raw = compute_portfolio_lcoe(
        data, discount_rate=discount_rate, thermal_flh=thermal_flh, target_years=years
    )

    cleaned_rows = []
    for yr in years:
        sub = df_raw[df_raw["Year"] == yr].copy()
        sub["CleanName"] = sub["Technology"].map(NAME_MAP)
        sub = sub[sub["CleanName"].isin(NEW_BUILD_ORDER)].copy()

        # In 2024, fallback to Nuclear_Plant_2024_new if Nuclear_Plant_2030 is not yet built
        if yr == 2024 and (sub["CleanName"] == "Nuclear").sum() == 0:
            nuc_row = df_raw[
                (df_raw["Year"] == 2024) & (df_raw["Technology"] == "Nuclear_Plant_2024_new")
            ].copy()
            if not nuc_row.empty:
                nuc_row["CleanName"] = "Nuclear"
                sub = pd.concat([sub, nuc_row], ignore_index=True)

        # Keep first matching vintage per year (identical to `generate_all_plots()`)
        sub = sub.drop_duplicates(subset=["CleanName"], keep="first")
        cleaned_rows.append(sub)

    df_clean = pd.concat(cleaned_rows, ignore_index=True)
    # Convert CAPEX from EUR/kW to MEUR/MW (1,000 EUR/kW = 1 MEUR/MW)
    df_clean["CAPEX_MEUR_MW"] = df_clean["CAPEX_EUR_kW"] / 1000.0
    return df_clean


def plot_single_panel_metric(
    df: pd.DataFrame,
    value_col: str,
    ylabel: str,
    out_stem: str,
    output_dir: Path = OUTPUT_DIR,
    label_size: int = 14,
    tick_size: int = 12,
    legend_size: int = 11,
    figsize: tuple = (8.8, 5.2),
):
    """Render a clean single-panel trajectory plot with a unified bottom legend."""
    output_dir.mkdir(parents=True, exist_ok=True)
    years_present = sorted(df["Year"].unique())

    fig, ax = plt.subplots(figsize=figsize)

    handles = []
    labels = []

    for tech in NEW_BUILD_ORDER:
        sub = df[df["CleanName"] == tech].sort_values("Year")
        if sub.empty:
            continue

        style = TECH_STYLE_MAP[tech]
        line, = ax.plot(
            sub["Year"].values,
            sub[value_col].values,
            color=style["color"],
            linestyle=style["ls"],
            linewidth=1.6,
            marker=style["marker"],
            markersize=5.0,
            zorder=style["zorder"],
        )
        handles.append(line)
        labels.append(tech)

    ax.set_xlim(min(years_present), max(years_present))
    ax.set_xticks(years_present)
    ax.xaxis.set_minor_locator(MultipleLocator(2))

    y_upper = df[value_col].max() * 1.08
    ax.set_ylim(0, y_upper)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))

    ax.set_ylabel(ylabel, fontsize=label_size, labelpad=6)
    ax.set_xlabel("Year", fontsize=label_size, labelpad=4)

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

    fig.legend(
        handles,
        labels,
        loc="lower center",
        bbox_to_anchor=(0.5, -0.02),
        ncol=4,
        frameon=False,
        fontsize=legend_size,
        columnspacing=1.3,
        handletextpad=0.5,
        handlelength=1.8,
    )

    fig.tight_layout(rect=(0.0, 0.16, 1.0, 1.0))

    out_pdf = output_dir / f"{out_stem}.pdf"
    out_png = output_dir / f"{out_stem}.png"
    safe_savefig(fig, out_pdf, format="pdf", bbox_inches="tight")
    safe_savefig(fig, out_png, format="png", dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"[OK] Saved figure: {out_pdf}")


if __name__ == "__main__":
    df_park = prepare_clean_portfolio_df(discount_rate=0.03, thermal_flh=5000.0)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df_park.to_excel(OUTPUT_DIR / "Data_TechPark_Exact_CAPEX_and_LCOE.xlsx", index=False)

    print("\n" + "=" * 88)
    print("  EXACT TECHNOLOGY PARK CAPEX (MEUR/MW) & LCOE (EUR/MWh) FROM portfolio_lcoe.py")
    print("=" * 88)
    print(
        df_park[["Year", "CleanName", "FLH", "CAPEX_MEUR_MW", "LCOE_Total_EUR_MWh"]]
        .sort_values(["Year", "LCOE_Total_EUR_MWh"])
        .to_string(index=False)
    )

    # 1. Overnight CAPEX (MEUR/MW)
    plot_single_panel_metric(
        df_park,
        value_col="CAPEX_MEUR_MW",
        ylabel="Overnight CAPEX (MEUR/MW)",
        out_stem="Fig_TechPark_CAPEX_MEUR_per_MW",
    )

    # 2. LCOE (EUR/MWh)
    plot_single_panel_metric(
        df_park,
        value_col="LCOE_Total_EUR_MWh",
        ylabel="Levelized cost of electricity (EUR/MWh)",
        out_stem="Fig_TechPark_LCOE_EUR_per_MWh",
    )