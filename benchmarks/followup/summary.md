18 cases, 149 ground-truth locations. Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.

| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | 10/149 | 7% | 28% | 8/18 | 29% | 659,283 |
| Diff + touched files only | 5/149 | 3% | 13% | 4/18 | 23% | 56,226 |
| Diff + BM25 top-24 chunks | 5/149 | 3% | 13% | 4/18 | 22% | 29,252 |

| Ground-truth location | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| file the diff does not touch | 6/21 | 0/21 | 1/21 |
| file the diff touches | 4/128 | 5/128 | 4/128 |


| Ground truth in | Whole repository, one request | Diff + touched files only | Diff + BM25 top-24 chunks |
|---|---|---|---|
| code | 4/38 | 3/38 | 2/38 |
| config | 2/2 | 2/2 | 2/2 |
| docs | 2/31 | 0/31 | 0/31 |
| tests | 2/78 | 0/78 | 1/78 |
