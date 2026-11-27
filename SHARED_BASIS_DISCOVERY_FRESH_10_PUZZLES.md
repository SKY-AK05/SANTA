# Shared Representation Discovery — Fresh 10 Practice Puzzles

**Study date:** 27 November 2026  
**Input:** `practice_puzzles.csv` (200 rows)  
**Input SHA-256:** `a87e4e0ad263f31af1a9e51459117212b03404339c5940be3aa6afd1596ff6d9`  
**Scope:** 10 hard practice puzzles, none from the earlier selected watchlist

## 1. Executive summary

This experiment tests a single shared arithmetic basis per puzzle. Each target is decomposed as

\[ T_i = Q_i B + R_i, \qquad Q_i = \lfloor T_i/B \rfloor, \qquad 0 \le R_i < B. \]

We searched a restricted family of low-cost bases and measured the complete construction cost, not just quotient/remainder bit lengths. For the selected basis in each puzzle, the candidate programs were constructed and replayed instruction by instruction.

| Aggregate over 10 puzzles | Reference binary baseline | Shared-basis candidate | Difference |
|---|---:|---:|---:|
| Cost excluding the common `1` setup | 16,375 | 15,266 | **-1,109** |
| Actual replayed program instructions, including one `1` setup per puzzle | 16,385 | 15,276 | **-1,109** |

**Net reduction against this reference baseline: 6.77%.** The reduction is real for the constructed programs, but it is not a proof of global optimality and it is not an official Kaggle sample-submission comparison.

### Cost decomposition

| Component | Instructions |
|---|---:|
| `C_basis` | 73
| `C_residuals` (quotients and non-zero remainders) | 14,605
| `C_assembly` | 588
| **`C_total`** | **15,266**

Across the 303 target rows, 63 distinct quotient/remainder component values were reused across multiple targets, producing 98 additional uses without rebuilding those components. Eighteen targets had zero remainder and therefore needed only the multiplication step during assembly.

## 2. Puzzle selection

The 10 prior watchlist IDs were excluded: `practice_0191`, `practice_0122`, `practice_0034`, `practice_0037`, `practice_0199`, `practice_0046`, `practice_0055`, `practice_0100`, `practice_0195`, and `practice_0054`.

The new sample was selected from the remaining **hard** puzzles using a family-stratified random draw: 2 independent, 2 multiplicative, 3 shared, and 3 mixed. The sample is intentionally varied across starting-value counts and target magnitudes; it is not presented as a difficulty ranking.

| Family | Selected puzzles |
|---|---|
| Independent | `practice_0013`, `practice_0181` |
| Multiplicative | `practice_0030`, `practice_0066` |
| Shared | `practice_0083`, `practice_0084`, `practice_0090` |
| Mixed | `practice_0095`, `practice_0160`, `practice_0167` |

## 3. Rules and arithmetic model

