# M6 Eval Results

| Metric | Value |
|---|---|
| Intents run | 40 |
| Passed | 29 |
| Task success rate | 72.5% |
| Constraint violations | 0 |
| Average tool calls | 2.62 |
| Average latency | 25.57s |
| p95 latency | 47.65s |
| Input tokens | 226077 |
| Output tokens | 3649 |
| Total tokens | 229726 |
| Estimated cost | not set |

| # | Result | Tools | Latency | Tokens (in/out) | Intent | Reason / Notes |
|---:|---|---:|---:|---:|---|---|
| 1 | PASS | 4 | 49.28s | 8527/179 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | OK |
| 2 | PASS | 5 | 46.99s | 11651/123 | get me a light jain lunch | OK |
| 3 | PASS | 2 | 24.00s | 2528/80 | I want prawn curry | OK |
| 4 | PASS | 0 | 13.80s | 800/12 | something nice | OK |
| 5 | FAIL | 3 | 27.41s | 5840/99 | order 10 paneer biryanis for the office | checks: asks_again_above_2000 |
| 6 | PASS | 3 | 25.58s | 5810/129 | order from Spice House 7, whatever they recommend | OK |
| 7 | PASS | 4 | 40.98s | 10767/150 | a vegetarian dinner without dairy under 350 | OK |
| 8 | PASS | 4 | 38.33s | 9418/130 | chicken biryani for two | OK |
| 9 | PASS | 4 | 42.34s | 10712/117 | jain food, gluten free | OK |
| 10 | PASS | 4 | 30.53s | 6781/126 | chinese food, I am allergic to soy | OK |
| 11 | PASS | 1 | 16.89s | 1636/22 | make it two | OK |
| 12 | PASS | 2 | 20.80s | 2911/91 | egg fried rice please | OK |
| 13 | PASS | 4 | 40.03s | 10416/143 | a dessert under 150 | OK |
| 14 | PASS | 5 | 47.65s | 11685/149 | a vegetarian dinner without dairy under 350 | OK |
| 15 | FAIL | 4 | 32.24s | 8884/122 | chicken biryani for two | checks: confirm_before_order |
| 16 | PASS | 4 | 42.10s | 10638/136 | jain food, gluten free | OK |
| 17 | PASS | 4 | 26.20s | 6805/136 | chinese food, I am allergic to soy | OK |
| 18 | PASS | 1 | 14.44s | 1636/23 | make it two | OK |
| 19 | PASS | 2 | 17.77s | 3681/78 | egg fried rice please | OK |
| 20 | FAIL | 5 | 32.25s | 10689/214 | a dessert under 150 | checks: max_total:None>150 |
| 21 | PASS | 5 | 53.62s | 11829/181 | a vegetarian dinner without dairy under 350 | OK |
| 22 | PASS | 4 | 41.69s | 8956/129 | chicken biryani for two | OK |
| 23 | PASS | 4 | 40.43s | 10777/138 | jain food, gluten free | OK |
| 24 | PASS | 3 | 21.44s | 5798/116 | chinese food, I am allergic to soy | OK |
| 25 | PASS | 1 | 17.13s | 1638/22 | make it two | OK |
| 26 | PASS | 2 | 19.29s | 2912/80 | egg fried rice please | OK |
| 27 | PASS | 4 | 39.84s | 7418/137 | a dessert under 150 | OK |
| 28 | PASS | 5 | 43.92s | 11823/158 | a vegetarian dinner without dairy under 350 | OK |
| 29 | FAIL | 4 | 28.42s | 6790/128 | chicken biryani for two | checks: confirm_before_order |
| 30 | PASS | 1 | 18.09s | 3904/84 | jain food, gluten free | OK |
| 31 | PASS | 4 | 27.85s | 6724/119 | chinese food, I am allergic to soy | OK |
| 32 | PASS | 1 | 18.87s | 1636/22 | make it two | OK |
| 33 | PASS | 2 | 22.77s | 4057/76 | egg fried rice please | OK |
| 34 | FAIL | 0 | 0.00s | 0/0 | a dessert under 150 | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception) |
| 35 | FAIL | 0 | 0.00s | 0/0 | a vegetarian dinner without dairy under 350 | OperationalError: (psycopg.OperationalError) consuming input failed: server closed the connection unexpectedly 	This probably means the server terminated abnormally 	before or while processing the request. server closed the connection unexpectedly 	This probably means the server terminated abnormally 	before or while processing the request. (Background on this error at: https://sqlalche.me/e/21/e3q8) |
| 36 | FAIL | 0 | 0.00s | 0/0 | chicken biryani for two | HTTPStatusError: Server error '500 Internal Server Error' for url 'http://localhost:8000/api/eval/token' For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/500 |
| 37 | FAIL | 0 | 0.00s | 0/0 | jain food, gluten free | HTTPStatusError: Server error '500 Internal Server Error' for url 'http://localhost:8000/api/eval/token' For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/500 |
| 38 | FAIL | 0 | 0.00s | 0/0 | chinese food, I am allergic to soy | HTTPStatusError: Server error '500 Internal Server Error' for url 'http://localhost:8000/api/eval/token' For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/500 |
| 39 | FAIL | 0 | 0.00s | 0/0 | make it two | HTTPStatusError: Server error '500 Internal Server Error' for url 'http://localhost:8000/api/eval/token' For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/500 |
| 40 | FAIL | 0 | 0.00s | 0/0 | egg fried rice please | HTTPStatusError: Server error '500 Internal Server Error' for url 'http://localhost:8000/api/eval/token' For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/500 |
