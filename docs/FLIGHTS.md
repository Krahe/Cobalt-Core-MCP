# Flight records and token use

[Windows setup](WINDOWS.md) · [Pilot guide](PILOT.md) · [Checks and known limits](TESTING.md) · [Flight data (CSV)](flights.csv)

## Flights on 3.50

Three flights used Normal, High reasoning and Standard + Assist in a Windows VM with Game VM Relay 0.1.22. We used OpenRouter with Anthropic on December 24, 2026. Prices are actual USD charges for these games. The last column includes both interviews. The games used different seeds, crews and context limits.

| Flight | Model | Ship | Crew | Result | Turns | Peak input | Cached | Play | Total |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 19 | Claude Opus 4.5 | Artemis | Dizzy, Riggs, Drake | Loss | 25 | 88,120 | 98.46% | $4.16 | $4.29 |
| 20 | Claude Opus 4.5 | Gemini | Dizzy, Isaac, Drake | Loss | 116 | 120,549 | 97.42% | $28.46 | $28.59 |
| 21 | Claude Opus 5 | Ares | Dizzy, Peri, Max | Loss | 37 | 233,807 | 99.15% | $16.76 | $17.06 |

Flights 19 and 20 used a 200,000-token window with [guarded map handoffs](../src/cobalt/ZONE-HANDOFF.md). The short Artemis flight needed no handoff. On Gemini, the pilot wrote four letters. The largest letter request used 120,549 input tokens. Each first request after a handoff used 4,960 to 5,279 input tokens, including the current board. The four letters cost $3.02 combined and are included in play and the CSV gameplay request count.

