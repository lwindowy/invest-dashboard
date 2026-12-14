#!/usr/bin/env bash
# Pre-filter SEC FSDS archives before Python parses the tables.
set -euo pipefail
export LC_ALL=C
for path in "$@"; do
    prefix=${path%.zip}
    unzip -p "$path" sub.txt > "$prefix.sub"
    unzip -p "$path" num.txt | grep -E $'\t(RevenueFromContractWithCustomerExcludingAssessedTax|Revenues|OperatingIncomeLoss|AssetsCurrent|LiabilitiesCurrent|GrossProfit|WeightedAverageNumberOfSharesOutstandingBasic|NetCashProvidedByUsedInOperatingActivities)\tus-gaap/' > "$prefix.num.tmp"
    mv "$prefix.num.tmp" "$prefix.num"
done
