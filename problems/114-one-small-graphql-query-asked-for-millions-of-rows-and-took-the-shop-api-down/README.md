# 114 · One small GraphQL query asked for millions of rows and took the shop API down

## Problem
A shop opened its GraphQL API to partners. It allowed 100 requests per minute
per client and at most 50 items per list, and normal traffic was fine. One
partner then shipped a report that asked for customers, their orders, the items
in each order and the reviews of each item. It sent one request every few
minutes, far below the rate limit, but each one kept the database busy until it
timed out, and checkout slowed down for everybody.

With 20 items per list, that query loads **168,420 rows** in the test. With 50
per list, which every limit allowed, it would be **6,377,550 rows**.

## Root cause
The limits covered the *number of requests* and the *size of each list*, but in a
nested query list sizes **multiply**: 20 customers × 20 orders × 20 items × 20
reviews. The client decides how deep to nest, so the cost of one request had no
upper bound the team had chosen.

## Solution
- `worst_case_rows` walks through the query and calculates the rows it could
  load: nested lists are multiplied by the number of parents, lists next to
  each other are added.
- `run_query` compares that price with a budget of 10,000 rows **before**
  loading anything. The report query is rejected with 0 rows loaded; a normal
  query for 20 orders with 10 items each costs 220.
- A list without a size is priced at the default size that will really be used.
- Negative sizes are rejected. Otherwise `first: -50` could cancel out the price
  of another list.
- Depth is limited to 10, because a long chain of single items is cheap in rows
  but needs one round of queries per level.

## Trade-offs
- The price is a worst case. A query over lists that are mostly empty can be
  rejected although it would have been cheap, so document the budget and return
  the calculated price in the error.
- Rows are not equally expensive. Real systems give costly fields, such as
  search or calculated prices, a higher weight.
- A depth limit alone is simpler but misses wide queries: the same list repeated
  under different aliases is only two levels deep.
- If only your own apps use the API, accept only a list of known queries
  (persisted queries); this is stricter and needs no pricing.
- Keep database statement timeouts as a second line of defence.

## Run
```bash
python -m unittest -v test_solution.py
```