For flight 21, Claude Opus 5 chose Ares after inspecting all five ships. It kept the full history in a 1,000,000-token window with no handoffs. It defeated the first boss in six turns and lost in the Sapphire Cluster with the opponent on one hull. The longest request, including the interviews, used 233,807 input tokens. The [release checks](TESTING.md#windows-release-350) describe the fresh installation, unlocks, input recovery and live Admin Deploy result.

## Flights on 3.42

### Four difficulties with GPT-6.1 Sol

Sol won one unseeded game at each difficulty, returning to the same campaign in a fresh conversation each time. Dizzy and Riggs flew all four games. The table shows the third crewmate. We used High reasoning, Standard text and Assist over the game-only relay. The model kept full history in a 1,050,000-token window.

| Flight | Bridge | Difficulty | Ship | Third crew | Turns | Hull damage | Peak input | Cached | Play | With interviews |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 14 | 3.39 | Normal | Artemis | Isaac | 58 | 7 | 219,150 | 99.47% | $2.41 | $2.45 |
| 15 | 3.40 | Hard | Artemis | Drake | 76 | 42 | 279,267 | 99.58% | $3.97 | $4.05 |
| 16 | 3.41 | Harder | Ares | Peri | 95 | 4 | 371,062 | 99.68% | $9.03 | $9.12 |
| 17 | 3.42 | Hardest | Ares | Isaac | 108 | 6 | 369,665 | 99.71% | $9.77 | $9.87 |

These were OpenRouter charges on OpenAI Flex in December 2026. All four games and eight interview responses cost $25.49 combined. Each peak and cache share includes the interviews. Even a high cache hit rate leaves repeated history to pay for. For a request-by-request average across each game, see the [CSV](flights.csv). The seeds, builds, crews, ship and encounters varied. Four wins do not establish a win rate or measure the effect of difficulty alone.

On Hardest, Sol turned moves into attacks with Strafe. Two right moves ended the fight, dealing one damage through armor and three against a weak part. After the win, a new connection verified the four results and all five saved pictures.

### From an empty slot to a first win

Flight 18 used a fresh Codex conversation on a new Normal save. The pilot used Standard with Assist, played Artemis with Dizzy, Riggs and Peri, and won in 48 combat turns with 12 hull damage. The game clock showed 33:52. The pilot saw 24 tutorial prompts, watched a memory and unlocked Isaac.

The ten default tools returned 13 images and an estimated 148,257 text tokens in 413 calls. The median text reply across 225 combat observations was 433 tokens. The local adapter passed the latest frame token on each input. This flight used no OpenRouter credit. We have no comparable API bill or model-level usage figures for it, so those cells are blank in the CSV.

Both 3.42 games used fresh installations in the same Windows VM. No operator made game decisions. The [test notes](TESTING.md#windows-release-342) describe refusals, transitions and the limits of those checks.

## Flights on 3.39

The earlier Opus and Neon comparison used Artemis on Normal with Dizzy, Riggs and Isaac. Both used High reasoning effort, Standard text and Assist. They played different seeds with separate campaign histories. One flight per model gives us two examples of game length and cost. It cannot establish a ranking or isolate the effect of a feature.

| Flight | Model | Result | Combat turns | Hull damage | Game calls | Journal calls | Images |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 12 | Claude Opus 4.6 | Loss | 69 | 26 | 378 | 1 | 9 |
| 13 | Gemini 4 Neon | Win | 65 | 2 | 482 | 3 | 6 |

The rig showed an aim readout in all 293 combat replies on flight 12 and all 325 on flight 13. Neither flight needed a context summary, relay reconnect or operator intervention.

### Gameplay cost per call

The charges for flights 12 and 13 came from OpenRouter on December 20, 2026 UTC. The Opus run used Anthropic and the Neon run used Google AI Studio Flex. One Neon debrief had a cold cache and its follow-up took an extra response to finish. All interview charges are included in the totals.

For a whole game, budget from **Play**. For a shorter session, the two averages below use the same gameplay spend. **Per request** divides by the number of gameplay model requests. **Per game call** divides by the number of game tool calls alone. These are observed averages. The provider charges for model usage, and individual requests cost different amounts.

| Flight | Model requests during play | Play | Per request | Per game call | Total including follow-up |
| --- | ---: | ---: | ---: | ---: | ---: |
| 12 | 379 | $34.95 | $0.092222 | $0.092466 | $35.31 |
| 13 | 485 | $9.45 | $0.019481 | $0.019602 | $10.15 |

The next table covers **play alone**. The [CSV](flights.csv) gives the corresponding whole-flight model totals. Across flights 12 and 13, 864 gameplay requests cost $44.40. Debriefs and follow-ups brought the combined cost to $45.45. We summed the charges before rounding.

| Flight | MCP text estimate | Median combat reply | Peak input | Uncached input | Cached input | Share cached | Output | Of which reasoning |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 12 | 154,165 | 403 | 318,795 | 322,779 | 60,346,029 | 99.47% | 124,799 | 88,262 |
| 13 | 230,835 | 524 | 386,363 | 1,273,522 | 91,374,153 | 98.63% | 104,030 | 83,955 |

## Flights 5 through 11

The flight numbers identify records across two campaigns. Gemini 4 Neon flew flights 1–8 and 13. Claude Opus 4.6 flew flights 9–12. The pilots used Standard text. Assist was on except for flight 11. During flight 10 the relay disconnected twice. The operator reconnected and verified the board each time before the pilot resumed with Assist. Later versions changed how the guest handles an idle connection. Build, difficulty, crew, effort, seed and available unlocks varied.

| Flight | Build | Difficulty | Ship | Crew | Effort | Result | Turns | Hull damage |
| --- | --- | --- | --- | --- | --- | --- | ---: | ---: |
| 5 | 3.33 | Harder | Artemis | Dizzy, Riggs, Peri | High | Win | 85 | 20 |
| 6 | 3.34 | Hardest | Artemis | Dizzy, Riggs, Peri | High | Win | 81 | 16 |
| 7 | 3.34 | Normal | Ares | Isaac, Drake, Max | High | Win | 109 | 16 |
| 8 | 3.35 | Normal | Jupiter | Dizzy, Peri, Isaac | High | Win | 72 | 5 |
| 9 | 3.36 | Normal | Artemis | Dizzy, Riggs, Peri | High | Win | 58 | 33 |
| 10 | 3.37 | Normal | Artemis | Dizzy, Riggs, Peri | Medium | Loss | 105 | 66 |
| 11 | 3.38 | Normal | Artemis | Dizzy, Riggs, Isaac | Medium | Loss | 61 | 32 |

| Flight | Game calls | Journal calls | Play | Per request | Total | Peak input during play | Play input cached | Play reasoning tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 647 | 2 | $16.86 | $0.025984 | $17.71 | 535,142 | 99.04% | 153,939 |
| 6 | 577 | 2 | $13.99 | $0.024159 | $14.78 | 478,855 | 98.93% | 148,423 |
| 7 | 653 | 5 | $18.64 | $0.028325 | $19.59 | 595,775 | 99.11% | 173,002 |
| 8 | 537 | 2 | $12.89 | $0.023917 | $13.67 | 472,380 | 98.92% | 129,872 |
| 9 | 455 | 3 | $45.83 | $0.100074 | $46.25 | 365,276 | 99.54% | 82,206 |
| 10 | 569 | 5 | $69.24 | $0.120628 | $69.72 | 448,877 | 99.49% | 87,892 |
| 11 | 340 | 1 | $24.64 | $0.072265 | $24.94 | 255,442 | 99.38% | 52,587 |

Across flights 5–13, 4,638 game calls and 24 journal calls accounted for 4,662 gameplay model requests. Play cost **$246.50** in total. Debriefs, follow-ups and separately metered setup brought the total to **$252.12**. Setup cost $0.0008613 on flight 10 and $0.0009504 on flight 11. All dollar figures are in USD.

## Four flights on 3.33

These were the first four games in the campaign. The [later Harder run](#flights-5-through-11) also used 3.33.

Gemini 4 Neon flew Artemis in a Windows VM with Standard text and Assist enabled. Each flight began in a new conversation with the same save and [pilot journal](PILOT-REFERENCE.md#three-journal-tools). We increased both game difficulty and reasoning effort on the last flight. The crew, seed and run length also varied, so these observations can’t isolate the effect of any one change.

| Flight | Difficulty | Reasoning | Crew | Result | Combat turns | Hull damage | Game calls | Journal calls |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| 1 | Normal | Medium | Dizzy, Riggs, Peri | Win | 74 | 13 | 566 | 0 |
| 2 | Normal | Medium | Dizzy, Riggs, Isaac | Win | 82 | 4 | 529 | 1 |
| 3 | Normal | Medium | Dizzy, Riggs, Drake | Win | 53 | 0 | 426 | 2 |
| 4 | Hard | High | Dizzy, Peri, Max | Win | 79 | 8 | 530 | 3 |

The pilot consulted earlier results on all three return visits. Flight 3 saved a victory picture. Flight 4 opened that picture and later saved a new one. The CSV counts 2,057 pilot calls across the campaign, including six journal calls. This shows that records carried over. It can’t establish whether the journal improved play.

### API costs in USD

We used Google AI Studio Flex through OpenRouter on December 18, 2026 UTC. **For a gameplay budget, use the “Play alone” column.** We also asked for a debrief and a separate follow-up after each game.

| Flight | Difficulty / reasoning | Play alone | Debrief | Follow-up | Total |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | Normal / Medium | $10.81 | $0.57 | $0.57 | $11.94 |
| 2 | Normal / Medium | $10.77 | $0.61 | $0.61 | $11.98 |
| 3 | Normal / Medium | $6.89 | $0.46 | $0.04 | $7.39 |
| 4 | Hard / High | $11.63 | $0.63 | $0.04 | $12.30 |
| **All four** | | **$40.10** | **$2.26** | **$1.25** | **$43.61** |

Normal / Medium averaged **$9.49 for play** and **$10.44 including interviews**. The Hard / High row is a single observation. We calculated totals before rounding, so displayed components can differ by a cent. The [CSV](flights.csv) includes unrounded charges for play, both interviews combined and the whole run. Blank cost fields mean unknown.

The meter includes text and image input, repeated conversation history, and model output including reasoning. During play, 98.53% of input came from cache. The provider still charged for cached input. A client with fewer cache hits, a longer game or a different rate can cost substantially more. The figures exclude the game, hardware and any subscription fees.

### Token use on 3.33

| Flight | MCP text estimate | Median combat reply | Peak input | Uncached input | Input cached | Output | Of which reasoning |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 242,163 | 429 | 378,893 | 2,572,320 | 97.52% | 81,251 | 56,948 |
| 2 | 241,600 | 481 | 405,621 | 2,259,925 | 97.91% | 104,114 | 81,410 |
| 3 | 185,490 | 485 | 304,393 | 1,416,665 | 97.85% | 66,086 | 47,110 |
| 4 | 221,020 | 443 | 419,640 | 1,816,706 | 98.46% | 133,637 | 110,117 |

For flights 1–4, the model totals in this table and the CSV include both interviews per flight. Together the four flights used **8,065,616 uncached input tokens** and **385,088 output tokens**. Play alone used 5,776,129 uncached input tokens and 376,913 output tokens. [How to read the counts](#how-to-read-the-counts) explains why repeated input can be much larger than a single context window.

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

In 3.39, the largest gameplay input was 318,795 tokens for Opus and 386,363 for Neon. Including interviews, the peaks rose to 319,835 and 392,172. Each pilot kept a full conversation within a one-million-token window. These figures describe those games and include client and tool overhead.

The [first four 3.33 flights](#four-flights-on-333) peaked between **304,393 and 419,640 input tokens** each and kept their full histories. If you use a 200,000-token window, those same inputs would have reached 75% of the window on requests 240, 194, 213 and 171, respectively. That’s an illustration of when to plan a handoff. The client decides when to summarize.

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

**What does the reading mode change?** Accessible repeats hand details. Ashwing’s median combat reply was 770 tokens. Glass Wing’s was 431 in Standard. The encounters and decks also differed. Try [Compact](PILOT-REFERENCE.md#choose-the-right-view) if the pilot can refer back to earlier replies.

### How to read the counts

- **MCP text** estimates saved tool reply text with the `o200k_base` tokenizer. It includes journal replies for the numbered campaign flights and excludes images, client formatting, prompts and model output. **Median combat reply** uses the same tokenizer. The first four 3.33 medians cover 378, 381, 277 and 354 combat replies respectively. Flight 5 has a median but no recorded sample count.
- **Pilot tool calls** include the pilot’s game calls and journal calls. Game calls include observations, menu actions and failed attempts. Operator setup and recovery calls are excluded. On flights 1–17 the gameplay request count matched the pilot tool call count. The two [cost averages](#gameplay-cost-per-call) use unrounded gameplay charges and report six decimal places.
- **Peak input** measures one request. **Uncached input** sums all requests, including cache writes. The cache percentage is the share of cumulative input served from cache. Repeated history can make that total large. For example, Glass Wing sent 182,103,778 input tokens across requests, of which 181,585,593 were cached.
- **Output** already includes reasoning. The CSV’s model totals include metered setup, gameplay, debriefs and follow-ups where recorded. Blank cells and dashes indicate no separate figure. The first debrief for each of flights 1–4 returned zero cached input tokens. The follow-ups on flights 3 and 4 reused most of the input. A cache miss alone does not mean the client shortened the conversation.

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
