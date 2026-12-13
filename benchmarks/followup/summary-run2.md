19 cases, 153 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 10/153 | 6% | 28% | 8/19 | 37% | 639,879 |
| Diff + touched files only | 6/153 | 4% | 13% | 5/19 | 32% | 55,805 |
| Diff + BM25 top-24 chunks | 8/153 | 5% | 14% | 5/19 | 40% | 29,258 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| file the diff does not touch | 4/23 | 0/23 | 4/23 |
| file the diff touches | 6/130 | 6/130 | 4/130 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| code | 3/40 | 4/40 | 4/40 |
| config | 2/2 | 2/2 | 2/2 |
| docs | 3/31 | 0/31 | 0/31 |
| tests | 2/80 | 0/80 | 2/80 |