The calculator accepts `+`, `-`, `*`, and exact `/`; an instruction reads two source registers and writes one destination register. Values must remain positive integers at or below the puzzle value limit. A target only has to appear in a register once, so its register may be overwritten later. The public rule walkthrough also documents the 48-register, 4,096-instruction, and 128-KiB program limits. See the [competition page](https://www.kaggle.com/competitions/santa-2026/data?select=practice_puzzles.csv) and the [Elf Calculator instruction/rule overview](https://malcolmlow.com/2026/11/21/kaggle-santa-2026-elf-calculator-introduction/).

All starting values in these 10 rows are positive. We create `1` once per puzzle with an exact division of a starting value by itself. This one setup instruction is included in the actual replayed program counts, but excluded from both sides of the cost comparison because both constructions require it.

## 4. Cost model

### 4.1 Reference baseline: independent binary construction

For an integer `n > 1`, the binary addition sequence builds `n` from `1` by reading its binary digits from left to right: double the current value for each next bit and add `1` when that bit is `1`. Its instruction cost is

\[ C_{\mathrm{bin}}(n) = (\operatorname{bitlength}(n)-1) + (\operatorname{popcount}(n)-1). \]

For a target that is already a starting value, the cost is zero. Otherwise the reference baseline for a puzzle is

\[ C_{\mathrm{baseline}} = \sum_i C_{\mathrm{bin}}(T_i). \]

This is the same independent binary-synthesis metric that produced the previous watchlist values (for example, 2,418 for `practice_0191`); the formula was checked against all 10 previous watchlist baseline totals and reproduced them exactly. It is a **constructive reference program**, not an optimality bound and not an official sample-submission program.

### 4.2 Candidate basis family and basis cost

For each puzzle, we searched every numeric basis below the smallest target from these simple power families:

| Basis family | Construction from `1` | Cost |
|---|---|---:|
| `2^k` | `k` repeated doublings | `k` |
| `3^m` | Build `2`, then `3`; multiply by `3` `m-1` times | `m+1` |
| `5^m` | Build `2`, `3`, `5`; multiply by `5` `m-1` times | `m+2` |
| `6^m` | Build `2`, `3`, `6`; multiply by `6` `m-1` times | `m+2` |
| `10^m` | Build `2`, `3`, `5`, `10`; multiply by `10` `m-1` times | `m+3` |
| `12^m` | Build `2`, `3`, `4`, `12`; multiply by `12` `m-1` times | `m+3` |

Bases are constrained to `B < min(T)` so every quotient is positive. Duplicate numeric bases arising from different families are counted once, using the cheapest listed construction. A total of **840 distinct candidate bases** were evaluated across the 10 puzzles. The chosen basis is the minimum-cost candidate within this restricted family only.

### 4.3 Quotient and remainder construction cost

For each target, calculate `Q = T // B` and `R = T % B`. `C_residuals` includes construction of both `Q` and every non-zero `R`, using the same binary-addition cost formula. Values that are already starting values, `1`, or the selected basis are free to reference. If the same completed quotient/remainder value appears in more than one target row, it is built once and retained until its last use. If `Q = R` in one target row, only one component register is needed.

No shared internal binary-prefix DAG is credited between two *different* quotient/remainder values. This keeps the cost model aligned with the reference binary construction and makes the reported basis program a conservative, explicit construction rather than an estimate that assumes hidden prefix reuse.

### 4.4 Assembly cost

For each target:

- If `R > 0`: one multiplication `P = Q * B`, then one addition `T = P + R` (2 instructions).
- If `R = 0`: one multiplication `T = Q * B` (1 instruction).

Thus:

\[ C_{\mathrm{total}} = C_{\mathrm{basis}} + C_{\mathrm{residuals}} + C_{\mathrm{assembly}}. \]

## 5. Results for all 10 puzzles

The costs below exclude the single common `seed / seed = 1` setup instruction. The last column shows the maximum number of register slots actually touched by the replayed candidate program; every puzzle provides 48.

| Puzzle | Family | Targets | Basis `B` | `C_basis` | `C_residuals` | `C_assembly` | `C_total` | Baseline | Saved | Saved % | Max regs used |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `practice_0013` | independent | 31 | `3^22 = 31,381,059,609` | 23 | 1585 | 62 | **1670** | 1774 | **104** | 5.86% | 11 |
| `practice_0030` | multiplicative | 31 | `6^2 = 36` | 4 | 929 | 61 | **994** | 1097 | **103** | 9.39% | 15 |
| `practice_0066` | multiplicative | 30 | `12^2 = 144` | 5 | 679 | 60 | **744** | 856 | **112** | 13.08% | 13 |
| `practice_0083` | shared | 31 | `12^2 = 144` | 5 | 1279 | 60 | **1344** | 1433 | **89** | 6.21% | 11 |
| `practice_0084` | shared | 29 | `2^16 = 65,536` | 16 | 1530 | 58 | **1604** | 1820 | **216** | 11.87% | 9 |
| `practice_0090` | shared | 30 | `3^3 = 27` | 4 | 1158 | 56 | **1218** | 1344 | **126** | 9.38% | 13 |
| `practice_0095` | mixed | 31 | `5^2 = 25` | 4 | 1872 | 59 | **1935** | 2050 | **115** | 5.61% | 16 |
| `practice_0160` | mixed | 28 | `12^1 = 12` | 4 | 1285 | 50 | **1339** | 1424 | **85** | 5.97% | 12 |
| `practice_0167` | mixed | 31 | `2^4 = 16` | 4 | 2196 | 61 | **2261** | 2343 | **82** | 3.50% | 14 |
| `practice_0181` | independent | 31 | `2^4 = 16` | 4 | 2092 | 61 | **2157** | 2234 | **77** | 3.45% | 13 |

### Constraint and replay audit

| Puzzle | Value limit | Largest replayed intermediate | Remaining headroom | Candidate steps (including setup) | Program JSON bytes |
|---|---:|---:|---:|---:|---:|
| `practice_0013` | 2,020,833,877,832 | 987,993,130,817 | 1,032,840,747,015 | 1,671 | 20,167 |
| `practice_0030` | 52,492,932,699,988 | 34,256,401,454,979 | 18,236,531,245,009 | 995 | 12,038 |
| `practice_0066` | 45,255,755,136 | 21,267,310,080 | 23,988,445,056 | 745 | 9,074 |
| `practice_0083` | 22,057,268,250,990 | 6,317,639,236,788 | 15,739,629,014,202 | 1,345 | 16,234 |
| `practice_0084` | 562,683,838,958,354,168 | 148,434,244,045,523,910 | 414,249,594,912,830,258 | 1,605 | 19,261 |
| `practice_0090` | 77,185,029,573,706 | 74,301,367,537,152 | 2,883,662,036,554 | 1,219 | 14,698 |
| `practice_0095` | 118,173,854,606,756,166 | 39,205,096,124,218,430 | 78,968,758,482,537,736 | 1,936 | 23,344 |
| `practice_0160` | 452,482,963,604,826 | 141,921,179,990,038 | 310,561,783,614,788 | 1,340 | 16,097 |
| `practice_0167` | 862,884,105,673,086,448 | 829,936,280,938,409,243 | 32,947,824,734,677,205 | 2,262 | 27,200 |
| `practice_0181` | 2,375,192,092,892,026 | 944,951,224,682,090 | 1,430,240,868,209,936 | 2,158 | 25,940 |

**Replay outcome:** 10/10 candidate programs and 10/10 binary reference programs passed local exact-arithmetic replay. Every target was observed at least once. Every operation result was a positive integer within the puzzle limit; division was exact; all register indices were within 0–47; candidate programs were below 4,096 instructions and 128 KiB. The largest candidate register footprint was 16 of 48 slots.

## 6. Full target-by-target decompositions

Each row below is the exact integer identity `T = Q × B + R` for the selected basis. This is the complete decomposition table for all 303 targets in this sample.

### practice_0013 — basis `3^22` = `31381059609`

Seeds: `[252, 328, 1230, 1466, 1578]`  
Targets: **31**  
Cost: basis **23** + quotient/remainder **1585** + assembly **62** = **1670**  
Reference baseline: **1774**; saved **104** (5.86%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `159619723056` | `5` | `2714425011` |
| 2 | `181573781924` | `5` | `24668483879` |
| 3 | `222250194736` | `7` | `2582777473` |
| 4 | `231905048317` | `7` | `12237631054` |
| 5 | `250879158693` | `7` | `31211741430` |
| 6 | `255524761237` | `8` | `4476284365` |
| 7 | `282967034343` | `9` | `537497862` |
| 8 | `283056253923` | `9` | `626717442` |
| 9 | `283744232868` | `9` | `1314696387` |
| 10 | `302754703671` | `9` | `20325167190` |
| 11 | `314400842820` | `10` | `590246730` |
| 12 | `340127477416` | `10` | `26316881326` |
| 13 | `342168862546` | `10` | `28358266456` |
| 14 | `355045686357` | `11` | `9854030658` |
| 15 | `481727761415` | `15` | `11011867280` |
| 16 | `556929041413` | `17` | `23451028060` |
| 17 | `588230216071` | `18` | `23371143109` |
| 18 | `598097285693` | `19` | `1857153122` |
| 19 | `603406574450` | `19` | `7166441879` |
| 20 | `604222467857` | `19` | `7982335286` |
| 21 | `647875292453` | `20` | `20254100273` |
| 22 | `681195459362` | `21` | `22193207573` |
| 23 | `726486402994` | `23` | `4722031987` |
| 24 | `731158962823` | `23` | `9394591816` |
| 25 | `745520680642` | `23` | `23756309635` |
| 26 | `795385632250` | `25` | `10859142025` |
| 27 | `887265194644` | `28` | `8595525592` |
| 28 | `905596747371` | `28` | `26927078319` |
| 29 | `925776159949` | `29` | `15725431288` |
| 30 | `932779113462` | `29` | `22728384801` |
| 31 | `987993130817` | `31` | `15180282938` |

### practice_0030 — basis `6^2` = `36`

Seeds: `[5, 10, 17, 22]`  
Targets: **31**  
Cost: basis **4** + quotient/remainder **929** + assembly **61** = **994**  
Reference baseline: **1097**; saved **103** (9.39%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `13560` | `376` | `24` |
| 2 | `19388` | `538` | `20` |
| 3 | `25894` | `719` | `10` |
| 4 | `40069` | `1113` | `1` |
| 5 | `48651` | `1351` | `15` |
| 6 | `90490` | `2513` | `22` |
| 7 | `163063` | `4529` | `19` |
| 8 | `166948` | `4637` | `16` |
| 9 | `249770` | `6938` | `2` |
| 10 | `263351` | `7315` | `11` |
| 11 | `474810` | `13189` | `6` |
| 12 | `582038` | `16167` | `26` |
| 13 | `601206` | `16700` | `6` |
| 14 | `826328` | `22953` | `20` |
| 15 | `971096` | `26974` | `32` |
| 16 | `1009675` | `28046` | `19` |
| 17 | `3401800` | `94494` | `16` |
| 18 | `4560822` | `126689` | `18` |
| 19 | `9315451` | `258762` | `19` |
| 20 | `10601096` | `294474` | `32` |
| 21 | `17811390` | `494760` | `30` |
| 22 | `37404342` | `1039009` | `18` |
| 23 | `142762565` | `3965626` | `29` |
| 24 | `7664824885` | `212911802` | `13` |
| 25 | `41699558402` | `1158321066` | `26` |
| 26 | `57177776064` | `1588271557` | `12` |
| 27 | `111538104228` | `3098280673` | `0` |
| 28 | `187589986574` | `5210832960` | `14` |
| 29 | `360491363808` | `10013648994` | `24` |
| 30 | `20478626876792` | `568850746577` | `20` |
| 31 | `34256401454979` | `951566707082` | `27` |

### practice_0066 — basis `12^2` = `144`

Seeds: `[16, 28, 30]`  
Targets: **30**  
Cost: basis **5** + quotient/remainder **679** + assembly **60** = **744**  
Reference baseline: **856**; saved **112** (13.08%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `2684` | `18` | `92` |
| 2 | `3065` | `21` | `41` |
| 3 | `4313` | `29` | `137` |
| 4 | `6003` | `41` | `99` |
| 5 | `6428` | `44` | `92` |
| 6 | `11325` | `78` | `93` |
| 7 | `11381` | `79` | `5` |
| 8 | `11395` | `79` | `19` |
| 9 | `13281` | `92` | `33` |
| 10 | `18902` | `131` | `38` |
| 11 | `23039` | `159` | `143` |
| 12 | `36986` | `256` | `122` |
| 13 | `65269` | `453` | `37` |
| 14 | `65325` | `453` | `93` |
| 15 | `239139` | `1660` | `99` |
| 16 | `242972` | `1687` | `44` |
| 17 | `613980` | `4263` | `108` |
| 18 | `1164473` | `8086` | `89` |
| 19 | `1578254` | `10960` | `14` |
| 20 | `2612264` | `18140` | `104` |
| 21 | `3431298` | `23828` | `66` |
| 22 | `5799705` | `40275` | `105` |
| 23 | `13856760` | `96227` | `72` |
| 24 | `25900248` | `179862` | `120` |
| 25 | `118359468` | `821940` | `108` |
| 26 | `186709463` | `1296593` | `71` |
| 27 | `947177012` | `6577618` | `20` |
| 28 | `6329484240` | `43954751` | `96` |
| 29 | `20608902396` | `143117377` | `108` |
| 30 | `21267310080` | `147689653` | `48` |

### practice_0083 — basis `12^2` = `144`

Seeds: `[11, 15, 25, 26]`  
Targets: **31**  
Cost: basis **5** + quotient/remainder **1279** + assembly **60** = **1344**  
Reference baseline: **1433**; saved **89** (6.21%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `56934058` | `395375` | `58` |
| 2 | `59257670` | `411511` | `86` |
| 3 | `59258437` | `411516` | `133` |
| 4 | `59258614` | `411518` | `22` |
| 5 | `59258679` | `411518` | `87` |
| 6 | `59613137` | `413980` | `17` |
| 7 | `296288645` | `2057560` | `5` |
| 8 | `476904972` | `3311840` | `12` |
| 9 | `834580894` | `5795700` | `94` |
| 10 | `894197087` | `6209701` | `143` |
| 11 | `1125915117` | `7818854` | `141` |
| 12 | `1366417536` | `9489010` | `96` |
| 13 | `1489140675` | `10341254` | `99` |
| 14 | `1718501513` | `11934038` | `41` |
| 15 | `1737319621` | `12064719` | `85` |
| 16 | `2562032610` | `17791893` | `18` |
| 17 | `3437000888` | `23868061` | `104` |
| 18 | `4782460922` | `33211534` | `26` |
| 19 | `5441066868` | `37785186` | `84` |
| 20 | `6438223008` | `44709882` | `0` |
| 21 | `7321561403` | `50844176` | `59` |
| 22 | `10666558692` | `74073324` | `36` |
| 23 | `11319105340` | `78604898` | `28` |
| 24 | `29273782356` | `203290155` | `36` |
| 25 | `56394056928` | `391625395` | `48` |
| 26 | `58572039370` | `406750273` | `58` |
| 27 | `159998252400` | `1111098975` | `0` |
| 28 | `219968187152` | `1527556855` | `32` |
| 29 | `422955404798` | `2937190311` | `14` |
| 30 | `5549246913193` | `38536436897` | `25` |
| 31 | `6317639236788` | `43872494699` | `132` |

### practice_0084 — basis `2^16` = `65536`

Seeds: `[2, 6, 19]`  
Targets: **29**  
Cost: basis **16** + quotient/remainder **1530** + assembly **58** = **1604**  
Reference baseline: **1820**; saved **216** (11.87%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `214939802708` | `3279721` | `7252` |
| 2 | `362866681620` | `5536906` | `10004` |
| 3 | `431049286850` | `6577290` | `9410` |
| 4 | `431049294073` | `6577290` | `16633` |
| 5 | `612600505455` | `9347541` | `58479` |
| 6 | `727708074196` | `11103944` | `212` |
| 7 | `727708077832` | `11103944` | `3848` |
| 8 | `727708081473` | `11103944` | `7489` |
| 9 | `727708082464` | `11103944` | `8480` |
| 10 | `864444353680` | `13190374` | `3216` |
| 11 | `1719518363641` | `26237767` | `65529` |
| 12 | `1728888718104` | `26380748` | `17176` |
| 13 | `1728888718242` | `26380748` | `17314` |
| 14 | `2183124246762` | `33311832` | `24810` |
| 15 | `2450402021180` | `37390167` | `36668` |
| 16 | `3009157136398` | `45916094` | `14` |
| 17 | `5080133510984` | `77516685` | `42824` |
| 18 | `10187913140195` | `155455217` | `38883` |
| 19 | `12069380233788` | `184164127` | `6716` |
| 20 | `12102221040367` | `184665238` | `2799` |
| 21 | `13098745465923` | `199870994` | `3139` |
| 22 | `20690366117632` | `315709932` | `14080` |
| 23 | `97417140457786` | `1486467597` | `20794` |
| 24 | `386090147331468` | `5891268117` | `15756` |
| 25 | `1317151627202772` | `20098138842` | `53460` |
| 26 | `3114047757028333` | `47516597855` | `3053` |
| 27 | `23708729234345404` | `361766498326` | `52668` |
| 28 | `24331870552229856` | `371274880252` | `34784` |
| 29 | `148434244045523910` | `2264926819542` | `19398` |

### practice_0090 — basis `3^3` = `27`

Seeds: `[2, 6, 12, 18, 23]`  
Targets: **30**  
Cost: basis **4** + quotient/remainder **1158** + assembly **56** = **1218**  
Reference baseline: **1344**; saved **126** (9.38%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `7354870` | `272402` | `16` |
| 2 | `7356109` | `272448` | `13` |
| 3 | `7356639` | `272468` | `3` |
| 4 | `29429456` | `1089979` | `23` |
| 5 | `31882218` | `1180822` | `24` |
| 6 | `36327643` | `1345468` | `7` |
| 7 | `46198455` | `1711053` | `24` |
| 8 | `85497303` | `3166566` | `21` |
| 9 | `120020565` | `4445206` | `3` |
| 10 | `127529666` | `4723320` | `26` |
| 11 | `184787694` | `6843988` | `18` |
| 12 | `765193080` | `28340484` | `12` |
| 13 | `797056334` | `29520604` | `26` |
| 14 | `1029031872` | `38112291` | `15` |
| 15 | `1185359685` | `43902210` | `15` |
| 16 | `1221365100` | `45235744` | `12` |
| 17 | `1594112236` | `59041193` | `25` |
| 18 | `4102769640` | `151954431` | `3` |
| 19 | `7858989864` | `291073698` | `18` |
| 20 | `10562547750` | `391205472` | `6` |
| 21 | `12042637956` | `446023628` | `0` |
| 22 | `13039662744` | `482950472` | `0` |
| 23 | `15643072506` | `579373055` | `21` |
| 24 | `22767607455` | `843244720` | `15` |
| 25 | `69033827181` | `2556808414` | `3` |
| 26 | `70188509647` | `2599574431` | `10` |
| 27 | `78047654960` | `2890653887` | `11` |
| 28 | `1117633797504` | `41393844352` | `0` |
| 29 | `1389567390625` | `51465458912` | `1` |
| 30 | `74301367537152` | `2751902501376` | `0` |

### practice_0095 — basis `5^2` = `25`

Seeds: `[4, 5, 25, 32, 34]`  
Targets: **31**  
Cost: basis **4** + quotient/remainder **1872** + assembly **59** = **1935**  
Reference baseline: **2050**; saved **115** (5.61%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `833101208` | `33324048` | `8` |
| 2 | `1709824812` | `68392992` | `12` |
| 3 | `41091919346` | `1643676773` | `21` |
| 4 | `61312311585` | `2452492463` | `10` |
| 5 | `151651987869` | `6066079514` | `19` |
| 6 | `173480876446` | `6939235057` | `21` |
| 7 | `609094043505` | `24363761740` | `5` |
| 8 | `2540956261616` | `101638250464` | `16` |
| 9 | `6307569225465` | `252302769018` | `15` |
| 10 | `6939724357512` | `277588974300` | `12` |
| 11 | `11505741816520` | `460229672660` | `20` |
| 12 | `22917558730344` | `916702349213` | `19` |
| 13 | `28385557449200` | `1135422297968` | `0` |
| 14 | `104278094163290` | `4171123766531` | `15` |
| 15 | `116109530438404` | `4644381217536` | `4` |
| 16 | `125736181115100` | `5029447244604` | `0` |
| 17 | `151011995568139` | `6040479822725` | `14` |
| 18 | `173741835757158` | `6949673430286` | `8` |
| 19 | `237972529037602` | `9518901161504` | `2` |
| 20 | `316508253660553` | `12660330146422` | `3` |
| 21 | `433075401968856` | `17323016078754` | `6` |
| 22 | `454619088852979` | `18184763554119` | `4` |
| 23 | `575592072477537` | `23023682899101` | `12` |
| 24 | `630246446838825` | `25209857873553` | `0` |
| 25 | `672554083033645` | `26902163321345` | `20` |
| 26 | `709054764118648` | `28362190564745` | `23` |
| 27 | `896573468111885` | `35862938724475` | `10` |
| 28 | `922345096588018` | `36893803863520` | `18` |
| 29 | `950125181427392` | `38005007257095` | `17` |
| 30 | `964150049896773` | `38566001995870` | `23` |
| 31 | `39205096124218430` | `1568203844968737` | `5` |

### practice_0160 — basis `12^1` = `12`

Seeds: `[6, 7, 8]`  
Targets: **28**  
Cost: basis **4** + quotient/remainder **1285** + assembly **50** = **1339**  
Reference baseline: **1424**; saved **85** (5.97%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `15050316` | `1254193` | `0` |
| 2 | `15051411` | `1254284` | `3` |
| 3 | `18885089` | `1573757` | `5` |
| 4 | `56653552` | `4721129` | `4` |
| 5 | `80029880` | `6669156` | `8` |
| 6 | `640247458` | `53353954` | `10` |
| 7 | `2115120672` | `176260056` | `0` |
| 8 | `5762230632` | `480185886` | `0` |
| 9 | `16328955144` | `1360746262` | `0` |
| 10 | `16775449741` | `1397954145` | `1` |
| 11 | `83232152787` | `6936012732` | `3` |
| 12 | `134654546990` | `11221212249` | `2` |
| 13 | `238677436207` | `19889786350` | `7` |
| 14 | `324174132392` | `27014511032` | `8` |
| 15 | `325912213988` | `27159351165` | `8` |
| 16 | `366495656522` | `30541304710` | `2` |
| 17 | `415187029532` | `34598919127` | `8` |
| 18 | `428863453039` | `35738621086` | `7` |
| 19 | `466060717572` | `38838393131` | `0` |
| 20 | `487261080412` | `40605090034` | `4` |
| 21 | `631129862656` | `52594155221` | `4` |
| 22 | `634720324610` | `52893360384` | `2` |
| 23 | `720335604439` | `60027967036` | `7` |
| 24 | `758020236408` | `63168353034` | `0` |
| 25 | `862063407339` | `71838617278` | `3` |
| 26 | `909051596098` | `75754299674` | `10` |
| 27 | `1291356641836` | `107613053486` | `4` |
| 28 | `141921179990038` | `11826764999169` | `10` |

### practice_0167 — basis `2^4` = `16`

Seeds: `[17, 18]`  
Targets: **31**  
Cost: basis **4** + quotient/remainder **2196** + assembly **61** = **2261**  
Reference baseline: **2343**; saved **82** (3.50%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `205356701409` | `12834793838` | `1` |
| 2 | `788588400753` | `49286775047` | `1` |
| 3 | `964122526623` | `60257657913` | `15` |
| 4 | `2169428202904` | `135589262681` | `8` |
| 5 | `7864551946037` | `491534496627` | `5` |
| 6 | `11570283746799` | `723142734174` | `15` |
| 7 | `11807901178920` | `737993823682` | `8` |
| 8 | `26144258128653` | `1634016133040` | `13` |
| 9 | `29412290397228` | `1838268149826` | `12` |
| 10 | `65649717828399` | `4103107364274` | `15` |
| 11 | `586746358770090` | `36671647423130` | `10` |
| 12 | `653034319269344` | `40814644954334` | `0` |
| 13 | `1772047803978950` | `110752987748684` | `6` |
| 14 | `2127391315479966` | `132961957217497` | `14` |
| 15 | `2299593913677000` | `143724619604812` | `8` |
| 16 | `104939363799424248` | `6558710237464015` | `8` |
| 17 | `110342883540903522` | `6896430221306470` | `2` |
| 18 | `147522302373850478` | `9220143898365654` | `14` |
| 19 | `155876053032623367` | `9742253314538960` | `7` |
| 20 | `189727826837785091` | `11857989177361568` | `3` |
| 21 | `226381425613787180` | `14148839100861698` | `12` |
| 22 | `229812654854996769` | `14363290928437298` | `1` |
| 23 | `317798351310297671` | `19862396956893604` | `7` |
| 24 | `357870528533677178` | `22366908033354823` | `10` |
| 25 | `366250808749458822` | `22890675546841176` | `6` |
| 26 | `376647041997338629` | `23540440124833664` | `5` |
| 27 | `437071443271445863` | `27316965204465366` | `7` |
| 28 | `471563025880358711` | `29472689117522419` | `7` |
| 29 | `596586361938862383` | `37286647621178898` | `15` |
| 30 | `807851174824112213` | `50490698426507013` | `5` |
| 31 | `829936280938409243` | `51871017558650577` | `11` |

### practice_0181 — basis `2^4` = `16`

Seeds: `[253, 1036]`  
Targets: **31**  
Cost: basis **4** + quotient/remainder **2092** + assembly **61** = **2157**  
Reference baseline: **2234**; saved **77** (3.45%)

| # | Target `T` | Quotient `Q` | Remainder `R` |
|---:|---:|---:|---:|
| 1 | `168976434426031` | `10561027151626` | `15` |
| 2 | `180882684015183` | `11305167750948` | `15` |
| 3 | `187685900572100` | `11730368785756` | `4` |
| 4 | `193035964721473` | `12064747795092` | `1` |
| 5 | `210646715967013` | `13165419747938` | `5` |
| 6 | `211571345817361` | `13223209113585` | `1` |
| 7 | `304313550924739` | `19019596932796` | `3` |
| 8 | `331473947784336` | `20717121736521` | `0` |
| 9 | `389154974497619` | `24322185906101` | `3` |
| 10 | `398280235105160` | `24892514694072` | `8` |
| 11 | `411772023869177` | `25735751491823` | `9` |
| 12 | `412891216722008` | `25805701045125` | `8` |
| 13 | `447315716664415` | `27957232291525` | `15` |
| 14 | `481080769504069` | `30067548094004` | `5` |
| 15 | `558253850837932` | `34890865677370` | `12` |
| 16 | `608356226339265` | `38022264146204` | `1` |
| 17 | `629354968020019` | `39334685501251` | `3` |
| 18 | `654025300417150` | `40876581276071` | `14` |
| 19 | `663579941488831` | `41473746343051` | `15` |
| 20 | `688599686345799` | `43037480396612` | `7` |
| 21 | `726403742840221` | `45400233927513` | `13` |
| 22 | `806830395265575` | `50426899704098` | `7` |
| 23 | `817728086487864` | `51108005405491` | `8` |
| 24 | `828691257260985` | `51793203578811` | `9` |
| 25 | `838400457402484` | `52400028587655` | `4` |
| 26 | `873590453481353` | `54599403342584` | `9` |
| 27 | `874882096672526` | `54680131042032` | `14` |
| 28 | `877513852251227` | `54844615765701` | `11` |
| 29 | `925922011323929` | `57870125707745` | `9` |
| 30 | `932491728031672` | `58280733001979` | `8` |
| 31 | `944951224682090` | `59059451542630` | `10` |

## 7. Interpretation

### What this experiment supports

1. A single reusable basis can reduce the independent binary reference cost on this fresh sample. The verified reduction ranges from **3.45% to 13.08% per puzzle**, with a weighted reduction of **6.77%** across all 10.
2. The savings do not come only from small remainders. They come from the complete construction trade-off: a low-cost basis, cheaper quotient and remainder values, exact repeated-component reuse, and the assembly instructions.
3. Register pressure was modest in this experiment: at most 16 of 48 slots were touched. All intermediate values stayed within the supplied value limits.
4. The basis selected by the search is not always a power of two or ten. The best basis varied across `3^22`, `6^2`, `12^2`, `2^16`, `3^3`, `5^2`, `12`, and `16`.

### What this experiment does not prove

- It does not prove that the selected basis is globally optimal. The search considered only powers of 2, 3, 5, 6, 10, and 12 below the smallest target; arbitrary bases, products of bases, signed decompositions, and multi-basis linear combinations were not searched.
- It does not prove that 6.77% will generalize to all 200 practice puzzles or the 1,000 scored puzzles. This is a 10-puzzle, family-stratified sample.
- It does not compare against an official practice-puzzle submission because the provided `practice_puzzles.csv` contains puzzle data but no reference program for these practice IDs. The baseline here is the independently replayed binary-addition reference that matches the previous report’s baseline metric.
- It does not account for cross-component reuse of internal binary prefixes or reuse of temporary values created while building the basis. Those could lower the candidate cost further, but would require a separate shared-DAG/register-allocation experiment.
- It does not show that the proposed 3–4 delta-basis approach is viable. This is specifically a **single-basis quotient/remainder experiment**.

## 8. Research conclusion

The quotient-grid hypothesis passes an initial constructive test: for these 10 new puzzles, a one-basis `Q × B + R` representation produces valid programs and saves 1,109 instructions against the established binary reference. The result is meaningful but moderate, not a breakthrough to one instruction per target. The residual/quotient synthesis still dominates the total cost (`14,605` of `15,266` instructions).

The next experiment should test whether a **small shared dictionary of multiple bases or arithmetic components** can reduce `C_residuals` enough to produce a much larger gain. That should be evaluated with the same complete cost equation, interval-based register allocation, and exact replay—not by residual magnitude alone.

## 9. Reproducibility details

- Raw input path used: `/mnt/data/practice_puzzles.csv`.
- Input SHA-256: `a87e4e0ad263f31af1a9e51459117212b03404339c5940be3aa6afd1596ff6d9`.
- Sample IDs: ``practice_0013`, `practice_0030`, `practice_0066`, `practice_0083`, `practice_0084`, `practice_0090`, `practice_0095`, `practice_0160`, `practice_0167`, `practice_0181``.
- Candidate search: all deduplicated `2^k`, `3^m`, `5^m`, `6^m`, `10^m`, and `12^m` values strictly below the smallest target in each puzzle.
- Baseline and candidate programs were explicitly constructed, then independently replayed with integer arithmetic and per-step checks for register bounds, positive values, exact division, and the puzzle value limit.
- The setup instruction `seed / seed = 1` is included in the replayed instruction totals but excluded from `C_basis`, `C_residuals`, and `C_assembly` on both sides.

### External rules references

- [Kaggle — Santa 2026: The Elf Calculator, data page](https://www.kaggle.com/competitions/santa-2026/data?select=practice_puzzles.csv).
- [Malcolm Low — A Gentle Introduction to the Elf Calculator](https://malcolmlow.com/2026/11/21/kaggle-santa-2026-elf-calculator-introduction/): operation format, register behavior, exact division, positive-integer/value-limit rule, target overwrite behavior, and program caps.

---

*Generated from the uploaded practice dataset for research use. The analysis is a controlled constructive comparison, not a claim of optimal arithmetic programs.*