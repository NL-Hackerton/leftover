21 cases, 34 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 19/34 | 56% | 61% | 16/21 | 56% | 506,951 |
| Diff + touched files only | 4/34 | 12% | 14% | 4/21 | 33% | 13,676 |
| Diff + BM25 top-24 chunks | 15/34 | 44% | 42% | 12/21 | 55% | 23,395 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| file the diff does not touch | 19/34 | 4/34 | 15/34 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| code | 9/13 | 2/13 | 7/13 |
| docs | 3/5 | 0/5 | 3/5 |
| tests | 7/16 | 2/16 | 5/16 |
