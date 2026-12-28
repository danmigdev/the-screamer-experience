# #379 | Bind generated wheel pivots to the exported source variant

## Goal and observation

The [first fleet review](20261226_124149_s2_fleet_inventory.md)
required generated wheel and hub pivots to match a complete source
variant. On `0257ed6e4f`, the checker accepted an invented bonus car
in the second position whose four matched wheel and hub pivots came
from any of the other three variants. Moving only a hub or using
positions outside every source variant failed as expected.

The [exporter](../../tools/s2/s2_export.py) passes both rosters to
`add_cars` after applying track lighting. It and the `cars_only`
preview helper both call [load_car](../../tools/s2/s2_cars.py)
with the default daytime indexed geometry. High colour changes
the palette lookup. The near-detail tyre supplies each wheel and
hub centre, converted to metres. Confirm those calls on invented
inputs before narrowing the unpinned checker.

## Plan

1. Keep all four lighting and palette variants under the existing
   independent mesh and material checks. Keep the existing unique
   missing middle-detail hub inference.
2. Use only the exported variant as the generated pivot reference.
   Exercise default and non-default owners, including a bonus car,
   with invented positive and damaged records.
3. Run focused fleet, content and privacy checks. Where possible,
   corroborate ownership and pivot consistency using existing private
   installed metadata only. Preserve all sources and recipes.
4. Report exactly what was checked. The public selector, actual
   player assignment, visual parity, unlock eligibility and original
   measurements are outside this change.

## Export contract and correction

A synthetic call trace followed four invented car choices split
between two rosters. Both lighting modes at each palette setting
accounted for 16 geometry loads through `export`. The two palette
settings in `cars_only` accounted for another eight. All 24 requested
the daytime indexed file. Geometry loading, material reads, drawing
and output were stubbed. A separate `car_parts` control gave the near
and middle wheels different positions. All eight wheel and hub
records used the near tyre centre of their respective corner.

The [fleet checker](../../tools/s2/s2_fleet.py) now retains a single
generated pivot reference per identifier from that source. It still
inspects the full set of variants. The public report format, owner
checks, draw ranges and middle-detail hub inference are unchanged.

## Verification

The generated [fixture](../../tools/test_s2_fleet.py) initially accepted
all six invalid cases. It now rejects the three alternatives for each
of a first-position league car and a second-position bonus car while
accepting the expected four wheel and hub pairs for both owners.
The existing missing middle-detail hub case still passes. All 86
checks passed without skips on Windows with Python 3.12.6. From
`tools/` run

```text
python -B -W error::ResourceWarning -m unittest test_s2_fleet test_s2_instruments test_s2_coverage test_content_index test_car_checks test_safe_scrdat test_no_local_paths
```

The generation lock check also verified all 69 pinned inputs and
the prepared dependencies.

### Installed metadata

The private check read the prepared block counts and position
offsets for the near and middle levels of all 80 variants. It used
multi-face blocks off both axes to identify exactly four near tyre
positions per car. Prepared file sizes matched the earlier member
inventory. All four variants of every identity agreed on the near
pivots in this installation. The synthetic cases provide the
distinguishing evidence for the corrected rule.

Using those daytime indexed centres, `check_index` passed on the CPU,
offline HD and GPU HD installations. Each had 12 layouts, 24 generated
sets and 240 assignments, including 216 nonzero owner numbers and
48 bonus assignments. All three assignment maps matched. The active
selection IDs matched the receipt digests. Index digests matched the
existing QA records and the scene receipt digests matched the earlier
structural report. Rechecking the 80 source metadata fingerprints,
72 generated headers and selection controls found no changes.

This was a bounded metadata check. It did not repeat the full artwork,
geometry or material inventory, launch a game, or identify any
incorrectly installed model. [Earlier material findings](20261227_230031_s2_fleet_material_states.md)
and the remaining preview, player assignment, access and visual checks
under #362, #375 and #379 stand separately.
