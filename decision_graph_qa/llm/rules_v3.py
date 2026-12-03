"""Wording of the two SKU-specific constraints in the dispatch pilot."""
from .rules import RULES
from .rules import SCENARIO_LABEL as SCENARIO_LABEL

SHARED_CAPACITY = "- The kilograms on route j at offset u are at most public.capacity[j], for every u and j."
SHARED_CARBON = ("- The emissions of all dispatches in the window add up to at most "
                 "carbon_remaining * h / (public.periods - t).")
SKU_CAPACITY = ("- For every u, i and j, public.mass[i] * x[u][i][j] kilograms are at most "
                "capacity_by_sku[i][j].")
SKU_CARBON = ("- For each SKU i, the sum over u and j of public.mass[i] * public.emissions[j] * x[u][i][j] "
              "in the window is at most carbon_by_sku[i] * h / (public.periods - t).")
SKU_RULES = RULES.replace(SHARED_CAPACITY, SKU_CAPACITY).replace(SHARED_CARBON, SKU_CARBON)
CAPACITY_LABEL = "Route capacity by SKU in kilograms (capacity_by_sku)"
CARBON_LABEL = "Remaining emissions budget by SKU (carbon_by_sku)"
