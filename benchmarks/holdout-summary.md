68 cases, 94 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 50/94 | 53% | 58% | 46/68 | 44% | 569,480 |
| Diff + touched files only | 30/94 | 32% | 35% | 27/68 | 64% | 16,903 |
| Diff + BM25 top-24 chunks | 40/94 | 43% | 45% | 38/68 | 55% | 23,524 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| file the diff does not touch | 29/54 | 6/54 | 20/54 |
| file the diff touches | 21/40 | 24/40 | 20/40 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| code | 25/43 | 16/43 | 20/43 |
| docs | 7/14 | 1/14 | 6/14 |
| tests | 18/37 | 13/37 | 14/37 |
