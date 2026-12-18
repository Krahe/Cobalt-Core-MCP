# Flight records and token use

[Windows setup](WINDOWS.md) · [Pilot guide](PILOT.md) · [Checks and known limits](TESTING.md) · [Ten-run CSV](flights.csv)

## Three flights on 3.33

**Gemini 4 Neon at Medium effort** flew Artemis on Normal in a Windows VM, using Standard mode with Assist on. Each flight started a fresh conversation with the same save and [pilot journal](PILOT.md#three-journal-tools). Isaac unlocked after Flight 1 and joined Flight 2. Drake unlocked after Flight 2 and joined Flight 3.

| Flight | Crew | Result | Combat turns | Hull damage | Game calls | Journal calls |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 1 | Dizzy, Riggs, Peri | Win | 74 | 13 | 566 | 0 |
| 2 | Dizzy, Riggs, Isaac | Win | 82 | 4 | 529 | 1 |
| 3 | Dizzy, Riggs, Drake | Win | 53 | 0 | 426 | 2 |

The pilot read one automatic flight record on Flight 2 and both earlier records on Flight 3, then saved a highlight after the third win. The CSV counts all 1,524 pilot calls, including those three journal calls. These flights show that records carried across conversations. They can’t tell us whether the journal improved play.

| Flight | MCP text estimate | Median combat reply | Peak input | Uncached input | Input cached | Output | Of which reasoning |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 242,163 | 429 | 378,893 | 2,572,320 | 97.52% | 81,251 | 56,948 |
| 2 | 241,600 | 481 | 405,621 | 2,259,925 | 97.91% | 104,114 | 81,410 |
| 3 | 185,490 | 485 | 304,393 | 1,416,665 | 97.85% | 66,086 | 47,110 |

The model totals in the table and CSV include each flight’s debrief and follow-up. Together the three flights used **6,248,910 uncached input tokens** and **251,451 output tokens**. Play alone used 4,379,219 uncached input tokens and 245,262 output tokens. The provider served 98.41% of the cumulative gameplay input from cache.

### API costs in USD

We used Google AI Studio Flex through OpenRouter on 2026-12-18 UTC. The two interviews after each flight were a debrief and a follow-up.

| Flight | Play alone | Both interviews | Total |
| --- | ---: | ---: | ---: |
| 1 | $10.81 | $1.13 | $11.94 |
| 2 | $10.77 | $1.21 | $11.98 |
| 3 | $6.89 | $0.50 | $7.39 |
| **All three** | **$28.47** | **$2.84** | **$31.31** |

The charges cover text and image inputs as well as model output, including reasoning. Our client sent earlier turns again as the game progressed. Providers can charge for that repeated input even when it’s cached. These examples give you a rough budget. Your cost can vary with rates, cache use and game length.

The [CSV](flights.csv) keeps the amounts before rounding to cents. Blank cost fields mean the price is unknown.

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

The [three 3.33 flights](#three-flights-on-333) peaked between **304,393 and 405,621 input tokens** each and kept their full histories. If you use a 200,000-token window, those same inputs would have reached 75% of the window on requests 240, 194 and 213, respectively. That’s an illustration of when to plan a handoff. The client decides when to summarize.

Across the four first-loop wins on 3.27–3.31, the largest input in a single request ranged from **361,815 to 833,137 tokens**. A one-million-token window gives room for runs like these. With a smaller window, plan for a summary and a fresh `observe_text(full=true)` when play resumes. Leave room for the reply and your client’s own instructions.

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

- **MCP text** counts the pilot’s saved tool reply text with the same `o200k_base` tokenizer for all ten runs. It includes journal replies on 3.33 and excludes images, client formatting, prompts and model output. **Median combat reply** uses the same tokenizer. The three 3.33 medians cover 378, 381 and 277 combat replies respectively. Game calls include observations and menu actions. Operator setup and recovery calls are excluded.
- **Peak input** measures one request. **Uncached input** sums all requests, including cache writes. The cache percentage is the share of cumulative input served from cache. Repeated history can make that total large. For example, Glass Wing sent 182,103,778 input tokens across requests, of which 181,585,593 were cached.
- **Output** already includes reasoning. A dash means the audit had no separate count. Model totals cover the debriefs, including both interviews for Opus 4.8. The first debrief for each 3.33 flight returned zero cached input tokens. A follow-up on the third flight reused most of the input. A cache miss alone does not mean the client shortened the conversation.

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
