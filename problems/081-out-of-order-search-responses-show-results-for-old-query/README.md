# 081 · Search box shows results for "ip" after the user finished typing "iphone 15"

## Problem
An electronics shop's search box calls `GET /search?q=` on every keystroke
and renders each response as it arrives. After a catalogue import, support
started getting screenshots: the box says "iphone 15" while the list
underneath shows 52 iPad cases and iPhone 14 covers. Users thought the
shop didn't stock the iPhone 15 and left. Retyping the last letter "fixed"
it, so the bug looked random and QA could not reproduce it on the office
network.

## Root cause
Requests are independent and finish in order of *server time*, not send
order. A short prefix matches far more products and is slower: in the
reproduction, `"i"` and `"ip"` take 540 ms each, while `"iphone 15"` takes
40 ms. With 60 ms between keystrokes, the `"iphone 15"` response arrives at
520 ms and is shown, then the `"ip"` response arrives at 600 ms and
overwrites it. The client trusted "last response to arrive" to mean
"answer to the latest query". On a fast office network every request was
quick enough to finish in order.

## Solution
`SequencedSearchBox`:
1. Gives each request an increasing `request_id` and remembers the newest one sent.
2. Renders a response only if its `request_id` is the newest. Any other
   response is counted and dropped. For "iphone 15" that drops the 8 stale
   ones.
3. Has the server echo the query it answered, and checks it against the text
   in the box, as a second check.

Typing the same text twice (`i` → `ip` → `i`) still renders only the
newest request's response.

## Trade-offs
- The stale requests still cost the server. Debounce input by 150-300 ms
  and cancel in-flight requests (`AbortController` in browsers) to cut that
  load. Debouncing on its own does not fix ordering, because two requests
  can still overlap.
- Dropping stale responses means a slow network may show no results for a
  while. Keep the previous list and show a spinner instead of clearing it.
- An HTTP/2 connection does not help: streams on one connection still
  finish independently.

## Run
```bash
python -m unittest -v test_solution.py
```
