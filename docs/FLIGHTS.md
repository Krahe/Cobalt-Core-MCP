# Flight records and token use

[Windows setup](WINDOWS.md) · [Pilot guide](PILOT.md) · [Checks and known limits](TESTING.md) · [Seven-run CSV](flights.csv)

## Who flew the first loop?

These seven VM runs used **Normal difficulty, Artemis, Dizzy, Riggs and Peri**. Each pilot played a different seed. The two 3.31 pilots used the same Windows preview ZIP. Versions, clients and effort settings vary across the other flights, so these results can’t establish a model ranking or the effect of Assist.

| Build | Model and pilot | Effort | Reading mode | Assist | Result | Combat turns | Game calls |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| **3.31** | GPT-5.6 Sol · Glass Wing | High | Standard | On | **Win** | 101 | 709 |
| **3.31** | GPT-5.6 Sol · Ashwing | High | Accessible | On | Loss | 78 | 463 |
| 3.30 | Gemini 4 Neon | High | Standard | On | **Win** | 80 | 573 |
| 3.29 | Claude Opus 4.8 | High | Standard | On | **Win** | 84 | 561 |
| 3.28 | Claude Opus 4.7 | Medium | Standard | On | Loss | 54 | 295 |
| 3.27 | Claude Opus 5.5 | Medium | Standard | Unavailable | **Win** | 78 | 477 |
| 3.27 | Claude Opus 4.6 | Medium | Standard | Unavailable | Loss | 109 | 657 |

Glass Wing reconnected after 53 calls and resumed the same conversation. Ashwing finished in one uninterrupted session. Neither 3.31 pilot needed a context summary or had a gameplay input refused. Opus 4.8 resumed a saved run with full history on a second provider. We count its two legs as one victory.

## How much context should I plan for?

Across the four wins above, the largest input in a single request ranged from **361,815 to 833,137 tokens**. A one-million-token window gives room for runs like these. With a smaller window, plan for a summary and a fresh `observe_text(full=true)` when play resumes. Leave room for the reply and your client’s own instructions.

| Pilot | MCP text estimate | Peak input | Uncached input | Input cached | Output | Of which reasoning |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Glass Wing | 301,718 | 523,216 | 518,185 | 99.72% | 82,013 | 43,818 |
| Ashwing | 317,196 | 420,290 | 421,685 | 99.56% | 58,978 | 26,313 |
| Gemini 4 Neon | 221,202 | 418,686 | 1,972,029 | 98.38% | 151,155 | 125,999 |
| Opus 4.8 | 223,121 | 833,137 | 1,473,472 | 99.34% | 489,646 | 412,299 |
| Opus 4.7 | 110,778 | 302,752 | 303,052 | 99.31% | 119,370 | — |
| Opus 5.5 | 176,794 | 361,815 | 362,771 | 99.55% | 79,598 | — |
| Opus 4.6 | 226,268 | 468,681 | 946,316 | 99.39% | 159,632 | — |

**What does the reading mode change?** Accessible repeats hand details. Ashwing’s median combat reply was 770 tokens. Glass Wing’s was 431 in Standard. The encounters and decks also differed. Try [Compact](PILOT.md#choose-the-right-view) if the pilot can refer back to earlier replies.

### How to read the counts

- **MCP text** counts the pilot’s saved tool reply text with the same `o200k_base` tokenizer for all seven runs. It excludes images, client formatting, prompts and model output. Game calls include observations and menu actions. Operator setup and recovery calls are excluded.
- **Peak input** measures one request. **Uncached input** sums all requests, including cache writes. The cache percentage is the share of cumulative input served from cache. Repeated history can make that total large. For example, Glass Wing sent 182,103,778 input tokens across requests, of which 181,585,593 were cached.
- **Output** already includes reasoning. A dash means the audit had no separate count. Model totals cover the debriefs, including both interviews for Opus 4.8. Opus 4.6 and Neon had to process the history again for their interviews because the cache returned no tokens for those requests.

The [CSV](flights.csv) includes exact cached totals, seeds, image counts and hull damage. The rig’s text is already part of the model’s input. Adding those columns would count it twice. Providers can charge for cache reads, so the cached share alone won’t tell you the price.

## Earlier wins across ships and difficulties

These selected flights used **GPT-6.3 Astra at Ultra effort** before Assist was available. The pilots used separate copies of a developing save with different unlocks. The names identify individual pilots.

| Pilot | Build | Difficulty | Ship | Crew | Mode | Turns | Hull damage |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| Oak | 3.22 | **Hardest** | Tiderunner | Dizzy, Riggs, Books | Compact from call 22 | 100 | 1 |
| Party Hat | 3.22 | Harder | Artemis | Dizzy, Riggs, Peri | Standard | 65 | 22 |
| One Dent | 3.25 | Harder | Ares | Riggs, Peri, Drake | Standard | 84 | 1 |
| Thirteen | 3.25 | Hard | Jupiter | CAT, Isaac, Books | Compact | 80 | 5 |
| Second Stone | 3.24 | Hard | Tiderunner | Dizzy, Isaac, Books | Standard | 93 | 0 |
| Two Apart | 3.25 | Normal | Gemini | Dizzy, Peri, Max | Accessible | 72 | 25 |
| Carbon Paper | 3.24 | Normal | Artemis | Dizzy, Riggs, Max | Compact | 87 | 7 |

**Historical caveat.** Version 3.22 could reveal normally hidden enemy actions. Oak’s Hardest victory remains a test of that earlier build. On the five 3.24–3.25 runs, three pilots needed a context summary between Start Run and the score screen with a 258,400-token window.

Oak’s run also gives us a way to measure Compact on the same game. It shortened 116 repeated enemy intents. Writing them out in full would have added an estimated 8,155 text tokens to the 201,671 returned from Start Run through the score.

If you [report a flight](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md), the build, model, effort, difficulty, ship, mode, Assist setting and outcome help us compare runs. Optional totals are welcome. Keep credentials, frame tokens, logs, saves and private chats out of public reports.
