# QueryProof design

## Idea

**An auditor's working paper.** Pale green ledger stock, a ruled margin, and marks left by someone who checked the numbers. The one memorable thing is **the struck number**: the wrong figure crossed out in red pencil with the right one large beside it. Everything else is quiet.

`prototype/queryproof-prototype.html` is the reference for look, spacing, wording and behaviour. Match it.

## Don't

- No dark theme, dashboards, stat cards or feature grids
- No gradients, glows, glass, emoji, sparkle icons or illustrations
- No rounded cards or soft shadows. Paper has square corners and thin edges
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

## Type

Atkinson Hyperlegible Next for everything and Atkinson Hyperlegible Mono for SQL. It was drawn so that similar characters such as 0 and O are hard to confuse, which suits a product about reading numbers correctly. Host the files with the app. Use tabular figures.

| Role | Size | Weight |
|---|---|---|
| Answer | 46–104px, fluid | 720 |
| Struck number | 27–50px, fluid | 480 |
| Home headline | 40–74px, fluid | 740 |
| Page title | 32–54px | 700 |
| Trust label | 24px | 700 |
| Body | 17px on 1.5 lines | 400 |
| SQL | 14.5px | 400 |

## Layout

```
QueryProof  Ask  Data  Definitions  Test it  History      Sample shop  Connect AI

What do you          ┌────┬┬──────────────────────────────────────┐
want to know?        │    ││ What are our total sales?            │┐
[Ask] [Check my SQL] │    ││ ~~19,40,358~~  8,32,054              ││
┌─────────────────┐  │    ││ Verified  why                        ││
│ question or SQL │  ├────┼┼──────────────────────────────────────┤│
└─────────────────┘  │ ✓  ││ Only reads data      finding         ││
[ Ask             ]  │ ✗  ││ Nothing counted twice  437 rows      ││
suggested questions  │    ││   Hide these rows                    ││
or tables, columns   │    ││   ┌ the actual rows ───────────────┐ ││
                     │ ✓  ││ What was corrected   - JOIN …        ││
                     │    ││ ▸ Show the SQL                       ││
                     └────┴┴──────────────────────────────────────┘│
                      └────────────────────────────────────────────┘
```

Marks sit in the margin and findings sit right of it. The paper has two more sheets showing underneath. Evidence opens **inside** the paper, under the finding it proves, so nobody loses their place. Below 980px the question goes above the paper.

## Screens

| Screen | Job | Must have |
|---|---|---|
| Home | Show a wrong number being caught | A live working paper, “Test it in one minute”, how to use it in three steps, the three outcomes |
| Ask | Get a checked answer | Ask, choose from menus or check SQL, working paper |
| Data | Use my own files | Several CSVs, paste from Excel, the file check, a preview of each |
| Definitions | Say what words mean | Add, switch off, delete |
| Test it | Let a stranger prove it to themselves | One-click tricks, a message for their own AI, practice files, results with every miss |
| History | Reopen an answer | Mark, question, label |

## Motion

One moment: the red line crosses the wrong number, then the right one appears. Under a second in total, once per answer. With reduced motion on, both are simply there.

## Behaviour that makes it feel real

- Ctrl/Cmd+Enter runs. Arrow keys move through suggestions. Escape closes.
- Every problem has **Show these rows**, which opens the evidence right under that problem.
- A correction is a line-by-line change with **Use the corrected query**. Removed lines are struck out in red.
- When a correction passes and the second query agrees, show both numbers: the wrong one struck, the right one marked Verified.
- Clicking a column shows its blanks, range and most common values.
- Column headers sort. Blanks always sort last.
- The editor keeps its height, scroll and cursor after a run.
- Files can be dropped anywhere.

## States

| State | What it shows |
|---|---|
| Working | One line naming the step: “Writing the query”. The rest stays usable. |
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

Two columns with a number and up to 40 rows. Horizontal bars for groups, columns for dates, one colour, starting at zero. Two results side by side share one scale. Everything else is a table. Use Indian digit grouping, and a currency sign only when the currency is known.
