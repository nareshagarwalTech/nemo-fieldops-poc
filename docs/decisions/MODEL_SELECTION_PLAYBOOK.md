# How to choose a model

Seven steps. The example is the exception team; its figures are in [DR-001](DR-001-models.md).

## 1. Write the requirements first

Before looking at any model, answer these on one page:

- What must be right, and what does a mistake cost?
- How long may a person wait? How many cases a minute at the peak?
- Where may the data go? May it leave the country, or the building?
- Must it call tools, return JSON, read pictures, or know a language?
- What may one case cost?

This removes most models without a test. *Here:* tools and JSON are needed, a case may take a minute, and a person checks
every action.

## 2. Make a shortlist from what really runs

A list of models is not a list of working models. Send each candidate one request with a tool. Drop those that do not
answer. *Here:* many names on the list gave an error or no answer in 60 seconds (`docs/STACK_NOTES.md`).

## 3. Test on your own cases

Public benchmarks say which models are worth a test. They do not say which one is right for you. Take 50 to 100 closed
cases with known answers, hard ones and "do nothing" ones too. Give every model the same prompt, tools and limits. Run it
more than once, because the same model gives different answers.

## 4. Test each step alone

A team of agents has easy steps and hard steps. Measure each one with each model. A small model that fails the whole job is
often perfect for one step.

## 5. Take the smallest model that passes

Decide the pass mark before you see the results. Of the models that pass, take the fastest and cheapest. A better score
above the mark is worth nothing if a person or a check catches the rest.

Be careful with small test sets. With 60 cases, 59 and 57 right are the same result.

## 6. Route, and send up what is unsure

Use the small model where it passes. Send a case to the large one when the small one is unsure, when a code check fails, or
when a mistake is expensive. Measure the router as if it were a model. It must beat "large model everywhere" on time or
cost, and not lose on quality.

## 7. Test again at every change

A new model version, a new prompt and a new tool are all changes. Keep the test in the build, with a pass mark, and prove
that it can fail. Keep the model's name in one setting, so that a retired model is a small change. *Here:* several of
NVIDIA's hosted models were retired or down while this was built.

## Buying or running it yourself

| Choose | When |
|---|---|
| A hosted service | Demand is low or uneven, the data may leave, and you want the newest models |
| Your own server | The data may not leave, demand is steady and high, or you need a fixed version for years |

Do this sum last. A card that waits most of the day costs more than any hosted price.
