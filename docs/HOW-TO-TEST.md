# How to test QueryProof

Open https://queryproof-beta.vercel.app. Nothing to install and no account. The whole list takes about ten minutes.

| # | Do this | You should see |
|---|---|---|
| 1 | Open the home page and wait a few seconds | One order becomes three rows, the total swells to ₹19,40,358, then it's struck out and ₹8,32,054 appears |
| 2 | **Ask**, choose "What are our total sales?", then **Show these rows** | A Verified stamp, and the repeated orders bracketed in red |
| 3 | Type "how many orders in February" | 44, with "Read as: … No AI was used." |
| 4 | Type "Which product category sold the most units?" | Storage. This one uses Gemini, so it can take several seconds |
| 5 | Type "What was our profit?" | Can't answer, because the shop has no costs, and what to add |
| 6 | **Test it**, and click each of the six tricks | Five are caught. "Fool it" gets through, as the button says |
| 7 | **Test it**, then **Open the practice files** | Three problems: mixed spelling, one blank, and one payment with no order |
| 8 | **Data**, then add a CSV of your own | The columns, a file check and a preview. Compare a total with Excel |
| 9 | **Ask**, then **Check my SQL**, and paste `DELETE FROM orders` | It's stopped, and nothing is deleted |
| 10 | **Definitions**, switch "sales" off, and ask for total sales again | The check called Follows "sales" is gone. Switch it back on afterwards |
| 11 | **History**, then open the same site in a private window | Your answers here, and none of them there |
| 12 | **Data**, then **Delete now** | Your file and its answers are gone |
| 13 | Open the site on your phone | Everything fits without scrolling sideways |
| 14 | **Ask** "total sales in February", then **by customer city** under "Break it down" | ₹1,57,921 is Verified, but the split says Check this, because "Mumbai" and "mumbai" are separate |
| 15 | Press Ctrl K, type "feb" and press Enter | The first match opens |
| 16 | **History**, then search or pick a label | Only the matching answers |

## Clean up a messy file

1. **Data**, then **Paste a table**, and paste this:

   ```
   Order ID	City	Amount
   1	Mumbai	1000
   2	Pune	2000
   2	Pune	2000
   3	mumbai	500
   Total		5500
   ```

2. File check finds the total row, the copied row and the mixed spelling. Ask for the total amount: Check this.
3. Press the button on each of the three, then ask again: 3,500, Verified.

## Test your own AI

1. Go to **Test it** and find "Test the AI you already use".
2. Copy the message into ChatGPT, Claude or Gemini.
3. Paste its SQL back and choose **Check its answer**.

## If something looks wrong

- "Check this" isn't an error. It means there's a reason to look before using the number. Read the line with a cross.
- If the first page is slow, the server was asleep. Try again.
- If the AI is unavailable, you'll be offered the closest questions it can answer without one.

## Automatic tests

In the project folder, `npm run check` runs every test. GitHub runs them too, on each push.
