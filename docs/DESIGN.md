# QueryProof design

## Idea

**An auditor's working paper, in a bound ledger.** Pale green ledger stock, a ruled margin, and marks left by someone who checked the numbers. The header and footer are the ledger's dark green cloth cover. Notes and forms are on manila, a second, warmer paper. The one memorable thing is **the struck number**: the wrong figure crossed out in red pencil with the right one large beside it, and a rubber stamp that says whether to use it.

`prototype/queryproof-prototype.html` was the first reference for spacing, wording and behaviour. This file wins where they differ (see “What changed on 2026-12-31”).

## Don't

- No dark theme, dashboards, stat cards or grids of icon cards
- No gradients, glows, glass, emoji, sparkle icons or illustrations, except the one coin figure on the home page
- No rounded cards. Paper has square corners and thin edges, and one low shadow that shows it lies on the desk
- No “AI-powered” labels, fake numbers, fake users or controls that do nothing
- Don't reuse the red pencil as decoration. It only marks something wrong

## Colour

| Name | Hex | Use |
|---|---|---|
| Ledger | `#DBE6DD` | Page |
| Sheet | `#FAFCF8` | Working paper, inputs |
| Edge | `#A9BFB0` | Paper edges |
| Rule | `#C6D6CB` | Ruled lines |
| Margin | `#DC8F85` | Double margin line, row numbers |
| Ink | `#13213A` | Text, answer |
| Soft ink | `#4A596D` | Supporting text |
| Red pencil | `#B3261B` | Strikes, crosses, underlines |
| Tick green | `#0C5C45` | Fine, Verified |
| Amber | `#7A4700` | Check this, not checked |
| Pen blue | `#1A3F97` | Buttons, links, chart bars |
| Cloth | `#153F36` | Header, footer, the last call to action, the chosen mode |
| Manila | `#F2E6C8` | Second paper: forms, notes, examples, the drop box |
| Manila edge | `#CDB987` | Edges on manila |
| Pink wash | `#FDF1EE` | Behind a check that found a problem, never alone |
| Field edge | `#5F7D6C` | Borders of inputs, at least 3:1 on every paper |

## Type

Atkinson Hyperlegible Next for everything and Atkinson Hyperlegible Mono for SQL. It was drawn so that similar characters such as 0 and O are hard to confuse, which suits a product about reading numbers correctly. Host the files with the app. Use tabular figures.

Seven sizes (13, 15, 17, 20, 24, 28 and 34px) and three weights (400, 600, 680), set in `styles/tokens.css`. Only headlines, the answer and the stamp leave the scale. Spacing is in steps of 4px.

| Role | Size | Weight |
|---|---|---|
| Page title | 32–48px, fluid | 680 |
| Trust label (stamp) | 24px, capitals | 680 |
| Body | 17px on 1.5 lines | 400 |

## Layout

```
█ ✓ QueryProof  [Ask] Data  Definitions  Test it  History    Sample shop █

What do you want to know?              [ Ask | Choose from menus | Check my SQL ]
┌──────────────────────────────────────────────────────────────────┬───────┐
│ question                                                       / │  Ask  │
└──────────────────────────────────────────────────────────────────┴───────┘
Try one of these   ┌────┬┬────────────────────────────────────────┐
 What are our …    │    ││ What are our total sales?              │┐
 Which city …      │    ││ ~~19,40,358~~            ┌──────────┐  ││
                   │    ││ 8,32,054                 │ VERIFIED │  ││
                   │    ││ [Print] [Export] [Copy]   why          ││
                   │    ││ Data      │ Query     │ Number         ││
                   ├────┼┼────────────────────────────────────────┤│
                   │ ✓  ││ Only reads data      finding           ││
                   │ ✗  ││ Nothing counted twice  437 rows        ││
                   │    ││   ⎡ the actual rows, bracketed ⎤       ││
                   │ ✓  ││ What was corrected   - JOIN …          ││
                   │    ││ ▸ Show the SQL                         ││
                   └────┴┴────────────────────────────────────────┘│
                    └──────────────────────────────────────────────┘
```

The page you're on is an index tab joined to the page. The question runs across the top, because it's the first thing to do. Menus read as one sentence. SQL keeps the editor beside the paper, so both can be seen.

Marks sit in the margin and findings sit right of it. The paper has two more sheets showing underneath, the last one manila. Evidence opens **inside** the paper, under the finding it proves, so nobody loses their place. Rows that a join repeated are bracketed in red, and the repeats are in red. A strip under the answer says which data, who wrote the query and what worked out the number.

## Screens

