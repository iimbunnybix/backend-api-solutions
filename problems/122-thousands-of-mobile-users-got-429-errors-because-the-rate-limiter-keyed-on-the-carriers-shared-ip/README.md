# 122 · Thousands of mobile users got 429 errors because the rate limiter keyed on the carrier's shared IP

## Problem
A food-delivery API limits clients to 60 requests per minute to protect itself from scrapers.
The limiter counted requests per client IP address. On a Friday evening the support queue
filled with "Too many requests" screenshots, all from customers on one mobile carrier. Wi-Fi
users and other carriers were fine. Orders from that carrier dropped sharply during the
dinner peak.

In the tests, 300 signed-in phone users behind one carrier IP each make 5 requests in a
minute, a light, normal load of 1,500 requests. The IP-keyed limiter allows **60** of them and
rejects **1,440**, and **all 300** users see at least one 429.

## Root cause
An IPv4 address is not a person. Mobile carriers (and offices, universities, VPNs) put many
devices behind a few public addresses with carrier-grade NAT; the `100.64.0.0/10` range is
reserved for exactly this. A per-IP limit therefore gave one shared 60-request budget to
everyone on that carrier, while a scraper with its own IP got a full budget to itself. The
limit was protecting against the wrong unit.

## Solution
- Count signed-in traffic per **user**: each user gets their own 60 requests per minute, no
  matter how many other users share their IP. All 1,500 requests in the test pass.
- One heavy user is still capped at 60 and cannot use up a neighbour's budget on the same IP.
- Anonymous requests can only be told apart by IP, so they fall back to a per-IP limit with a
  larger budget (600 per minute) that a whole NAT pool can share.
- The user id must come from the verified session or token, never from a client-set header,
  or a scraper could invent a new id for every request.

## Trade-offs
- Attackers can create many accounts to get many budgets. Make sign-up costly (verification,
  CAPTCHA) and add a coarse per-IP ceiling well above normal NAT traffic as a second layer.
- The anonymous per-IP budget is a compromise: too low and NAT users suffer, too high and an
  anonymous scraper gets more room. Keep anonymous endpoints cheap or cacheable.
- With IPv6, limit per /64 prefix rather than per address, because one device can rotate
  through a whole /64 (see security-engineering-solutions problem 047).
- The fixed window lets a client send up to twice the limit across a window boundary; use a
  sliding window or token bucket (problem 002) when that matters.

## Run
```bash
python -m unittest -v test_solution.py
```
