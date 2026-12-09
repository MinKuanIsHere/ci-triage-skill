| Group | Runs | Median total input | Median turns | Median cost | Median latency (s) | Category | Action | File |
|---|---|---|---|---|---|---|---|---|
| baseline | 39 | 131,603 | 7 | $0.0063 | 25.1 | 31/39 | 38/39 | 30/30 |
| skill-regex | 39 | 81,821 | 5 | $0.0036 | 17.3 | 35/39 | 36/39 | 27/30 |
| skill-s1 | 39 | 81,931 | 5 | $0.0036 | 19.6 | 35/39 | 37/39 | 27/30 |

Paired sign tests on per-case medians (win = second group lower):

| Comparison | Metric | Wins | Losses | Ties | p |
|---|---|---|---|---|---|
| baseline vs skill-regex | total_input | 13 | 0 | 0 | 0.0002 |
| baseline vs skill-regex | turns | 10 | 2 | 1 | 0.0386 |
| baseline vs skill-s1 | total_input | 13 | 0 | 0 | 0.0002 |
| baseline vs skill-s1 | turns | 10 | 2 | 1 | 0.0386 |
| skill-regex vs skill-s1 | total_input | 4 | 9 | 0 | 0.2668 |
| skill-regex vs skill-s1 | turns | 1 | 4 | 8 | 0.3750 |
