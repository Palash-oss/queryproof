# Glossary

| Word | Meaning | Don't say |
|---|---|---|
| **Dataset** | One or more uploaded CSV files that can be queried together, or the built-in sample shop | Source, file, DB |
| **Question** | What the person typed in plain English | Prompt |
| **First query** | The SQL written to answer the question | Generated SQL |
| **Second query** | SQL for the same question, written separately without seeing the first | Verification query |
| **Check** | One test of a query against the dataset. Its result is *fine*, *problem*, *stopped* or *not checked* | Validator, rule |
| **Double count** | A row added more than once because a join repeated it | Fan-out |
| **Left-out row** | A row that silently disappeared because a join found no match | Dropped row |
| **Correction** | A repaired query, run through every check again | Auto-fix |
| **Trust label** | Verified, Checks passed, Check this, or Can't answer | Confidence score |
| **Definition** | What a business word stands for, such as "sales leaves out cancelled orders" | Semantic layer, metric, meaning |
| **Evidence** | The actual rows behind a problem | Details, debug output |
| **Answer** | The result, its trust label, its checks and its SQL together | Response |
| **Working paper** | The sheet that shows one answer, its checks and its evidence | Card, panel, dashboard |
| **Planted mistake** | A wrong query added to the benchmark on purpose | Bug, mutation |
| **False alarm** | A correct query that got a *problem* | False positive |
