# Capacity: how much for how many exceptions?

This joins two measurements. The evaluation says what one case needs from the model. The local cluster says how many cases
one worker finishes. `make capacity` fills the tables from the committed results, and a test compares them.

<!-- capacity:start -->
<!-- capacity:end -->

## What is assumed

- The next month's cases look like the 60 seeded ones, in the same proportions.
- We plan to use 70% of what was measured, so that a peak or a lost worker fits.
- A worker's speed was measured with recorded model answers at their recorded pace. A slower model means fewer cases for
  each worker, because a worker mostly waits.
- The free key's limit of about 40 requests a minute is what its users report. We did not measure it.
- Load is spread evenly over the hour. If a day's cases arrive in one hour, plan for that hour.

## What this cannot tell you

- **GPUs.** No server of our own has run, so the column stays empty until the GPU session.
- **The large model.** The GPU session covers the small one. The large one needs more than one card.
- **The database and the event log at cloud size.** Both ran as one copy on a laptop.
