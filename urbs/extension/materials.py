from abc import ABC, abstractmethod
import pyomo.core as pyomo
from pyomo.environ import value


class AbstractConstraint(ABC):
    @abstractmethod
    def apply_rule(self, m, *args):
        pass


# --- Helper to handle "All Combination" iteration safely ---
def check_valid_indices(m, tech, stage):
    """
    Returns True if the (tech, stage) pair is valid in the model sets.
    Used to safely skip invalid combinations when iterating over the full dense set.
    """
    return (tech, stage) in m.tech_stage_combinations


class GhostCapacityZeroRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if (tech, stage) in m.tech_stage_combinations:
            return pyomo.Constraint.Skip

        # Force all stage-dependent variables to 0 for invalid (ghost) tech/stage combinations
        return (
            m.capacity_processing_total[stf, location, tech, stage]
            + m.processing_cap_new[stf, location, tech, stage]
            + m.capacity_produced_output[stf, location, tech, stage]
            + m.capacity_produced_flow[stf, location, tech, stage]
            + m.capacity_produced_storage[stf, location, tech, stage]
            + m.capacity_produced_stockout[stf, location, tech, stage]
            + m.capacity_imported[stf, location, tech, stage]
            + m.capacity_imported_flow[stf, location, tech, stage]
            + m.capacity_imported_storage[stf, location, tech, stage]
            + m.capacity_imported_stockout[stf, location, tech, stage]
            + m.Supply[stf, location, tech, stage]
            + m.stock_domestic[stf, location, tech, stage]
            + m.stock_imported[stf, location, tech, stage]
            + m.components_stockpile[stf, location, tech, stage]
            == 0
        )


#################################################################################
# GROWTH CONSTRAINTS FOR PROCESSING AND SCRAP-PROCESSING
#################################################################################


class ProcessingCapacitiesOutputLimitRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        return (
            m.capacity_processing_total[stf, location, tech, stage]
            >= m.capacity_produced_output[stf, location, tech, stage]
        )


class ProcessingCapacitiesSizeRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        lhs = m.capacity_processing_total[stf, location, tech, stage]
        rhs = m.processing_cap_init[location, tech, stage] + sum(
            m.processing_cap_new[y, location, tech, stage] for y in m.stf if y <= stf
        )
        return lhs == rhs


class ProcessingCapacityGrowthLimitRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        # SCALING NOTE: Values are in GW (k-Universe)
        if stf == 2024:
            if tech in ["solarPV", "Batteries"]:
                max_capacity = 2.5
            else:
                max_capacity = 1.5
            return m.processing_cap_new[stf, location, tech, stage] <= max_capacity
        else:
            lhs = (
                m.processing_cap_new[stf, location, tech, stage]
                - m.processing_cap_new[stf - 1, location, tech, stage]
            )
            rhs = (
                m.processing_delta_grow[location, tech, stage]
                + m.processing_avg_growth[location, tech, stage]
                * m.processing_cap_new[stf - 1, location, tech, stage]
            )
            return lhs <= rhs


##################################################################################
# COMPOSITION & STOCK RULES
##################################################################################


class CapacityProducedOutputCompositionRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        return (
            m.capacity_produced_output[stf, location, tech, stage]
            == m.capacity_produced_flow[stf, location, tech, stage]
            + m.capacity_produced_storage[stf, location, tech, stage]
        )


class CapacityImportedCompositionRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        return (
            m.capacity_imported[stf, location, tech, stage]
            == m.capacity_imported_flow[stf, location, tech, stage]
            + m.capacity_imported_storage[stf, location, tech, stage]
        )


class ForbiddenPartImportRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if (stf, location, tech, stage) not in m.forbidden_part_imports:
            return pyomo.Constraint.Skip
        return m.capacity_imported[stf, location, tech, stage] == 0


class LimitFinalWindImportsRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip
        # 1. Spezifische Prüfung: Nur für Wind-Technologien und die passenden Assembly-Stages
        if tech == "windon" and stage == "AssemblyOn":
            percentage_factor = 0.10
        elif tech == "windoff" and stage == "AssemblyOff":
            percentage_factor = 0.02
        else:
            # Für alle anderen Kombinationen (z.B. EU-Assembly oder andere Techs) überspringen
            return pyomo.Constraint.Skip

        # 2. Der Constraint: Import-Kapazität vs. Gesamtzubau (Q_ext_new)
        # Hinweis: Stelle sicher, dass m.capacity_imported nur den CHINA-Import-Pfad trackt!
        return (
            m.capacity_imported[stf, location, tech, stage]
            <= percentage_factor * m.Q_ext_new[stf, location, tech]
        )


class StockpileTotalRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        return (
            m.components_stockpile[stf, location, tech, stage]
            == m.stock_domestic[stf, location, tech, stage]
            + m.stock_imported[stf, location, tech, stage]
        )


