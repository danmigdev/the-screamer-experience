# Keep a compatible Time Attack rival without its second paint (#204)

## Observation

The same locally generated circuit and car are available in two installations. The current one also has an extra paint file for a manual car. A private engine test flagged a recorded lap as manual and gave it an invented one-second time. With the extra paint the slower driver lost and the file stayed intact. Without the extra paint the engine dropped the rival despite matching the same track and model, and a 37.70 second solo finish overwrote the faster file. This is a compatibility issue specific to the local generation system.

## Design

Keep all track, model and format checks. If selecting the manual finish fails during ghost setup, try the same installed model's standard paint and log the choice. This changes only the appearance of a compatible ghost on an installation missing its optional asset. Use the same poses, grid, result comparison and retry as with the alternate paint. Preserve the one-lap rules and the player's car.

## Verification

Run the generated-content ghost regressions on both installations. Check the original bytes, unchanged target, pose coverage and retry arguments after a slower lap. A normal ghost must keep the original behaviour. Share release configuration, installed race checks, native and Python tests with #181 and #203.

## Integrated result

All eleven Time Attack tests passed on the installation with the extra finish. In a separate paired test the installation lacking the paint logged the fallback and kept the same car visible for 3,035 frames with zero pose mismatches. The repeated slower lap now leaves the faster file byte-identical on both installations. The retry still loads that ghost. The fallback changes only the missing visual variant.
