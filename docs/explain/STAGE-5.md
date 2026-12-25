# Stage 5 explained: the scale runtime

## What we built

The same exception team on a local Kubernetes cluster, with load we can turn up and workers we can kill.

```
 event stream --> detector --> event log (Redpanda) --> workers 1 to 8 --> model (recorded answers)
                                     |                     |      |
                               KEDA counts what        saves each  tool gateway
                               waits, adds workers     step in     (a limit for each customer)
                                                       Postgres
                                                           |
                                           person approves --> mock ERP, once
```

To redraw it: a log in front, workers that hold nothing, a database that holds everything.

## Why this and not the alternatives

- **Scale on waiting cases, not on processor use.** At the limit the pods used about a sixth of the processors. A worker mostly
  waits for the model, so processor use would never have asked for more.
- **An event log, not direct calls.** A worker that dies has not confirmed its case, so another one gets it.
- **Recorded model answers.** The free key allows about 40 requests a minute, and one case needs 16. A load test against it would
  measure the key. The answers come back at their recorded pace, so our waiting is real.
- **Slots kept for each customer.** Without them, the one who sends most takes everything.

## Numbers to remember

| Number | From |
|---|---|
| Kept up with 60 cases a minute, fell behind at 80, with 8 workers | `eval/results/scale/limit.json` |
| 3 workers killed with 24 cases in work: 0 lost, 24 actions in the ERP, 0 twice | `eval/results/scale/kill.json` |
| Small customer during a flood: 66.8 s for 95%, and 351.6 s without fair sharing | `eval/results/scale/flood.json` |
| 3 of 3 broken messages set aside, 16 of 16 good cases finished | `eval/results/scale/poison.json` |
| The free model key is full at about 145 cases an hour, which one worker can carry | `docs/CAPACITY.md` |

## What broke and how we found it

- **The model was told that the gateway was busy.** Under load, a refused call went to the model as an answer and changed what it
  did next. Now the client waits and asks again. We found it because replayed cases asked for things nobody had recorded.
- **The clock of the virtual machine jumped.** Two programs were setting it. Consumers were thrown out of their group for no
  visible reason.
- **"It keeps up" was too generous.** The first rule only looked at waiting time and passed 80 a minute, while the queue grew by 17
  a minute. Now it also asks that nine of ten arriving cases are finished.

## Live-change exercise

Give the large customer 4 slots in each worker in place of 6, and predict what happens to both customers in the flood. Files:
`backend/packs/supplychain/worker.py` (`tenant_slots`) and `deploy/k8s/workers.yaml`.

## Quiz

Five questions, one at a time. Questions and model answers are added here afterwards.
