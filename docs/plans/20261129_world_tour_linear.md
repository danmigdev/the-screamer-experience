# Forkless World Tour transitions

A single-set leg in a v1 course manifest can have one `next` record. The first field
is the zero-based index of a later leg. If followed by 16 floats, they describe the
row-major transform from the child road frame into the parent road frame. If both
legs share coordinates, omit the floats.

```text
  next 1
```

Only terminal legs carry a finish plane. A linked leg ends at its racing line's endpoint
and grants the next leg's checkpoint time. For continuous driving, align the parent
line's end with the child line's start and match heading, elevation, bank, lane offsets
and roadway width. A standalone stage's back-from-line grid and its terminal gantry
should be omitted when turning it into a continuation.

The loader places the next leg with the same transform convention as a fork. At a
short linked stage it loads the successor before the previous fork's unchosen arm.
Chaining keeps the previous leg in view where possible, and the map, road height and
lighting follow the same seam as the cars. The supplied L/R script still advances once
per actual fork.

## Progress

- Implemented linked manifests, continuous driving, checkpoint bonuses and streamed placement.
- Updated illustrated map generation to use manifest edges. All 20 original edges in each
  of the five World layouts, and both links in the linear sample, passed a graph check.
- A local three-leg fixture covers identity and translated seams, terminal finish, and
  four invalid manifests. The combined engine build will run it in the AI and player paths.