obsolescence_factor = 0.015
STOCKPILE_MATERIAL_START_YEAR = 2030  # Raw material strategic stockpiling starts in 2030 (CRMA timeline)


class StockpileDomesticRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        if stf == 2024:
            return (
                m.stock_domestic[stf, location, tech, stage]
                == m.stock_domestic_init[location, tech, stage]
                + m.capacity_produced_storage[stf, location, tech, stage]
                - m.capacity_produced_stockout[stf, location, tech, stage]
            )
        else:
            return (
                m.stock_domestic[stf, location, tech, stage]
                == m.stock_domestic[stf - 1, location, tech, stage]
                * (1 - obsolescence_factor)
                + m.capacity_produced_storage[stf, location, tech, stage]
                - m.capacity_produced_stockout[stf, location, tech, stage]
            )


class StockpileImportedRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        if stf == 2024:
            return (
                m.stock_imported[stf, location, tech, stage]
                == m.stock_imported_init[location, tech, stage]
                + m.capacity_imported_storage[stf, location, tech, stage]
                - m.capacity_imported_stockout[stf, location, tech, stage]
            )
        else:
            return (
                m.stock_imported[stf, location, tech, stage]
                == m.stock_imported[stf - 1, location, tech, stage]
                * (1 - obsolescence_factor)
                + m.capacity_imported_storage[stf, location, tech, stage]
                - m.capacity_imported_stockout[stf, location, tech, stage]
            )


class StockoutDomesticLimitRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        if stf == 2024 or (stf - 1, location, tech, stage) not in m.stock_domestic:
            return (
                m.capacity_produced_stockout[stf, location, tech, stage]
                <= m.stock_domestic_init[location, tech, stage]
            )
        else:
            return (
                m.capacity_produced_stockout[stf, location, tech, stage]
                <= m.stock_domestic[stf - 1, location, tech, stage]
                * (1 - obsolescence_factor)
            )


class StockoutImportedLimitRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        if stf == 2024 or (stf - 1, location, tech, stage) not in m.stock_imported:
            return (
                m.capacity_imported_stockout[stf, location, tech, stage]
                <= m.stock_imported_init[location, tech, stage]
            )
        else:
            return (
                m.capacity_imported_stockout[stf, location, tech, stage]
                <= m.stock_imported[stf - 1, location, tech, stage]
                * (1 - obsolescence_factor)
            )


class MaximumStockpileImportsRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        return (
            m.capacity_imported_storage[stf, location, tech, stage]
            <= 0.25 * m.capacity_imported[stf, location, tech, stage]
        )


class MaximumStockpileDomesticRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        return (
            m.capacity_produced_storage[stf, location, tech, stage]
            <= 0.25 * m.capacity_produced_output[stf, location, tech, stage]
        )


class TurnoverStockImportsNewRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        valid_years = [2025, 2030, 2035, 2040, 2045]
        if stf not in valid_years:
            return pyomo.Constraint.Skip

        step_size = 5
        lhs = sum(
            m.capacity_imported_stockout[j, location, tech, stage]
            for j in range(stf, stf + step_size)
            if (j, location, tech, stage) in m.capacity_imported_stockout
        )

        rhs = (
            1
            * (1 / step_size)
            * sum(
                m.stock_imported[j, location, tech, stage]
                for j in range(stf, stf + step_size)
                if (j, location, tech, stage) in m.stock_imported
            )
        )
        return lhs >= rhs


class TurnoverStockDomesticNewRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        valid_years = [2025, 2030, 2035, 2040, 2045]
        if stf not in valid_years:
            return pyomo.Constraint.Skip

        step_size = 2
        lhs = sum(
            m.capacity_produced_stockout[j, location, tech, stage]
            for j in range(stf, stf + step_size)
            if (j, location, tech, stage) in m.capacity_produced_stockout
        )

        rhs = (
            1
            * (1 / step_size)
            * sum(
                m.stock_domestic[j, location, tech, stage]
                for j in range(stf, stf + step_size)
                if (j, location, tech, stage) in m.stock_domestic
            )
        )
        return lhs >= rhs


class SupplyCompositionRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech, stage):
        if not check_valid_indices(m, tech, stage):
            return pyomo.Constraint.Skip

        # CON: Supply Definition | Aggregates flow and stockout variables into total Supply
        return m.Supply[stf, location, tech, stage] == (
            m.capacity_produced_flow[stf, location, tech, stage]
            + m.capacity_produced_stockout[stf, location, tech, stage]
        ) + (
            m.capacity_imported_flow[stf, location, tech, stage]
            + m.capacity_imported_stockout[stf, location, tech, stage]
        )


class ComponentBalanceRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, input_tech, input_stage):
        # NOTE: Supply exists for (input_tech, input_stage) which we assume is valid since it's passed here.
        # But we need to make sure we don't crash if it's invalid.
        if not check_valid_indices(m, input_tech, input_stage):
            return pyomo.Constraint.Skip

        supply = m.Supply[stf, location, input_tech, input_stage]

        # ROBUST SUMMATION: Iterate over the BOM MAP directly
        # This catches any consumer that is defined in the data, even if sets are wonky.
        demand = sum(
            m.capacity_produced_output[stf, location, consumer_tech, consumer_stage]
            * val
            for (
                consumer_tech,
                consumer_stage,
                i_tech,
                i_stage,
            ), val in m.bom_map.items()
            if i_tech == input_tech and i_stage == input_stage
            # Safety: ensure consumer is valid in the model variables
            if check_valid_indices(m, consumer_tech, consumer_stage)
        )
        return supply >= demand


class InstallationSupplyLinkRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech):
        # 1. Retrieve the defined Final Stage for this tech
        try:
            # We assume m.final_stage uses the same casing as m.tech
            # If m.final_stage has 'SolarPV' but tech is 'solarPV', this lookup fails.

            # FAST FIX: Try direct lookup, then try case-insensitive fallback
            if tech in m.final_stage:
                final_s = value(m.final_stage[tech])
            else:
                # Fallback: Look for a key that matches case-insensitively
                # This is slow but safe for debugging
                found = False
                for k in m.final_stage:
                    if str(k).lower() == str(tech).lower():
                        final_s = value(m.final_stage[k])
                        found = True
                        break
                if not found:
                    return pyomo.Constraint.Skip

        except (ValueError, KeyError):
            return pyomo.Constraint.Skip

        # 2. Safety Check (The previous point of failure)
        # Instead of skipping silently if indices look wrong, we FORCE the constraint
        # if the variables exist.

        # Check if Supply variable exists for this (tech, final_s) combo
        # We assume 'EU27' and 2030 exist to test the key
        if (stf, location, tech, final_s) not in m.Supply:
            # OPTIONAL: Print warning only once
            if stf == 2030 and location == "EU27":
                print(f"🚨 LINK BROKEN: Supply variable missing for {tech} - {final_s}")
            return pyomo.Constraint.Skip

        # 3. The Link Constraint
        # Installation (GW) == Supply of Final Stage (GW)
        return (
            m.capacity_ext_new[stf, location, tech]
            == m.Supply[stf, location, tech, final_s]
        )


class NewlyAddedBalanceLCOE(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech):
        return m.balance_yearly_new_capacity[stf, location, tech] == sum(
            m.capacity_ext_new[stf, location, tech]
            * m.lf_solar[t, stf, location, tech]
            * m.hours[t]
            for t in m.timesteps_ext
        )


##################################################################################
# MATERIAL & ENERGY RULES
##################################################################################


class ProcessingOutputMaterialRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        # ROBUST SUMMATION: Iterate over the INTENSITY DICT directly.
        # This catches any intensity defined in Excel, ignoring set filters.

        # 1. Grab all valid (Tech, Stage) pairs for THIS material from the intensity dict
        relevant_keys = [
            (t, s, val)
            for (t, s, mat), val in m.material_intensity.items()
            if mat == material
        ]

        if not relevant_keys:
            return m.demand_material_total[stf, material] == 0

        total_demand = sum(
            m.capacity_produced_output[stf, location, t, s] * val
            for (t, s, val) in relevant_keys
            for location in m.location
            # Safety: Ensure variable exists before accessing
            if check_valid_indices(m, t, s)
        )

        return m.demand_material_total[stf, material] == total_demand


class MaterialExtractionSplitRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        return (
            m.material_extraction[stf, material]
            == m.material_mined_flow[stf, material]
            + m.material_mined_storage[stf, material]
        )


class MaterialMinedDeliveryRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        return (
            m.material_mined[stf, material]
            == m.material_mined_flow[stf, material]
            + m.material_mined_stockout[stf, material]
        )


class MaterialDemandBalanceRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        return (
            m.demand_material_total[stf, material]
            == m.material_imported[stf, material]
            + m.material_mined[stf, material]
            + m.material_recycled[stf, material]
        )


class ScrapMaterialLinkageRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        magnet_materials = ["dysprosium", "neodymium", "praseodymium", "terbium"]
        lhs = m.material_recycled[stf, material]

        rhs = 0
        for location in m.location:
            for tech in m.tech:
                if (tech, material) in m.scrap_content and m.f_scrap[
                    location, tech
                ] > 0:
                    actual_f_scrap = m.f_scrap[location, tech]

                    if tech in ["windon", "windoff"]:
                        if material in magnet_materials:
                            # Magnets are ONLY recovered if the turbine goes through the advanced magnet route
                            rhs += (
                                m.capacity_scrap_magnet_route[stf, location, tech]
                                * (m.scrap_content[tech, material] / actual_f_scrap)
                                * m.recycling_efficiency[tech, material]
                            )
                        else:
                            # Bulk materials (steel, copper, aluminum) are recovered regardless of which route the turbine takes.
                            # We explicitly sum both routes here so both pathways are visibly contributing.
                            rhs += (
                                (
                                    m.capacity_scrap_magnet_route[stf, location, tech]
                                    + m.capacity_scrap_bulk_route[stf, location, tech]
                                )
                                * (m.scrap_content[tech, material] / actual_f_scrap)
                                * m.recycling_efficiency[tech, material]
                            )
                    else:
                        rhs += (
                            m.capacity_scrap_rec[stf, location, tech]
                            * (m.scrap_content[tech, material] / actual_f_scrap)
                            * m.recycling_efficiency[tech, material]
                        )
        return lhs == rhs


