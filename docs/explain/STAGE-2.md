# Stage 2 explained: events, rules and governed data

## What we built

Ninety days of an invented distributor's business, played through an event log, with a rules service that spots four kinds
of problem and a set of tables the agents will read.

```
 seed (one number) --> events + documents            hidden answers (evals only)
                          |
      ERP records         |        partner messages
   (orders, invoices,     |        (ship notices,
    payments, stock)      |         carrier updates)
          v               |               |
   mock ERP: document + outbox row        |
   saved in one transaction               |
          | publisher                     |
          v                               v
   ============ event log (Redpanda, Kafka API) ============
          |                                        |
      detector (rules)                        lake writer
          |          \                             |
   exceptions topic   dead letters        bronze files -> silver -> gold
                                                   |
                                      named queries (tenant + "as of")
                                       /                        \
                              local DuckDB              Databricks pipeline
```

To redraw it: one seed at the top, one log in the middle, two readers below it. The detector finds problems. The lake
keeps the facts.

## Why this and not the alternatives

- **Rules, not an agent, for detection.** "Paid less than invoiced" is exact. A rule is free, instant, testable and right
  every time. An agent wins when the question is open, such as why it happened and what to do. That is Stage 3.
- **An event log, not a simple queue.** A queue message is gone once it is read. Here two services read the same events at
  their own pace, and we can replay 90 days at will. A queue such as SQS wins for one kind of worker with no need to
  replay: it is less to run.
- **An outbox, not "save, then publish".** If the ERP saves an order and stops before publishing, the event is lost for
  ever. Writing both in one database transaction removes that gap. Change-data-capture tools do the same from the
  database log, and win when you cannot change the application.
- **At least once, plus consumers that cope with repeats.** We commit offsets last. A crash repeats work and loses
  nothing. The exception ID is computed from the problem itself, so a repeat is the same record.
- **A lakehouse, not the ERP's own database.** Agents should not put load on, or see all of, the system that runs the
  business. The lake keeps history and gives read-only views. For a single small app, its own database is enough.
- **Named queries, not SQL written by a model.** The model picks a name and fills in IDs. The tenant and the time come from
  the run, so it cannot read another tenant or the future. Free SQL wins for exploring data with a trusted person.
- **One SQL file for DuckDB and Databricks.** Two versions would drift apart. The cost is using only SQL both understand.
  The Databricks pipeline is generated from that file, and a check compares the rows from both.

## Numbers to remember

| Number | From |
|---|---|
| 2,334 events, 60 exceptions found of 60, none extra, no dead letters | `eval/results/desk_replay.json` |
| 90 seconds to replay 90 days at speed 1 | `eval/results/desk_replay.json` |
| 60 of 60 answers reachable from the named queries alone | `backend/tests/test_desk_lake.py` |
| 240 queries on both data planes, 477 rows, no difference | `eval/results/desk_planes.json` |

## What broke and how we found it

- **A bad order spoiled a good one.** An order with an unknown contract was sent to dead letters, but the detector had
  already stored part of it. The real order with the same ID was then ignored. A test that mixed bad messages with good
  ones showed five dead letters where four were expected. Each event is now undone completely if it fails.
- **Topics are not ordered against each other.** A payment can arrive before its invoice. Each rule runs again when the
  missing record arrives. A test shuffles all the events and expects the same 60 IDs.

- **The first Databricks build failed.** Its error said that times without a time zone need a table setting. We declared
  it in the generated SQL. Databricks had also started a retry by itself, so automatic retries are now off.

## Live-change exercise

Add a named query, `customer_open_orders`, that lists a customer's orders not yet shipped. Look at
`backend/packs/supplychain/lake/catalogue.py` and `backend/tests/test_desk_lake.py`. Which two parameters must never come
from the model?

## Quiz

Five questions, one at a time. Questions and model answers are added here afterwards.
