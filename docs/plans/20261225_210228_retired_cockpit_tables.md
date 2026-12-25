# Remove historical cockpit measurements from the distributed generator

## Goal and observation

The owner asked to include issue 154 in the milestone 9 and 10 release. Issue 154 was closed after the original acceptance, but the review found legacy picture coordinates still present in the pinned dashboard module. The fitted path replaces them with measurements. An older fallback can still consume them. The generator is part of the Windows archive.

## Approach

Remove the redundant per-picture data without transferring it to another file or to fixtures. Use the existing measured layout before selecting either generic builder. Retain the project's independent design choices and the existing handling for the separate cabin. Work from source and tests only. Do not copy game-derived material or change the approved surfaces, runtime or race rules.

## Verification

Check the generic fallback with invented test inputs. Validate the existing supported cases sequentially, compare with earlier private inventories and report any changed output. Verify the pinned generator with new profile revisions and updated selection. Do not edit historical recipes. Record exact payload comparisons and rerun affected tests before proposing this separately for review.

## Implementation

The measurement and design boundary is documented in [the cockpit measurement plan](20261204_234537_cockpit_measured.md). The previous generator kept picture coordinates for eight kinds of detail and a separate small dial. Remove those groups and the associated old comments. Keep the existing design values, gauge roles and the materials sampled from the local picture. Both generic builders now receive the existing measured layout. The fitted builder still attaches the live indicator bank. The separate cabin keeps its own builder.

A source comparison to c61e844 found that all seven designs retain their independent entries. Twelve targeted checks covered the fallback, the fitted builder, the design boundary and the separate dispatch. The v106 and CPU v107 recipes change only the two cockpit modules, the profile selection in the generator and their recipe identities. The pinned CPU and Real-ESRGAN resource checks passed. No earlier recipe was edited.

## Acceptance checks

The reference release build exercised 8,400 rows of instrument and wiper telemetry. The automatic speed runs did not reach every gear, so a separate CPU draw test loaded each of the twelve actual sidecars. It exercised the complete gear range for one model at a time with the live input, both panel choices and day and night illumination. Only the selected gear draw was visible in all 1,968 checks. The first regenerated cockpit binary and metadata match CPU v105 byte for byte.

Release build and 11-member archive verification passed. Check the entire CPU v107 generation against CPU v105, excluding the two provenance records from the payload comparison and checking them separately. Keep the per-file digests, suite results and actual package inventory private. Approval of the earlier gallery does not establish approval of later changes.
