47 cases, 60 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 30/60 | 50% | 54% | 28/47 | 36% | 597,418 |
| Diff + touched files only | 27/60 | 45% | 47% | 25/47 | 73% | 18,345 |
| Diff + BM25 top-24 chunks | 25/60 | 42% | 46% | 25/47 | 50% | 23,581 |
| Diff + BM25 top-100 chunks | 30/60 | 50% | 53% | 28/47 | 38% | 92,247 |
| Diff + grep of changed identifiers | 25/60 | 42% | 46% | 25/47 | 55% | 74,152 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks | Diff + grep of changed identifiers |
|---|---|---|---|---|---|
| file the diff does not touch | 9/20 | 3/20 | 5/20 | 7/20 | 6/20 |
| file the diff touches | 21/40 | 24/40 | 20/40 | 23/40 | 19/40 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks | Diff + grep of changed identifiers |
|---|---|---|---|---|---|
| code | 16/30 | 16/30 | 13/30 | 17/30 | 14/30 |
| docs | 4/9 | 1/9 | 3/9 | 4/9 | 3/9 |
| tests | 10/21 | 10/21 | 9/21 | 9/21 | 8/21 |
