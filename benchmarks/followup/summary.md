19 cases, 153 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 10/153 | 6% | 27% | 8/19 | 27% | 639,879 |
| Diff + touched files only | 5/153 | 3% | 12% | 4/19 | 22% | 55,805 |
| Diff + BM25 top-24 chunks | 5/153 | 3% | 12% | 4/19 | 21% | 29,258 |
| Diff + BM25 top-100 chunks | 7/153 | 5% | 17% | 5/19 | 29% | 100,616 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks |
|---|---|---|---|---|
| file the diff does not touch | 6/23 | 0/23 | 1/23 | 3/23 |
| file the diff touches | 4/130 | 5/130 | 4/130 | 4/130 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks | Diff + BM25 top-100 chunks |
|---|---|---|---|---|
| code | 4/40 | 3/40 | 2/40 | 4/40 |
| config | 2/2 | 2/2 | 2/2 | 2/2 |
| docs | 2/31 | 0/31 | 0/31 | 0/31 |
| tests | 2/80 | 0/80 | 1/80 | 1/80 |
