21 cases, 34 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 20/34 | 59% | 66% | 18/21 | 67% | 506,951 |
| Diff + touched files only | 3/34 | 9% | 10% | 2/21 | 27% | 13,676 |
| Diff + BM25 top-24 chunks | 15/34 | 44% | 44% | 13/21 | 67% | 23,395 |
| Diff + BM25 top-100 chunks | 18/34 | 53% | 56% | 15/21 | 59% | 90,483 |
| Diff + grep of changed identifiers | 17/34 | 50% | 54% | 15/21 | 71% | 75,998 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks | Diff + grep of changed identifiers |
|---|---|---|---|---|---|
| file the diff does not touch | 20/34 | 3/34 | 15/34 | 18/34 | 17/34 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks | Diff + grep of changed identifiers |
|---|---|---|---|---|---|
| code | 9/13 | 0/13 | 7/13 | 9/13 | 6/13 |
| docs | 3/5 | 0/5 | 3/5 | 3/5 | 3/5 |
| tests | 8/16 | 3/16 | 5/16 | 6/16 | 8/16 |
