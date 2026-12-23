## What happens in a week

A company needs one clean table. Its data comes out of old systems, and each one writes things its own way. You get a short brief, a few sample records and some starter code that cleans nothing. You write the code that turns the raw feed into the table.

Then your code runs on the full data, which you never see. That is what "scored blind" means: up to a million records, with problems the sample does not show. Each kind of problem is called a **hazard**. Some are named in the brief if you read closely. Most are only hinted at.

There are two shapes:

- **Stream** weeks are Python. Records arrive one line at a time and you emit rows as you go.
- **Batch** weeks are SQL. Tables land night after night, old nights disappear, and you schedule queries that build the result.

## How to use this archive

1. **Pick a week.** Read its brief and nothing else.
2. **Write down what you expect to be broken.** Guessing first is what makes the answer stick, even when the guess is wrong.
3. **Try it.** Every week has a *Try it* page where you can write code and run it against the sample. Some also have harder records, taken from the ones that broke the solution kept here.
4. **Compare.** Now open the solution, the results and the notes. Look for the hazards you did not think of.
5. **Learn the pattern.** The same few ideas come back every week under new names. The [patterns](patterns.html) collect them.

## How scoring works

Every cell of your table is compared with the right answer.

| Your cell | Points | Why |
| --- | --- | --- |
| The right value | +1 | A correct `null` counts too. |
| `null` where there was a value | 0 | Saying "I don't know" is free. |
| A wrong value | −1 | A confident mistake is worse than a gap. |
| A row that should not exist | −2 | An extra row, or a second row for the same key. |

So when a value cannot be read, `null` beats a guess. Say the right row is `C-0294609`, `team`, `46`:

| You send | Points |
| --- | --- |
| `C-0294609`, `team`, `46` | 3 of 3 |
| `C-0294609`, `team`, `null` | 2 of 3 |
| `C-0294609`, `team`, `0` | 1 of 3 |

The score is points earned over points possible. When two people tie, the one whose code did less work ranks higher.

## Words used here

| Word | Meaning |
| --- | --- |
| Batch | Data handled in chunks on a schedule, such as once a night. |
| DAG | A set of tasks and the order they must run in. |
| Epoch time | A moment written as a count since 1 January 1970. |
| Grain | What one row stands for: one call, one trip, one employee per week. |
| Hazard | One kind of problem hidden in the data. |
| Key | The columns that identify a row. Two rows may not share a key. |
| Landing | Where raw files arrive before anyone cleans them. |
| Null | No value. Different from zero and from empty text. |
| Retention | How long the landing keeps a file before deleting it. |
| Snapshot | A full copy of a table as it looked at one moment. |
| Spurious row | A row in your result that should not be there. |
| Stream | Records that arrive one at a time, in no promised order. |
| Survived | Of the cells touched by a hazard, the share that still came out right. |
| Work | How much computing the solution did, compared with the median entry. |
