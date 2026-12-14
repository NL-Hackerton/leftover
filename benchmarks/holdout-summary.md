68 cases, 94 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 50/94 | 53% | 58% | 46/68 | 44% | 569,480 |
| Diff + touched files only | 30/94 | 32% | 35% | 27/68 | 64% | 16,903 |
| Diff + BM25 top-24 chunks | 40/94 | 43% | 45% | 38/68 | 55% | 23,524 |
| Diff + BM25 top-100 chunks | 48/94 | 51% | 54% | 43/68 | 44% | 91,702 |
| Diff + grep of changed identifiers | 42/94 | 45% | 48% | 40/68 | 60% | 74,722 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks | Diff + grep of changed identifiers |
|---|---|---|---|---|---|
| file the diff does not touch | 29/54 | 6/54 | 20/54 | 25/54 | 23/54 |
| file the diff touches | 21/40 | 24/40 | 20/40 | 23/40 | 19/40 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks | Diff + grep of changed identifiers |
|---|---|---|---|---|---|
| code | 25/43 | 16/43 | 20/43 | 26/43 | 20/43 |
| docs | 7/14 | 1/14 | 6/14 | 7/14 | 6/14 |
| tests | 18/37 | 13/37 | 14/37 | 15/37 | 16/37 |
