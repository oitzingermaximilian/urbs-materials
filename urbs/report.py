import pandas as pd
from .input import get_input
from .output import get_constants, get_timeseries
from .util import is_string


def report(instance, filename, report_tuples=None, report_sites_name={}):
    """Write result summary to a spreadsheet file

    Args:
        - instance: a urbs model instance;
        - filename: Excel spreadsheet filename, will be overwritten if exists;
        - report_tuples: (optional) list of (sit, com) tuples for which to
          create detailed timeseries sheets;
        - report_sites_name: (optional) dict of names for created timeseries
          sheets
    """

    # default to all demand (sit, com) tuples if none are specified
    if report_tuples is None:
        report_tuples = get_input(instance, "demand").columns

    (
        costs,
        cpro,
        ctra,
        csto,
        capacity_ext_total,
        grouped_co2,
        combined_balance,
        scrapdf,
        decomdf,
        inst_processes_time,
        df_e_pro_in_grouped,
        pricereduction_sec,
        gas_usage_block,
        pricereduction_scrap,
        demand_production,
        P_sec_relative,
        minerals_df,
        process_capacities,
        net_domestic_production,
        net_domestic_stockout,
        domestic_caps,
        imported_caps,
        supply,
        stock,
        bd_one_tech_scrap,
        bd_scrap_solar,
        bd_scrap_wind,
        scrap_processed,
        stock_domestic,
        stock_imported,
        scrap_magnet_route,
        scrap_bulk_route,
        bd_one_tech_base,
        costs_extension,
        new_balance,
        overnight_capex
    ) = get_constants(instance)

    # create spreadsheet writer object
    with pd.ExcelWriter(filename) as writer:
        #################################################################################
        combined_balance.to_excel(writer, sheet_name="extension_balance", index=False)
        grouped_co2.to_excel(writer, sheet_name="us_co2", index=False)
        capacity_ext_total.to_excel(writer, sheet_name="extension_only_totalcapacity")
        scrapdf.to_excel(writer, sheet_name="scrap")
        decomdf.to_excel(writer, sheet_name="decom")
        inst_processes_time.to_excel(writer, sheet_name="inst_process")
        df_e_pro_in_grouped.to_excel(writer, sheet_name="e_pro_in")
        pricereduction_sec.to_excel(writer, sheet_name="pricereduction_sec")
        gas_usage_block.to_excel(writer, sheet_name="gas demand per block")
        pricereduction_scrap.to_excel(writer, sheet_name="pricereduction_scrap")
        demand_production.to_excel(writer, sheet_name="production_elec_demand")
        P_sec_relative.to_excel(writer, sheet_name="P_sec_relative")
        minerals_df.to_excel(writer, sheet_name="minerals")
        process_capacities.to_excel(writer, sheet_name="processing_capacities")
        domestic_caps.to_excel(writer, sheet_name="domestic_caps")
        net_domestic_production.to_excel(writer, sheet_name="net_domestic_production")
        net_domestic_stockout.to_excel(writer, sheet_name="net_domestic_stockout")
        imported_caps.to_excel(writer, sheet_name="imported_caps")
        supply.to_excel(writer, sheet_name="supply_mix")
        stock.to_excel(writer, sheet_name="stock_levels")
        if not bd_one_tech_scrap.empty:
            bd_one_tech_scrap.to_excel(writer, sheet_name="bd_one_tech_scrap")
        if not bd_scrap_solar.empty:
            bd_scrap_solar.to_excel(writer, sheet_name="bd_scrap_solar")
        if not bd_scrap_wind.empty:
            bd_scrap_wind.to_excel(writer, sheet_name="bd_scrap_wind")
        scrap_processed.to_excel(writer, sheet_name="scrap_processed")
        stock_domestic.to_excel(writer, sheet_name="stock_domestic")
        stock_imported.to_excel(writer, sheet_name="stock_imported")
        scrap_magnet_route.to_excel(
            writer, sheet_name="capacity_scrap_magnet_route"
        )
        scrap_bulk_route.to_excel(
            writer, sheet_name="capacity_scrap_bulk_route"
        )
        bd_one_tech_base.to_excel(writer, sheet_name="bd_one_tech_base")
        costs_extension.to_excel(writer, sheet_name="costs_extension")
        new_balance.to_excel(writer, sheet_name="new_balance")
        overnight_capex.to_excel(writer, sheet_name="overnight_capex")
        #################################################################################

        # write constants to spreadsheet
        costs.to_frame().to_excel(writer, sheet_name="Costs")
        cpro.to_excel(writer, sheet_name="Process caps")
        ctra.to_excel(writer, sheet_name="Transmission caps")
        csto.to_excel(writer, sheet_name="Storage caps")

        # initialize timeseries tableaus
        energies = []
        timeseries = {}
        help_ts = {}

        # collect timeseries data
        for stf, sit, com in report_tuples:
            # wrap single site name in 1-element list for consistent behavior
            if is_string(sit):
                help_sit = [sit]
            else:
                help_sit = sit
                sit = tuple(sit)

            # check existence of predefined names, else define them
            try:
                report_sites_name[sit]
            except BaseException:
                report_sites_name[sit] = str(sit)

            for lv in help_sit:
                (created, consumed, stored, imported, exported, dsm, voltage_angle) = (
                    get_timeseries(instance, stf, com, lv)
                )

                overprod = pd.DataFrame(
                    columns=["Overproduction"],
                    data=created.sum(axis=1)
                    - consumed.sum(axis=1)
                    + imported.sum(axis=1)
                    - exported.sum(axis=1)
                    + stored["Retrieved"]
                    - stored["Stored"],
                )

                tableau = pd.concat(
                    [
                        created,
                        consumed,
                        stored,
                        imported,
                        exported,
                        overprod,
                        dsm,
                        voltage_angle,
                    ],
                    axis=1,
                    keys=[
                        "Created",
                        "Consumed",
                        "Storage",
                        "Import from",
                        "Export to",
                        "Balance",
                        "DSM",
                        "Voltage Angle",
                    ],
                )
                help_ts[(stf, lv, com)] = tableau.copy()

                # timeseries sums
                help_sums = pd.concat(
                    [
                        created.sum(),
                        consumed.sum(),
                        stored.sum().drop("Level"),
                        imported.sum(),
                        exported.sum(),
                        overprod.sum(),
                        dsm.sum(),
                    ],
                    axis=0,
                    keys=[
                        "Created",
                        "Consumed",
                        "Storage",
                        "Import",
                        "Export",
                        "Balance",
                        "DSM",
                    ],
                )
                try:
                    timeseries[(stf, report_sites_name[sit], com)] = timeseries[
                        (stf, report_sites_name[sit], com)
                    ].add(help_ts[(stf, lv, com)], axis=1, fill_value=0)
                    sums = sums.add(help_sums, fill_value=0)
                except BaseException:
                    timeseries[(stf, report_sites_name[sit], com)] = help_ts[
                        (stf, lv, com)
                    ]
                    sums = help_sums

            # timeseries sums
            sums = pd.concat(
                [
                    created.sum(),
                    consumed.sum(),
                    stored.sum().drop("Level"),
                    imported.sum(),
                    exported.sum(),
                    overprod.sum(),
                    dsm.sum(),
                ],
                axis=0,
                keys=[
                    "Created",
                    "Consumed",
                    "Storage",
                    "Import",
                    "Export",
                    "Balance",
                    "DSM",
                ],
            )
            energies.append(sums.to_frame("{}.{}.{}".format(stf, sit, com)))

        # write timeseries data (if any)
        if timeseries:
            # concatenate Commodity sums
            energy = pd.concat(energies, axis=1).fillna(0)
            energy.to_excel(writer, sheet_name="Commodity sums")

            # write timeseries to individual sheets
            for stf, sit, com in report_tuples:
                if isinstance(sit, list):
                    sit = tuple(sit)
                # sheet names cannot be longer than 31 characters...
                sheet_name = "{}.{}.{} timeseries".format(
                    stf, report_sites_name[sit], com
                )[:31]
                timeseries[(stf, report_sites_name[sit], com)].to_excel(
                    writer, sheet_name=sheet_name
                )
