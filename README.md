# Backend & API Engineering Solutions

Real production problems in backend services and APIs (retries, rate limits, caching, concurrency, databases), each with root cause, a working Python fix and tests.

Every problem folder has the same structure:

| File | Contents |
|---|---|
| `README.md` | The incident or requirement, root cause, solution and trade-offs |
| `solution.py` | Working implementation (Python standard library only) |
| `test_solution.py` | Tests that reproduce the problem and prove the fix |

## Problems

<!-- INDEX:START -->
| # | Problem |
|---|---|
| 001 | [Payment API double-charges customers when the mobile app retries](problems/001-idempotent-payment-retries) |
| 002 | [One client's script floods the public API and slows it for everyone](problems/002-token-bucket-rate-limiter) |
| 003 | [Order history page gets slower the more orders a customer has, and the database CPU climbs with it](problems/003-n-plus-one-order-listing) |
| 004 | [Mobile activity feed shows the same items twice while scrolling, and some items never appear](problems/004-keyset-pagination-duplicates) |
| 005 | [Checkout API hangs for every user a few minutes after a spike in validation errors, and only a restart fixes it](problems/005-connection-pool-leak-exhaustion) |
| 006 | [Customers were charged but their orders never shipped, and nothing in the logs said why](problems/006-transactional-outbox-lost-events) |
| 007 | [Merchandisers' price changes kept reverting a few minutes after they saved them](problems/007-optimistic-locking-lost-updates) |
| 008 | [Customers saw "checkout timed out", retried, and found their card charged twice](problems/008-deadline-propagation-timeouts) |
| 009 | [Product pages went down because the optional "you may also like" widget's service was slow](problems/009-circuit-breaker-slow-dependency) |
| 010 | [Order confirmation emails stopped for six hours while the queue consumer ran at 100% CPU](problems/010-poison-message-dead-letter) |
| 011 | [Dishes the kitchen marked "sold out" kept showing as available in the app for a whole day](problems/011-cache-invalidation-stale-set-race) |
| 012 | [Finance found invoices that didn't add up and tax lines a cent short, every single day](problems/012-float-money-rounding-cents) |
| 013 | [Wallet transfers failed with "deadlock detected" every evening, and the support queue filled with "my money is stuck" tickets](problems/013-transfer-deadlock-lock-ordering) |
| 014 | [Older Android app versions crashed on the order screen right after a backend release that "only renamed a field"](problems/014-breaking-change-api-versioning) |
| 015 | [Checkout returned 503 for most shoppers because the optional recommendations service got slow](problems/015-bulkhead-shared-worker-pool) |
| 016 | [Primary database CPU spiked during a scrape of product IDs that don't exist](problems/016-negative-caching-missing-keys) |
| 017 | [Merchants re-uploaded the same 1,000-row product file a dozen times because one bad row rejected all of it](problems/017-bulk-import-all-or-nothing-rollback) |
| 018 | [API workers were OOM-killed one after another when a customer's script uploaded a huge file to a JSON endpoint](problems/018-unbounded-request-body-oom) |
| 019 | [Shoppers on one store saw another store's prices after a "harmless" response-caching release](problems/019-response-cache-key-missing-tenant) |
| 020 | [Support found customers with two accounts, and a user registered "Admin" right next to "admin"](problems/020-case-unicode-duplicate-accounts) |
| 021 | [Customers clicking an order in the web app saw someone else's order, but the mobile app was fine](problems/021-json-large-id-precision-loss) |
| 022 | [Patients in India arrived five and a half hours early for video consultations booked through the app](problems/022-naive-datetime-timezone-shift) |
| 023 | [Database CPU spikes to 100% exactly five minutes after every deploy, then again every five minutes](problems/023-synchronized-cache-expiry-ttl-jitter) |
| 024 | [Users who changed only their display name in the app found their phone number and bio erased](problems/024-partial-update-null-vs-missing) |
| 025 | [Support agents searching for "_" got every customer in the database, and "bob_smith" also returned "bobXsmith"](problems/025-like-wildcard-search-escaping) |
| 026 | [Push notifications from customers with Hindi names or emoji in their message silently stopped arriving](problems/026-utf8-byte-truncation-split-characters) |
| 027 | [Ops dashboard users switched the order filter mid-scroll and orders silently went missing from the list](problems/027-pagination-cursor-not-bound-to-filters) |
| 028 | [After one member checked out, every shopper saw the member price, and it dropped further with each new member](problems/028-shared-cache-object-mutation) |
| 029 | [Every API endpoint returned "connection pool exhausted" whenever the payment provider got slow](problems/029-transaction-held-across-payment-call) |
| 030 | ["My orders" showed only an error for every customer who had used the new click-and-collect option](problems/030-closed-enum-new-value-client-crash) |
| 031 | [Support console returned HTTP 500 whenever an agent selected more than a thousand customers](problems/031-sql-in-list-bind-parameter-limit) |
| 032 | [Big merchants' "Export orders" button always ended in a 504, and every retry made the database slower](problems/032-long-export-load-balancer-timeout) |
| 033 | [New users tapping "Continue with Google" got "Something went wrong" on their very first login](problems/033-get-or-create-signup-race) |
| 034 | [Paid orders vanished during deploys, with no error in any log and an empty queue](problems/034-ack-before-processing-lost-orders) |
| 035 | [Users who deleted their account got "email already registered" when they tried to come back](problems/035-soft-delete-unique-email-resignup) |
| 036 | [Autoscaling during a traffic spike made new API instances crash with "too many connections"](problems/036-scale-out-exceeds-db-max-connections) |
| 037 | [Logged-out visitors saw "Hello, <someone else's name>" on the home page](problems/037-thread-local-user-context-leak) |
| 038 | [After an NTP correction, stuck requests never timed out, then every request was cancelled at once](problems/038-wall-clock-step-breaks-request-timeouts) |
| 039 | [Product pages were re-downloaded in full on every visit even though nothing had changed](problems/039-nondeterministic-etag-cache-misses) |
| 040 | [Uploaded contracts showed up as empty 0-byte files after a network blip, with a 201 to the client](problems/040-retry-resends-consumed-body-stream) |
| 041 | [After a routine database failover, the API kept returning "server closed the connection unexpectedly" until every pod was restarted](problems/041-stale-pool-connections-after-db-failover) |
| 042 | [After an HTTP/2 proxy went live, checkout failed with "415 Unsupported Media Type" and retried payments were charged twice](problems/042-case-sensitive-header-lookup-behind-http2-proxy) |
| 043 | [Order API froze completely at the lunch peak with an idle database, and every request ended in "pool timeout"](problems/043-nested-pool-checkout-deadlock) |
| 044 | [Invoice workers hung for 90 minutes on a call configured with "timeout=10", and month-end billing stalled](problems/044-per-read-timeout-trickle-response) |
| 045 | [Anonymous visitors saw another company's unreleased products on the public catalogue page](problems/045-pooled-connection-session-state-leak) |
| 046 | [A customer's sync script ran 120 times over its API quota and was never rate limited](problems/046-batch-endpoint-bypasses-request-rate-limit) |
| 047 | [Invoice emails stopped going out for a whole afternoon while order webhooks were processed instantly](problems/047-priority-job-queue-starves-low-priority) |
| 048 | [The app kept showing a ₹19,990 price for a ₹1,999 product hours after the typo was fixed](problems/048-last-modified-second-resolution-stale-cache) |
| 049 | [Product pages kept showing "503 Service Unavailable" for five minutes after a 30-second outage was over](problems/049-cached-5xx-errors-outlive-outage) |
| 050 | [Every new order failed with "Duplicate entry '2147483647' for key 'PRIMARY'" while the orders table was only 70% full](problems/050-int32-primary-key-exhaustion) |
| 051 | [Every order page failed during a 2-minute maintenance window, even though the API said "come back in 120 seconds"](problems/051-retry-after-ignored-clients-hammer-maintenance) |
| 052 | [Product pages for "Zoë" and prices in ₹ failed with "Unexpected end of JSON input", while English pages worked](problems/052-content-length-counts-characters-truncates-json) |
| 053 | [Users were unsubscribed from the newsletter before they had even opened the email](problems/053-get-unsubscribe-link-triggered-by-email-scanners) |
| 054 | [A hospital night shift ended up with zero doctors on call after two leave requests at the same second](problems/054-snapshot-isolation-write-skew-empty-on-call-rota) |
| 055 | [Bulk price update marked the wrong products as failed, and the products that really failed showed "saved"](problems/055-parallel-batch-results-returned-in-completion-order) |
| 056 | [Customers who resumed an interrupted download got a "corrupt installer" error right after each new release](problems/056-resumed-download-range-without-if-range-corrupts-file) |
| 057 | [Wallet balances of exactly $10 or $100 showed "Amount unavailable" in the mobile app after a serialiser clean-up](problems/057-decimal-exponent-notation-rejected-by-clients) |
| 058 | [A user tapped "Delete selected" with nothing selected and every customer's notes disappeared](problems/058-empty-ids-filter-bulk-delete-wipes-table) |
| 059 | [Finance found refunds and invoices off by a few paise on every order that used a "₹100 off" coupon](problems/059-proportional-discount-split-rounding-drifts) |
| 060 | [The support dashboard's "pending or failed" order filter showed only failed orders, and stuck pending payments went unnoticed](problems/060-repeated-query-param-keeps-only-last-value) |
| 061 | [Customers who signed up on the 31st were billed on the 28th of every month after February, and finance saw revenue slide earlier each month](problems/061-month-end-renewal-date-drifts-to-28th) |
| 062 | [A German seller's bulk price upload listed a €12.50 kettle at €1,250, and a €1,234.56 espresso machine at about €1.23](problems/062-decimal-comma-price-import-100x-prices) |
| 063 | [Product pages for SKUs like "TOOLS/DRILL-18V" returned 404 "store DRILL-18V not found" even though clients encoded the slash](problems/063-encoded-slash-in-sku-routes-to-wrong-endpoint) |
| 064 | [Items added to the cart vanished a second later whenever the product page was still loading in the background](problems/064-concurrent-requests-overwrite-whole-session-cart-items-vanish) |
| 065 | [The product-listing cache hit rate stayed below 50% during a sale, and the database fell over serving the same 20 pages](problems/065-query-param-order-fragments-response-cache) |
| 066 | [Customers on mobile data never saw "your order has shipped" in the app, although the notification service logged every event as sent](problems/066-sse-reconnect-without-last-event-id-drops-notifications) |
| 067 | [Customers who set their browser to German kept getting French product pages, and Swiss users got English](problems/067-accept-language-q-values-ignored-wrong-language) |
| 068 | [Support agents searched for customers with "+" in their email, got "user not found", and created duplicate accounts](problems/068-plus-in-email-query-param-decoded-as-space) |
| 069 | [One partner call with `?limit=500000` pinned the orders database at 100% CPU and timed out every other request](problems/069-unbounded-page-size-limit-param) |
| 070 | [Customers named "Émile" or "anna" were missing from the A-Z contact directory and support could not find them](problems/070-codepoint-sorted-names-break-alphabetical-order) |
| 071 | [Checkout pods grew in memory until OOMKilled, and the "cached" catalog service saw no drop in traffic](problems/071-lru-cache-on-request-method-leaks-memory-never-hits) |
| 072 | [Every order from the new app version failed with 415 Unsupported Media Type, though the JSON body was valid](problems/072-content-type-charset-parameter-rejected-with-415) |
| 073 | [Orders placed from the new app showed "order placed" but never reached the database](problems/073-post-redirect-301-replayed-as-get-orders-lost) |
| 074 | [Product pages re-downloaded the full catalog JSON on every visit after the CDN enabled compression](problems/074-weak-etag-strict-compare-never-returns-304) |
| 075 | [Partner order exports were missing the newest orders, and small shops got empty exports](problems/075-floor-divided-page-count-hides-last-orders) |
| 076 | [Customers' webhook handlers ran every event six times, and the dashboard said delivery had failed](problems/076-webhook-sender-retries-204-as-failure-duplicate-deliveries) |
| 077 | [Older thermostats failed every firmware check with "invalid JSON" while the same URL worked fine in a browser](problems/077-missing-vary-accept-encoding-serves-gzip-to-plain-clients) |
| 078 | [At month-end, one "Export invoices" click produced dozens of identical exports and dozens of export charges](problems/078-job-status-404-before-worker-starts-clients-resubmit) |
| 079 | [Customers saw warnings about other companies' products on their quotes, and the list got longer all day](problems/079-mutable-default-argument-leaks-warnings-across-requests) |
| 080 | [Customers' partner integration kept disconnecting itself every hour with "invalid_grant"](problems/080-concurrent-token-refresh-trips-rotation-reuse-detection) |
| 081 | [Search box shows results for "ip" after the user finished typing "iphone 15"](problems/081-out-of-order-search-responses-show-results-for-old-query) |
| 082 | ["Top rated" listing shows 1-star products above 4.9-star ones after a new product is added](problems/082-nan-rating-scrambles-sort-by-top-rated) |
| 083 | [Storefront showed "in stock" for sold-out items although the warehouse sync reported every batch as successful](problems/083-bulk-sync-trusts-207-status-drops-rejected-items) |
| 084 | [Load balancer pulled healthy API pods out of rotation whenever customers downloaded invoices](problems/084-blocking-call-in-async-handler-stalls-health-checks) |
| 085 | [Checkout timed out with "could not get a database connection" whenever a few customers downloaded their order history on their phones](problems/085-slow-csv-downloads-hold-pool-connections-checkout-times-out) |
| 086 | [New users who signed up around a deploy never got their welcome email, and no error was ever logged](problems/086-fire-and-forget-tasks-lose-welcome-emails-on-deploy) |
| 087 | [Sold-out product pages hammered the database while in-stock pages were served from cache](problems/087-falsy-cached-values-treated-as-misses-out-of-stock-pages-hit-db) |
| 088 | [Users opened "My account" and found themselves logged in as a stranger](problems/088-response-cache-stores-set-cookie-users-logged-in-as-strangers) |
| 089 | [After a supplier import, product pages showed other products' stock and some items read "out of stock"](problems/089-upsert-returning-ids-zipped-to-wrong-rows-stock-on-wrong-products) |
| 090 | [Search kept hiding a quarter of the results for almost a minute after a 20-second shard stall had ended](problems/090-partial-shard-results-cached-as-complete-search-misses-items) |
| 091 | [Audit-log export showed the same events twice, then looped forever on one page after a bulk import](problems/091-millisecond-cursor-repeats-and-loops-on-same-millisecond-events) |
| 092 | [Finance imported half an order export as the full month because the failed download still ended with 200 OK](problems/092-export-stream-fails-midway-clients-save-truncated-file-as-success) |
| 093 | [Parcels shipped to addresses customers had already corrected, and cancelled orders still got labels](problems/093-shipping-label-printed-with-old-address-from-queued-snapshot) |
| 094 | [Customers got the same "you earned points" email two or three times during a sale](problems/094-serialization-retries-send-loyalty-email-three-times) |
| 095 | [Support-chat replies sometimes reached customers exactly 30 seconds late, even though the agent had already sent them](problems/095-long-poll-check-then-wait-race-delays-chat-messages-30s) |
| 096 | [The helpdesk "Unassigned" queue always showed zero tickets while new tickets breached their SLA unnoticed](problems/096-unassigned-ticket-filter-compares-equal-null-returns-nothing) |
| 097 | [Analytics ingest workers were OOM-killed by 1 MiB gzip uploads even though the 1 MiB body limit was in place](problems/097-gzip-request-body-bomb-bypasses-size-limit) |
| 098 | [Reports API answered 503 to every request for hours after users closed slow report tabs, until pods were restarted](problems/098-cancelled-requests-leak-limiter-permits-api-returns-503) |
| 099 | [A price change that failed and rolled back still showed at checkout, and headphones sold for $1.99](problems/099-rolled-back-price-change-still-served-from-cache) |
| 100 | [Opening the order list for big merchants pinned database CPU at 100% and every page took seconds](problems/100-exact-total-count-on-every-page-saturates-database) |
| 101 | [Japanese customers were charged ¥50,000 for a ¥500 order, and Kuwaiti orders went through at a tenth of the price](problems/101-jpy-charges-sent-100x-minor-units-assume-two-decimals) |
| 102 | [Payment webhooks for customers with accented names were rejected as forged and their orders stayed unpaid](problems/102-webhooks-with-accented-names-rejected-signature-checked-on-reserialized-json) |
| 103 | [A sales rep removed one quote line, but a different line vanished and the customer was billed for the one they dropped](problems/103-sales-rep-removed-one-quote-line-but-a-different-line-vanished) |
| 104 | [A customer downloaded their invoice and got another company's PDF](problems/104-customer-downloaded-their-invoice-and-got-another-companys-pdf) |
| 105 | [Prices changed, but the API served the old prices for days after a reboot](problems/105-prices-changed-but-the-api-served-old-prices-for-days-after-a-reboot) |
| 106 | [Customers logged in with their phone and found an empty account with no order history](problems/106-customers-logged-in-with-their-phone-and-found-an-empty-account-with-no-order-history) |
| 107 | [Customers opened the CSV export in Excel and every accented name was garbled](problems/107-customers-opened-the-csv-export-in-excel-and-every-accented-name-was-garbled) |
| 108 | [Product pages showed broken images because the database row was saved before the upload finished](problems/108-product-pages-showed-broken-images-because-the-database-row-was-saved-before-the-upload-finished) |
| 109 | [Partner locked out of the API for hours because rejected retries counted against its rate limit](problems/109-partner-locked-out-of-the-api-for-hours-because-rejected-retries-counted-against-its-rate-limit) |
| 110 | [Report downloads returned 404 when the app retried, because the first read deleted the result](problems/110-report-downloads-returned-404-when-the-app-retried-because-the-first-read-deleted-the-result) |
| 111 | [Mobile app failed to load about one order in a thousand, because whole-second timestamps lost their fraction](problems/111-mobile-app-failed-to-load-one-order-in-a-thousand-because-whole-second-timestamps-lost-their-fraction) |
| 112 | [Admin export listed some orders twice and skipped others, because pages were sorted by date alone](problems/112-admin-export-listed-some-orders-twice-and-skipped-others-because-pages-were-sorted-by-date-alone) |
| 113 | [CRM sync restarted from page one whenever the last contact on a page was deleted](problems/113-crm-sync-restarted-from-page-one-whenever-the-last-contact-on-a-page-was-deleted) |
| 114 | [One small GraphQL query asked for millions of rows and took the shop API down](problems/114-one-small-graphql-query-asked-for-millions-of-rows-and-took-the-shop-api-down) |
| 115 | [Two customers turned up for the same meeting room because a full-day booking was accepted around a one-hour one](problems/115-long-booking-around-a-short-one-double-books-the-room) |
| 116 | [The tax auditor asked for nine invoices that never existed, because failed checkouts used up their numbers](problems/116-failed-checkouts-leave-gaps-in-invoice-numbers) |
| 117 | [Customers who had already paid got payment reminders, because the script had misspelled a filter name](problems/117-misspelled-filter-name-returns-every-invoice) |
| 118 | [Last year's revenue suddenly shrank after an employee deleted one old product category](problems/118-deleting-one-category-erases-products-and-sales-history) |
| 119 | [Products without a price vanished from the catalog after page one](problems/119-products-without-a-price-vanished-from-the-catalog-after-page-one) |
| 120 | [Product images broke because cached API responses held expired signed URLs](problems/120-product-images-broke-because-cached-api-responses-held-expired-signed-urls) |
| 121 | [Half of the renewal reminders were never sent because the batch job paged with OFFSET while marking rows sent](problems/121-half-of-the-renewal-reminders-were-never-sent-because-the-batch-job-paged-with-offset-while-marking-rows-sent) |
| 122 | [Thousands of mobile users got 429 errors because the rate limiter keyed on the carrier's shared IP](problems/122-thousands-of-mobile-users-got-429-errors-because-the-rate-limiter-keyed-on-the-carriers-shared-ip) |
| 123 | [When the product service failed once, every request for that product hung for 30 seconds](problems/123-when-the-product-service-failed-once-every-request-for-that-product-hung-for-30-seconds) |
| 124 | [Mobile app's "load more" button broke because next-page links pointed at the server's internal HTTP address](problems/124-mobile-apps-load-more-button-broke-because-next-page-links-pointed-at-the-servers-internal-http-address) |
| 125 | [Customers who pressed "Save" without changing anything were told their profile does not exist](problems/125-saving-a-profile-without-changes-returned-404-because-mysql-counts-changed-rows) |
| 126 | [Customers saw other people's orders after the web server started loading the app before creating its workers](problems/126-customers-saw-other-peoples-orders-because-forked-workers-shared-one-database-connection) |
| 127 | [Customers could never retry a payment because a crashed request left its idempotency key locked forever](problems/127-customers-could-never-retry-a-payment-because-a-crashed-request-left-its-idempotency-key-locked-forever) |
| 128 | [Category pages showed no products for everyone but the first visitor because the cache stored a generator](problems/128-category-pages-showed-no-products-for-everyone-but-the-first-visitor-because-the-cache-stored-a-generator) |
| 129 | [Customers' delivery notes vanished whenever they edited their profile in an older app version](problems/129-customers-delivery-notes-vanished-whenever-they-edited-their-profile-in-an-older-app-version) |
| 130 | [A few API customers were rate limited forever because a worker died between INCR and EXPIRE](problems/130-a-few-customers-were-rate-limited-forever-because-a-worker-died-between-incr-and-expire) |
| 131 | [One impatient app client gave up and every shopper waiting on the same product page got an error](problems/131-one-impatient-app-client-gave-up-and-every-shopper-waiting-on-the-same-product-page-got-an-error) |
| 132 | [The order history screen crashed for every imported order because timestamps on a whole second had no fraction](problems/132-the-order-history-screen-crashed-for-every-imported-order-because-timestamps-on-a-whole-second-had-no-fraction) |
| 133 | [Shop sold more units than it had because the same product on two cart lines was checked against stock separately](problems/133-shop-sold-more-units-than-it-had-because-the-same-product-on-two-cart-lines-was-checked-against-stock-separately) |
| 134 | [Customers whose signup failed halfway could never sign up again because the account row was already committed](problems/134-customers-whose-signup-failed-halfway-could-never-sign-up-again-because-the-account-row-was-already-committed) |
| 135 | [Shipping texts reported "2000 sent" while a third were rejected, because gathered exceptions were counted as successes](problems/135-shipping-texts-reported-2000-sent-while-a-third-were-rejected-because-gathered-exceptions-were-counted-as-successes) |
| 136 | ["Top rated" page never showed the best new products, because the API sorted only the first 50 rows the database returned](problems/136-top-rated-page-never-showed-the-best-new-products-because-the-api-sorted-only-the-first-50-rows-the-database-returned) |
| 137 | [PDF export audit log recorded every download as "anonymous", because executor threads lost the request context](problems/137-pdf-export-audit-log-recorded-every-download-as-anonymous-because-executor-threads-lost-the-request-context) |
| 138 | [Partner API banned us for sending 40 concurrent calls when the limit was 10, because every timeout released the semaphore twice](problems/138-partner-api-banned-us-for-sending-40-concurrent-calls-when-the-limit-was-10-because-every-timeout-released-the-semaphore-twice) |
| 139 | [Exchange-rate endpoint failed for a full minute after one upstream timeout, because the cache stored the error like a result](problems/139-exchange-rate-endpoint-failed-for-a-full-minute-after-one-upstream-timeout-because-the-cache-stored-the-error-like-a-result) |
| 140 | [Order-update texts with an emoji were billed as two SMS, because the length check counted Python characters, not UTF-16 units](problems/140-order-update-texts-with-an-emoji-were-billed-as-two-sms-because-the-length-check-counted-python-characters-not-utf-16-units) |
| 141 | [Warehouse received orders for 1 and 0 units that no customer typed, because the API accepted JSON true/false as quantities](problems/141-json-boolean-accepted-as-order-quantity) |
| 142 | [Nightly reconciliation flagged hundreds of invoices a cent short of the processor, because Decimal.quantize used banker's rounding](problems/142-bankers-rounding-invoice-tax-off-by-one-cent) |
| 143 | [Shoppers with big carts were sent back to the address step, or reached payment with an empty cart, because the session cookie outgrew 4096 bytes](problems/143-checkout-progress-lost-at-payment-step-because-the-session-cookie-outgrew-4096-bytes-and-the-browser-dropped-it) |
| 144 | [The web dashboard hit "network error" after 50 calls a minute although the API allowed 100, because CORS preflight requests were counted against the rate limit](problems/144-browser-users-hit-429-at-half-the-documented-rate-limit-because-cors-preflight-requests-were-counted) |
| 145 | [Customers saw another customer's order history after the order API had a slow minute, because a timed-out connection went back to the pool](problems/145-customers-saw-another-customers-order-because-a-timed-out-connection-went-back-to-the-pool) |
| 146 | [Agents searching for "open or pending" tickets saw other companies' tickets, because an appended OR filter escaped the tenant condition](problems/146-search-for-open-tickets-returned-other-companies-tickets-because-an-appended-or-filter-escaped-the-tenant-condition) |
| 147 | [Customer got another customer's order confirmation, because idempotency keys were shared across accounts](problems/147-customer-got-another-customers-order-confirmation-because-idempotency-keys-were-shared-across-accounts) |
| 148 | [Order statuses scrambled after a new status was added in the middle of the enum, because the database stored its position](problems/148-order-statuses-scrambled-after-a-new-status-was-added-in-the-middle-of-the-enum-because-the-database-stored-its-position) |
| 149 | [Customers west of UTC saw their birthday a day early and lost another day every time they saved their profile](problems/149-customers-west-of-utc-saw-their-birthday-a-day-early-and-lost-a-day-each-profile-save-because-the-date-of-birth-was-sent-as-midnight-utc) |
| 150 | [Catalog kept selling at supplier prices from three days ago while every price refresh was failing](problems/150-catalog-showed-supplier-prices-from-three-days-ago-during-an-outage-because-stale-while-revalidate-had-no-limit-on-staleness) |
<!-- INDEX:END -->

## Run the tests

```bash
python run_tests.py                       # all problems
cd problems/<folder> && python -m unittest -v
```

Requires Python 3.10+. No third-party packages.

## Author

Hrishikesh Jadhav