| Screen | Job | Must have |
|---|---|---|
| Home | Show a wrong number being caught | A box to ask the sample shop, “Watch one order become three”, the coins, five more mistakes with an example from the sample shop, who it's for, a live working paper with how to use it, the benchmark with its limits, a last call to action |
| Ask | Get a checked answer | Ask, choose from menus or check SQL, working paper |
| Data | Use my own files | A drop box, paste from Excel, the file check with its counts, how tables connect, a preview of one table at a time with tabs, a mark for each column's type |
| Definitions | Say what words mean | Add, switch off, delete |
| Test it | Let a stranger prove it to themselves | One-click tricks, a message for their own AI, practice files, results with every miss |
| History | Reopen an answer | Mark, question, label, search, label filter |
| Find | Get anywhere by typing | Pages, questions, datasets, earlier answers |

## Watch one order become three

The home page's example. Five steps: one order, its items repeat it, the total is added three times, the same across the shop, then the strike and the stamp. It plays once when it comes into view, and stops at the end. Further down, beside the buttons, a tray of coin stacks makes the same point: point at a stack and it comes apart, and only the bottom coin is real. Pause, Next and a button for each step are always there. Every value comes from the sample shop's own answer and the rows behind it. If those rows have no repeated order, it says so and shows no example.

## Motion

- The answer: the red line crosses the wrong number, the right one appears, the stamp lands. About a second in total, once per answer.
- The example on the home page, as above.
- While working: a tick is drawn as each step finishes, and a circle turns beside the current one.

Everything uses one easing curve. With reduced motion on, nothing moves. The home page's example opens on its last step and can still be stepped through.

## Behaviour that makes it feel real

- Ctrl/Cmd+Enter runs. Arrow keys move through suggestions. Escape closes.
- Every problem has **Show these rows**, which opens the evidence right under that problem.
- A correction is a line-by-line change with **Use the corrected query**. Removed lines are struck out in red.
- When a correction passes and the second query agrees, show both numbers: the wrong one struck, the right one marked Verified.
- Clicking a column shows its blanks, range and most common values.
- Column headers sort. Blanks always sort last.
- The editor keeps its height, scroll and cursor after a run.
- Files can be dropped anywhere.
- “/” goes to the question from any page. Ctrl/Cmd+K opens Find.
- The stamp opens to say what earns that label.
- A short guide shows on the first visit, and stays closed once closed.
- With more than one dataset, the header has a menu to change it.

## States

| State | What it shows |
|---|---|
| Working | Each step in the margin, ticked when done, and the query once it's written. The number is held back until the end. The rest stays usable. |
| Read by rules | “Read as: Total sales by city. No AI was used.” |
| Upload too big | Says how big it is and how much fits, before anything is sent |
| Unclear question | “Best by what?” with up to three buttons |
| Can't answer | The reason, then what to add |
| Stopped | What wasn't allowed, or the database's own error |
| AI limit reached | Says so. Writing and checking SQL still works. |
| File problem | The file, the reason and what was read differently |
| No result yet | One sentence on what to do |

## Words

Plain, short, sentence case, with real counts.

| Say | Not |
|---|---|
| 218 orders became 437 rows after joining, so some orders were added more than once. | Fan-out detected on join key |
| Your data has sales but no costs, so profit can't be worked out. | Sorry! I couldn't find that |
| Check this | 73% confidence |

## Charts

Two columns with a number and up to 40 rows. Horizontal bars for groups, columns for dates, one colour, starting at zero. The value is written on each bar. Lines behind the columns appear only when there's no room for that. Two results side by side share one scale. Everything else is a table. Use Indian digit grouping, and a currency sign only when the currency is known.

A score out of 60 or fewer also gets one small tick or cross per test, so it can be counted.

## What changed on 2026-12-31

The owner found the first version too plain, and its value wasn't obvious. So this version adds the cloth cover, manila, larger type, the stamp and the home page's example. It drops two earlier rules: “no soft shadows” now allows one low shadow under paper, and the trust label is a stamp in capitals instead of coloured text. The red pencil still only marks something wrong.

## What changed on 2027-01-02

The owner asked for a redesign using three design skills. The ledger idea stayed.

- **Unslop:** one type and spacing scale, calmer weights, one easing curve, and a home page that is complete on first paint.
- **Hairline:** one line figure, the coins. Its engine, `src/hairline/kernel.js`, is a copy and is never edited.
- **Astryx:** used only for Find, and loaded when Find is first opened. Its colours are set on `.find-box`. Don't use its `Theme` component: that restyles the whole page. The style layers are ordered in `styles/index.css`.
