#!/usr/bin/env bash
# Local, offline reproduction using the dated inputs in docs/market-sources.md.
# Takes an unused destination, and never replaces the published studies.
set -euo pipefail
if [[ $# -ne 8 ]]; then
  printf 'Usage: %s FSDS CASH LISTS DAILY OLD_PRICES SEC_DATA EXITS_CSV NEW_OUTPUT\n' "$0" >&2
  exit 2
fi

fsds=$1 cash=$2 lists=$3 daily=$4 past=$5 sec=$6 exits=$7 out=$8
scripts=$(cd -- "$(dirname -- "$0")" && pwd)
for input in "$fsds/sub" "$fsds/num" "$cash" "$lists" "$daily" "$past" "$sec/companies" "$sec/events"; do
  [[ -d $input ]] || { printf 'Missing directory %s\n' "$input" >&2; exit 2; }
done
for input in "$exits" "$lists"/{sec-2021.json,sec-2023.json,sec-2024.json,list-2020b.txt,list-2021a.txt,screen-{0,1,2,4}.csv}; do
  [[ -s $input ]] || { printf 'Missing file %s\n' "$input" >&2; exit 2; }
done
mkdir -- "$out"
study=$out/studies
mkdir -- "$study"
panel=$out/panel.jsonl.gz
enriched=$out/enriched.parquet
quotes=$out/quotes.npz
units=$out/units.json
frozen=$out/frozen.jsonl.gz
sealed=$out/sealed.jsonl.gz
controls=$out/controls.json

market_stage() {
  local name=$1
  shift
  printf '\n%s  %s\n' "$(date -u '+%Y-%m-%d %H:%M:%S')" "$name"
  python "$scripts/$name.py" "$@"
}

# Extract from the two SEC archives, including unambiguous cash facts.
market_stage inflection_replay --archive "$fsds" --cash "$cash" --compact "$out/base.parquet" --out "$out/base.json"
market_stage market_replay_data "$out/base.cash.parquet" "$fsds" "$cash" "$enriched"
market_stage market_panel "$enriched" "$panel"
market_stage market_analogs "$panel" --output "$out/market_analogs.json"
cmp "$scripts/market_analogs.json" "$out/market_analogs.json"
market_stage market_prices "$daily" "$quotes"
market_stage market_units "$quotes" "$past" "$units"

# Seal both decision sets and auxiliary inputs before computing returns.
market_stage market_selection "$panel" "$quotes" "$lists/sec-2021.json" "$lists/sec-2023.json" \
  "$lists/sec-2024.json" "$frozen" --units "$units"
market_stage market_vintages "$panel" "$enriched" "$lists" "$sealed"
market_stage business_freeze "$out" "$out/business-decisions.jsonl.gz"
market_stage market_demand_inputs "$panel" "$frozen" "$out/demand.jsonl.gz"
market_stage market_pairs "$frozen" "$sealed" "$controls"
market_stage market_scope "$frozen" "$sealed" "$enriched" "$cash" "$out/scope.json"
market_stage market_recovery_inputs "$frozen" "$sealed" "$out/recovery.json"

market_stage market_business "$panel" "$out/business.json"
market_stage market_extension "$panel" "$enriched" "$past" "$out/extended.json" \
  --quotes "$quotes" --scales "$units" --sec "$sec" --exits "$exits"
market_stage market_trials "$frozen" "$quotes" "$panel" "$sec" "$exits" "$out/trials.jsonl.gz" --units "$units"
market_stage market_summary "$out/trials.jsonl.gz" "$out/business.json" "$study" --extension "$out/extended.json" \
  --panel "$panel" --frozen "$frozen" --demand "$out/demand.jsonl.gz"
market_stage market_five "$sealed" "$panel" "$past" "$quotes" "$units" "$sec" "$exits" "$study"
market_stage market_compare "$controls" "$study" --spending "$out/scope.json" --recovery "$out/recovery.json"
market_stage business_study "$out/business-decisions.jsonl.gz" "$study"
market_stage market_portfolio "$frozen" "$controls" "$quotes" "$panel" "$sec" "$exits" "$units" "$study/market-portfolio.json"

market_stage market_continuity "$panel" "$past" "$quotes" "$units" "$sec" "$exits" "$study" "$study/market-continuity.json"

for name in market-{validation,records,vintages,vintage-records,portfolio,continuity} business-{validation,recent,older}; do
  file=$name.json
  cmp "$scripts/../site/studies/$file" "$study/$file"
  printf '%s matches\n' "$file"
done
PYTHONPATH="$scripts${PYTHONPATH:+:$PYTHONPATH}" python "$scripts/../tests/market_replay.py" "$quotes" "$frozen"
PYTHONPATH="$scripts${PYTHONPATH:+:$PYTHONPATH}" python "$scripts/../tests/market_first_replay.py" "$quotes" "$frozen"