class MiningLimit(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        lhs = m.material_extraction[stf, material]
        rhs = (
            m.primary_material_availability[stf, material]
            * m.mining_energy_transission_share[stf, material]
            / m.mining_conversion_factor[stf, material]
        )
        return lhs <= rhs


# class LimitResourceExistanceRule(AbstractConstraint): #deactivated
#    def apply_rule(self, m, stf, material):
#        total_allowable_metal_stock = (
#                m.initial_total_reserves[material]
#                + m.initial_total_resources[material] * 0.1
#        )
#        cumulative_mined = sum(m.material_mined[y, material] for y in m.stf if y <= stf)
#        return m.remaining_reserves[stf, material] == total_allowable_metal_stock - cumulative_mined


class MiningQuantityIncreaseRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        # Define the maximum allowed increase (30%)
        max_increase_rate = 0.30
        prev_stf = stf - 1
        if prev_stf not in m.stf:
            return pyomo.Constraint.Skip

        current_mining = m.material_extraction[stf, material]
        previous_mining = m.material_extraction[prev_stf, material]

        # Additive seed capacity allowing dormant or new mines to start up in any year
        # Scaled to 2% of baseline demand (Block 1 limit) with a floor of 0.0001 kton (100 kg)
        seed_capacity = 0.0001
        if hasattr(m, "mat_block_limits") and (stf, material, 1) in m.mat_block_limits:
            base_vol = pyomo.value(m.mat_block_limits[stf, material, 1])
            if base_vol < 500000:
                seed_capacity = max(0.02 * base_vol, 0.0001)
            else:
                seed_capacity = 1.0
        elif hasattr(m, "primary_material_availability") and (stf, material) in m.primary_material_availability:
            avail = pyomo.value(m.primary_material_availability[stf, material])
            seed_capacity = max(0.005 * avail, 0.0001)

        # Rule: Current <= Previous * 1.30 + seed_capacity
        return current_mining <= previous_mining * (1 + max_increase_rate) + seed_capacity


class MiningQuantityDecreaseRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        # Define the maximum allowed decrease (30%)
        max_decrease_rate = 0.30
        prev_stf = stf - 1
        if prev_stf not in m.stf:
            return pyomo.Constraint.Skip

        current_mining = m.material_extraction[stf, material]
        previous_mining = m.material_extraction[prev_stf, material]

        # Rule: Current >= Previous * 0.70
        return current_mining >= previous_mining * (1 - max_decrease_rate)


class StockpileMaterialRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        if stf < STOCKPILE_MATERIAL_START_YEAR:
            return m.stock_material[stf, material] == 0
        elif stf == STOCKPILE_MATERIAL_START_YEAR:
            return (
                m.stock_material[stf, material]
                == m.material_mined_storage[stf, material]
                - m.material_mined_stockout[stf, material]
            )
        else:
            return (
                m.stock_material[stf, material]
                == m.stock_material[stf - 1, material] * (1 - obsolescence_factor)
                + m.material_mined_storage[stf, material]
                - m.material_mined_stockout[stf, material]
            )


class StockoutMaterialLimitRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        if stf <= STOCKPILE_MATERIAL_START_YEAR or (stf - 1, material) not in m.stock_material:
            # No withdrawals allowed in or before the first active year of stockpiling
            return m.material_mined_stockout[stf, material] <= 0
        else:
            # Withdrawals strictly limited to prior-year inventory brought forward
            return (
                m.material_mined_stockout[stf, material]
                <= m.stock_material[stf - 1, material] * (1 - obsolescence_factor)
            )


class StorageMaterialPre2030LimitRule(AbstractConstraint):
    def apply_rule(self, m, stf, material):
        if stf < STOCKPILE_MATERIAL_START_YEAR:
            return m.material_mined_storage[stf, material] == 0
        return pyomo.Constraint.Skip


class FactoryEnergyAnnualRule(AbstractConstraint):
    def apply_rule(self, m, stf, location, tech):
        total_gwh = sum(
            m.energy_needs[location, tech, stage]
            * m.capacity_produced_output[stf, location, tech, stage]
            for stage in m.stages
            if (location, tech, stage) in m.energy_needs
            # Safety check
            if check_valid_indices(m, tech, stage)
        )
        return m.FACTORY_ENERGY_ANNUAL[stf, location, tech] == total_gwh


class ElecNeedsProductionRule(AbstractConstraint):
    def apply_rule(self, m, tm, stf, location, tech):
        return (
            m.demand_production[tm, stf, location, tech]
            == m.FACTORY_ENERGY_ANNUAL[stf, location, tech] / 12
        )


##################################################################################
# GLOBAL COST RULES (k-Universe: k€)
##################################################################################


class CapexCostRule(AbstractConstraint):
    def apply_rule(self, m, stf):
        from pyomo.environ import value
        j, i, n_mfg = 0.03, 0.071, 25
        stf_min, stf_end = min(m.stf), max(m.stf)

        def calc_finv_fover(n_years):
            f_inv_val = (
                (1 + j) ** (1 - (stf - stf_min))
                * (i * (1 + i) ** n_years * ((1 + j) ** n_years - 1))
                / (j * (1 + j) ** n_years * ((1 + i) ** n_years - 1))
            )
            op_t = (stf + n_years) - stf_end - 1
            f_over_val = 0
            if op_t > 0:
                f_over_val = (
                    (1 + j) ** (1 - (stf - stf_min))
                    * (i * (1 + i) ** n_years * ((1 + j) ** op_t - 1))
                    / (j * (1 + j) ** n_years * ((1 + i) ** n_years - 1))
                )
            return f_inv_val - f_over_val

        f_inv_f_over = calc_finv_fover(n_mfg)

        gross = sum(
            m.processing_cap_new[stf, loc, tech, stage]
            * m.cost_capex[stf, loc, tech, stage]
            * f_inv_f_over
            for loc in m.location
            for (tech, stage) in m.tech_stage_combinations
        )

        # Balance of System (BOS) CAPEX for newly installed generation capacity
        # Uses technology-specific lifetime m.l[loc, tech] (e.g. 40y for solar, 30y for wind)
        has_bos_windoff = False
        if hasattr(m, "cost_bos_capex"):
            gross += sum(
                m.capacity_ext_new[stf, loc, tech]
                * m.cost_bos_capex[stf, loc, tech]
                * calc_finv_fover(int(value(m.l[loc, tech])) if hasattr(m, "l") and (loc, tech) in m.l else 25)
                for loc in m.location
                for tech in m.tech
            )
            if any(m.cost_bos_capex[stf, loc, "windoff"] > 0 for loc in m.location if (stf, loc, "windoff") in m.cost_bos_capex):
                has_bos_windoff = True

        # Fallback legacy grid connection fee for offshore wind only if not supplied via BOS
        if not has_bos_windoff and "windoff" in m.tech:
            gross += sum(
                m.capacity_ext_new[stf, loc, "windoff"] * 250000 * calc_finv_fover(int(value(m.l[loc, "windoff"])) if hasattr(m, "l") and (loc, "windoff") in m.l else 25)
                for loc in m.location
            )

        savings_capex = 0
        if hasattr(m, "PRICEREDUCTION_CAPEX_ONETECH_TOTAL"):
            savings_capex = sum(
                m.PRICEREDUCTION_CAPEX_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for tech in getattr(m, "tech_one_tech", [])
                for stage in getattr(m, "stages_one_tech", [])
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_CAPEX_ONETECH_TOTAL
            )

        return m.cost_capex_total_extension[stf] == gross - savings_capex * f_inv_f_over


class OpexCostRule(AbstractConstraint):
    def apply_rule(self, m, stf):
        j, stf_min = 0.03, min(m.stf)
        f_cost = (1 + j) ** (1 - (stf - stf_min))
        total_opex = (
            sum(
                m.capacity_processing_total[stf, loc, tech, stage]
                * m.cost_fixed[stf, loc, tech, stage]
                for loc in m.location
                for (tech, stage) in m.tech_stage_combinations
            )
            + sum(
                m.capacity_produced_output[stf, loc, tech, stage]
                * (
                    m.cost_variable[stf, loc, tech, stage]
                    + m.material_downstream_manufacturing_cost[stf, loc, tech, stage]
                )
                for loc in m.location
                for (tech, stage) in m.tech_stage_combinations
            )
            + sum(
                m.cost_electricity[stf] * m.FACTORY_ENERGY_ANNUAL[stf, loc, tech]
                for loc in m.location
                for tech in m.tech
            )
            + sum(m.cost_scrap[stf, loc, tech] for loc in m.location for tech in m.tech)
            + sum(
                m.material_extraction[stf, mat] * m.cost_mining[stf, mat]
                for mat in m.materials
            )
        )

        # Balance of System (BOS) Fixed OPEX on total active installed capacity
        if hasattr(m, "cost_bos_opexf"):
            total_opex += sum(
                m.capacity_ext[stf, loc, tech] * m.cost_bos_opexf[stf, loc, tech]
                for loc in m.location
                for tech in m.tech
                if (stf, loc, tech) in m.cost_bos_opexf
            )
        # Balance of System (BOS) Variable OPEX on electricity generated (balance_ext)
        if hasattr(m, "cost_bos_opexv") and hasattr(m, "balance_ext"):
            weight = getattr(m, "weight", 1.0)
            total_opex += sum(
                m.balance_ext[tm, stf, loc, tech]
                * weight
                * m.cost_bos_opexv[stf, loc, tech]
                for loc in m.location
                for tech in m.tech
                for tm in getattr(m, "timesteps_ext", [])
                if (tm, stf, loc, tech) in m.balance_ext
                and (stf, loc, tech) in m.cost_bos_opexv
            )

        # EoS-Einsparungen für bulk material downstream manufacturing abziehen
        savings_bulkmat = 0
        if hasattr(m, "PRICEREDUCTION_BULKMAT_ONETECH_TOTAL"):
            savings_bulkmat = sum(
                m.PRICEREDUCTION_BULKMAT_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for tech in getattr(m, "tech_one_tech", [])
                for stage in getattr(m, "stages_one_tech", [])
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_BULKMAT_ONETECH_TOTAL
            )

        # EoS-Einsparungen für variable OPEX abziehen
        savings_opex_var = 0
        if hasattr(m, "PRICEREDUCTION_ONETECH_TOTAL"):
            savings_opex_var = sum(
                m.PRICEREDUCTION_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for tech in getattr(m, "tech_one_tech", [])
                for stage in getattr(m, "stages_one_tech", [])
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_ONETECH_TOTAL
            )

        savings_fom = 0
        if hasattr(m, "PRICEREDUCTION_FOM_ONETECH_TOTAL"):
            savings_fom = sum(
                m.PRICEREDUCTION_FOM_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for tech in getattr(m, "tech_one_tech", [])
                for stage in getattr(m, "stages_one_tech", [])
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_FOM_ONETECH_TOTAL
            )

        return (
            m.cost_opex_total_extension[stf]
            == (total_opex - savings_bulkmat - savings_opex_var - savings_fom) * f_cost
        )


class TradeCostRule(AbstractConstraint):
    def apply_rule(self, m, stf):
        # Calculate discount factor
        j, stf_min = 0.03, min(m.stf)
        f_cost = (1 + j) ** (1 - (stf - stf_min))

        # 1. Base cost of imported parts/capacities
        cost_parts = sum(
            m.capacity_imported[stf, loc, tech, stage]
            * m.cost_import_part[stf, loc, tech, stage]
            for loc in m.location
            for (tech, stage) in m.tech_stage_combinations
        )

        # 2. Base cost of imported materials (Dynamic Block Pricing)
        # We multiply the volume in each block by that specific block's price
        cost_materials = sum(
            m.material_imported_block[stf, mat, blk] * m.mat_block_prices[stf, mat, blk]
            for mat in m.materials
            for blk in m.price_blocks
        )

        # Total base trade cost
        total_trade = cost_parts + cost_materials

        # Apply the discount factor to the total
        return m.cost_trade_total_extension[stf] == total_trade * f_cost


class StockpileHoldingCostRule(AbstractConstraint):
    def apply_rule(self, m, stf):
        j, stf_min = 0.03, min(m.stf)
        f_cost = (1 + j) ** (1 - (stf - stf_min))
        HOLDING_COST = 27500  # k€/GW
        equipment_stock_cost = sum(
            (
                m.stock_domestic[stf, loc, tech, stage]
                + m.stock_imported[stf, loc, tech, stage]
            )
            for loc in m.location
            for (tech, stage) in m.tech_stage_combinations
        ) * HOLDING_COST

        # Raw material holding cost (~2% of annual mining cost per year)
        material_stock_cost = 0
        if hasattr(m, "stock_material") and hasattr(m, "cost_mining"):
            material_stock_cost = sum(
                m.stock_material[stf, mat] * (0.02 * m.cost_mining[stf, mat])
                for mat in m.materials
                if (stf, mat) in m.stock_material and (stf, mat) in m.cost_mining
            )

        return m.cost_stockpile_holding[stf] == (equipment_stock_cost + material_stock_cost) * f_cost


CAPEX_REPORTING_TECHS = ("solarPV", "windon", "windoff")


class OvernightCapexDirectTechRule(AbstractConstraint):
    """
    Linear accounting constraint computing annual UNDISCOUNTED direct overnight
    CAPEX spend (k€) per technology (solarPV, windon, windoff), excluding
    BOS operational costs (OPEX_f, OPEX_v) and shared raw-material costs
    (allocated post-solve to preserve linearity).
    """

    def apply_rule(self, m, stf, tech):
        if tech not in CAPEX_REPORTING_TECHS:
            return pyomo.Constraint.Skip

        # Pure Capital Recovery Factor for manufacturing factories (i=7.1%, n=25y)
        i_wacc = 0.071
        n_mfg = 25
        crf_mfg = (i_wacc * (1 + i_wacc) ** n_mfg) / ((1 + i_wacc) ** n_mfg - 1)
        holding_cost = 27500  # k€/GW (matches StockpileHoldingCostRule)

        valid_stages = [
            stage for (t, stage) in m.tech_stage_combinations if t == tech
        ]

        # 1. BOS overnight CAPEX (undiscounted, NOT annualized)
        bos_capex = 0
        has_bos_windoff = False
        if hasattr(m, "cost_bos_capex"):
            bos_capex += sum(
                m.capacity_ext_new[stf, loc, tech] * m.cost_bos_capex[stf, loc, tech]
                for loc in m.location
                if (stf, loc, tech) in m.cost_bos_capex
            )
            if tech == "windoff" and any(
                value(m.cost_bos_capex[stf, loc, "windoff"]) > 0
                for loc in m.location
                if (stf, loc, "windoff") in m.cost_bos_capex
            ):
                has_bos_windoff = True

        if tech == "windoff" and not has_bos_windoff:
            bos_capex += sum(
                m.capacity_ext_new[stf, loc, "windoff"] * 250000
                for loc in m.location
            )

        # 2. Annualized manufacturing factory CAPEX across active vintages (y <= stf)
        active_vintages = [y for y in m.stf if y <= stf and (stf - y) < n_mfg]
        mfg_capex_ann = 0
        for y in active_vintages:
            vintage_gross = sum(
                m.processing_cap_new[y, loc, tech, stage]
                * m.cost_capex[y, loc, tech, stage]
                for loc in m.location
                for stage in valid_stages
            )
            vintage_savings = 0
            if hasattr(m, "PRICEREDUCTION_CAPEX_ONETECH_TOTAL"):
                vintage_savings = sum(
                    m.PRICEREDUCTION_CAPEX_ONETECH_TOTAL[y, loc, tech, stage]
                    for loc in m.location
                    for stage in valid_stages
                    if (y, loc, tech, stage) in m.PRICEREDUCTION_CAPEX_ONETECH_TOTAL
                )
            mfg_capex_ann += (vintage_gross - vintage_savings) * crf_mfg

        # 3. Factory Fixed + Variable O&M + bulk downstream materials (net of EoS)
        mfg_fixed = sum(
            m.capacity_processing_total[stf, loc, tech, stage]
            * m.cost_fixed[stf, loc, tech, stage]
            for loc in m.location
            for stage in valid_stages
        )
        mfg_var = sum(
            m.capacity_produced_output[stf, loc, tech, stage]
            * (
                m.cost_variable[stf, loc, tech, stage]
                + m.material_downstream_manufacturing_cost[stf, loc, tech, stage]
            )
            for loc in m.location
            for stage in valid_stages
        )
        mfg_elec = sum(
            m.cost_electricity[stf] * m.FACTORY_ENERGY_ANNUAL[stf, loc, tech]
            for loc in m.location
        )

        savings_fom = 0
        if hasattr(m, "PRICEREDUCTION_FOM_ONETECH_TOTAL"):
            savings_fom = sum(
                m.PRICEREDUCTION_FOM_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for stage in valid_stages
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_FOM_ONETECH_TOTAL
            )
        savings_var = 0
        if hasattr(m, "PRICEREDUCTION_ONETECH_TOTAL"):
            savings_var = sum(
                m.PRICEREDUCTION_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for stage in valid_stages
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_ONETECH_TOTAL
            )
        savings_bulk = 0
        if hasattr(m, "PRICEREDUCTION_BULKMAT_ONETECH_TOTAL"):
            savings_bulk = sum(
                m.PRICEREDUCTION_BULKMAT_ONETECH_TOTAL[stf, loc, tech, stage]
                for loc in m.location
                for stage in valid_stages
                if (stf, loc, tech, stage) in m.PRICEREDUCTION_BULKMAT_ONETECH_TOTAL
            )

        # 4. Imported components
        imported_parts = sum(
            m.capacity_imported[stf, loc, tech, stage]
            * m.cost_import_part[stf, loc, tech, stage]
            for loc in m.location
            for stage in valid_stages
        )

        # 5. Direct scrap processing & equipment stockpile holding costs
        scrap_cost = sum(m.cost_scrap[stf, loc, tech] for loc in m.location)
        equip_holding = (
            sum(
                m.stock_domestic[stf, loc, tech, stage]
                + m.stock_imported[stf, loc, tech, stage]
                for loc in m.location
                for stage in valid_stages
            )
            * holding_cost
        )

        total_direct = (
            bos_capex
            + mfg_capex_ann
            + mfg_fixed
            + mfg_var
            + mfg_elec
            - savings_fom
            - savings_var
            - savings_bulk
            + imported_parts
            + scrap_cost
            + equip_holding
        )
        return m.cost_overnight_capex_direct[stf, tech] == total_direct

##################################################################################
# REGISTRATION
##################################################################################


def apply_material_constraints(m):
    # GROUP 1: (stf, location, tech, stage)
    # FIX: NOW ITERATING OVER ALL COMBINATIONS (tech, stages)
    # The 'check_valid_indices' helper in each rule prevents crashing on invalid combos.
    stage_constraints = [
        GhostCapacityZeroRule(),
        ProcessingCapacitiesSizeRule(),
        ProcessingCapacityGrowthLimitRule(),
        ProcessingCapacitiesOutputLimitRule(),
        CapacityProducedOutputCompositionRule(),
        CapacityImportedCompositionRule(),
        ForbiddenPartImportRule(),
        LimitFinalWindImportsRule(),
        StockpileTotalRule(),
        StockpileDomesticRule(),
        StockpileImportedRule(),
        StockoutDomesticLimitRule(),
        StockoutImportedLimitRule(),
        MaximumStockpileImportsRule(),
        MaximumStockpileDomesticRule(),
        TurnoverStockDomesticNewRule(),
        TurnoverStockImportsNewRule(),
        SupplyCompositionRule(),
        ComponentBalanceRule(),
    ]
    for constraint_obj in stage_constraints:
        name = constraint_obj.__class__.__name__
        setattr(
            m,
            name,
            pyomo.Constraint(
                m.stf,
                m.location,
                m.tech,
                m.stages,  # <--- DENSE ITERATION
                rule=lambda m, y, l, t, s: constraint_obj.apply_rule(m, y, l, t, s),
            ),
        )

    # GROUP 2: (stf, location, tech)
    tech_constraints = [
        FactoryEnergyAnnualRule(),
        NewlyAddedBalanceLCOE(),
        InstallationSupplyLinkRule(),
    ]
    for constraint_obj in tech_constraints:
        name = constraint_obj.__class__.__name__
        setattr(
            m,
            name,
            pyomo.Constraint(
                m.stf,
                m.location,
                m.tech,
                rule=lambda m, y, l, k: constraint_obj.apply_rule(m, y, l, k),
            ),
        )

    # GROUP 3: (t, stf, location, tech)
    setattr(
        m,
        "ElecNeedsProductionRule",
        pyomo.Constraint(
            m.timesteps_ext,
            m.stf,
            m.location,
            m.tech,
            rule=lambda m, t, y, l, k: m.demand_production[t, y, l, k]
            == m.FACTORY_ENERGY_ANNUAL[y, l, k] / 12,
        ),
    )

    # GROUP 4: (stf, material)
    material_constraints = [
        ProcessingOutputMaterialRule(),
        MaterialExtractionSplitRule(),
        MaterialMinedDeliveryRule(),
        MaterialDemandBalanceRule(),
        ScrapMaterialLinkageRule(),
        MiningLimit(),
        # LimitResourceExistanceRule(),
        MiningQuantityDecreaseRule(),
        MiningQuantityIncreaseRule(),
        StockpileMaterialRule(),
        StockoutMaterialLimitRule(),
        StorageMaterialPre2030LimitRule(),
    ]
    for constraint_obj in material_constraints:
        name = constraint_obj.__class__.__name__
        setattr(
            m,
            name,
            pyomo.Constraint(
                m.stf,
                m.materials,
                rule=lambda m, y, mat: constraint_obj.apply_rule(m, y, mat),
            ),
        )

    # GROUP 5: Global / Cost Constraints
    global_constraints = [
        CapexCostRule(),
        OpexCostRule(),
        TradeCostRule(),
        StockpileHoldingCostRule(),
    ]
    for constraint_obj in global_constraints:
        name = constraint_obj.__class__.__name__
        setattr(
            m,
            name,
            pyomo.Constraint(m.stf, rule=lambda m, y: constraint_obj.apply_rule(m, y)),
        )

        # GROUP 6: Tech-level Overnight CAPEX Accounting (solarPV, windon, windoff)
    if not hasattr(m, "cost_overnight_capex_direct"):
         m.cost_overnight_capex_direct = pyomo.Var(
               m.stf, m.tech, within=pyomo.Reals
        )

    capex_direct_rule = OvernightCapexDirectTechRule()
    m.OvernightCapexDirectTechRule = pyomo.Constraint(
        m.stf,
        m.tech,
        rule=lambda m, y, k, obj=capex_direct_rule: obj.apply_rule(m, y, k),
    )

    print("✅ All manufacturing constraints registered successfully (Robust Mode).")
